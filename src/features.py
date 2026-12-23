"""One shared feature function for training sites, candidates and 500 m cells (v1 §4, §9).

    ctx = load_context()                    # reads every source once
    X = build_features(points, ctx)         # points: DataFrame with lat, lon, is_dc, age_days, operator_group,
                                            #         parking_kind, fee
    site_attributes(lat, lon, ctx)          # parking kind and fee of the nearest parking site within 50 m

Location features depend only on the coordinates, so a place gets the same values whether it is scored as a training
site, a candidate or a cell (tests/test_features.py checks this). Register charging points within OWN_SITE_M of the
place count as its own points and are left out of the competition features, for every kind of place alike.
"""
import json

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from sklearn.neighbors import KDTree

import params as P

# Competition features and the direction they may move a prediction (v2 §4): more supply nearby -> lower,
# further from the next station -> higher. Used for monotonic_cst.
COMPETITION_DIRECTION = {
    "points_500m": -1, "points_1km": -1, "points_5km": -1, "kw_1km": -1,
    "dist_station_m": 1, "dist_dc_station_m": 1,
}
PARKING_KINDS = ["surface", "street", "garage", "unknown"]
# Optional feature groups (params.EXTRA_FEATURE_GROUPS) and their columns, in model order
EXTRA_GROUP_COLUMNS = {
    "census": [f"{c}_1km" for c in P.CENSUS_COLUMNS],
    "destinations_extra": [f"poi_{c}_500m" for c in P.EXTRA_POI_CATEGORIES],
    "destination_distances": [f"dist_{c}_m" for c in P.DISTANCE_POI_CATEGORIES],
}


def _xy(lat, lon):
    pts = gpd.GeoSeries(gpd.points_from_xy(np.asarray(lon, float), np.asarray(lat, float)), crs="EPSG:4326").to_crs(P.METRIC_CRS)
    return np.column_stack([pts.x.to_numpy(), pts.y.to_numpy()])


def _geom_xy(gdf):
    pts = gdf.to_crs(P.METRIC_CRS).geometry.representative_point()
    return np.column_stack([pts.x.to_numpy(), pts.y.to_numpy()])


def _sample_lines(gdf, step=P.LINE_SAMPLE_M):
    """Vertices of line geometries densified to at most `step` metres apart (metric CRS): distances and lengths
    then come from a KDTree on these points."""
    geoms = gdf.to_crs(P.METRIC_CRS).geometry
    geoms = geoms[geoms.notna() & ~geoms.is_empty].to_numpy()
    return shapely.get_coordinates(shapely.segmentize(geoms, max_segment_length=step))


def _max_kv(voltage):
    vals = []
    for part in str(voltage or "").split(";"):
        try:
            vals.append(float(part.strip()) / 1000)
        except ValueError:
            continue
    return max(vals) if vals else np.nan


def _require(path):
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing. Run python src/extract.py first (see docs/pipeline.md).")
    return path


def _num(series):
    return pd.to_numeric(series.astype(str).str.replace(",", ".", regex=False), errors="coerce")


def load_register():
    """Register stations (Bundesnetzagentur) with metric coordinates, points, kW and opening date."""
    reg = json.load(open(_require(P.PROCESSED / "ladesaeulen.json"), encoding="utf-8"))
    df = pd.DataFrame(reg["rows"], columns=reg["columns"])
    lat_col = next(c for c in df.columns if c.startswith("Breitengrad"))
    lon_col = next(c for c in df.columns if c.startswith("L") and c.endswith("ngengrad"))
    out = pd.DataFrame({
        "lat": _num(df[lat_col]), "lon": _num(df[lon_col]),
        "points": _num(df["Anzahl Ladepunkte"]).fillna(1),
        "kw": _num(df["Nennleistung Ladeeinrichtung [kW]"]),
        "opened": pd.to_datetime(df["Inbetriebnahmedatum"], format="%d.%m.%Y", errors="coerce"),
        "operator": df["Betreiber"].astype(str),
        "city": df["Ort"].astype(str),
    }).dropna(subset=["lat", "lon"]).reset_index(drop=True)
    out[["x", "y"]] = _xy(out["lat"], out["lon"])
    out["is_dc"] = out["kw"] >= P.DC_KW
    return out


