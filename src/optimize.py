"""v2 sizing, profit check, greedy optimizer and economic sensitivity check (decision record v2 §5, §8, §9).

Usage: python src/optimize.py    ->  docs/results/economic_sensitivity.md, data/processed/model/sensitivity.json

The functions mirror app/js/optimizer.js line by line (the page runs the JavaScript version); tests/test_optimize.py
runs both on the same example and checks they agree. Change one, change both.

Sensitivity check (v2 §8): the whole of Baden-Wuerttemberg with the placeholder budgets, every uncertain cost value
at its low and high end (params.SENSITIVITY) and the three target-utilization levels, one at a time. Reported per
class: picks, overlap with the default picks, candidates that flip between profitable and unprofitable, mean size,
total profit, and the break-even occupancy of a 2-point site. Also the competition check's last part: how far the
picks are from the nearest existing station.

Existing-station spacing (params.EXISTING_SPACING_M): candidates closer than the class's distance to an existing register
station of the same class are not eligible; they are removed before the optimizer runs, here and in the page
(app/app.js). The sensitivity table also shows the rule switched off and set to the spacing between picks.
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import copy
import json
import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import features as F
import params as P

REFERENCE_POINTS = 2
M_PER_DEG_LAT = 110540


def m_per_deg_lon(lat):
    return 111320 * math.cos(lat * math.pi / 180)


LON_SCALE = m_per_deg_lon(50)  # see app/js/optimizer.js: buckets never narrower than the spacing in BW


def distance_m(lat1, lon1, lat2, lon2):
    dy = (lat1 - lat2) * M_PER_DEG_LAT
    dx = (lon1 - lon2) * m_per_deg_lon((lat1 + lat2) / 2)
    return math.hypot(dx, dy)


def annuity_factor(rate, years):
    return 1 / years if rate == 0 else rate / (1 - (1 + rate) ** -years)


# ---------------------------------------------------------------------------
# Settings from params.py (the app gets the same values through defaults.json)
# ---------------------------------------------------------------------------
def cost_settings(cls):
    b = P.BUILD_TYPES[cls]
    return {"site_eur": b["site_eur"], "grid_eur_per_kw": b["grid_eur_per_kw"], "grid_free_kw": b["grid_free_kw"],
            "kw_per_point": b["kw_per_point"], "point_eur": b["point_eur"], "running_eur": P.RUNNING_EUR_PER_POINT_YEAR[cls],
            "lifetime": P.LIFETIME_YEARS[cls], "rate": P.DISCOUNT_RATE, "delivered_kw": P.DELIVERED_KW[cls],
            "price": P.PRICE_EUR_PER_KWH[cls], "energy": P.ENERGY_EUR_PER_KWH[cls], "quota": P.QUOTA_EUR_PER_KWH[cls]}


def target_utilization(meta, level=P.DEFAULT_LEVEL):
    """u_target per class = percentile of today's site occupancy (v2 §5), from model_meta.json."""
    q = str(P.TARGET_LEVELS[level])
    return {c: meta["occupancy_percentiles"][c][q] for c in ("AC", "DC")}


# ---------------------------------------------------------------------------
# Same algorithm as app/js/optimizer.js
# ---------------------------------------------------------------------------
def economics(occ2, n, c, u):
    demand = occ2 * REFERENCE_POINTS * 24
    served = min(demand, n * 24 * u)
    kwh_per_day = served * c["delivered_kw"]
    sales = kwh_per_day * (c["price"] + c["quota"]) * 365
    energy_cost = kwh_per_day * c["energy"] * 365
    margin = sales - energy_cost
    investment = c["site_eur"] + c["grid_eur_per_kw"] * max(0, n * c["kw_per_point"] - c["grid_free_kw"]) + c["point_eur"] * n
    running = c["running_eur"] * n
    annual_cost = investment * annuity_factor(c["rate"], c["lifetime"]) + running
    profit = margin - annual_cost
    cashflow = margin - running
    return {"n": n, "demand": demand, "served": served, "hoursPerPoint": served / n, "kwhPerDay": kwh_per_day,
            "sales": sales, "energyCost": energy_cost, "margin": margin, "investment": investment, "running": running,
            "annualCost": annual_cost, "profit": profit, "payback": investment / cashflow if cashflow > 0 else None}


