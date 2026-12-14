"""Hourly usage profile per class and virtual k-point curves of large sites, from one pass over the history data.

Usage: python src/extract_profile.py    (~25 min for the 36 weekly files; skips if both outputs exist)

Inputs: the weekly files in data/processed/historie_parquet/ (read with the same status rules as the daily occupancy,
extract_occupancy.iter_status_intervals), auslastung_taeglich_bw.parquet (which station-days are valid) and
auslastung_stationen_bw.parquet (max power per station). Outputs, small enough to share with the team, so the rest of
the pipeline never needs the history data:

1. params.PROFILE_OUT (JSON): the hourly profile of the Erlang sizing (optimizer_v1 §4, step 2), per class (DC = max
   power >= params.DC_KW) and day type (weekday = Monday-Friday, weekend = Saturday and Sunday; public holidays count
   as weekdays). Value for hour h = mean charging point-hours in hour h (local time) on a valid station-day of that
   type, divided by the mean charging point-hours of an average day (5/7 weekday + 2/7 weekend). So
   5/7 x sum(weekday) + 2/7 x sum(weekend) = 1 and one array carries both the shape and the weekday / weekend level.
   Pooled over all valid station-days, time-weighted.
2. params.VIRTUAL_SITES_OUT (Parquet): large existing sites (stations within 50 m merged as in
   check_virtual_station.py; median live points >= params.CALIBRATION_MIN_POINTS; >= params.MIN_VALID_DAYS valid days).
   Per site the served point-hours per valid day with all points (s_full) and capped at k busy points (s_2, s_4, s_6):
   the measured "virtual k-point station" curves the Erlang calibration compares with (src/validate.py).
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import json
import time
from datetime import datetime, timezone

import geopandas as gpd
import numpy as np
import pandas as pd

import check_virtual_station as V
import extract_occupancy as eo
import params as P

CLASSES = ("AC", "DC")


def load_profile():
    """The hourly profile file as a dict; fails with the step to run when it is missing."""
    if not P.PROFILE_OUT.exists():
        raise FileNotFoundError(f"{P.PROFILE_OUT} is missing. Run python src/extract_profile.py on a computer with the "
                                f"history data (data/processed/historie_parquet/), or copy the file from a teammate.")
    return json.loads(P.PROFILE_OUT.read_text(encoding="utf-8"))


def hour_profile(charging, counts):
    """Profile per class and day type.

    charging: columns cls, weekend (bool), hour (0-23 local), charging_h (point-hours summed over valid station-days).
    counts: columns cls, weekend, days (number of valid station-days).
    """
    weights = {False: P.DAY_WEIGHTS["weekday"], True: P.DAY_WEIGHTS["weekend"]}
    out = {}
    for cls in CLASSES:
        mean = {}
        for weekend in (False, True):
            days = counts.loc[(counts["cls"] == cls) & (counts["weekend"] == weekend), "days"].sum()
            if days <= 0:
                raise ValueError(f"no valid {cls} station-days on {'weekends' if weekend else 'weekdays'}")
            rows = charging[(charging["cls"] == cls) & (charging["weekend"] == weekend)]
            mean[weekend] = rows.groupby("hour")["charging_h"].sum().reindex(range(24), fill_value=0).to_numpy() / days
        average_day = sum(weights[w] * mean[w].sum() for w in (False, True))
        if average_day <= 0:
            raise ValueError(f"no {cls} charging at all in the valid station-days")
        out[cls] = {"weekday": [float(v) for v in mean[False] / average_day],
                    "weekend": [float(v) for v in mean[True] / average_day]}
    return out


def _station_classes():
    st = pd.read_parquet(eo.OCC_STATIONS_OUT, columns=["id", "max_electric_power"])
    watts = pd.to_numeric(st["max_electric_power"], errors="coerce")
    return pd.Series(np.where(watts >= P.DC_KW * 1000, "DC", "AC"), index=st["id"].astype(str))


def _valid_days():
    d = pd.read_parquet(eo.OCC_DAILY_OUT, columns=["id", "date", "valid", "weekend"])
    d = d[d["valid"]]
    return pd.MultiIndex.from_arrays([d["id"].astype(str), pd.to_datetime(d["date"]).dt.date]), d


def _profile_sums(hourly, valid_index, cls_of):
    """Charging point-hours per class, day type and local hour over the valid station-days of one file."""
    local = pd.to_datetime(hourly["hour"], unit="s", utc=True).dt.tz_convert(eo.TZ)
    keys = pd.MultiIndex.from_arrays([hourly["id"].astype(str), local.dt.date])
    keep = keys.isin(valid_index)
    frame = pd.DataFrame({
        "cls": cls_of.reindex(hourly["id"].astype(str)).fillna("AC").to_numpy()[keep],
        "weekend": (local.dt.dayofweek >= 5).to_numpy()[keep],
        "hour": local.dt.hour.to_numpy()[keep],
        "charging_h": hourly["charging_ps"].to_numpy()[keep] / 3600,
    })
    return frame.groupby(["cls", "weekend", "hour"], as_index=False)["charging_h"].sum()


def _observed_intervals(rows, start, end, carry, codes):
    """Run-length merged observed intervals of one file (as check_virtual_station.read_intervals)."""
    keep = ~carry & (end > start)
    rows = rows[keep]
    live = (rows["available"] + rows["charging"] + rows["reserved"]).values
    observed = live > 0
    for sid in rows["id"].unique():
        codes.setdefault(sid, len(codes))
    iv = pd.DataFrame({
        "code": rows["id"].map(codes).values[observed].astype("int32"),
        "s": start[keep][observed],
        "e": end[keep][observed],
        "N": rows["charging"].values[observed].astype("int32"),
        "L": live[observed].astype("int32"),
    })
    return V._compress(iv)


def virtual_sites(intervals, ids, meta, feed_coords):
    """Large sites with served point-hours per valid day at all points and capped at k = params.CALIBRATION_K."""
    coords = V.station_coords(ids, feed_coords)
    stations = V.build_sites(coords)
    attrs = V.site_attributes(stations, meta)
    site_of_code = pd.Series(stations["site"].values, index=stations["id"].map({sid: c for c, sid in ids.items()}).values)
    sums, hist = V.site_day_table(intervals, site_of_code)
    days = sums[sums["obs"] / 86400 >= eo.MIN_COVERAGE]
    tot = days.groupby("site")[["obs", "sN", *[f"S{k}" for k in P.CALIBRATION_K]]].sum()
    out = pd.DataFrame(index=tot.index)
    out["valid_days"] = days.groupby("site").size()
    out["median_points"] = V._weighted_median_points(hist.merge(days[["site", "date"]], on=["site", "date"]))
    out["s_full"] = tot["sN"] / tot["obs"] * 24
    for k in P.CALIBRATION_K:
        out[f"s_{k}"] = tot[f"S{k}"] / tot["obs"] * 24
    out = out.join(attrs[["site_id", "power_class", "n_stations", "operator"]])
    out = out[(out["valid_days"] >= P.MIN_VALID_DAYS) & (out["median_points"] >= P.CALIBRATION_MIN_POINTS)]
    return out.rename(columns={"power_class": "cls"}).reset_index(drop=True)


def save_profile_and_sites(weeks=None, profile_out=None, sites_out=None):
    profile_out = profile_out or P.PROFILE_OUT
    sites_out = sites_out or P.VIRTUAL_SITES_OUT
    if profile_out.exists() and sites_out.exists():
        print(f"{profile_out} and {sites_out} already exist, skipping")
        return
    weeks = weeks or sorted(eo.HIST_PARQUET_DIR.glob("*.parquet"))
    if not weeks:
        raise FileNotFoundError(f"no weekly history files in {eo.HIST_PARQUET_DIR}: {profile_out.name} and "
                                f"{sites_out.name} can only be built on a computer with the history data; copy both from a teammate")
    for path in (eo.OCC_DAILY_OUT, eo.OCC_STATIONS_OUT):
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing; run python src/extract.py first (save_daily_occupancy)")
    t0 = time.perf_counter()
    states = gpd.read_file(eo.STATES_OUT)
    bw = states[states["AGS"] == "08"][["geometry"]].to_crs("EPSG:4326")
    valid_index, valid = _valid_days()
    cls_of = _station_classes()
    in_bw, meta, feed_coords, codes = {}, {}, {}, {}
    profile_parts, interval_parts = [], []
    delta_from = V._delta_from()  # switch to change-only deltas, as in the daily occupancy
    for path, rows, start, end, carry, _feed, _delta in eo.iter_status_intervals(weeks, bw, in_bw, meta, feed_coords, delta_from):
        profile_parts.append(_profile_sums(eo._hourly(rows, start, end, carry), valid_index, cls_of))
        interval_parts.append(_observed_intervals(rows, start, end, carry, codes))
        print(f"{path.stem}: {len(rows):,} status rows, {time.perf_counter() - t0:.0f} s")

    charging = pd.concat(profile_parts).groupby(["cls", "weekend", "hour"], as_index=False)["charging_h"].sum()
    valid = valid.assign(cls=cls_of.reindex(valid["id"].astype(str)).fillna("AC").to_numpy())
    counts = valid.groupby(["cls", "weekend"], as_index=False).size().rename(columns={"size": "days"})
    profiles = hour_profile(charging, counts)
    payload = {
        "meta": {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                 "source": f"{len(weeks)} weekly history files, valid station-days of {eo.OCC_DAILY_OUT.name}",
                 "definition": "mean charging point-hours in the local hour on a valid station-day of the day type / "
                               "mean charging point-hours of an average day (5/7 weekday + 2/7 weekend)",
                 "station_days": {f"{r.cls} {'weekend' if r.weekend else 'weekday'}": int(r.days) for r in counts.itertuples()}},
        "day_weights": P.DAY_WEIGHTS,
        "profiles": profiles,
    }
    profile_out.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(f"Saved {profile_out}")

    intervals = V._compress(pd.concat(interval_parts, ignore_index=True))
    ids = pd.Series({code: sid for sid, code in codes.items()}).sort_index()
    sites = virtual_sites(intervals, ids, meta, feed_coords)
    sites.to_parquet(sites_out, index=False)
    print(f"Saved {sites_out}: {len(sites)} large sites ({(sites['cls'] == 'AC').sum()} AC, {(sites['cls'] == 'DC').sum()} DC), "
          f"{time.perf_counter() - t0:.0f} s in total")


if __name__ == "__main__":
    save_profile_and_sites()