def load_feed_stations():
    """Station details of the occupancy feed (operator, power, last position), indexed by station id as string."""
    path = _require(P.PROCESSED / "auslastung_stationen_bw.parquet")
    info = pd.read_parquet(path)
    if not {"lat", "lon"} <= set(info.columns):
        raise ValueError(f"{path} is an older version without positions (lat, lon). Copy the current file from a teammate, or "
                         f"delete it and auslastung_taeglich_bw.parquet and run python src/extract.py (needs the history data).")
    info["id"] = info["id"].astype(str)
    return info.set_index("id")


def _groups(groups):
    groups = list(P.EXTRA_FEATURE_GROUPS if groups is None else groups)
    unknown = set(groups) - set(EXTRA_GROUP_COLUMNS)
    if unknown:
        raise ValueError(f"unknown feature groups {sorted(unknown)}; choose from {list(EXTRA_GROUP_COLUMNS)}")
    return [g for g in EXTRA_GROUP_COLUMNS if g in groups]


def load_context(groups=None):
    """Read every feature source once; returns coordinates, values and KDTrees. `groups`: optional feature groups to
    load (default params.EXTRA_FEATURE_GROUPS)."""
    ctx = {"groups": _groups(groups)}
    pop = np.array(json.load(open(_require(P.PROCESSED / "bevoelkerung_500m.json"), encoding="utf-8")), float)
    ctx["cell_lat"], ctx["cell_lon"], ctx["cell_res"] = pop[:, 0], pop[:, 1], pop[:, 2]
    ctx["cell_xy"] = _xy(pop[:, 0], pop[:, 1])
    ctx["cell_tree"] = KDTree(ctx["cell_xy"])

    def grid(name, cols):
        d = json.load(open(_require(P.PROCESSED / name), encoding="utf-8"))
        g = pd.DataFrame(d["rows"], columns=d["columns"])
        key = pd.DataFrame({"lat": np.round(pop[:, 0], 5), "lon": np.round(pop[:, 1], 5)})
        g["lat"], g["lon"] = g["lat"].round(5), g["lon"].round(5)
        merged = key.merge(g[["lat", "lon"] + cols].drop_duplicates(["lat", "lon"]), on=["lat", "lon"], how="left")
        return merged[cols].apply(pd.to_numeric, errors="coerce").to_numpy()

    ctx["cell_house"] = grid("nachfrage_luecke_500m_bw.json", ["house_share"])[:, 0]
    ctx["cell_evpub"] = grid("nachfrage_luecke_500m_bw.json", ["ev_public"])[:, 0]
    ctx["cell_income"] = grid("einkommen_500m_bw.json", ["median_income"])[:, 0]
    ctx["cell_ev"] = grid("ev_bevoelkerung_500m_bw.json", ["ev_index"])[:, 0]
    if "census" in ctx["groups"]:
        ctx["cell_census"] = grid("zensus_merkmale_500m_bw.json", P.CENSUS_COLUMNS)

    ev5 = gpd.read_file(_require(P.PROCESSED / "ev_anteil_5km_bw.geojson"))[["ev_share", "geometry"]]
    ctx["ev5"] = ev5.to_crs(P.METRIC_CRS)

    pois = gpd.read_file(_require(P.PROCESSED / "poi_osm_bw.geojson"))
    pois = pois[pois.geometry.notna()]
    extra = {"destinations_extra", "destination_distances"} & set(ctx["groups"])
    categories = P.POI_CATEGORIES + (P.EXTRA_POI_CATEGORIES if extra else [])
    missing = [c for c in P.EXTRA_POI_CATEGORIES if c in categories and not (pois["category"] == c).any()]
    if missing:
        raise ValueError(f"poi_osm_bw.geojson has no {missing}; delete it and run python src/extract.py again")
    ctx["poi_trees"] = {c: KDTree(_geom_xy(pois[pois["category"] == c])) for c in categories
                        if (pois["category"] == c).any()}

    rp = gpd.read_file(_require(P.PROCESSED / "strassenpunkte_osm_bw.geojson"))
    ctx["motorway_point_tree"] = KDTree(_geom_xy(rp))
    roads = gpd.read_file(_require(P.PROCESSED / "strassen_osm_bw.geojson"))
    ctx["major_road_tree"] = KDTree(_sample_lines(roads))
    ctx["motorway_tree"] = KDTree(_sample_lines(roads[roads["highway"] == "motorway"]))
    ctx["primary_tree"] = KDTree(_sample_lines(roads[roads["highway"] == "primary"]))

    subs = gpd.read_file(_require(P.PROCESSED / "umspannwerke_osm_bw.geojson"))
    subs_kv = subs["voltage"].map(_max_kv)
    ctx["substation_tree"] = KDTree(_geom_xy(subs[subs_kv >= P.HV_LINE_MIN_KV]))  # HV/MV substations (Umspannwerke)
    ctx["local_substation_tree"] = KDTree(_geom_xy(subs[subs["substation"] == "minor_distribution"]))
    lines = gpd.read_file(_require(P.PROCESSED / "stromleitungen_osm_bw.geojson"))
    ctx["hv_line_tree"] = KDTree(_sample_lines(lines[lines["max_voltage_kv"] >= P.HV_LINE_MIN_KV]))

    reg = load_register()
    ctx["register"] = reg
    ctx["reg_tree"] = KDTree(reg[["x", "y"]].to_numpy())
    ctx["reg_dc_tree"] = KDTree(reg.loc[reg["is_dc"], ["x", "y"]].to_numpy())
    ctx["reg_points"] = reg["points"].to_numpy()
    ctx["reg_kw"] = (reg["kw"].fillna(0)).to_numpy()

    park = gpd.read_file(_require(P.PROCESSED / "parkplaetze_kombiniert_bw.geojson"),
                         columns=["parking", "type", "fee", "has_fee", "access"])
    park = park[park.geometry.notna()].reset_index(drop=True)
    ctx["park"] = park
    ctx["park_xy"] = _geom_xy(park)
    ctx["park_tree"] = KDTree(ctx["park_xy"])
    return ctx


