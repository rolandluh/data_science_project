"""Site table, candidate table and cell table with their features (v1 §2, §4, §9; v2).

Usage: python src/prepare.py    ->  data/processed/model/{sites,site_features,candidates,candidate_features,
                                     cells,cell_features}.parquet

Each save_*() skips if its output exists (delete it to regenerate), like src/extract.py.

Site table (v1 §2): feed stations with >= 14 valid days are merged into sites (single linkage within 50 m; a site
with AC and DC stations is split into an AC part and a DC part). Target = sum of charging point-hours / sum of
capacity point-hours over the valid days, with each day's capacity scaled by the day's usage level (day_levels), so
sites seen only in a busy or a quiet season stay comparable; occupancy_raw is the same without the scaling. Opening date = earliest register commissioning date within 50 m.
The new-site test (v1 §8) needs the same sums before and after NEW_SITE_CUT, so they are stored too.
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import geopandas as gpd
import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN
from sklearn.neighbors import KDTree

import features as F
import params as P

SITES = P.MODEL_DIR / "sites.parquet"
SITE_FEATURES = P.MODEL_DIR / "site_features.parquet"
CANDIDATES = P.MODEL_DIR / "candidates.parquet"
CANDIDATE_FEATURES = P.MODEL_DIR / "candidate_features.parquet"
CELLS = P.MODEL_DIR / "cells.parquet"
CELL_FEATURES = P.MODEL_DIR / "cell_features.parquet"


def _skip(path):
    if path.exists():
        print(f"{path} exists, skipping")
        return True
    return False


def _save(df, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    print(f"Saved {path} ({len(df)} rows)")


# ---------------------------------------------------------------------------
# Operator groups (v1 §4)
# ---------------------------------------------------------------------------
def operator_groups(feed):
    """Operator name -> group by the v1 rule. `feed` = located feed stations with operator, is_dc, x, y."""
    groups = {}
    for name, g in feed.groupby("operator"):
        if "enbw" in str(name).lower():
            groups[name] = "enbw"
        elif len(g) < P.OPERATOR_MIN_STATIONS:
            groups[name] = "other"
        elif g["is_dc"].mean() >= P.OPERATOR_FAST_DC_SHARE:
            groups[name] = "fast_network"
        else:
            spread_km = np.sqrt(((g["x"] - g["x"].mean()) ** 2 + (g["y"] - g["y"].mean()) ** 2).mean()) / 1000
            groups[name] = ("city" if spread_km < P.OPERATOR_CITY_SPREAD_KM
                            else "regional" if spread_km < P.OPERATOR_REGIONAL_SPREAD_KM else "statewide")
    return groups


# ---------------------------------------------------------------------------
# Site table
# ---------------------------------------------------------------------------
def day_levels(daily, rounds=50):
    """Usage level of each day (mean 1 over the days): charging = capacity x station level x day level, fitted by turns.

    Each station is compared with itself, so new stations joining the feed do not move the level (a plain daily mean
    would). `daily` = rows of one class with id, date, charging_point_hours, capacity_point_hours.
    """
    charging, capacity, sid, day = (daily[c] for c in ("charging_point_hours", "capacity_point_hours", "id", "date"))
    station = charging.groupby(sid).sum() / capacity.groupby(sid).sum()
    for _ in range(rounds):
        level = charging.groupby(day).sum() / (capacity * sid.map(station)).groupby(day).sum()
        level = level / level.mean()
        station = charging.groupby(sid).sum() / (capacity * day.map(level)).groupby(sid).sum()
    return level


def stuck_days(daily, min_days=P.STUCK_DAYS):
    """True for days in a run of at least min_days on which a station charges all day without any new session."""
    d = daily.sort_values(["id", "date"])
    still = (d["session_starts"] == 0) & (d["charging_point_hours"] >= 0.98 * d["observed_hours"]) & (d["charging_point_hours"] > 0)
    new_run = (d["id"] != d["id"].shift()) | (still != still.shift()) | (d["date"].diff() > pd.Timedelta(days=1))
    length = still.groupby(new_run.cumsum()).transform("size")
    return (still & (length >= min_days)).reindex(daily.index)


def idle_gaps(daily):
    """Missing days of idle stations as rows with zero charging (params.IDLE_GAP_DAYS says why). `daily` = valid days."""
    d = daily.sort_values(["id", "date"])
    n = d.groupby("date").size()
    outage = n.index[n < P.IDLE_GAP_MIN_FEED * n.rolling(15, center=True, min_periods=1).median()]
    missing = (d.groupby("id")["date"].shift(-1) - d["date"]).dt.days.fillna(0).astype(int) - 1
    start = d[(d["charging_point_hours"] == 0) & missing.between(1, P.IDLE_GAP_DAYS)]
    rows = start.loc[start.index.repeat(missing[start.index])]
    date = rows["date"] + pd.to_timedelta(rows.groupby(level=0).cumcount() + 1, unit="D")
    rows = rows.assign(date=date, capacity_point_hours=rows["mean_points"] * 24, observed_hours=24.0, session_starts=0)
    in_feed = rows["date"].isin(n.index) & ~rows["date"].isin(outage)
    return rows[in_feed & (rows["date"] >= P.DELTA_FIRST_DAY)]


def station_table():
    """Feed stations with location, class, operator and valid-day sums (all days, before and after the cut)."""
    daily = pd.read_parquet(F._require(P.PROCESSED / "auslastung_taeglich_bw.parquet"),
                            columns=["id", "date", "valid", "charging_point_hours", "capacity_point_hours", "mean_points",
                                     "session_starts", "observed_hours"])
    daily = daily[daily["valid"] & (daily["capacity_point_hours"] > 0)].copy()
    daily["id"] = daily["id"].astype(str)
    gaps = idle_gaps(daily)
    print(f"Idle days missing from the change-only feed, added with zero usage: {len(gaps)}")
    daily = pd.concat([daily, gaps], ignore_index=True)
    info = F.load_feed_stations()
    excluded = daily["id"].map(info["operator_name"]).isin(P.EXCLUDED_OPERATORS)
    stuck = stuck_days(daily)
    print(f"Left out: {excluded.sum()} station-days of excluded operators, {(stuck & ~excluded).sum()} with a stuck status, "
          f"of {len(daily)}")
    daily = daily[~excluded & ~stuck].copy()
    is_dc = pd.to_numeric(info["max_electric_power"], errors="coerce") / 1000 >= P.DC_KW
    daily["is_dc"] = daily["id"].map(is_dc)
    cut = pd.Timestamp(P.NEW_SITE_CUT)
    rows = []
    for part, sub in [("", daily), ("_pre", daily[daily["date"] < cut]), ("_post", daily[daily["date"] >= cut])]:
        # Levels per period, so the training period of the new-site test never sees later days
        sub = sub.assign(cap_adj=pd.concat([g["capacity_point_hours"] * g["date"].map(day_levels(g)) for _, g in sub.groupby("is_dc")]))
        agg = sub.groupby("id").agg(**{f"days{part}": ("date", "size"), f"cph{part}": ("charging_point_hours", "sum"),
                                      f"cap{part}": ("capacity_point_hours", "sum"), f"cap_adj{part}": ("cap_adj", "sum"),
                                      f"mid_date{part}": ("date", "median")})
        rows.append(agg)
    stats = pd.concat(rows, axis=1)
    stats["points"] = daily.groupby("id")["mean_points"].median()
    for part in ["_pre", "_post"]:
        stats[f"days{part}"] = stats[f"days{part}"].fillna(0).astype(int)
        cols = [f"cph{part}", f"cap{part}", f"cap_adj{part}"]
        stats[cols] = stats[cols].fillna(0)

    st = stats.join(info[["lat", "lon"]].dropna(), how="inner")
    states = gpd.read_file(F._require(P.PROCESSED / "laender.geojson"))
    points = gpd.GeoSeries(gpd.points_from_xy(st["lon"], st["lat"]), index=st.index, crs="EPSG:4326")
    st = st[points.within(states.loc[states["AGS"] == "08"].to_crs("EPSG:4326").union_all())].copy()
    print(f"Feed stations dropped, no position or moved out of the state: {len(stats) - len(st)} of {len(stats)}")
    st["is_dc"] = is_dc.reindex(st.index)
    st["operator"] = info["operator_name"].reindex(st.index).fillna("unknown").astype(str)
    st[["x", "y"]] = F._xy(st["lat"], st["lon"])
    return st


def save_site_table(out=SITES):
    if _skip(out):
        return
    st = station_table()
    groups = operator_groups(st.reset_index())  # rule on all located feed stations
    st = st[st["days"] >= P.MIN_VALID_DAYS].copy()
    print(f"Feed stations with >= {P.MIN_VALID_DAYS} valid days and a location: {len(st)} "
          f"({(~st['is_dc']).sum()} AC, {st['is_dc'].sum()} DC)")
    st["cluster"] = DBSCAN(eps=P.SITE_RADIUS_M, min_samples=1).fit_predict(st[["x", "y"]].to_numpy())
    st["cls"] = np.where(st["is_dc"], "DC", "AC")
    st["site_id"] = "S" + st["cluster"].astype(str) + "_" + st["cls"]

    reg = F.load_register()
    reg_tree = KDTree(reg[["x", "y"]].to_numpy())
    near = reg_tree.query_radius(st[["x", "y"]].to_numpy(), r=P.REGISTER_MATCH_M)

    site_rows = []
    for sid, g in st.groupby("site_id"):
        idx = [i for pos in g.index.map(st.index.get_loc) for i in near[pos]]
        cand = reg.iloc[sorted(set(idx))] if idx else reg.iloc[[]]
        same = cand[cand["is_dc"] == g["is_dc"].iloc[0]]
        opened = (same if len(same) else cand)["opened"].min()
        main = g["cap"].idxmax()
        row = {"site_id": sid, "cls": g["cls"].iloc[0], "is_dc": bool(g["is_dc"].iloc[0]),
               "cluster": int(g["cluster"].iloc[0]), "n_stations": len(g), "points": float(g["points"].sum()),
               "x": g["x"].mean(), "y": g["y"].mean(), "operator": g.at[main, "operator"],
               "has_register": bool(len(cand)), "opened": opened}
        for part in ["", "_pre", "_post"]:
            cph, cap, cap_adj = (g[f"{c}{part}"].sum() for c in ("cph", "cap", "cap_adj"))
            row[f"occupancy{part}"] = min(cph / cap_adj, 1.0) if cap_adj > 0 else np.nan
            row[f"occupancy_raw{part}"] = cph / cap if cap > 0 else np.nan
            row[f"days{part}"] = int(g[f"days{part}"].max())
            mid = g[f"mid_date{part}"].dropna()
            row[f"mid_date{part}"] = mid.median() if len(mid) else pd.NaT
        site_rows.append(row)
    sites = pd.DataFrame(site_rows)
    ll = gpd.GeoSeries(gpd.points_from_xy(sites["x"], sites["y"]), crs=P.METRIC_CRS).to_crs("EPSG:4326")
    sites["lat"], sites["lon"] = ll.y.to_numpy(), ll.x.to_numpy()
    for part in ["", "_pre", "_post"]:
        sites[f"age_days{part}"] = (sites[f"mid_date{part}"] - sites["opened"]).dt.days.clip(lower=0)
    sites["operator_group"] = sites["operator"].map(groups).fillna("other")
    ctx_attrs = _site_attrs(sites)
    sites = pd.concat([sites, ctx_attrs], axis=1)
    print(f"Sites: {len(sites)} parts ({(sites['cls'] == 'AC').sum()} AC, {(sites['cls'] == 'DC').sum()} DC) "
          f"from {sites['cluster'].nunique()} locations; register match {sites['has_register'].mean():.0%}")
    print("Operator groups:", sites["operator_group"].value_counts().to_dict())
    _check_sites(sites)
    _save(sites, out)


def _site_attrs(sites):
    park = gpd.read_file(F._require(P.PROCESSED / "parkplaetze_kombiniert_bw.geojson"), columns=["parking", "type", "fee", "has_fee"])
    park = park[park.geometry.notna()].reset_index(drop=True)
    ctx = {"park": park, "park_tree": KDTree(F._geom_xy(park))}
    return F.site_attributes(sites["lat"], sites["lon"], ctx)


def _check_sites(sites):
    """Plausibility checks; fail loudly with the reason."""
    problems = []
    if not 3000 <= len(sites) <= 7000:
        problems.append(f"{len(sites)} site parts, expected about 4,500 (v1 §2)")
    if sites["occupancy"].isna().any() or not sites["occupancy"].between(0, 1).all():
        problems.append("occupancy outside 0-1 or missing")
    if not sites["lat"].between(47.4, 49.9).all() or not sites["lon"].between(7.4, 10.6).all():
        problems.append("site coordinates outside Baden-Wuerttemberg")
    if problems:
        raise ValueError("Site table failed checks: " + "; ".join(problems))
    print(f"Checks passed: mean occupancy AC {sites.loc[~sites['is_dc'], 'occupancy'].mean():.3f}, "
          f"DC {sites.loc[sites['is_dc'], 'occupancy'].mean():.3f}")


def save_site_features(ctx, out=SITE_FEATURES):
    if _skip(out):
        return
    sites = pd.read_parquet(SITES)
    X = F.build_features(sites, ctx)
    X.insert(0, "site_id", sites["site_id"].to_numpy())
    X["baseline_supply_gap"] = F.supply_gap(sites["lat"].to_numpy(), sites["lon"].to_numpy(), ctx)
    _save(X, out)


# ---------------------------------------------------------------------------
# Candidates (v1 §6, §9) and cells
# ---------------------------------------------------------------------------
def save_candidate_table(ctx, out=CANDIDATES):
    """Public parking candidates inside a BW Kreis, with the AC/DC context rule (v1 §6)."""
    if _skip(out):
        return
    park = gpd.read_file(F._require(P.PROCESSED / "parkplaetze_kombiniert_bw.geojson"),
                         columns=["name", "parking", "type", "fee", "has_fee", "access", "source"])
    park = park[~park["access"].isin(P.EXCLUDED_ACCESS) & park.geometry.notna()].copy()
    park["geometry"] = park.geometry.representative_point()
    kreise = gpd.read_file(F._require(P.PROCESSED / "kreise_bw.geojson"))[["AGS", "geometry"]]
    joined = gpd.sjoin(park, kreise, how="inner", predicate="within")
    park = joined[~joined.index.duplicated()].drop(columns="index_right").reset_index(drop=True)
    lat, lon = park.geometry.y.to_numpy(), park.geometry.x.to_numpy()
    xy = F._xy(lat, lon)
    motorway_m = ctx["motorway_point_tree"].query(xy, k=1)[0][:, 0]
    supermarket_m = ctx["poi_trees"]["supermarket"].query(xy, k=1)[0][:, 0]
    primary_m = ctx["primary_tree"].query(xy, k=1)[0][:, 0]
    reason = np.full(len(park), "", dtype=object)  # first rule that applies, in this order
    reason[supermarket_m <= P.DC_SUPERMARKET_M] = "supermarket"
    reason[primary_m <= P.DC_PRIMARY_M] = "primary road"
    reason[motorway_m <= P.DC_MOTORWAY_M] = "motorway"
    cand = pd.DataFrame({
        "cand_id": np.arange(len(park)), "lat": lat, "lon": lon, "kreis": park["AGS"].to_numpy(),
        "cls": np.where(reason != "", "DC", "AC"), "dc_reason": reason,
        "parking_kind": [F.parking_kind(p, t) for p, t in zip(park["parking"], park["type"])],
        "fee": [F.fee_value(f, h) for f, h in zip(park["fee"], park["has_fee"])],
        "parking": park["parking"].fillna("").astype(str), "source": park["source"].fillna("").astype(str),
        "name": park["name"].fillna("").astype(str),
    })
    print(f"Candidates: {len(cand)} public parking sites; DC by rule {(cand['cls'] == 'DC').mean():.1%}")
    if not 80_000 <= len(cand) <= 150_000:
        raise ValueError(f"{len(cand)} candidates, expected about 115,000 (v1 §9)")
    _save(cand, out)


def save_candidate_features(ctx, out=CANDIDATE_FEATURES):
    """Candidate features at the mature age; operator columns are set per group when predicting (marginalized)."""
    if _skip(out):
        return
    cand = pd.read_parquet(CANDIDATES)
    pts = cand.assign(is_dc=cand["cls"] == "DC", age_days=P.CANDIDATE_AGE_DAYS, operator_group="other")
    X = F.build_features(pts, ctx)
    X.insert(0, "cand_id", cand["cand_id"].to_numpy())
    _save(X, out)


def save_cell_table(ctx, out=CELLS):
    if _skip(out):
        return
    cells = pd.DataFrame({"cell_id": np.arange(len(ctx["cell_lat"])), "lat": ctx["cell_lat"], "lon": ctx["cell_lon"],
                          "residents": ctx["cell_res"]})
    _save(cells, out)


def save_cell_features(ctx, out=CELL_FEATURES):
    """Cells get explicit site defaults (v1 §9); is_dc is set when predicting (both classes are scored)."""
    if _skip(out):
        return
    cells = pd.read_parquet(CELLS)
    pts = cells.assign(is_dc=False, age_days=P.CANDIDATE_AGE_DAYS, operator_group="other",
                       parking_kind=P.CELL_PARKING_DEFAULT, fee=P.CELL_FEE_DEFAULT)
    X = F.build_features(pts, ctx)
    X.insert(0, "cell_id", cells["cell_id"].to_numpy())
    _save(X, out)


def main():
    save_site_table()
    outputs = [SITE_FEATURES, CANDIDATES, CANDIDATE_FEATURES, CELLS, CELL_FEATURES]
    if all(p.exists() for p in outputs):
        print("All feature tables exist; delete one to regenerate it")
        return
    print("Loading feature sources ...")
    ctx = F.load_context()
    save_site_features(ctx)
    save_candidate_table(ctx)
    save_candidate_features(ctx)
    save_cell_table(ctx)
    save_cell_features(ctx)


if __name__ == "__main__":
    main()
