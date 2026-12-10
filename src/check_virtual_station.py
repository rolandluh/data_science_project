"""Diagnostic pilot: does mean occupancy per point understate how busy a 2-point station would be?

The current target is the mean occupancy per point of a site (charging point-hours / live point-hours).
Two suspected biases:

- dilution: overbuilt sites spread demand over many points, so per-point occupancy understates how
  busy a 2-point station at the same place would be
- blocking: small sites that are full turn drivers away, which never shows up in the data

Candidates are scored as 2-point stations, so this script computes a "virtual k-point station" per
site from the time-weighted counts and compares it with the current target. It does not change the
existing outputs or the existing target.

Status intervals come from extract_occupancy (same reading, hold, delta and outage rules). Stations
within SITE_RADIUS_M are merged into sites (single linkage); their charging (N_t) and live (L_t)
counts are summed over a merged step function. Per site, over valid days:

- rho    = sum(N_t dt) / sum(L_t dt)                       current target
- S_k    = sum(min(N_t, k, L_t) dt) / observed time        k = 1..K_MAX, only where k <= median live points
- V2     = sum(min(N_t, 2, L_t) dt) / sum(min(L_t, 2) dt)  candidate target
- P_full = share of observed time with N_t >= L_t          all live points busy
- lost2  = sum(max(N_t - 2, 0) dt) / sum(N_t dt)           usage a 2-point station would lose (>= 3 points)

Usage:
    python src/check_virtual_station.py          # pilot weeks, report to docs/virtual_station_pilot.md
    python src/check_virtual_station.py --all    # all weeks, report to docs/virtual_station_full.md
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import argparse
import math
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from scipy.stats import spearmanr

import extract_occupancy as eo

# ---------------------------------------------------------------------------
# Parameters
# ---------------------------------------------------------------------------
HIST_GEOJSON = Path("data/processed/historie_bw.geojson")
REPORT = {"pilot": Path("docs/virtual_station_pilot.md"), "full": Path("docs/virtual_station_full.md")}
SITES_OUT = {
    "pilot": Path("data/processed/virtual_station_sites_pilot.parquet"),
    "full": Path("data/processed/virtual_station_sites_full.parquet"),
}

# Pilot: 4 weeks before the switch to change-only deltas and 4 after (week 38 skipped, outage anomaly).
# "read" weeks are read in order as one contiguous block; only days in "count" weeks enter the results.
# The extra weeks before each block are warm-up (after the switch a status holds up to 72 h, so a
# block that starts cold would miss quiet stations); week 38 is read only to keep the block contiguous.
PILOT_BLOCKS = [
    {"read": ["202627", "202628", "202629", "202630", "202631"], "count": ["202628", "202629", "202630", "202631"]},
    {"read": ["202635", "202636", "202637", "202638", "202639", "202640"], "count": ["202636", "202637", "202639", "202640"]},
]
# Switch to change-only deltas, used when the stations file does not carry it (CLAUDE.md)
DELTA_FROM_FALLBACK = "2026-08-14 17:04:02+02:00"

SITE_RADIUS_M = 50  # stations within this distance form one site (single linkage)
DC_MIN_W = 50_000  # DC if any member station has max_electric_power >= 50 kW
K_MAX = 8  # virtual station sizes k = 1..K_MAX
MIN_VALID_DAYS = 14  # sites need at least this many valid days (also per period in the pre/post check)
TOP_SHARE = 0.20  # top share for the rho / V2 overlap
SITES_PER_CHUNK = 400  # sites per chunk when merging step functions (bounds memory)
SIZE_BINS = [(1, 1, "1"), (2, 2, "2"), (3, 4, "3-4"), (5, 8, "5-8"), (9, 10**9, "9+")]

# Decision hints (reported against, not decided here)
HINT_SPEARMAN = 0.95
HINT_OVERLAP = 0.90
HINT_PFULL_2 = 0.10
HINT_CEILING = 0.05
HINT_REL_DIFF = 0.10

SUM_COLS = ["obs", "sN", "sL", "sL2", "full", "exc2", *[f"S{k}" for k in range(1, K_MAX + 1)]]


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def _week_paths(stems):
    """Paths of the weekly files; missing files are logged and skipped."""
    paths = []
    for stem in stems:
        path = eo.HIST_PARQUET_DIR / f"{stem}.parquet"
        if path.exists():
            paths.append(path)
        else:
            print(f"missing week file {path}, skipped")
    return paths


def _delta_from():
    """Switch to change-only deltas (epoch seconds) from the stations file, else the fallback."""
    stamp = None
    if eo.OCC_STATIONS_OUT.exists():
        stamp = pd.read_parquet(eo.OCC_STATIONS_OUT).attrs.get("delta_from")
    if not stamp or stamp == "None":
        print(f"switch to deltas not found in {eo.OCC_STATIONS_OUT}, using {DELTA_FROM_FALLBACK}")
        stamp = DELTA_FROM_FALLBACK
    return int(pd.Timestamp(stamp).tz_convert("UTC").timestamp())


def _compress(iv):
    """Merge back-to-back intervals of a station with the same counts (run-length), sorted by station and start."""
    iv = iv.sort_values(["code", "s"], kind="stable").reset_index(drop=True)
    same = (
        iv["code"].eq(iv["code"].shift())
        & iv["s"].eq(iv["e"].shift())
        & iv["N"].eq(iv["N"].shift())
        & iv["L"].eq(iv["L"].shift())
    )
    group = (~same).cumsum()
    out = iv.groupby(group, sort=False).agg(code=("code", "first"), s=("s", "first"), e=("e", "last"),
                                           N=("N", "first"), L=("L", "first"))
    return out.reset_index(drop=True)


def read_intervals(blocks, delta_from):
    """Observed status intervals (station code, start, end, charging N, live L) of all blocks.

    Returns the intervals, the station id per code, station metadata, feed geometries,
    the per-file runtimes and the ISO weeks whose days are counted.
    """
    states = gpd.read_file(eo.STATES_OUT)
    bw = states[states["AGS"] == "08"][["geometry"]].to_crs("EPSG:4326")
    in_bw, meta, coords, codes = {}, {}, {}, {}
    parts, timing, counted = [], [], set()
    for block in blocks:
        paths = _week_paths(block["read"])
        if not paths:
            print(f"no files for block {block['read']}, skipped")
            continue
        counted.update(f"{w[:4]}-W{w[4:]}" for w in block["count"])
        intervals = eo.iter_status_intervals(paths, bw, in_bw, meta, coords, delta_from)
        t0 = time.perf_counter()
        for path, rows, start, end, carry, _feed, _delta in intervals:
            keep = ~carry & (end > start)
            rows = rows[keep]
            live = (rows["available"] + rows["charging"] + rows["reserved"]).values
            observed = live > 0  # all points unknown / out of order = no data, as in extract_occupancy
            for sid in rows["id"].unique():
                codes.setdefault(sid, len(codes))
            iv = pd.DataFrame({
                "code": rows["id"].map(codes).values[observed].astype("int32"),
                "s": start[keep][observed],
                "e": end[keep][observed],
                "N": rows["charging"].values[observed].astype("int32"),
                "L": live[observed].astype("int32"),
            })
            parts.append(_compress(iv))
            t1 = time.perf_counter()
            timing.append({"file": path.name, "gb": path.stat().st_size / 1e9, "seconds": t1 - t0})
            print(f"{path.stem}: {len(rows):,} status rows, {len(parts[-1]):,} intervals after merging, {t1 - t0:.0f} s")
            t0 = t1
    if not parts:
        raise FileNotFoundError("no weekly history files could be read")
    intervals = _compress(pd.concat(parts, ignore_index=True))
    ids = pd.Series({code: sid for sid, code in codes.items()}).sort_index()
    return intervals, ids, meta, coords, pd.DataFrame(timing), counted


# ---------------------------------------------------------------------------
# Sites
# ---------------------------------------------------------------------------
def station_coords(ids, feed_wkt):
    """Lon/lat per station: historie_bw.geojson first, the feed geometry as fallback."""
    hist = gpd.read_file(HIST_GEOJSON)
    hist_xy = pd.DataFrame({"lon": hist.geometry.x.values, "lat": hist.geometry.y.values},
                           index=hist["id"].astype(str).values)
    hist_xy = hist_xy[~hist_xy.index.duplicated()]
    out = pd.DataFrame({"id": ids.values})
    out = out.join(hist_xy, on="id")
    out["coord_source"] = np.where(out["lon"].notna(), "geojson", None)
    feed = pd.Series(feed_wkt).reindex(out["id"]).astype("string")
    xy = feed.str.extract(r"POINT \(([-\d.]+) ([-\d.]+)\)").astype(float)
    # Axis order differs between sources; in Germany latitude is the larger number (as in extract_occupancy)
    lat, lon = xy.max(axis=1).values, xy.min(axis=1).values
    fill = out["lon"].isna().values & ~np.isnan(lat)
    out.loc[fill, "lon"], out.loc[fill, "lat"] = lon[fill], lat[fill]
    out.loc[fill, "coord_source"] = "feed"
    missing = out["lon"].isna().sum()
    if missing:
        print(f"{missing} stations without coordinates, skipped")
    return out


def build_sites(coords):
    """Site label per station: connected components of the 'within SITE_RADIUS_M' graph."""
    coords = coords.dropna(subset=["lon"]).reset_index(drop=True)
    pts = gpd.GeoSeries(gpd.points_from_xy(coords["lon"], coords["lat"]), crs="EPSG:4326").to_crs("EPSG:25832")
    xy = np.column_stack([pts.x.values, pts.y.values])
    pairs = cKDTree(xy).query_pairs(SITE_RADIUS_M, output_type="ndarray")
    n = len(coords)
    graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(n, n))
    _, label = connected_components(graph, directed=False)
    return coords.assign(site=label)


def site_attributes(stations, meta):
    """One row per site: id (lowest member id), member count, power class, operators, max kW."""
    m = pd.DataFrame.from_dict(meta, orient="index")
    st = stations.join(m[["operator_name", "max_electric_power", "name"]], on="id")
    st["max_w"] = pd.to_numeric(st["max_electric_power"], errors="coerce")
    st["id_num"] = pd.to_numeric(st["id"], errors="coerce")
    st = st.sort_values(["site", "id_num", "id"])
    sites = st.groupby("site").agg(
        site_id=("id", "first"),
        n_stations=("id", "size"),
        max_w=("max_w", "max"),
        operator=("operator_name", lambda s: "; ".join(sorted({str(v) for v in s.dropna()}))),
        name=("name", "first"),
    )
    sites["power_class"] = np.where(sites["max_w"] >= DC_MIN_W, "DC", "AC")
    sites["no_power_info"] = sites["max_w"].isna()
    return sites


# ---------------------------------------------------------------------------
# Merged step function per site, split by local day
# ---------------------------------------------------------------------------
def _local_midnights(t_min, t_max):
    """Epoch seconds of local midnights covering [t_min, t_max] (DST-safe) and their dates."""
    first = pd.Timestamp(t_min, unit="s", tz="UTC").tz_convert(eo.TZ).date()
    last = pd.Timestamp(t_max, unit="s", tz="UTC").tz_convert(eo.TZ).date()
    dates = pd.date_range(first, last + pd.Timedelta(days=1), freq="D")
    mid = dates.tz_localize(eo.TZ).as_unit("s").asi8
    return mid, dates


def _site_segments(iv):
    """Merged step function: rows (site, start, end, N, L) where N and L are summed over member stations."""
    ev = pd.DataFrame({
        "site": np.concatenate([iv["site"].values, iv["site"].values]),
        "t": np.concatenate([iv["s"].values, iv["e"].values]),
        "dN": np.concatenate([iv["N"].values, -iv["N"].values]).astype("int64"),
        "dL": np.concatenate([iv["L"].values, -iv["L"].values]).astype("int64"),
    })
    ev = ev.groupby(["site", "t"], as_index=False, sort=True)[["dN", "dL"]].sum()
    ev["N"] = ev.groupby("site")["dN"].cumsum()
    ev["L"] = ev.groupby("site")["dL"].cumsum()
    last = ~ev["site"].eq(ev["site"].shift(-1))
    assert (ev.loc[last, ["N", "L"]] == 0).all().all(), "a site's step function does not return to zero"
    ev["end"] = ev["t"].shift(-1)
    seg = ev.loc[~last & (ev["L"] > 0), ["site", "t", "end", "N", "L"]]
    return seg.rename(columns={"t": "start"}).astype({"end": "int64"})


def _split_days(seg, mid):
    """Split segments at local midnights; adds the day index into mid."""
    s, e = seg["start"].values, seg["end"].values
    lo = np.searchsorted(mid, s, side="right")  # first midnight after the start
    hi = np.searchsorted(mid, e, side="left")  # first midnight at or after the end
    pieces = hi - lo + 1
    idx = np.repeat(np.arange(len(seg)), pieces)
    j = np.arange(len(idx)) - np.repeat(np.cumsum(pieces) - pieces, pieces)
    cut = lo[idx] + j  # index of the midnight that ends piece j
    p_start = np.where(j == 0, s[idx], mid[np.clip(cut - 1, 0, len(mid) - 1)])
    p_end = np.where(j == pieces[idx] - 1, e[idx], mid[np.clip(cut, 0, len(mid) - 1)])
    return pd.DataFrame({
        "site": seg["site"].values[idx],
        "day": lo[idx] + j - 1,
        "dt": p_end - p_start,
        "N": seg["N"].values[idx],
        "L": seg["L"].values[idx],
    })


def _day_sums(p):
    """Per site-day sums of the time-weighted quantities, and the live-point time histogram."""
    dt, N, L = p["dt"].values, p["N"].values, p["L"].values
    cols = {
        "obs": dt,
        "sN": N * dt,
        "sL": L * dt,
        "sL2": np.minimum(L, 2) * dt,
        "full": dt * (N >= L),
        "exc2": np.maximum(N - 2, 0) * dt,
    }
    for k in range(1, K_MAX + 1):
        cols[f"S{k}"] = np.minimum(np.minimum(N, k), L) * dt
    frame = pd.DataFrame({"site": p["site"].values, "day": p["day"].values, **cols})
    sums = frame.groupby(["site", "day"], as_index=False).sum()
    hist = p.groupby(["site", "day", "L"], as_index=False)["dt"].sum()
    return sums, hist


def site_day_table(intervals, site_of_code):
    """Site-day sums and live-point histogram over all sites, processed in chunks of sites."""
    iv = intervals.assign(site=site_of_code.reindex(intervals["code"]).values)
    dropped = iv["site"].isna().sum()
    if dropped:
        print(f"{dropped:,} intervals of stations without a site (no coordinates), skipped")
    iv = iv.dropna(subset=["site"]).astype({"site": "int64"})
    mid, dates = _local_midnights(iv["s"].min(), iv["e"].max())
    sums, hists = [], []
    site_ids = np.sort(iv["site"].unique())
    for i in range(0, len(site_ids), SITES_PER_CHUNK):
        chunk = iv[iv["site"].isin(site_ids[i:i + SITES_PER_CHUNK])]
        s, h = _day_sums(_split_days(_site_segments(chunk), mid))
        sums.append(s)
        hists.append(h)
    sums, hist = pd.concat(sums, ignore_index=True), pd.concat(hists, ignore_index=True)
    sums["date"] = dates[sums["day"].values]
    hist["date"] = dates[hist["day"].values]
    return sums.drop(columns="day"), hist.drop(columns="day")


def mark_days(sums, counted, switch_date):
    """Valid flag (site observed >= MIN_COVERAGE of 24 h, as for stations), counted flag and period."""
    sums["valid"] = sums["obs"] / 86400 >= eo.MIN_COVERAGE
    sums["counted"] = sums["date"].dt.strftime("%G-W%V").isin(counted)
    dates = sums["date"].dt.date
    sums["period"] = np.where(dates < switch_date, "pre", np.where(dates > switch_date, "post", "switch"))
    return sums


def check_against_daily(sums, sites):
    """Single-station sites must reproduce the station-days of auslastung_taeglich_bw.parquet.

    Returns (matched share, max absolute difference in hours over observed / charging / capacity hours),
    or None when the daily file is missing.
    """
    if not eo.OCC_DAILY_OUT.exists():
        print(f"{eo.OCC_DAILY_OUT} missing, consistency check skipped")
        return None
    single = sites.index[sites["n_stations"] == 1]
    s1 = sums[sums["site"].isin(single) & sums["counted"]].copy()
    s1["id"] = s1["site"].map(sites["site_id"])
    daily = pd.read_parquet(eo.OCC_DAILY_OUT, columns=["id", "date", "observed_hours", "charging_point_hours",
                                                       "capacity_point_hours"])
    daily["date"] = pd.to_datetime(daily["date"]).dt.normalize()
    s1["date"] = pd.to_datetime(s1["date"]).dt.normalize()
    j = s1.merge(daily, on=["id", "date"], how="left")
    found = j["observed_hours"].notna()
    diff = max(float((j.loc[found, a] / 3600 - j.loc[found, b]).abs().max())
               for a, b in [("obs", "observed_hours"), ("sN", "charging_point_hours"), ("sL", "capacity_point_hours")])
    return float(found.mean()), diff, len(j)


# ---------------------------------------------------------------------------
# Site metrics
# ---------------------------------------------------------------------------
def _weighted_median_points(hist):
    """Time-weighted median of live points per site."""
    h = hist.groupby(["site", "L"], as_index=False)["dt"].sum().sort_values(["site", "L"])
    h["cum"] = h.groupby("site")["dt"].cumsum()
    h["half"] = h.groupby("site")["dt"].transform("sum") / 2
    return h[h["cum"] >= h["half"]].groupby("site")["L"].first()


def site_metrics(days, hist):
    """rho, V2, S_k, P_full, lost2 and median live points per site over the given site-days."""
    tot = days.groupby("site")[SUM_COLS].sum()
    out = pd.DataFrame(index=tot.index)
    out["valid_days"] = days.groupby("site").size()
    keys = days[["site", "date"]]
    out["points"] = _weighted_median_points(hist.merge(keys, on=["site", "date"]))
    out["rho"] = tot["sN"] / tot["sL"]
    out["V2"] = tot["S2"] / tot["sL2"]
    out["P_full"] = tot["full"] / tot["obs"]
    out["lost2"] = (tot["exc2"] / tot["sN"].where(tot["sN"] > 0)).where(out["points"] >= 3)
    for k in range(1, K_MAX + 1):
        out[f"S{k}"] = (tot[f"S{k}"] / tot["obs"]).where(out["points"] >= k)
    return out


def size_class(points):
    """Size label (1, 2, 3-4, 5-8, 9+) from median live points."""
    labels = pd.Series(pd.NA, index=points.index, dtype="object")
    for lo, hi, label in SIZE_BINS:
        labels[(points >= lo) & (points <= hi)] = label
    return labels


def metrics_for(sums, hist, sites, mask):
    """Site metrics over valid, counted site-days in mask; keeps sites with >= MIN_VALID_DAYS valid days."""
    days = sums[mask & sums["valid"] & sums["counted"]]
    m = site_metrics(days, hist)
    m = m[m["valid_days"] >= MIN_VALID_DAYS]
    return m.join(sites, how="left")


# ---------------------------------------------------------------------------
# Report helpers
# ---------------------------------------------------------------------------
def _fmt(v, digits=3):
    if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA:
        return "–"
    if isinstance(v, (int, np.integer)):
        return f"{v:,}"
    if isinstance(v, (float, np.floating)):
        return f"{v:.{digits}f}"
    return str(v).replace("|", "/")


def _md(df, digits=3):
    """Markdown table without extra dependencies."""
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join(_fmt(v, digits) for v in row) + " |")
    return "\n".join(lines)


def _q(s, q):
    return float(s.quantile(q)) if len(s.dropna()) else float("nan")


def _rel(a, b):
    return abs(b - a) / abs(a) if a and not math.isnan(a) and not math.isnan(b) else float("nan")


# ---------------------------------------------------------------------------
# Report sections (each returns markdown and the numbers it found)
# ---------------------------------------------------------------------------
def counts_table(m):
    """1. Site counts by class and size."""
    t = pd.crosstab(m["power_class"], pd.Categorical(m["size"], [b[2] for b in SIZE_BINS]), dropna=False)
    t["all"] = t.sum(axis=1)
    t.loc["all"] = t.sum()
    return t.reset_index().rename(columns={"power_class": "class", "row_0": "class"})


def dilution(m):
    """2. Spearman(rho, V2) and top-share overlap per class (sites >= 2 points); median V2/rho by size."""
    rows, ratio_rows = [], []
    for cls, g in m[m["points"] >= 2].groupby("power_class"):
        g = g.dropna(subset=["rho", "V2"])
        n_top = max(1, round(TOP_SHARE * len(g)))
        top_rho = set(g["rho"].sort_values(ascending=False, kind="stable").index[:n_top])
        top_v2 = set(g["V2"].sort_values(ascending=False, kind="stable").index[:n_top])
        rho_s = spearmanr(g["rho"], g["V2"]).statistic if len(g) > 2 else float("nan")
        rows.append({"class": cls, "sites": len(g), "spearman": float(rho_s),
                     "top_overlap": len(top_rho & top_v2) / n_top})
    ok = m[(m["points"] >= 2) & (m["rho"] > 0)]
    for (cls, size), g in ok.groupby(["power_class", "size"]):
        r = g["V2"] / g["rho"]
        ratio_rows.append({"class": cls, "size": size, "sites": len(g), "median_V2/rho": float(r.median()),
                           "q90_V2/rho": _q(r, 0.9)})
    return pd.DataFrame(rows), pd.DataFrame(ratio_rows)


def top_ratio(m, n=20):
    """2. The n sites with the largest V2/rho (sites >= 2 points, rho > 0)."""
    ok = m[(m["points"] >= 2) & (m["rho"] > 0)].copy()
    ok["V2/rho"] = ok["V2"] / ok["rho"]
    ok = ok.sort_values("V2/rho", ascending=False).head(n)
    ok["operator"] = ok["operator"].str.slice(0, 40)
    return ok[["site_id", "n_stations", "operator", "power_class", "points", "valid_days", "rho", "V2", "V2/rho"]]


def blocking(m):
    """3. P_full at 1- and 2-point sites; lost2 at sites >= 3 points."""
    pf = []
    for (cls, size), g in m[m["size"].isin(["1", "2"])].groupby(["power_class", "size"]):
        pf.append({"class": cls, "size": size, "sites": len(g), "median_P_full": float(g["P_full"].median()),
                   "q90_P_full": _q(g["P_full"], 0.9), "mean_P_full": float(g["P_full"].mean())})
    lost = []
    for (cls, size), g in m[m["points"] >= 3].groupby(["power_class", "size"]):
        x = g["lost2"].dropna()
        lost.append({"class": cls, "size": size, "sites": len(x), "median_lost2": float(x.median()),
                     "q75_lost2": _q(x, 0.75), "q90_lost2": _q(x, 0.9)})
    return pd.DataFrame(pf), pd.DataFrame(lost)


def ceiling(m):
    """4. Share of sites with V2 > 0.8 and > 0.9 by class (all kept sites and sites >= 2 points)."""
    rows = []
    for label, sub in [("all sites", m), (">= 2 points", m[m["points"] >= 2])]:
        for cls, g in sub.groupby("power_class"):
            rows.append({"sites": label, "class": cls, "n": len(g), "share_V2>0.8": float((g["V2"] > 0.8).mean()),
                         "share_V2>0.9": float((g["V2"] > 0.9).mean())})
    return pd.DataFrame(rows)


def sizing_curve(m):
    """5. Median S_k / S_2 by class and V2 quintile (sites >= 2 points; site counted for k only if points >= k)."""
    rows, counts = [], []
    for cls, g in m[(m["points"] >= 2) & (m["S2"] > 0)].groupby("power_class"):
        bins = pd.qcut(g["V2"], 5, duplicates="drop")
        for b, gb in g.groupby(bins, observed=True):
            row = {"class": cls, "V2 quintile": f"{max(b.left, 0):.3f}–{b.right:.3f}"}
            cnt = dict(row)
            for k in range(1, K_MAX + 1):
                r = (gb[f"S{k}"] / gb["S2"]).dropna()
                row[f"k={k}"] = float(r.median()) if len(r) else float("nan")
                cnt[f"k={k}"] = len(r)
            rows.append(row)
            counts.append(cnt)
    return pd.DataFrame(rows), pd.DataFrame(counts)


def polling_sensitivity(pre, post):
    """6. Items 2 and 3 on the same sites for pre- and post-switch days; relative differences."""
    out = []

    def add(metric, cls, group, a, b):
        d = _rel(a, b)
        out.append({"metric": metric, "class": cls, "group": group, "pre": a, "post": b, "rel_diff": d,
                    "flag >10%": "yes" if d > HINT_REL_DIFF else ("–" if math.isnan(d) else "no")})

    (d_pre, r_pre), (d_post, r_post) = dilution(pre), dilution(post)
    for _, a in d_pre.iterrows():
        b = d_post[d_post["class"] == a["class"]]
        if len(b):
            add("Spearman(rho, V2)", a["class"], ">= 2 points", a["spearman"], b.iloc[0]["spearman"])
            add("top-20% overlap", a["class"], ">= 2 points", a["top_overlap"], b.iloc[0]["top_overlap"])
    for _, a in r_pre.iterrows():
        b = r_post[(r_post["class"] == a["class"]) & (r_post["size"] == a["size"])]
        if len(b):
            add("median V2/rho", a["class"], a["size"], a["median_V2/rho"], b.iloc[0]["median_V2/rho"])
    (p_pre, l_pre), (p_post, l_post) = blocking(pre), blocking(post)
    for _, a in p_pre.iterrows():
        b = p_post[(p_post["class"] == a["class"]) & (p_post["size"] == a["size"])]
        if len(b):
            add("median P_full", a["class"], a["size"], a["median_P_full"], b.iloc[0]["median_P_full"])
            add("q90 P_full", a["class"], a["size"], a["q90_P_full"], b.iloc[0]["q90_P_full"])
    for _, a in l_pre.iterrows():
        b = l_post[(l_post["class"] == a["class"]) & (l_post["size"] == a["size"])]
        if len(b):
            add("median lost2", a["class"], a["size"], a["median_lost2"], b.iloc[0]["median_lost2"])
            add("q90 lost2", a["class"], a["size"], a["q90_lost2"], b.iloc[0]["q90_lost2"])
    return pd.DataFrame(out)


def runtime_estimate(timing, post_seconds, total_seconds):
    """7. Linear fit of read time on file size, applied to all weekly files."""
    all_files = sorted(eo.HIST_PARQUET_DIR.glob("*.parquet"))
    gb_all = sum(p.stat().st_size for p in all_files) / 1e9
    if len(timing) >= 2:
        slope, intercept = np.polyfit(timing["gb"], timing["seconds"], 1)
    else:
        slope, intercept = timing["seconds"].sum() / max(timing["gb"].sum(), 1e-9), 0.0
    read_est = sum(intercept + slope * p.stat().st_size / 1e9 for p in all_files)
    # Merging and site sums scale roughly with the number of intervals; size is the available proxy
    post_est = post_seconds * gb_all / max(timing["gb"].sum(), 1e-9)
    return {"files_all": len(all_files), "gb_all": gb_all, "read_est": read_est, "post_est": post_est,
            "total": total_seconds, "read_pilot": float(timing["seconds"].sum()), "post_pilot": post_seconds}


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def _hint_lines(dil, pf, ceil, sens):
    """Decision hints as plain statements against the thresholds (no decision)."""
    lines = []
    for _, r in dil.iterrows():
        met = r["spearman"] >= HINT_SPEARMAN and r["top_overlap"] >= HINT_OVERLAP
        lines.append(f"- **Dilution negligible ({r['class']}):** Spearman {r['spearman']:.3f} "
                     f"(threshold ≥ {HINT_SPEARMAN}), top-20% overlap {r['top_overlap']:.1%} "
                     f"(threshold ≥ {HINT_OVERLAP:.0%}) → criterion **{'met' if met else 'not met'}**.")
    two = pf[pf["size"] == "2"]
    relevant = (two["median_P_full"] > HINT_PFULL_2).any()
    vals = ", ".join(f"{r['class']} {r['median_P_full']:.1%}" for _, r in two.iterrows())
    lines.append(f"- **Blocking at small sites:** median P_full at 2-point sites: {vals} "
                 f"(threshold > {HINT_PFULL_2:.0%} in either class) → criterion for 'relevant' "
                 f"**{'met' if relevant else 'not met'}**.")
    c = ceil[ceil["sites"] == "all sites"]
    ceil_ok = (c["share_V2>0.9"] < HINT_CEILING).all()
    cvals = ", ".join(f"{r['class']} {r['share_V2>0.9']:.1%}" for _, r in c.iterrows())
    n_flag = int((sens["flag >10%"] == "yes").sum())
    n_cmp = int(sens["rel_diff"].notna().sum())
    agree = n_flag == 0 and n_cmp > 0
    lines.append(f"- **V2 usable as target:** share of sites with V2 > 0.9: {cvals} (threshold < {HINT_CEILING:.0%} "
                 f"per class) → ceiling part **{'met' if ceil_ok else 'not met'}**; pre/post-switch: "
                 f"{n_flag} of {n_cmp} compared numbers differ by more than {HINT_REL_DIFF:.0%} → agreement part "
                 f"**{'met' if agree else 'not met'}**.")
    return lines


def _check_line(check):
    """Setup line for the consistency check against the existing station-days."""
    if check is None:
        return "- Consistency check against `auslastung_taeglich_bw.parquet`: skipped (file missing)."
    share, diff, n = check
    return (f"- Consistency check: {n:,} counted site-days of single-station sites; {share:.2%} found in "
            f"`auslastung_taeglich_bw.parquet`; largest absolute difference in observed, charging or capacity "
            f"hours: {diff:.4f} h.")


def write_report(path, mode, ctx):
    """Write the markdown report from the computed tables."""
    m, rt = ctx["all"], ctx["runtime"]
    dil, ratio = dilution(m)
    pf, lost = blocking(m)
    ceil = ceiling(m)
    curve, curve_n = sizing_curve(m)
    sens = ctx["sens"]
    weeks = ", ".join(sorted(ctx["counted"]))
    s = ctx["stats"]
    parts = [
        f"# Virtual 2-point station: {mode} run",
        "",
        "Diagnostic only: existing outputs and the current target are unchanged. Generated by "
        "`src/check_virtual_station.py`; every number below comes from that run.",
        "",
        "## Setup",
        "",
        f"- Counted ISO weeks: {weeks}. Warm-up weeks read but not counted: "
        f"{', '.join(ctx['warmup']) or 'none'}.",
        f"- Switch to change-only deltas: {ctx['switch']}. Pre = days before the switch day, post = days after it.",
        f"- Stations with observed intervals: {s['stations']:,} ({s['coord_geojson']:,} coordinates from "
        f"`historie_bw.geojson`, {s['coord_feed']:,} from the feed geometry, {s['coord_missing']:,} without).",
        f"- Sites (stations within {SITE_RADIUS_M} m, single linkage): {s['sites']:,}, of which "
        f"{s['multi_sites']:,} have more than one station; {s['kept']:,} sites with ≥ {MIN_VALID_DAYS} valid days kept.",
        f"- Valid site-day: site observed (L_t > 0) for ≥ {eo.MIN_COVERAGE:.0%} of 24 h, same rule as station-days "
        "in `auslastung_taeglich_bw.parquet`, applied to the merged site.",
        f"- Power class: DC if any member has max_electric_power ≥ {DC_MIN_W / 1000:.0f} kW, else AC "
        f"({s['no_power']:,} kept sites have no power value and count as AC). Mixed sites are not split "
        "(the decision record §75 splits them; this pilot follows the pilot brief).",
        "- Size class = time-weighted median of live points over valid days.",
        _check_line(ctx["check"]),
        "- Code change for reuse: in `src/extract_occupancy.py` the status-interval rules (hold, delta switch, "
        "outages) were moved out of `_hourly` and the main loop into `_feed_timeline`, `_status_intervals` and "
        "`iter_status_intervals`, and `_read_week` can also collect station geometries. `save_daily_occupancy` "
        "output is unchanged: its daily and station tables were identical before and after the change on weeks "
        "33–35 (checked once when the change was made, not by this run).",
        "",
        "## 1. Site counts",
        "",
        _md(counts_table(m)),
        "",
        "## 2. Dilution",
        "",
        "Sites with ≥ 2 points. Top-20% overlap = share of the top 20% by rho that are also in the top 20% by V2.",
        "",
        _md(dil),
        "",
        "V2/rho by size class (sites with rho > 0; for 1-point sites V2 = rho by definition, so they are left out):",
        "",
        _md(ratio),
        "",
        "20 sites with the largest V2/rho (site id = lowest member station id):",
        "",
        _md(top_ratio(m)),
        "",
        "## 3. Blocking",
        "",
        "P_full = share of observed time with all live points charging (N_t ≥ L_t):",
        "",
        _md(pf),
        "",
        "lost2 = share of charging point-hours above 2 points (what a 2-point station would not serve), sites ≥ 3 points:",
        "",
        _md(lost),
        "",
        "## 4. Ceiling",
        "",
        _md(ceil),
        "",
        "## 5. Sizing curve",
        "",
        "Median S_k / S_2 (served point-hours per hour of a virtual k-point station, relative to k = 2) by V2 "
        "quintile within each class. A site enters column k only if its median live points ≥ k.",
        "",
        _md(curve),
        "",
        "Sites per cell:",
        "",
        _md(curve_n),
        "",
        "## 6. Polling sensitivity (pre vs post switch, same sites)",
        "",
        f"Sites with ≥ {MIN_VALID_DAYS} valid days in both periods: {ctx['n_same']:,}. Size and power class from "
        "the combined run. Relative difference = |post − pre| / |pre|.",
        "",
        _md(sens),
        "",
        "## 7. Runtime",
        "",
        f"- This run: {rt['total']:.0f} s in total; reading and interval building {rt['read_pilot']:.0f} s "
        f"over {len(ctx['timing'])} files, site merging and metrics {rt['post_pilot']:.0f} s.",
        f"- Estimate for all {rt['files_all']} weekly files ({rt['gb_all']:.1f} GB): reading about "
        f"{rt['read_est'] / 60:.0f} min (linear fit of seconds on file size) plus about "
        f"{rt['post_est'] / 60:.0f} min for merging and metrics (scaled by file size, rough).",
        "",
        _md(ctx["timing"].rename(columns={"gb": "GB"}), digits=2),
        "",
        "## Decision hints (reported, not decided)",
        "",
        *_hint_lines(dil, pf, ceil, sens),
        "",
        "## Limits of this check",
        "",
        "- Out-of-order time is not observed (as in the current target); a site's live points can change when "
        "a member station stops reporting.",
        "- Blocking is only visible as P_full; drivers turned away are still not observed, so lost2 and the "
        "sizing curve describe what existing sites served, not latent demand.",
        "- Session starts and short sessions between polls are not resolved; after the switch the poll interval "
        "doubled, which section 6 checks.",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")
    print(f"report written to {path}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def _align_sizes(period, combined):
    """Use the combined run's points and size class in a period table, so groups match across periods."""
    period["points"] = combined.loc[period.index, "points"]
    period["size"] = combined.loc[period.index, "size"]
    period["lost2"] = period["lost2"].where(period["points"] >= 3)
    for k in range(1, K_MAX + 1):
        period[f"S{k}"] = period[f"S{k}"].where(period["points"] >= k)
    return period