def size_site(occ2, c, u, max_points, override=None):
    if override:
        return {**economics(occ2, override, c, u), "rule": None, "capped": False, "dropped": 0, "override": True}
    demand = occ2 * REFERENCE_POINTS * 24
    rule = max(2, 2 * math.ceil(demand / (2 * 24 * u)))
    capped = rule > max_points
    n = max(2, min(rule, max_points))
    best = economics(occ2, n, c, u)
    dropped = 0
    while n > 2:
        smaller = economics(occ2, n - 2, c, u)
        if best["profit"] > smaller["profit"]:
            break
        n -= 2
        best = smaller
        dropped += 1
    return {**best, "rule": rule, "capped": capped, "dropped": dropped, "override": False}


def optimize(cands, s):
    """cands: list of dicts {id, lat, lon, occ}; s: {cost, u, maxPoints, spacing, budget, overrides}."""
    overrides = s.get("overrides") or {}
    result = {"budget": s["budget"], "used": 0, "picks": [], "inArea": len(cands), "profitable": 0,
              "skippedSpacing": 0, "skippedBudget": 0}
    scored = []
    for cand in cands:
        site = size_site(cand["occ"], s["cost"], s["u"], s["maxPoints"], overrides.get(cand["id"]))
        if site["profit"] > 0:
            scored.append((cand, site, site["profit"] / site["investment"]))
    result["profitable"] = len(scored)
    if not (s["budget"] > 0) or not scored:
        return result
    scored.sort(key=lambda x: (-x[2], x[0]["id"]))
    cheapest = min(x[1]["investment"] for x in scored)
    cell = max(s["spacing"], 1)
    grid = {}
    remaining = s["budget"]
    for cand, site, ratio in scored:
        if remaining < cheapest:
            break
        gx = math.floor(cand["lon"] * LON_SCALE / cell)
        gy = math.floor(cand["lat"] * M_PER_DEG_LAT / cell)
        too_close = False
        if s["spacing"] > 0:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if any(distance_m(cand["lat"], cand["lon"], p["lat"], p["lon"]) < s["spacing"] for p in grid.get((gx + dx, gy + dy), [])):
                        too_close = True
                        break
                if too_close:
                    break
        if too_close:
            result["skippedSpacing"] += 1
            continue
        if site["investment"] > remaining:
            result["skippedBudget"] += 1
            continue
        remaining -= site["investment"]
        result["picks"].append({**site, "id": cand["id"], "lat": cand["lat"], "lon": cand["lon"], "occ": cand["occ"], "ratio": ratio})
        grid.setdefault((gx, gy), []).append(cand)
    result["used"] = s["budget"] - remaining
    return result


def break_even_occupancy(c, u, n=2):
    """Occupancy per point at which an n-point site breaks even (served hours below the target cap)."""
    margin_per_hour = c["delivered_kw"] * (c["price"] + c["quota"] - c["energy"])
    if margin_per_hour <= 0:
        return None
    investment = economics(0.0, n, c, u)["investment"]
    hours = (investment * annuity_factor(c["rate"], c["lifetime"]) + c["running_eur"] * n) / (margin_per_hour * 365)
    return hours / (n * 24)


# ---------------------------------------------------------------------------
# Economic sensitivity (v2 §8)
# ---------------------------------------------------------------------------
def apply_variant(costs, name, value):
    """Copy of the per-class cost settings with one uncertain value changed (names as in params.SENSITIVITY)."""
    costs = copy.deepcopy(costs)
    if name == "quota":
        for c in costs.values():
            c["quota"] = value
    elif name == "dc_demand_charge":
        costs["DC"]["running_eur"] = 600 + value
    else:
        field, cls = name.rsplit("_", 1)
        field = {"delivered_kw": "delivered_kw", "energy": "energy", "price": "price", "point_eur": "point_eur"}[field]
        costs[cls][field] = value
    return costs