def parking_kind(parking, mobidata_type=None):
    """Parking kind from the OSM `parking` tag, else the MobiData type: surface / street / garage / unknown."""
    p = str(parking or "").lower()
    t = str(mobidata_type or "").upper()
    if p in {"surface", "layby", "carports"} or t == "OFF_STREET_PARKING_GROUND":
        return "surface"
    if p in {"street_side", "lane", "on_kerb", "half_on_kerb"} or t == "ON_STREET":
        return "street"
    if p in {"multi-storey", "underground", "rooftop"} or t in {"CAR_PARK", "UNDERGROUND"}:
        return "garage"
    return "unknown"


def fee_value(fee, has_fee=None):
    """'yes' / 'no' / 'unknown' from the OSM fee tag (anything but yes/no counts as unknown) or MobiData has_fee."""
    f = str(fee or "").lower()
    if f in {"yes", "no"}:
        return f
    if isinstance(has_fee, (bool, np.bool_)) or str(has_fee).lower() in {"true", "false"}:
        return "yes" if str(has_fee).lower() == "true" else "no"
    return "unknown"


def site_attributes(lat, lon, ctx, max_m=P.OWN_SITE_M):
    """Parking kind and fee of the nearest parking site within max_m; 'unknown' if there is none."""
    xy = _xy(lat, lon)
    dist, idx = ctx["park_tree"].query(xy, k=1)
    dist, idx = dist[:, 0], idx[:, 0]
    park = ctx["park"]
    kinds = [parking_kind(park.at[i, "parking"], park.at[i, "type"]) if d <= max_m else "unknown" for d, i in zip(dist, idx)]
    fees = [fee_value(park.at[i, "fee"], park.at[i, "has_fee"]) if d <= max_m else "unknown" for d, i in zip(dist, idx)]
    return pd.DataFrame({"parking_kind": kinds, "fee": fees})


def _nearest(tree, xy, cap=P.MAX_DISTANCE_M):
    return np.minimum(tree.query(xy, k=1)[0][:, 0], cap)


def same_class_station_m(lat, lon, is_dc, reg=None):
    """Metres to the nearest existing register station of the same power class (DC = max power >= DC_KW).

    Input of the existing-station spacing rule (params.EXISTING_SPACING_M). Unlike the competition features it does not
    skip stations within OWN_SITE_M: a candidate on a parking lot that already has a station of its class gets ~0 m.
    """
    reg = load_register() if reg is None else reg
    xy, is_dc = _xy(lat, lon), np.asarray(is_dc, bool)
    out = np.full(len(xy), float(P.MAX_DISTANCE_M))
    for dc in (False, True):
        mask, pts = is_dc == dc, reg.loc[reg["is_dc"] == dc, ["x", "y"]].to_numpy()
        if mask.any() and len(pts):
            out[mask] = _nearest(KDTree(pts), xy[mask])
    return out


