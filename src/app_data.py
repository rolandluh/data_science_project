"""Browser-sized data for the recommender page (app/): real model predictions and the cost settings of params.py.

Usage: python src/app_data.py    ->  data/processed/app/*.json, then python src/serve.py -> http://localhost:8000/app/

Same {columns, rows} layout and meta block as the former mock-up files (mockup/README.md, "Data files"); the schema of
every file is in app/README.md. Each save_*() skips if its output exists and matches APP_DATA_VERSION.
Nothing here is synthetic: meta.synthetic is empty in every file.

Demand growth (lifetime version, optimizer_v1 §4 and §7): Kreis factors for 2030 / 2035 come from
`data/processed/future_demand_now_bw.xlsx` (params.FUTURE_FACTORS_XLSX, built by src/build_future_factors.py from the
StandortTOOL dashboard values read by hand on 16 Dec 2026; read by optimize.kreis_factors). The page grows each site's
demand with its Kreis factor; without the workbook scenarios.json has no factors and the page uses the flat rate
params.GROWTH_PER_YEAR (editable on the page).
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import json
from datetime import datetime, timezone

import geopandas as gpd
import numpy as np
import pandas as pd

import extract_profile as XP
import features as F
import optimize as O
import params as P

OUT = P.APP_DATA_DIR
APP_DATA_VERSION = 5  # bump when a file's content or schema changes; the page refuses older files
# 2 (9 Dec 2026): candidates.json gets the municipality (gemeinde) of every candidate
# 3 (9 Dec 2026): candidates.json gets existing_m (minimum distance to existing stations)
# 4 (10 Dec 2026): Erlang sizing over the lifetime: candidates.json gets demand and sat, sizing.json holds the hourly
#   profiles (no target levels), defaults.json gets growth, scenarios.json drops occ_cap
# 5 (20 Dec 2026): scenarios.json factors from the StandortTOOL workbook (supply: points_2026, added_per_year,
#   trend_years, trend); defaults.json lifetime 10 years
VG250_TOWNS = "vg250_01-01.geo84.shape.ebenen/vg250_ebenen_0101/VG250_GEM.shp"
FULL_HOUR = 0.999  # overused-stations layer: an hour with every point busy (as in the mock-up)
OVERUSED_PERCENTILE = 0.75  # overused = share of full days above today's 75th percentile of the class (as in the mock-up)


def text(value):
    return "" if value is None or (isinstance(value, float) and np.isnan(value)) else str(value)


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    print(f"Saved {path} ({path.stat().st_size / 1e6:.1f} MB)")


def skip(path):
    if path.exists():
        try:
            if json.loads(path.read_text(encoding="utf-8")).get("meta", {}).get("version") == APP_DATA_VERSION:
                print(f"{path} exists, skipping")
                return True
        except ValueError:
            pass
        print(f"{path} is outdated, regenerating")
    return False


def meta(source, **extra):
    return {"version": APP_DATA_VERSION, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "source": source, "synthetic": [], **extra}


def model_meta():
    return json.loads(F._require(P.MODEL_DIR / "model_meta.json").read_text(encoding="utf-8"))


def low_confidence_m():
    path = P.MODEL_DIR / "validation.json"
    if path.exists():
        value = json.loads(path.read_text(encoding="utf-8")).get("low_confidence_m")
        if value:
            return int(value)
    return P.LOW_CONFIDENCE_DEFAULT_M


def load_kreise():
    kreise = gpd.read_file(F._require(P.PROCESSED / "kreise_bw.geojson"))[["AGS", "GEN", "BEZ"]]
    return kreise.sort_values("GEN").reset_index(drop=True)


def load_towns():
    """BW municipalities (VG250, land area) as polygons in metres: AGS, name."""
    towns = gpd.read_file(f"/vsizip/{F._require(P.VG250_ZIP).as_posix()}/{VG250_TOWNS}", encoding="utf-8")
    towns = towns[towns["AGS"].str.startswith("08") & (towns["GF"] == 4)]
    return towns.dissolve(by="AGS", aggfunc="first").reset_index()[["AGS", "GEN", "geometry"]].to_crs(P.METRIC_CRS)


def municipalities(df):
    """Municipality of every candidate (polygon it lies in, else the nearest one): list [{ags, name}] and row indices."""
    towns = load_towns().sort_values("GEN").reset_index(drop=True)
    pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs="EPSG:4326").to_crs(P.METRIC_CRS)
    joined = gpd.sjoin_nearest(pts, towns[["geometry"]], how="left")
    town_of = joined[~joined.index.duplicated()]["index_right"].reindex(range(len(df))).to_numpy()
    if np.isnan(town_of.astype(float)).any():
        raise ValueError("Some candidates got no municipality; check data/raw/vg250.zip")
    inside = gpd.sjoin(pts, towns[["geometry"]], how="inner", predicate="within")
    print(f"Municipalities: {len(towns)}; candidates inside a municipality polygon: {inside.index.nunique() / len(df):.1%}")
    return [{"ags": a, "name": n} for a, n in zip(towns["AGS"], towns["GEN"])], town_of.astype(int)


# ---------------------------------------------------------------------------
def save_candidates(kreise, out=OUT / "candidates.json"):
    if skip(out):
        return
    cand = pd.read_parquet(F._require(P.MODEL_DIR / "candidates.parquet"))
    pred = pd.read_parquet(F._require(P.MODEL_DIR / "candidate_predictions.parquet"))
    X = pd.read_parquet(F._require(P.MODEL_DIR / "candidate_features.parquet"))
    df = cand.merge(pred, on="cand_id").merge(X, on="cand_id")
    if len(df) != len(cand):
        raise ValueError("Predictions do not cover every candidate; run python src/predict.py")
    poi = df[[f"poi_{c}_500m" for c in P.POI_CATEGORIES]].sum(axis=1)
    towns, town_of = municipalities(df)
    existing = F.same_class_station_m(df["lat"], df["lon"], df["cls"] == "DC")  # existing-station spacing rule
    profile = XP.load_profile()
    demand, sat = np.zeros(len(df)), np.zeros(len(df), bool)
    for cls in ("AC", "DC"):  # offered demand behind the predicted served occupancy (optimizer_v1 §4, step 4)
        mask = (df["cls"] == cls).to_numpy()
        demand[mask], sat[mask] = O.offered_demand(df.loc[mask, "occ"].to_numpy(), O.hour_slots(profile, cls))
    kreis_index = {ags: i for i, ags in enumerate(kreise["AGS"])}
    m = model_meta()
    rows = [[int(r.cand_id), round(float(r.lat), 5), round(float(r.lon), 5), kreis_index[r.kreis], r.cls, round(float(r.occ), 4),
             int(r.low_conf), int(r.feed_m), int(r.out_of_range), r.dc_reason, int(round(r.residents_1km)), int(p),
             int(round(r.dist_major_road_m)), int(round(r.dist_station_m)), text(r.parking), text(r.source), int(g),
             int(round(e)), round(float(d), 3), int(s)]
            for r, p, g, e, d, s in zip(df.itertuples(index=False), poi, town_of, existing, demand, sat)]
    write_json(out, {
        "meta": meta("model/candidate_predictions.parquet (src/predict.py), candidates.parquet, candidate_features.parquet",
                     excluded_access=sorted(P.EXCLUDED_ACCESS),
                     dc_rule_m={"motorway": P.DC_MOTORWAY_M, "primary_road": P.DC_PRIMARY_M, "supermarket": P.DC_SUPERMARKET_M},
                     low_confidence_m=low_confidence_m(), range_features=P.RANGE_FEATURES,
                     model={"variant": m["main_variant"], "sklearn": m["sklearn"], "trained": m["generated"],
                            "candidate_age_days": m["candidate_age_days"]}),
        "kreise": [{"ags": a, "name": n, "type": b} for a, n, b in kreise[["AGS", "GEN", "BEZ"]].itertuples(index=False)],
        "gemeinden": towns,  # index = row.gemeinde
        "columns": ["id", "lat", "lon", "kreis", "type", "occ", "low_conf", "feed_m", "out_of_range", "dc_reason",
                    "residents_1km", "destinations_500m", "major_road_m", "station_m", "parking", "source", "gemeinde",
                    "existing_m", "demand", "sat"],
        "rows": rows,
    })


def save_cells(out=OUT / "cells.json"):
    if skip(out):
        return
    cells = pd.read_parquet(F._require(P.MODEL_DIR / "cells.parquet"))
    pred = pd.read_parquet(F._require(P.MODEL_DIR / "cell_predictions.parquet"))
    df = cells.merge(pred, on="cell_id")
    rows = [[round(float(a), 5), round(float(b), 5), round(float(c), 4), round(float(d), 4)]
            for a, b, c, d in zip(df["lat"], df["lon"], df["occ_AC"], df["occ_DC"])]
    write_json(out, {"meta": meta("model/cell_predictions.parquet (src/predict.py)",
                                  defaults={"parking": P.CELL_PARKING_DEFAULT, "fee": P.CELL_FEE_DEFAULT}),
                     "columns": ["lat", "lon", "occ", "occ_dc"], "rows": rows})


def save_stations(out=OUT / "stations.json"):
    if skip(out):
        return
    reg = F.load_register()
    rows = [[round(float(r.lat), 5), round(float(r.lon), 5), int(r.points), float(r.kw) if pd.notna(r.kw) else None,
             text(r.operator), text(r.city)] for r in reg.itertuples(index=False)]
    write_json(out, {"meta": meta("ladesaeulen.json (Bundesnetzagentur register)"),
                     "columns": ["lat", "lon", "points", "kw", "operator", "city"], "rows": rows})


def save_overused(out=OUT / "overused.json"):
    """Saturation map layer (v2 §9): feed stations by share of days with a fully occupied hour."""
    if skip(out):
        return
    daily = pd.read_parquet(F._require(P.PROCESSED / "auslastung_taeglich_bw.parquet"),
                            columns=["id", "valid", "charging_point_hours", "capacity_point_hours", "peak_hour_occupancy"])
    daily = daily[daily["valid"]].copy()
    daily["full"] = daily["peak_hour_occupancy"] >= FULL_HOUR
    stats = daily.groupby("id").agg(days=("full", "size"), cph=("charging_point_hours", "sum"),
                                    cap=("capacity_point_hours", "sum"), full_share=("full", "mean"))
    stats = stats[(stats["days"] >= P.MIN_VALID_DAYS) & (stats["cap"] > 0)]
    stats["occ"] = stats["cph"] / stats["cap"]
    stats.index = stats.index.astype(str)
    info = pd.read_parquet(F._require(P.PROCESSED / "auslastung_stationen_bw.parquet"))
    info["id"] = info["id"].astype(str)
    info = info.set_index("id")
    stats["cls"] = np.where(pd.to_numeric(info["max_electric_power"], errors="coerce").reindex(stats.index) / 1000 >= P.DC_KW, "DC", "AC")
    feed = gpd.read_file(F._require(P.PROCESSED / "historie_bw.geojson"), columns=["id", "geometry"])
    feed["id"] = feed["id"].astype(str)
    feed = feed.drop_duplicates("id").set_index("id")
    stats = stats.join(pd.DataFrame({"lat": feed.geometry.y, "lon": feed.geometry.x}), how="inner")
    targets = {c: round(float(stats.loc[stats["cls"] == c, "full_share"].quantile(OVERUSED_PERCENTILE)), 4) for c in ("AC", "DC")}
    rows = [[sid, round(r.lat, 5), round(r.lon, 5), r.cls, round(float(r.full_share), 4), round(float(r.occ), 4), int(r.days),
             int(r.full_share > targets[r.cls]), text(info.at[sid, "name"]) if sid in info.index else "",
             text(info.at[sid, "operator_name"]) if sid in info.index else ""]
            for sid, r in stats.iterrows()]
    write_json(out, {"meta": meta("auslastung_taeglich_bw.parquet, historie_bw.geojson", min_valid_days=P.MIN_VALID_DAYS,
                                  full_hour_threshold=FULL_HOUR, targets=targets, target_percentile=OVERUSED_PERCENTILE),
                     "columns": ["id", "lat", "lon", "type", "full_share", "occ", "days", "overused", "name", "operator"],
                     "rows": rows})


def save_sizing(out=OUT / "sizing.json"):
    """optimizer_v1 §4: hourly profiles of the Erlang sizing, saturation share, size cap."""
    if skip(out):
        return
    profile = XP.load_profile()
    write_json(out, {"meta": meta(f"{P.PROFILE_OUT.name} (src/extract_profile.py)", profile=profile["meta"]),
                     "reference_points": O.REFERENCE_POINTS, "saturation_share": P.SATURATION_SHARE,
                     "day_weights": profile["day_weights"], "profiles": profile["profiles"], "max_points": P.MAX_POINTS})


def save_scenarios(kreise, out=OUT / "scenarios.json"):
    """Kreis demand growth factors for 2030 / 2035 (empty without params.FUTURE_FACTORS_XLSX)."""
    if skip(out):
        return
    factors = O.kreis_factors(kreise["AGS"]) or {}
    trend = {"kreis": "the Kreis's own", "state": "the Baden-Württemberg"}[P.KREIS_SUPPLY_TREND]
    note = (f"(StandortTOOL public demand in Y / 2026) / (charging points in Y / 2026) per Kreis, points growing linearly "
            f"by {trend} {P.SUPPLY_TREND_YEARS[0]}-{P.SUPPLY_TREND_YEARS[-1]} average of points added per year "
            "(optimizer_v1 §7)" if factors else
            f"Kreis factors not available; build {P.FUTURE_FACTORS_XLSX} with python src/build_future_factors.py "
            "(until then the page grows demand by a flat rate per year)")
    write_json(out, {"meta": meta(f"{P.FUTURE_FACTORS_XLSX} (src/build_future_factors.py, StandortTOOL dashboard values)",
                                  factor_definition=note),
                     "years": list(P.SCENARIO_YEARS) if factors else [], "supply": O.supply_summary(), "factors": factors})


def save_defaults(out=OUT / "defaults.json"):
    """All cost, revenue and optimizer defaults from params.py; the page keeps no copy of its own."""
    if skip(out):
        return
    write_json(out, {
        "meta": meta("src/params.py (cost table: notes and concepts/charging_cost_table.md)"),
        "budget_eur": P.BUDGET_PLACEHOLDER_EUR,
        "build_types": {c: {"label": P.BUILD_TYPES[c]["label"], **O.cost_settings(c)} for c in ("AC", "DC")},
        "spacing_m": P.SPACING_M,
        "existing_spacing_m": P.EXISTING_SPACING_M,
        "max_points": P.MAX_POINTS,
        "growth": {"on": P.GROWTH_ON, "rate": P.GROWTH_PER_YEAR},
        "low_confidence_m": low_confidence_m(),
        "recheck": [],
        "notes": {"money": "net of VAT", "running_DC": "without electricity and without a demand charge (cost table)",
                  "quota": "greenhouse-gas quota not included (0 ct/kWh) by decision"},
    })


def save_places(out=OUT / "places.json"):
    if skip(out):
        return
    towns = gpd.read_file(f"/vsizip/{F._require(P.VG250_ZIP).as_posix()}/{VG250_TOWNS}", encoding="utf-8")
    towns = towns[towns["AGS"].str.startswith("08") & (towns["GF"] == 4)]
    towns = towns.dissolve(by="AGS", aggfunc="first").reset_index()[["AGS", "GEN", "geometry"]]
    centre = towns.to_crs(P.METRIC_CRS).geometry.representative_point().to_crs("EPSG:4326")
    rows = sorted([name, ags[:5], round(p.y, 5), round(p.x, 5)] for name, ags, p in zip(towns["GEN"], towns["AGS"], centre))
    write_json(out, {"meta": meta("BKG VG250 municipalities (data/raw/vg250.zip)"), "columns": ["name", "kreis_ags", "lat", "lon"], "rows": rows})


def main():
    kreise = load_kreise()
    save_defaults()
    save_sizing()
    save_scenarios(kreise)
    save_places()
    save_stations()
    save_overused()
    save_cells()
    save_candidates(kreise)


if __name__ == "__main__":
    main()