def run(blocks, mode):
    """Read the blocks, build sites and metrics, write the site table and the report."""
    t_start = time.perf_counter()
    delta_from = _delta_from()
    switch = pd.Timestamp(delta_from, unit="s", tz="UTC").tz_convert(eo.TZ)
    intervals, ids, meta, feed_wkt, timing, counted = read_intervals(blocks, delta_from)
    t_read = time.perf_counter()
    print(f"{len(intervals):,} station intervals for {len(ids):,} stations")

    coords = station_coords(ids, feed_wkt)
    stations = build_sites(coords)
    sites = site_attributes(stations, meta)
    code_of = pd.Series(np.arange(len(ids)), index=ids.values)
    site_of_code = pd.Series(stations["site"].values, index=code_of.reindex(stations["id"]).values)

    sums, hist = site_day_table(intervals, site_of_code)
    sums = mark_days(sums, counted, switch.date())
    check = check_against_daily(sums, sites)
    everything = pd.Series(True, index=sums.index)
    m = metrics_for(sums, hist, sites, everything)
    if m.empty:
        raise ValueError(f"no site has >= {MIN_VALID_DAYS} valid days in the counted weeks")
    m["size"] = size_class(m["points"])
    pre = metrics_for(sums, hist, sites, sums["period"].eq("pre"))
    post = metrics_for(sums, hist, sites, sums["period"].eq("post"))
    same = m.index.intersection(pre.index).intersection(post.index)
    pre, post = _align_sizes(pre.loc[same].copy(), m), _align_sizes(post.loc[same].copy(), m)
    sens = polling_sensitivity(pre, post) if len(same) else pd.DataFrame(
        columns=["metric", "class", "group", "pre", "post", "rel_diff", "flag >10%"])
    t_end = time.perf_counter()

    out = SITES_OUT[mode]
    m.reset_index().to_parquet(out, index=False)
    print(f"site table ({len(m):,} sites) written to {out}")
    read_weeks = [w for b in blocks for w in b["read"]]
    count_weeks = {w for b in blocks for w in b["count"]}
    ctx = {
        "all": m, "sens": sens, "counted": counted, "check": check, "switch": str(switch), "timing": timing,
        "warmup": [w for w in read_weeks if w not in count_weeks], "n_same": len(same),
        "runtime": runtime_estimate(timing, t_end - t_read, t_end - t_start),
        "stats": {
            "stations": len(ids),
            "coord_geojson": int((coords["coord_source"] == "geojson").sum()),
            "coord_feed": int((coords["coord_source"] == "feed").sum()),
            "coord_missing": int(coords["lon"].isna().sum()),
            "sites": len(sites), "multi_sites": int((sites["n_stations"] > 1).sum()),
            "kept": len(m), "no_power": int(m["no_power_info"].sum()),
        },
    }
    write_report(REPORT[mode], mode, ctx)
    return m, pre, post, sens


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--all", action="store_true", help="use all weekly files instead of the pilot weeks")
    args = parser.parse_args()
    if args.all:
        stems = [p.stem for p in sorted(eo.HIST_PARQUET_DIR.glob("*.parquet"))]
        run([{"read": stems, "count": stems}], "full")
    else:
        run(PILOT_BLOCKS, "pilot")


if __name__ == "__main__":
    main()