def _radius_sum(tree, xy, values, r, chunk=20_000):
    """Sum of `values` of tree points within r of each query point."""
    out = np.zeros(len(xy))
    for s in range(0, len(xy), chunk):
        ind = tree.query_radius(xy[s:s + chunk], r=r)
        out[s:s + chunk] = [values[i].sum() if len(i) else 0.0 for i in ind]
    return out


def _radius_weighted_mean(tree, xy, values, weights, r, chunk=20_000):
    out = np.full(len(xy), np.nan)
    for s in range(0, len(xy), chunk):
        ind = tree.query_radius(xy[s:s + chunk], r=r)
        for j, i in enumerate(ind):
            if len(i):
                v, w = values[i], weights[i]
                ok = ~np.isnan(v) & (w > 0)
                if ok.any():
                    out[s + j] = np.average(v[ok], weights=w[ok])
    return out


def _nearest_beyond(tree, xy, min_m, cap=P.MAX_DISTANCE_M):
    """Distance to the nearest tree point further than min_m (the place's own stations are skipped)."""
    n = tree.data.shape[0]
    out = np.full(len(xy), cap, float)
    todo = np.arange(len(xy))
    for k in (20, 200, n):
        if not len(todo):
            break
        k = min(k, n)
        dist = tree.query(xy[todo], k=k)[0]
        masked = np.where(dist > min_m, dist, np.inf)
        best = masked.min(axis=1)
        found = np.isfinite(best) | (k == n)
        out[todo[found]] = np.minimum(np.where(np.isfinite(best[found]), best[found], cap), cap)
        todo = todo[~found]
    return out


def location_features(lat, lon, ctx):
    """Features that depend only on the coordinates (shared by sites, candidates and cells)."""
    xy = _xy(lat, lon)
    f = {}
    ct = ctx["cell_tree"]
    f["residents_1km"] = _radius_sum(ct, xy, ctx["cell_res"], P.RESIDENTS_M)
    f["evs_1km"] = _radius_sum(ct, xy, np.nan_to_num(ctx["cell_ev"]), P.RESIDENTS_M)
    f["house_share_1km"] = _radius_weighted_mean(ct, xy, ctx["cell_house"], ctx["cell_res"], P.RESIDENTS_M)
    f["income_1km"] = _radius_weighted_mean(ct, xy, ctx["cell_income"], ctx["cell_res"], P.RESIDENTS_M)
    pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy(xy[:, 0], xy[:, 1]), crs=P.METRIC_CRS)
    joined = gpd.sjoin(pts, ctx["ev5"], how="left", predicate="within")
    f["ev_share_5km"] = joined.groupby(level=0)["ev_share"].first().reindex(range(len(xy))).to_numpy()
    for c in P.POI_CATEGORIES:
        tree = ctx["poi_trees"].get(c)
        f[f"poi_{c}_500m"] = tree.query_radius(xy, r=P.DESTINATIONS_M, count_only=True) if tree else np.zeros(len(xy))
    f["dist_motorway_point_m"] = _nearest(ctx["motorway_point_tree"], xy)
    f["dist_motorway_m"] = _nearest(ctx["motorway_tree"], xy)
    f["dist_major_road_m"] = _nearest(ctx["major_road_tree"], xy)
    f["major_road_len_1km_m"] = ctx["major_road_tree"].query_radius(xy, r=P.ROAD_LENGTH_M, count_only=True) * P.LINE_SAMPLE_M
    # Competition (register), own points within OWN_SITE_M left out
    own_pts = _radius_sum(ctx["reg_tree"], xy, ctx["reg_points"], P.OWN_SITE_M)
    own_kw = _radius_sum(ctx["reg_tree"], xy, ctx["reg_kw"], P.OWN_SITE_M)
    for r, name in zip(P.COMPETITION_RADII_M, ["points_500m", "points_1km", "points_5km"]):
        f[name] = _radius_sum(ctx["reg_tree"], xy, ctx["reg_points"], r) - own_pts
    f["kw_1km"] = _radius_sum(ctx["reg_tree"], xy, ctx["reg_kw"], 1000) - own_kw
    f["dist_station_m"] = _nearest_beyond(ctx["reg_tree"], xy, P.OWN_SITE_M)
    f["dist_dc_station_m"] = _nearest_beyond(ctx["reg_dc_tree"], xy, P.OWN_SITE_M)
    # Grid (requested 9 Dec 2026)
    f["dist_substation_m"] = _nearest(ctx["substation_tree"], xy)
    f["substations_5km"] = ctx["substation_tree"].query_radius(xy, r=P.SUBSTATION_COUNT_M, count_only=True)
    f["dist_local_substation_m"] = _nearest(ctx["local_substation_tree"], xy)
    f["dist_hv_line_m"] = _nearest(ctx["hv_line_tree"], xy)
    # Optional groups (params.EXTRA_FEATURE_GROUPS)
    if "census" in ctx["groups"]:
        for j, c in enumerate(P.CENSUS_COLUMNS):
            f[f"{c}_1km"] = _radius_weighted_mean(ct, xy, ctx["cell_census"][:, j], ctx["cell_res"], P.RESIDENTS_M)
    if "destinations_extra" in ctx["groups"]:
        for c in P.EXTRA_POI_CATEGORIES:
            tree = ctx["poi_trees"].get(c)
            f[f"poi_{c}_500m"] = tree.query_radius(xy, r=P.DESTINATIONS_M, count_only=True) if tree else np.zeros(len(xy))
    if "destination_distances" in ctx["groups"]:
        for c in P.DISTANCE_POI_CATEGORIES:
            f[f"dist_{c}_m"] = _nearest(ctx["poi_trees"][c], xy)
    return pd.DataFrame(f)