def load_inputs():
    cand = pd.read_parquet(F._require(P.MODEL_DIR / "candidates.parquet"), columns=["cand_id", "lat", "lon", "cls"])
    pred = pd.read_parquet(F._require(P.MODEL_DIR / "candidate_predictions.parquet"))
    feats = pd.read_parquet(P.MODEL_DIR / "candidate_features.parquet", columns=["cand_id", "dist_station_m"])
    meta = json.loads(F._require(P.MODEL_DIR / "model_meta.json").read_text(encoding="utf-8"))
    df = cand.merge(pred[["cand_id", "occ"]], on="cand_id").merge(feats, on="cand_id")
    if len(df) != len(cand):
        raise ValueError("candidate_predictions.parquet does not cover every candidate; rerun python src/predict.py")
    df["existing_m"] = F.same_class_station_m(df["lat"], df["lon"], df["cls"] == "DC")
    return df, meta


def run_all(df, costs, u, budgets=P.BUDGET_PLACEHOLDER_EUR, existing=P.EXISTING_SPACING_M):
    """Optimizer per class over the eligible candidates (at least existing[cls] m from a same-class existing station)."""
    out = {}
    for cls in ("AC", "DC"):
        sub = df[(df["cls"] == cls) & (df["existing_m"] >= existing[cls])]
        cands = [{"id": int(i), "lat": float(a), "lon": float(b), "occ": float(o)}
                 for i, a, b, o in zip(sub["cand_id"], sub["lat"], sub["lon"], sub["occ"])]
        out[cls] = optimize(cands, {"cost": costs[cls], "u": u[cls], "maxPoints": P.MAX_POINTS[cls],
                                    "spacing": P.SPACING_M[cls], "budget": budgets[cls]})
        out[cls]["profitable_ids"] = {int(i) for i, o in zip(sub["cand_id"], sub["occ"])
                                      if size_site(float(o), costs[cls], u[cls], P.MAX_POINTS[cls])["profit"] > 0}
    return out


def summarize(res, base, costs, u):
    rows = {}
    for cls in ("AC", "DC"):
        picks = res[cls]["picks"]
        ids = {p["id"] for p in picks}
        base_ids = {p["id"] for p in base[cls]["picks"]}
        prof, base_prof = res[cls]["profitable_ids"], base[cls]["profitable_ids"]
        be = break_even_occupancy(costs[cls], u[cls])
        rows[cls] = {
            "picks": len(picks),
            "overlap_with_default": round(len(ids & base_ids) / len(base_ids), 3) if base_ids else None,
            "profitable": len(prof),
            "became_unprofitable": len(base_prof - prof),
            "became_profitable": len(prof - base_prof),
            "mean_points": round(float(np.mean([p["n"] for p in picks])), 2) if picks else None,
            "total_profit_eur": round(sum(p["profit"] for p in picks)),
            "budget_used_eur": round(res[cls]["used"]),
            "break_even_occupancy_2pt": round(be, 4) if be is not None else None,
        }
    return rows


def sensitivity(df, meta):
    base_costs = {c: cost_settings(c) for c in ("AC", "DC")}
    u0 = target_utilization(meta)
    base = run_all(df, base_costs, u0)
    table = {"default": summarize(base, base, base_costs, u0)}
    for name, (low, high) in P.SENSITIVITY.items():
        for label, value in (("low", low), ("high", high)):
            costs = apply_variant(base_costs, name, value)
            table[f"{name} {label} ({value})"] = summarize(run_all(df, costs, u0), base, costs, u0)
    for level in P.TARGET_LEVELS:
        if level != P.DEFAULT_LEVEL:
            u = target_utilization(meta, level)
            table[f"target level {level}"] = summarize(run_all(df, base_costs, u), base, base_costs, u)
    for label, existing in (("existing-station spacing off (0 m)", {"AC": 0, "DC": 0}),
                            (f"existing-station spacing = pick spacing ({P.SPACING_M['AC']} / {P.SPACING_M['DC']} m)", P.SPACING_M)):
        table[label] = summarize(run_all(df, base_costs, u0, existing=existing), base, base_costs, u0)
    return base, table, u0


