"""Erlang marginal-pair sizing, lifetime profit, greedy optimizer and economic sensitivity (optimizer_v1 §4-§6, §8).

Usage: python src/optimize.py    ->  docs/results/economic_sensitivity.md, data/processed/model/sensitivity.json

Sizing (optimizer_v1 §4):
1. The prediction p is the occupancy per point of a 2-point site: it served p x 2 x 24 point-hours per day.
2. Hourly profile per class and day type (src/extract_profile.py): offered load in an hour = D x w_h (Erlangs), with D
   the offered demand in point-hours of an average day.
3. Erlang loss model: arrivals that find all n points busy leave. Served point-hours per day at n points
   S_n(D) = 5/7 sum over weekday hours + 2/7 sum over weekend hours of A_h (1 - B(n, A_h)).
4. Inversion: D solves S_2(D) = p x 48 (done once in the pipeline, offered_demand). p >= params.SATURATION_SHARE is
   capped there and flagged ("near the ceiling").
5. Lifetime version (option B, decided 10 Dec 2026): demand in year t is D x g_t (growth_path: Kreis scenario factors
   2030 / 2035 from params.FUTURE_FACTORS_XLSX, optimizer_v1 §7; without it params.GROWTH_PER_YEAR; off = 1). Lifetime profit
   NPV(n) = sum_t (365 m S_n(D g_t) - n O_p) / (1 + r)^t - I(n), with m = delivered kW x (price + quota - energy cost).
   The size to build now is the n in {2, 4, ..., cap} with the highest NPV; a site is recommended only if NPV > 0.

Selection (optimizer_v1 §6): per class, rank by NPV / investment, skip candidates within the spacing of an earlier pick,
stop when the budget is used. Candidates closer than params.EXISTING_SPACING_M to an existing station of their class are
not eligible (removed before the optimizer runs, here and in the page).

The page runs the same algorithm in app/js/optimizer.js (one candidate at a time, with a cache). This module is
vectorized over candidates; tests/test_optimize.py runs both on the same cases and checks they agree. Change one,
change both.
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
BASE_YEAR = 2026  # year of the prediction; t = 1 is the first year of operation (2027)
CHUNK = 20_000  # candidates per chunk in served_curves (bounds memory)


def m_per_deg_lon(lat):
    return 111320 * math.cos(math.radians(lat))


LON_SCALE = m_per_deg_lon(50)  # bucket scale for the spacing check (as in app/js/optimizer.js)


def distance_m(lat1, lon1, lat2, lon2):
    dy = (lat1 - lat2) * M_PER_DEG_LAT
    dx = (lon1 - lon2) * m_per_deg_lon((lat1 + lat2) / 2)
    return math.hypot(dx, dy)


def annuity_factor(rate, years):
    return 1 / years if rate == 0 else rate / (1 - (1 + rate) ** -years)


# ---------------------------------------------------------------------------
# Settings from params.py (the app gets the same values through defaults.json and sizing.json)
# ---------------------------------------------------------------------------
def cost_settings(cls):
    b = P.BUILD_TYPES[cls]
    return {"site_eur": b["site_eur"], "grid_eur_per_kw": b["grid_eur_per_kw"], "grid_free_kw": b["grid_free_kw"],
            "kw_per_point": b["kw_per_point"], "point_eur": b["point_eur"], "running_eur": P.RUNNING_EUR_PER_POINT_YEAR[cls],
            "lifetime": P.LIFETIME_YEARS[cls], "rate": P.DISCOUNT_RATE, "delivered_kw": P.DELIVERED_KW[cls],
            "price": P.PRICE_EUR_PER_KWH[cls], "energy": P.ENERGY_EUR_PER_KWH[cls], "quota": P.QUOTA_EUR_PER_KWH[cls]}


def hour_slots(profile, cls):
    """48 hour slots of a class (24 weekday, 24 weekend): profile values w and day weights."""
    p = profile["profiles"][cls]
    w = np.array(p["weekday"] + p["weekend"], float)
    weight = np.repeat([profile["day_weights"]["weekday"], profile["day_weights"]["weekend"]], 24)
    return {"w": w, "weight": weight}


def load_future_kreise(path=None):
    """Sheet 'kreise' of the scenario workbook (src/build_future_factors.py): one row per Kreis plus the state row
    (ars "08"). None when the workbook is missing."""
    path = path or P.FUTURE_FACTORS_XLSX
    if not path.exists():
        return None
    return pd.read_excel(path, sheet_name="kreise", dtype={"ars": str})


def factor_columns(supply=None):
    """Workbook column of the factor per scenario year for a supply trend ("kreis" or "state", params.KREIS_SUPPLY_TREND)."""
    supply = supply or P.KREIS_SUPPLY_TREND
    if supply not in ("kreis", "state"):
        raise ValueError(f"params.KREIS_SUPPLY_TREND must be 'kreis' or 'state', not {supply!r}")
    return {y: f"factor_{y}" if supply == "kreis" else f"factor_state_supply_{y}" for y in P.SCENARIO_YEARS}


def kreis_factors(kreis_ags=None, supply=None, path=None):
    """Scenario factor per Kreis AGS and year from the workbook (optimizer_v1 §7):
    (StandortTOOL public demand in Y / 2026) / (charging points in Y / 2026), points growing linearly by the Kreis's own
    2023-25 trend (supply "kreis") or the state trend ("state").

    None when the workbook is missing (the optimizer then uses the flat params.GROWTH_PER_YEAR).
    kreis_ags: AGS that must all be present.
    """
    path = path or P.FUTURE_FACTORS_XLSX
    kreise = load_future_kreise(path)
    if kreise is None:
        print(f"WARNING: {path} not found; demand grows by the flat rate {P.GROWTH_PER_YEAR:.0%} per year instead of the "
              "Kreis factors (build it with python src/build_future_factors.py)")
        return None
    cols = factor_columns(supply)
    kreise = kreise[kreise["ars"].str.len() == 5]  # drop the state row
    missing = set(kreis_ags if kreis_ags is not None else []) - set(kreise["ars"])
    if missing:
        raise ValueError(f"{path} lacks {len(missing)} BW Kreise, e.g. {sorted(missing)[:3]}")
    values = kreise[list(cols.values())]
    if values.isna().any().any() or (values <= 0).any().any():
        raise ValueError(f"{path}: factors must be positive numbers ({', '.join(cols.values())})")
    return {r["ars"]: {str(y): round(float(r[c]), 3) for y, c in cols.items()} for _, r in kreise.iterrows()}


def supply_summary(path=None):
    """State totals behind the factors: charging points 2026 and points added per year (dashboard counts)."""
    kreise = load_future_kreise(path)
    if kreise is None:
        return None
    state = kreise[kreise["ars"] == "08"]
    if state.empty:
        return None
    row = state.iloc[0]
    return {"points_2026": int(row[f"points_total_{BASE_YEAR}"]), "added_per_year": int(round(row["points_added_per_year"])),
            "trend_years": P.SUPPLY_TREND_YEARS, "trend": P.KREIS_SUPPLY_TREND}


def default_growth(factors=None):
    """Growth settings of the default run: on, flat rate, Kreis factors when available."""
    return {"on": P.GROWTH_ON, "rate": P.GROWTH_PER_YEAR, "factors": factors}


# ---------------------------------------------------------------------------
# Erlang loss model, inversion, growth
# ---------------------------------------------------------------------------
def erlang_served(A, n_top):
    """Served Erlangs A (1 - B(n, A)) for n = 0..n_top; A any shape, result shape A.shape + (n_top + 1,)."""
    A = np.asarray(A, float)
    out = np.zeros(A.shape + (n_top + 1,))
    B = np.ones_like(A)
    for k in range(1, n_top + 1):
        B = A * B / (k + A * B)
        out[..., k] = A * (1 - B)
    return out


def served_curves(D, g, slots, n_top):
    """Served point-hours per average day, shape (N, L, n_top + 1): candidate, year, points.

    D: offered point-hours per day today, shape (N,). g: growth factors, shape (L,) or (N, L).
    """
    D = np.atleast_1d(np.asarray(D, float))
    g = np.broadcast_to(np.asarray(g, float), (len(D), np.shape(g)[-1]))
    w, weight = slots["w"], slots["weight"]
    out = np.zeros((len(D), g.shape[1], n_top + 1))
    for i in range(0, len(D), CHUNK):
        A = D[i:i + CHUNK, None, None] * g[i:i + CHUNK, :, None] * w[None, None, :]
        B = np.ones_like(A)
        for k in range(1, n_top + 1):
            B = A * B / (k + A * B)
            out[i:i + CHUNK, :, k] = (A * (1 - B)) @ weight
    return out


def offered_demand(occ, slots):
    """Offered point-hours per day D with S_2(D) = occ x 48, and the 'near the ceiling' flag (occ >= SATURATION_SHARE)."""
    occ = np.atleast_1d(np.asarray(occ, float))
    sat = occ >= P.SATURATION_SHARE
    target = np.clip(occ, 0, P.SATURATION_SHARE) * REFERENCE_POINTS * 24

    def s2(d):
        return served_curves(d, np.ones(1), slots, REFERENCE_POINTS)[:, 0, REFERENCE_POINTS]

    lo, hi = target.copy(), target * 2 + 1
    while True:
        short = s2(hi) < target
        if not short.any():
            break
        hi[short] *= 2
    for _ in range(80):
        mid = (lo + hi) / 2
        below = s2(mid) < target
        lo, hi = np.where(below, mid, lo), np.where(below, hi, mid)
    return np.where(target > 0, (lo + hi) / 2, 0.0), sat


def growth_path(years, growth, kreis=None):
    """Demand factor g_t for t = 1..years (t = 1 is BASE_YEAR + 1).

    growth: {on, rate, factors}; factors = {kreis: {"2030": f, "2035": f}} or None. With factors the candidate's Kreis
    factor is interpolated linearly between BASE_YEAR (1.0) and the scenario years and held after the last one;
    otherwise (1 + rate)^t. Off: 1.
    """
    t = np.arange(1, years + 1)
    if not growth["on"]:
        return np.ones(years)
    factors = (growth.get("factors") or {}).get(kreis)
    if factors:
        xs = [BASE_YEAR] + sorted(int(y) for y in factors)
        fs = [1.0] + [factors[str(y)] for y in xs[1:]]
        return np.interp(BASE_YEAR + t, xs, fs)
    return (1 + growth["rate"]) ** t


# ---------------------------------------------------------------------------
# Economics per size (same algorithm as app/js/optimizer.js)
# ---------------------------------------------------------------------------
def lifetime_years(c):
    return max(1, int(round(c["lifetime"])))


def investment(n, c):
    n = np.asarray(n, float)
    return c["site_eur"] + c["grid_eur_per_kw"] * np.maximum(0, n * c["kw_per_point"] - c["grid_free_kw"]) + c["point_eur"] * n


def margin_per_hour(c):
    return c["delivered_kw"] * (c["price"] + c["quota"] - c["energy"])


def discount(c):
    return (1 + c["rate"]) ** -np.arange(1, lifetime_years(c) + 1)


def sizes(max_points):
    """Sizes the rule may choose: pairs up to the cap (the cap itself when it is below 2)."""
    return list(range(2, max_points + 1, 2)) if max_points >= 2 else [max(1, int(max_points))]


def ns_cap(max_points):
    return sizes(max_points)[-1]


def npv_table(S, c, ns):
    """Lifetime profit per candidate and size: S (N, L, n_top + 1) -> (N, len(ns))."""
    disc, m = discount(c), margin_per_hour(c)
    ns = np.asarray(ns)
    value = 365 * m * np.einsum("nlk,l->nk", S[:, :, ns], disc)
    return value - ns * c["running_eur"] * disc.sum() - investment(ns, c)


def site_detail(S, demand, sat, c, max_points, n, override):
    """All outputs of one candidate at n points. S: (L, n_top + 1) served point-hours, demand: offered today x g_1."""
    L, disc, m, a = lifetime_years(c), discount(c), margin_per_hour(c), annuity_factor(c["rate"], lifetime_years(c))
    inv = float(investment(n, c))
    cash = 365 * m * S[:, n] - n * c["running_eur"]
    npv = float(cash @ disc - inv)
    served = float(S[0, n])
    kwh = served * c["delivered_kw"]
    cum = np.cumsum(cash)
    hit = np.nonzero(cum >= inv)[0]
    payback = None
    if len(hit) and cash[hit[0]] > 0:
        t = int(hit[0])
        payback = t + (inv - (cum[t - 1] if t else 0)) / cash[t]
    expansion = None
    if n + 2 <= max_points and n + 2 < S.shape[1]:
        need = float(investment(n + 2, c) - inv) * a + 2 * c["running_eur"]
        pays = np.nonzero(365 * m * (S[:, n + 2] - S[:, n]) >= need)[0]
        expansion = int(pays[0]) + 1 if len(pays) else None
    # Cap reached: the rule would add the next pair if the cap allowed it
    capped = (not override and n == ns_cap(max_points) and n + 2 < S.shape[1]
              and float((365 * m * S[:, n + 2] - (n + 2) * c["running_eur"]) @ disc - investment(n + 2, c)) > npv)
    grid_year = min(4, L - 1)  # year 5 (or the last year of a shorter lifetime)
    ns = sizes(max_points)
    annual = [365 * m * S[grid_year, k] - k * c["running_eur"] - float(investment(k, c)) * a for k in ns]
    pairs = []
    for k in range(2, min(S.shape[1] - 1, max(n, min(n + 2, max_points))) + 1, 2):  # up to the next pair, within the cap
        rescued = S[:, k] - S[:, k - 2]
        cost = float(investment(k, c) - (investment(k - 2, c) if k > 2 else 0)) + 2 * c["running_eur"] * disc.sum()
        value = float(365 * m * rescued @ disc)
        pairs.append({"k": k, "rescued1": float(rescued[0]), "rescuedL": float(rescued[-1]), "value": value,
                      "cost": cost, "pays": value >= cost})
    return {
        "n": int(n), "npv": npv, "profit": npv * a, "investment": inv, "ratio": npv / inv if inv > 0 else 0.0,
        "demand": float(demand), "served": served, "hoursPerPoint": served / n, "turnAway": 1 - served / demand if demand > 0 else 0.0,
        "kwhPerDay": kwh, "sales": kwh * (c["price"] + c["quota"]) * 365, "energyCost": kwh * c["energy"] * 365,
        "margin": 365 * m * served, "running": n * c["running_eur"], "annualCost": inv * a + n * c["running_eur"],
        "capped": capped, "payback": payback, "expansionYear": expansion, "gridPoints": int(ns[int(np.argmax(annual))]), "pairs": pairs,
        "sat": bool(sat), "override": bool(override), "years": L,
    }


def prepare_sites(cands, s):
    """Served curves, best size and lifetime profit of every candidate (vectorized).

    cands: list of {id, lat, lon, demand, sat (optional), kreis (optional)}.
    s: {cost, slots, growth, maxPoints, spacing, budget, overrides ({id: points}, optional)}.
    """
    c, overrides = s["cost"], s.get("overrides") or {}
    L = lifetime_years(c)
    n_top = max([s["maxPoints"], *[overrides.get(x["id"], 0) for x in cands]]) + 2
    D = np.array([x["demand"] for x in cands], float)
    if s["growth"]["on"] and s["growth"].get("factors"):
        g = np.array([growth_path(L, s["growth"], x.get("kreis")) for x in cands]) if cands else np.ones((0, L))
    else:
        g = growth_path(L, s["growth"])
    S = served_curves(D, g, s["slots"], n_top) if cands else np.zeros((0, L, n_top + 1))
    ns = sizes(s["maxPoints"])
    table = npv_table(S, c, ns) if cands else np.zeros((0, len(ns)))
    n = np.array(ns)[np.argmax(table, axis=1)] if cands else np.zeros(0, int)
    for i, x in enumerate(cands):
        if overrides.get(x["id"]):
            n[i] = overrides[x["id"]]
    disc, m = discount(c), margin_per_hour(c)
    served = S[np.arange(len(cands)), :, n] if cands else np.zeros((0, L))
    npv = 365 * m * served @ disc - n * c["running_eur"] * disc.sum() - investment(n, c)
    g1 = g[:, 0] if g.ndim == 2 else np.full(len(cands), g[0])
    return {"S": S, "n": n, "npv": npv, "investment": investment(n, c), "demand": D * g1}


def site_of(prep, i, cand, s):
    """Full output dict of candidate i of prepare_sites."""
    overrides = s.get("overrides") or {}
    return site_detail(prep["S"][i], prep["demand"][i], cand.get("sat", False), s["cost"], s["maxPoints"],
                       int(prep["n"][i]), bool(overrides.get(cand["id"])))


def optimize(cands, s, prep=None):
    """Greedy selection for one class; returns the result dict of the page (picks carry site_detail outputs)."""
    prep = prep or prepare_sites(cands, s)
    result = {"budget": s["budget"], "used": 0, "picks": [], "inArea": len(cands), "profitable": 0,
              "skippedSpacing": 0, "skippedBudget": 0}
    good = np.nonzero(prep["npv"] > 0)[0]
    result["profitable"] = len(good)
    if not (s["budget"] > 0) or not len(good):
        return result
    ratio = prep["npv"][good] / prep["investment"][good]
    ids = np.array([cands[i]["id"] for i in good])
    order = good[np.lexsort((ids, -ratio))]
    cheapest = float(prep["investment"][good].min())
    cell = max(s["spacing"], 1)
    grid, remaining = {}, s["budget"]
    for i in order:
        cand = cands[i]
        if remaining < cheapest:
            break
        gx = math.floor(cand["lon"] * LON_SCALE / cell)
        gy = math.floor(cand["lat"] * M_PER_DEG_LAT / cell)
        if s["spacing"] > 0 and any(distance_m(cand["lat"], cand["lon"], p["lat"], p["lon"]) < s["spacing"]
                                    for dx in (-1, 0, 1) for dy in (-1, 0, 1) for p in grid.get((gx + dx, gy + dy), [])):
            result["skippedSpacing"] += 1
            continue
        inv = float(prep["investment"][i])
        if inv > remaining:
            result["skippedBudget"] += 1
            continue
        remaining -= inv
        result["picks"].append({**site_of(prep, i, cand, s), "id": cand["id"], "lat": cand["lat"], "lon": cand["lon"]})
        grid.setdefault((gx, gy), []).append(cand)
    result["used"] = s["budget"] - remaining
    return result


def median_factors(factors):
    """Median Kreis factor per scenario year (a typical Kreis, for summaries without a site)."""
    years = next(iter(factors.values())).keys()
    return {y: float(np.median([f[y] for f in factors.values()])) for y in years}


def break_even_occupancy(c, slots, growth, n=REFERENCE_POINTS):
    """Predicted occupancy at 2 points at which an n-point site has a lifetime profit of 0 (None if never).
    With Kreis factors the site is in a Kreis with the median factor per year."""
    if growth.get("on") and growth.get("factors"):
        growth = {**growth, "factors": {"median": median_factors(growth["factors"])}}
    g = growth_path(lifetime_years(c), growth, "median")

    def npv(occ):
        D, _ = offered_demand([occ], slots)
        return float(npv_table(served_curves(D, g, slots, n), c, [n])[0, 0])

    if npv(P.SATURATION_SHARE) <= 0:
        return None
    lo, hi = 0.0, P.SATURATION_SHARE
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if npv(mid) < 0 else (lo, mid)
    return (lo + hi) / 2


# ---------------------------------------------------------------------------
# Economic sensitivity (optimizer_v1 §8)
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
    cand = pd.read_parquet(F._require(P.MODEL_DIR / "candidates.parquet"), columns=["cand_id", "lat", "lon", "cls", "kreis"])
    pred = pd.read_parquet(F._require(P.MODEL_DIR / "candidate_predictions.parquet"))
    df = cand.merge(pred[["cand_id", "occ"]], on="cand_id")
    if len(df) != len(cand):
        raise ValueError("candidate_predictions.parquet does not cover every candidate; rerun python src/predict.py")
    import extract_profile as XP  # noqa: PLC0415 (only this step needs the profile file)
    profile = XP.load_profile()
    slots = {c: hour_slots(profile, c) for c in ("AC", "DC")}
    df["demand"], df["sat"] = 0.0, False
    for cls in ("AC", "DC"):
        mask = (df["cls"] == cls).to_numpy()
        df.loc[mask, "demand"], df.loc[mask, "sat"] = offered_demand(df.loc[mask, "occ"].to_numpy(), slots[cls])
    df["existing_m"] = F.same_class_station_m(df["lat"], df["lon"], df["cls"] == "DC")
    return df, slots, kreis_factors(df["kreis"].unique())


def run_all(df, costs, slots, growth, budgets=P.BUDGET_PLACEHOLDER_EUR, existing=P.EXISTING_SPACING_M,
            spacing=P.SPACING_M):
    """Optimizer per class over the eligible candidates (at least existing[cls] m from a same-class existing station)."""
    out = {}
    for cls in ("AC", "DC"):
        sub = df[(df["cls"] == cls) & (df["existing_m"] >= existing[cls])]
        cands = [{"id": int(i), "lat": float(a), "lon": float(b), "demand": float(d), "sat": bool(t), "kreis": k}
                 for i, a, b, d, t, k in zip(sub["cand_id"], sub["lat"], sub["lon"], sub["demand"], sub["sat"], sub["kreis"])]
        s = {"cost": costs[cls], "slots": slots[cls], "growth": growth, "maxPoints": P.MAX_POINTS[cls],
             "spacing": spacing[cls], "budget": budgets[cls]}
        prep = prepare_sites(cands, s)
        out[cls] = optimize(cands, s, prep)
        out[cls]["profitable_ids"] = {cands[i]["id"] for i in np.nonzero(prep["npv"] > 0)[0]}
    return out


def summarize(res, base, costs, slots, growth):
    rows = {}
    for cls in ("AC", "DC"):
        picks = res[cls]["picks"]
        ids = {p["id"] for p in picks}
        base_ids = {p["id"] for p in base[cls]["picks"]}
        prof, base_prof = res[cls]["profitable_ids"], base[cls]["profitable_ids"]
        be = break_even_occupancy(costs[cls], slots[cls], growth)
        rows[cls] = {
            "picks": len(picks),
            "overlap_with_default": round(len(ids & base_ids) / len(base_ids), 3) if base_ids else None,
            "profitable": len(prof),
            "became_unprofitable": len(base_prof - prof),
            "became_profitable": len(prof - base_prof),
            "mean_points": round(float(np.mean([p["n"] for p in picks])), 2) if picks else None,
            "share_above_2_points": round(float(np.mean([p["n"] > 2 for p in picks])), 3) if picks else None,
            "total_lifetime_profit_eur": round(sum(p["npv"] for p in picks)),
            "total_profit_per_year_eur": round(sum(p["profit"] for p in picks)),
            "budget_used_eur": round(res[cls]["used"]),
            "break_even_occupancy_2pt": round(be, 4) if be is not None else None,
        }
    return rows


def sensitivity(df, slots, factors):
    base_costs = {c: cost_settings(c) for c in ("AC", "DC")}
    g0 = default_growth(factors)
    base = run_all(df, base_costs, slots, g0)
    table = {"default": summarize(base, base, base_costs, slots, g0)}
    for name, (low, high) in P.SENSITIVITY.items():
        for label, value in (("low", low), ("high", high)):
            costs = apply_variant(base_costs, name, value)
            table[f"{name} {label} ({value})"] = summarize(run_all(df, costs, slots, g0), base, costs, slots, g0)
    growth_rows = [("demand growth off (today's demand every year)", {**g0, "on": False})]
    if factors:
        other = "state" if P.KREIS_SUPPLY_TREND == "kreis" else "kreis"
        label = {"state": "Baden-Württemberg supply trend", "kreis": "own Kreis supply trend"}[other]
        growth_rows.append((f"Kreis factors with the {label}", {**g0, "factors": kreis_factors(df["kreis"].unique(), other)}))
    growth_rows += [(f"growth {r:.0%} per year (no Kreis factors)", {"on": True, "rate": r, "factors": None})
                    for r in P.SENSITIVITY_GROWTH]
    for label, growth in growth_rows:
        table[label] = summarize(run_all(df, base_costs, slots, growth), base, base_costs, slots, growth)
    for label, existing in (("existing-station spacing off (0 m)", {"AC": 0, "DC": 0}),
                            (f"existing-station spacing = pick spacing ({P.SPACING_M['AC']} / {P.SPACING_M['DC']} m)", P.SPACING_M)):
        table[label] = summarize(run_all(df, base_costs, slots, g0, existing=existing), base, base_costs, slots, g0)
    for spacing in P.SENSITIVITY_SPACING_M:
        table[f"spacing between picks {spacing['AC']} / {spacing['DC']} m"] = summarize(
            run_all(df, base_costs, slots, g0, spacing=spacing), base, base_costs, slots, g0)
    return base, table, g0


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


def _pct(v):
    return "–" if v is None else f"{v:.0%}"


def write_report(table, distances, g0):
    P.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    trend = {"kreis": "own Kreis", "state": "Baden-Württemberg"}[P.KREIS_SUPPLY_TREND]
    growth_text = ((f"Kreis scenario factors 2030 / 2035 (StandortTOOL, {trend} supply trend)" if g0["factors"]
                    else f"{g0['rate']:.0%} per year") if g0["on"] else "off")
    payload = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "growth": growth_text,
               "budgets_eur": P.BUDGET_PLACEHOLDER_EUR, "table": table, "station_distance": distances}
    (P.MODEL_DIR / "sensitivity.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
    lines = ["# Economic sensitivity check", "",
             f"Generated {payload['generated']} by `python src/optimize.py`. Whole of Baden-Württemberg, placeholder budgets "
             f"AC €{P.BUDGET_PLACEHOLDER_EUR['AC']:,} and DC €{P.BUDGET_PLACEHOLDER_EUR['DC']:,}. Sizing by the Erlang "
             f"marginal-pair rule over the lifetime (AC {P.LIFETIME_YEARS['AC']} / DC {P.LIFETIME_YEARS['DC']} years, "
             f"optimizer_v1 §4), demand growth {growth_text}, existing-station "
             f"spacing AC {P.EXISTING_SPACING_M['AC']:,} m and DC {P.EXISTING_SPACING_M['DC']:,} m (candidates closer to "
             "an existing station of their class are not eligible). One value changed at a time; everything else at "
             "the defaults in `src/params.py` (optimizer_v1 §8, cost table: notes and concepts/charging_cost_table.md).", "",
             "Columns: picks; overlap = share of the default picks that are picked again; profitable = candidates with a "
             "lifetime profit above 0 among the eligible candidates; flips = candidates that became unprofitable / "
             "profitable (or ineligible / eligible) compared with the default; mean points of the picks; share of the "
             "picks with more than 2 points; total lifetime profit and average profit per year of the picks; break-even "
             "= predicted occupancy per point at 2 points at which a 2-point site has a lifetime profit of 0 (with the "
             "row's growth; with Kreis factors for a Kreis with the median factor per year).", ""]
    for cls in ("AC", "DC"):
        lines += [f"## {cls}", "",
                  "| Setting | Picks | Overlap | Profitable | Flips (− / +) | Mean points | > 2 points | Lifetime profit € | Profit per year € | Break-even |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for name, rows in table.items():
            r = rows[cls]
            be = "–" if r["break_even_occupancy_2pt"] is None else f"{r['break_even_occupancy_2pt']:.1%} ({r['break_even_occupancy_2pt'] * 24:.1f} h)"
            lines.append(f"| {name} | {r['picks']} | {_pct(r['overlap_with_default'])} | {r['profitable']:,} | "
                         f"{r['became_unprofitable']:,} / {r['became_profitable']:,} | "
                         f"{r['mean_points'] if r['mean_points'] is not None else '–'} | {_pct(r['share_above_2_points'])} | "
                         f"{r['total_lifetime_profit_eur']:,} | {r['total_profit_per_year_eur']:,} | {be} |")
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
    df, slots, factors = load_inputs()
    base, table, g0 = sensitivity(df, slots, factors)
    for cls in ("AC", "DC"):
        d = table["default"][cls]
        be = "–" if d["break_even_occupancy_2pt"] is None else f"{d['break_even_occupancy_2pt']:.1%}"
        print(f"{cls}: {d['profitable']:,} profitable candidates, {d['picks']} picks, mean {d['mean_points']} points, "
              f"break-even {be}")
    write_report(table, station_distance(df, base), g0)


if __name__ == "__main__":
    main()