def supply_gap(lat, lon, ctx, radius=1500):
    """Supply-gap baseline (v1 §8): public EV demand within 1.5 km / register points within 1.5 km, own points
    (within OWN_SITE_M) left out; no point counts as one. Not a model feature."""
    xy = _xy(lat, lon)
    demand = _radius_sum(ctx["cell_tree"], xy, np.nan_to_num(ctx["cell_evpub"]), radius)
    points = _radius_sum(ctx["reg_tree"], xy, ctx["reg_points"], radius) - _radius_sum(ctx["reg_tree"], xy, ctx["reg_points"], P.OWN_SITE_M)
    return demand / np.maximum(points, 1)


def build_features(points, ctx):
    """Model matrix for any set of places. `points` needs lat, lon, is_dc, age_days, operator_group, parking_kind, fee."""
    X = location_features(points["lat"].to_numpy(), points["lon"].to_numpy(), ctx)
    X["is_dc"] = points["is_dc"].astype(int).to_numpy()
    X["age_days"] = points["age_days"].astype(float).to_numpy()
    for k in PARKING_KINDS:
        X[f"parking_{k}"] = (points["parking_kind"].to_numpy() == k).astype(int)
    X["fee_yes"] = np.where(points["fee"].to_numpy() == "unknown", np.nan, (points["fee"].to_numpy() == "yes").astype(float))
    for g in P.OPERATOR_GROUPS:
        X[f"op_{g}"] = (points["operator_group"].to_numpy() == g).astype(int)
    return X[feature_columns(ctx["groups"])]


def feature_columns(groups=None):
    """Model feature names in a fixed order (the order of build_features); `groups` as in load_context."""
    loc = (["residents_1km", "evs_1km", "house_share_1km", "income_1km", "ev_share_5km"]
           + [f"poi_{c}_500m" for c in P.POI_CATEGORIES]
           + ["dist_motorway_point_m", "dist_motorway_m", "dist_major_road_m", "major_road_len_1km_m",
              "points_500m", "points_1km", "points_5km", "kw_1km", "dist_station_m", "dist_dc_station_m",
              "dist_substation_m", "substations_5km", "dist_local_substation_m", "dist_hv_line_m"]
           + [c for g in _groups(groups) for c in EXTRA_GROUP_COLUMNS[g]])
    return (loc + ["is_dc", "age_days"] + [f"parking_{k}" for k in PARKING_KINDS] + ["fee_yes"]
            + [f"op_{g}" for g in P.OPERATOR_GROUPS])


def monotonic_constraints(columns):
    """monotonic_cst vector for RandomForestRegressor: competition features constrained, the rest free."""
    return [COMPETITION_DIRECTION.get(c, 0) for c in columns]