def station_distance(df, base):
    """Competition check, last part (v2 §8): distance of the default picks to the nearest existing same-class station."""
    out = {}
    for cls in ("AC", "DC"):
        sub = df[df["cls"] == cls].set_index("cand_id")["existing_m"]
        picks = sub.loc[[p["id"] for p in base[cls]["picks"]]]
        prof = sub.loc[sorted(base[cls]["profitable_ids"])]
        out[cls] = {k: {"median_m": round(float(v.median())) if len(v) else None,
                        "share_within_500m": round(float((v <= 500).mean()), 3) if len(v) else None}
                    for k, v in (("picks", picks), ("profitable candidates", prof), ("all candidates", sub))}
    return out


def write_report(table, distances, u0, meta):
    P.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "target_utilization": u0,
               "budgets_eur": P.BUDGET_PLACEHOLDER_EUR, "table": table, "station_distance": distances}
    (P.MODEL_DIR / "sensitivity.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
    lines = ["# Economic sensitivity check", "",
             f"Generated {payload['generated']} by `python src/optimize.py`. Whole of Baden-Württemberg, placeholder budgets "
             f"AC €{P.BUDGET_PLACEHOLDER_EUR['AC']:,} and DC €{P.BUDGET_PLACEHOLDER_EUR['DC']:,}, target utilization "
             f"{P.DEFAULT_LEVEL} (AC {u0['AC']:.1%}, DC {u0['DC']:.1%}), existing-station spacing AC "
             f"{P.EXISTING_SPACING_M['AC']:,} m and DC {P.EXISTING_SPACING_M['DC']:,} m (candidates closer to an existing "
             "station of their class are not eligible). One value changed at a time; everything else at "
             "the defaults in `src/params.py` (decision record v2 §8, §9).", "",
             "Columns: picks; overlap = share of the default picks that are picked again; profitable = candidates with "
             "annual profit above 0 among the eligible candidates; flips = candidates that became unprofitable / "
             "profitable (or ineligible / eligible) compared with the default; "
             "mean points of the picks; total annual profit of the picks; break-even = occupancy per point at which a "
             "2-point site covers its annual cost.", ""]
    for cls in ("AC", "DC"):
        lines += [f"## {cls}", "", "| Setting | Picks | Overlap | Profitable | Flips (− / +) | Mean points | Total profit € | Break-even |",
                  "|---|---|---|---|---|---|---|---|"]
        for name, rows in table.items():
            r = rows[cls]
            ov = "–" if r["overlap_with_default"] is None else f"{r['overlap_with_default']:.0%}"
            be = "–" if r["break_even_occupancy_2pt"] is None else f"{r['break_even_occupancy_2pt']:.1%} ({r['break_even_occupancy_2pt'] * 24:.1f} h)"
            lines.append(f"| {name} | {r['picks']} | {ov} | {r['profitable']:,} | {r['became_unprofitable']:,} / {r['became_profitable']:,} | "
                         f"{r['mean_points'] if r['mean_points'] is not None else '–'} | {r['total_profit_eur']:,} | {be} |")
        lines.append("")
    lines += ["## Distance of the picks to the nearest existing station of the same class", "",
              "Competition check (v2 §8). Picks and profitable candidates are the eligible ones, so their distance is at "
              "least the existing-station spacing; all candidates include the ineligible ones.", "",
              "| Class | Group | Median distance (m) | Share within 500 m |", "|---|---|---|---|"]
    for cls, groups in distances.items():
        for g, v in groups.items():
            lines.append(f"| {cls} | {g} | {v['median_m']} | {v['share_within_500m']:.0%} |" if v["median_m"] is not None else f"| {cls} | {g} | – | – |")
    lines.append("")
    (P.RESULTS_DIR / "economic_sensitivity.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Saved {P.RESULTS_DIR / 'economic_sensitivity.md'} and {P.MODEL_DIR / 'sensitivity.json'}")


def main():
    df, meta = load_inputs()
    base, table, u0 = sensitivity(df, meta)
    for cls in ("AC", "DC"):
        d = table["default"][cls]
        print(f"{cls}: {d['profitable']:,} profitable candidates, {d['picks']} picks, mean {d['mean_points']} points, "
              f"break-even {d['break_even_occupancy_2pt']:.1%}")
    write_report(table, station_distance(df, base), u0, meta)


if __name__ == "__main__":
    main()
