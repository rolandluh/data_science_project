"""Diagnostics of the demand model (v1 §7, §10; v2 §4, §8): where predictions can be trusted and whether competition behaves.

Usage: python src/validate.py [--dir data/processed/model/quick] [--skip-register] [--skip-importance]

Needs the output of python src/analyze.py (cv_predictions.parquet, model_*.joblib, and for part 4 newsite_tuning.json, in --dir; default
data/processed/model/). Sites, features and candidates are always read from data/processed/model/.

1. Error vs distance to the nearest training site: sets the low-confidence distance (v1 §7).
2. Feed vs register: how far the occupancy feed (about a third of all stations) differs from the register (coverage bias).
3. Competition check: partial dependence of the monotone and the unconstrained model (v2 §4, §8).
4. Grouped permutation importance on the new-site test (out of sample).
5. Erlang calibration (optimizer_v1 §4): at large existing sites, the measured virtual k-point curves (served hours when
   at most k points may be busy, src/extract_profile.py) against the Erlang loss model with the class profile.

Outputs (overwritten): docs/results/validation.md (docs/results/quick/ for a quick run), the plots
error_vs_distance.png, competition_pd.png, importance_newsite.png next to it, docs/results/erlang_calibration.md, and
<dir>/validation.json (key low_confidence_m is read by later pipeline steps).
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import spearmanr  # noqa: E402
from sklearn.neighbors import KDTree  # noqa: E402

import analyze  # noqa: E402
import extract_profile as XP  # noqa: E402
import features as F  # noqa: E402
import optimize as O  # noqa: E402
import params as P  # noqa: E402

# --- Constants not in params.py (assumed) ----------------------------------------------------------------------------
LOW_CONFIDENCE_FLOOR_M = 1000  # the threshold is never below 1 km; also the reference range for the error
PD_TOLERANCE = 0.002  # a curve step above this (occupancy share) counts as a rise
PD_GRID_POINTS = 20
PD_GRID_Q = (0.05, 0.95)
SMD_FLAG = 0.2  # |standardized mean difference| above this is flagged
N_SHUFFLES = 5  # permutations per group
IMPORTANCE_GROUPS = {  # group name -> column names or prefixes ending in "*"
    "residents and demographics": ["residents_1km", "evs_1km", "house_share_1km", "income_1km", "ev_share_5km",
                                   *[f"{c}_1km" for c in P.CENSUS_COLUMNS]],
    "destinations": ["poi_*", *[f"dist_{c}_m" for c in P.DISTANCE_POI_CATEGORIES]],
    "roads": ["dist_motorway_point_m", "dist_motorway_m", "dist_major_road_m", "major_road_len_1km_m"],
    "competition": ["points_*", "kw_1km", "dist_station_m", "dist_dc_station_m"],
    "grid": ["dist_substation_m", "substations_5km", "dist_local_substation_m", "dist_hv_line_m"],
    "power class": ["is_dc"],
    "age": ["age_days"],
    "parking and fee": ["parking_*", "fee_yes"],
    "operator": ["op_*"],
}
# ---------------------------------------------------------------------------------------------------------------------

HOURS = 24  # occupancy share -> hours per point per day


# ---------------------------------------------------------------------------
# Pure functions (tested in tests/test_validate.py)
# ---------------------------------------------------------------------------
def nearest_training_distance(xy, folds):
    """Distance of each site to the nearest site of another fold (the sites a model trained without it would have seen)."""
    xy, folds = np.asarray(xy, float), np.asarray(folds)
    out = np.full(len(xy), np.nan)
    for k in np.unique(folds):
        test, train = folds == k, folds != k
        if train.any():
            out[test] = KDTree(xy[train]).query(xy[test], k=1)[0][:, 0]
    return out


def standardized_mean_difference(a, b):
    """(mean a - mean b) / pooled standard deviation; NaN values are ignored; NaN if undefined."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    a, b = a[~np.isnan(a)], b[~np.isnan(b)]
    if len(a) < 2 or len(b) < 2:
        return float("nan")
    pooled = math.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2)
    return float("nan") if pooled == 0 else float((a.mean() - b.mean()) / pooled)


def rises_with_competition(curve, direction, tol=PD_TOLERANCE):
    """True if a partial dependence curve (feature values in increasing order) moves against the expected direction.

    direction = -1: more of the feature means more competition, so the curve should fall (a rise above tol, from start
    to end or between neighbouring points, is a violation). direction = +1: more distance, so it should rise."""
    curve = np.asarray(curve, float)
    sign = -direction
    steps = np.diff(curve) * sign
    return bool((steps > tol).any() or (curve[-1] - curve[0]) * sign > tol)


def choose_low_confidence(bins, reference_mae, min_sites, factor, floor=LOW_CONFIDENCE_FLOOR_M,
                          reference_spearman=None, spearman_factor=None):
    """Low-confidence distance from a bin table (list of dicts lo, hi, sites_per_repeat, mae, spearman, by distance).

    Going up from the first bin, a bin is acceptable if it has at least min_sites sites per repeat, an error of at
    most factor x reference_mae and (if reference_spearman is given) a Spearman correlation of at least
    spearman_factor x reference_spearman. The threshold is the upper edge of the last acceptable bin before the first
    unacceptable one (lower edge if that bin is the open last bin), never below floor."""
    last = None
    for b in bins:
        rank_ok = (reference_spearman is None or (b.get("spearman") is not None and not math.isnan(b["spearman"])
                                                  and b["spearman"] >= spearman_factor * reference_spearman))
        ok = (rank_ok and b["sites_per_repeat"] is not None and b["sites_per_repeat"] >= min_sites
              and b["mae"] is not None and not math.isnan(b["mae"]) and b["mae"] <= factor * reference_mae)
        if not ok:
            break
        last = b
    if last is None:
        return int(floor)
    edge = last["lo"] if last["hi"] >= 1e8 else last["hi"]
    return int(max(edge, floor))


def clean(obj):
    """Make a structure JSON safe: numpy to Python, NaN and infinity to None."""
    if isinstance(obj, dict):
        return {str(k): clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, np.ndarray)):
        return [clean(v) for v in obj]
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        return None if not math.isfinite(obj) else float(obj)
    return obj


def resolve_groups(columns, groups=IMPORTANCE_GROUPS):
    """Group name -> list of columns present; fails if a feature belongs to no group (a new feature needs a group)."""
    out = {}
    for name, patterns in groups.items():
        cols = [c for c in columns if any(c.startswith(p[:-1]) if p.endswith("*") else c == p for p in patterns)]
        if cols:
            out[name] = cols
    missing = set(columns) - {c for cols in out.values() for c in cols}
    if missing:
        raise ValueError(f"Features without importance group: {sorted(missing)}. Add them to IMPORTANCE_GROUPS in src/validate.py.")
    return out


def _spearman(a, b):
    if len(a) < 3 or np.std(a) == 0 or np.std(b) == 0:
        return float("nan")
    return float(spearmanr(a, b)[0])


def _md_table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def _fmt(v, d=3):
    return "n/a" if v is None or (isinstance(v, float) and not math.isfinite(v)) else f"{v:.{d}f}"


def _edge(v):
    return "open" if v >= 1e8 else f"{int(v)}"


def _label(lo, hi):
    return f"{int(lo)}+" if hi >= 1e8 else f"{int(lo)}-{int(hi)}"


# ---------------------------------------------------------------------------
# 1. Error vs distance
# ---------------------------------------------------------------------------
def distance_table(sites, cv, variant=P.MAIN_VARIANT, bins=P.DISTANCE_BINS_M):
    """Out-of-fold error per site, repeat and fold with the distance to the nearest training site."""
    sub = cv[cv["variant"] == variant].merge(sites[["site_id", "x", "y", "cls", "occupancy"]], on="site_id", how="left")
    parts = []
    for r in sorted(sub["repeat"].unique()):
        s = sub[sub["repeat"] == r].reset_index(drop=True)
        s["dist_m"] = nearest_training_distance(s[["x", "y"]].to_numpy(), s["fold"].to_numpy())
        parts.append(s)
    out = pd.concat(parts, ignore_index=True)
    out["abs_err"] = (out["pred"] - out["occupancy"]).abs()
    out["bin"] = pd.cut(out["dist_m"], bins=bins, right=False, labels=False)
    return out


def bin_stats(d, bins=P.DISTANCE_BINS_M):
    """Per bin: sites per repeat (mean), mean absolute error and Spearman; for a subset of the table."""
    n_rep = max(d["repeat"].nunique(), 1)
    rows = []
    for i in range(len(bins) - 1):
        s = d[d["bin"] == i]
        rows.append({"lo": bins[i], "hi": bins[i + 1], "sites_per_repeat": len(s) / n_rep,
                     "mae": float(s["abs_err"].mean()) if len(s) else float("nan"),
                     "spearman": _spearman(s["pred"].to_numpy(), s["occupancy"].to_numpy())})
    return rows


def error_vs_distance(sites, cand_xy, cv, out_dir_plot):
    d = distance_table(sites, cv)
    pooled = bin_stats(d)
    by_class = {c: bin_stats(d[d["cls"] == c]) for c in ("AC", "DC")}
    ref = float(d.loc[d["dist_m"] < LOW_CONFIDENCE_FLOOR_M, "abs_err"].mean())
    near = d[d["dist_m"] < LOW_CONFIDENCE_FLOOR_M]
    ref_rho = _spearman(near["pred"].to_numpy(), near["occupancy"].to_numpy())
    thr = choose_low_confidence(pooled, ref, P.MIN_BIN_SITES, P.RELIABLE_MAE_FACTOR,
                                reference_spearman=ref_rho, spearman_factor=P.RELIABLE_SPEARMAN_FACTOR)
    cand_d = KDTree(sites[["x", "y"]].to_numpy()).query(cand_xy, k=1)[0][:, 0]
    cand_bin = pd.cut(cand_d, bins=P.DISTANCE_BINS_M, right=False, labels=False)
    share = [float((cand_bin == i).mean()) for i in range(len(P.DISTANCE_BINS_M) - 1)]
    # plot
    fig, ax = plt.subplots(figsize=(9, 5))
    x = np.arange(len(pooled))
    for name, rows, style in [("pooled", pooled, "k-o"), ("AC", by_class["AC"], "b--s"), ("DC", by_class["DC"], "r--^")]:
        ax.plot(x, [r["mae"] * HOURS for r in rows], style, label=name)
    for i, r in enumerate(pooled):
        ax.annotate(f"n={r['sites_per_repeat']:.0f}", (i, r["mae"] * HOURS), textcoords="offset points", xytext=(0, 8),
                    ha="center", fontsize=8)
    ax.axhline(P.RELIABLE_MAE_FACTOR * ref * HOURS, color="grey", ls=":", label=f"{P.RELIABLE_MAE_FACTOR} x reference error")
    ax.set_xticks(x)
    ax.set_xticklabels([_label(r["lo"], r["hi"]) for r in pooled], rotation=30)
    ax.set_xlabel("Distance to the nearest training site (m)")
    ax.set_ylabel("Mean absolute error (hours per point per day)")
    ax.set_title(f"Error vs distance to training data (low-confidence distance {thr} m); n = sites per repeat")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_dir_plot / "error_vs_distance.png", dpi=130)
    plt.close(fig)
    return {"low_confidence_m": thr, "reference_mae": ref, "reference_spearman": ref_rho, "pooled": pooled, "by_class": by_class,
            "candidate_share_by_bin": share, "n_candidates": int(len(cand_xy))}


# ---------------------------------------------------------------------------
# 2. Feed vs register
# ---------------------------------------------------------------------------
def feed_vs_register(site_feats, sites):
    reg = F.load_register()
    print(f"Computing location features for {len(reg)} register stations (about 20 s)")
    ctx = F.load_context()
    rf = F.location_features(reg["lat"].to_numpy(), reg["lon"].to_numpy(), ctx)
    rf["dc_share"] = reg["is_dc"].astype(float).to_numpy()
    rf["points_per_station"] = reg["points"].to_numpy()
    sf = site_feats.copy()
    sf["dc_share"] = sites["is_dc"].astype(float).to_numpy()
    sf["points_per_station"] = (sites["points"] / sites["n_stations"].clip(lower=1)).to_numpy()
    rows = {}
    for c in P.COMPARE_FEATURES + ["dc_share", "points_per_station"]:
        a, b = sf[c].to_numpy(float), rf[c].to_numpy(float)
        smd = standardized_mean_difference(a, b)
        rows[c] = {"feed_mean": float(np.nanmean(a)), "feed_median": float(np.nanmedian(a)),
                   "register_mean": float(np.nanmean(b)), "register_median": float(np.nanmedian(b)),
                   "smd": smd, "flag": bool(abs(smd) > SMD_FLAG) if math.isfinite(smd) else False}
    return {"rows": rows, "n_feed": int(len(sf)), "n_register": int(len(rf))}


# ---------------------------------------------------------------------------
# 3. Competition partial dependence
# ---------------------------------------------------------------------------
def partial_dependence(model, X, feature, grid):
    """Mean prediction with `feature` set to each grid value for all rows of X."""
    out = []
    for g in grid:
        Z = X.copy()
        Z[feature] = g
        out.append(float(model.predict(Z).mean()))
    return np.array(out)


def constraint_pair():
    """Main variant and the variant that differs from it only by the missing monotone constraint (params.VARIANTS)."""
    main = P.VARIANTS[P.MAIN_VARIANT]
    other = [v for v, s in P.VARIANTS.items() if not s["monotone"] and s["parts"] == main["parts"]]
    if not main["monotone"] or not other:
        raise ValueError("params.VARIANTS needs a monotone main variant and an unconstrained variant with the same "
                         "parts for the competition check")
    return {"monotone": P.MAIN_VARIANT, "unconstrained": other[0]}


def competition_check(sites, X, dir_, plot_dir):
    models = {role: joblib.load(F._require(dir_ / f"model_{v}.joblib")) for role, v in constraint_pair().items()}
    curves, rises = {}, {}
    for cls in ("AC", "DC"):
        idx = np.flatnonzero((sites["cls"] == cls).to_numpy())
        if len(idx) > P.PD_SAMPLE:
            idx = np.random.default_rng(P.SEED).choice(idx, P.PD_SAMPLE, replace=False)
        Xs = X.iloc[idx].reset_index(drop=True)
        for feat in P.PD_FEATURES:
            vals = X.loc[(sites["cls"] == cls).to_numpy(), feat].to_numpy(float)
            grid = np.nanquantile(vals, np.linspace(*PD_GRID_Q, PD_GRID_POINTS))
            for v, m in models.items():
                curves[(feat, cls, v)] = (grid, partial_dependence(m, Xs, feat, grid))
    for feat in P.PD_FEATURES:
        rises[feat] = {cls: {v: rises_with_competition(curves[(feat, cls, v)][1], F.COMPETITION_DIRECTION[feat])
                             for v in models} for cls in ("AC", "DC")}
    n = len(P.PD_FEATURES)
    fig, axes = plt.subplots(2, n, figsize=(3.2 * n, 6), squeeze=False)
    for i, cls in enumerate(("AC", "DC")):
        for j, feat in enumerate(P.PD_FEATURES):
            ax = axes[i][j]
            for v, style in (("monotone", "b-"), ("unconstrained", "r--")):
                g, c = curves[(feat, cls, v)]
                ax.plot(g, c * HOURS, style, label=v)
            ax.set_title(f"{feat} ({cls})", fontsize=9)
            if j == 0:
                ax.set_ylabel("hours per point per day")
            if i == 0 and j == 0:
                ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(plot_dir / "competition_pd.png", dpi=130)
    plt.close(fig)
    return {"rises": rises, "curves": {f"{f}|{c}|{v}": {"grid": g.tolist(), "pred": p.tolist()} for (f, c, v), (g, p) in curves.items()}}


# ---------------------------------------------------------------------------
# 4. Grouped permutation importance on the new-site test
# ---------------------------------------------------------------------------
def grouped_importance(sites, X, dir_, plot_dir):
    train, test = analyze.new_site_split(sites)
    tuning = json.loads(F._require(dir_ / "newsite_tuning.json").read_text(encoding="utf-8"))
    Xtr = X[train].assign(age_days=sites.loc[train, "age_days_pre"].to_numpy())
    Xte = X[test].assign(age_days=sites.loc[test, "age_days_post"].to_numpy()).reset_index(drop=True)
    ytr, yte = sites.loc[train, "occupancy_pre"].to_numpy(), sites.loc[test, "occupancy_post"].to_numpy()
    model = analyze.fit_variant(P.MAIN_VARIANT, tuning["best"][P.MAIN_VARIANT], Xtr, ytr, sites.loc[train, "days_pre"].to_numpy())
    base = model.predict(Xte)
    base_mae, base_rho = float(np.abs(base - yte).mean()), _spearman(base, yte)
    rng = np.random.default_rng(P.SEED)
    out = {}
    for name, cols in resolve_groups(list(Xte.columns)).items():
        d_mae, d_rho = [], []
        for _ in range(N_SHUFFLES):
            Z = Xte.copy()
            Z[cols] = Xte[cols].to_numpy()[rng.permutation(len(Xte))]
            p = model.predict(Z)
            d_mae.append(float(np.abs(p - yte).mean()) - base_mae)
            d_rho.append(base_rho - _spearman(p, yte))
        out[name] = {"mae_increase": float(np.mean(d_mae)), "spearman_drop": float(np.nanmean(d_rho)), "n_columns": len(cols)}
    order = sorted(out, key=lambda k: out[k]["mae_increase"])
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.barh(order, [out[k]["mae_increase"] * HOURS for k in order], color="#4c78a8")
    ax.set_xlabel("Increase in mean absolute error when shuffled (hours per point per day)")
    ax.set_title(f"Grouped permutation importance, new-site test ({int(test.sum())} test site parts)")
    fig.tight_layout()
    fig.savefig(plot_dir / "importance_newsite.png", dpi=130)
    plt.close(fig)
    return {"baseline_mae": base_mae, "baseline_spearman": base_rho, "n_train": int(train.sum()), "n_test": int(test.sum()),
            "groups": out}


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def write_report(path, ev, reg, comp, imp):
    L = ["# Model diagnostics", "",
         f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}. Errors are shown as mean absolute error "
         "(MAE) in occupancy share; multiply by 24 for hours per point per day.", ""]
    L += ["## 1. Error versus distance to the nearest training site", "",
          f"**Low-confidence distance: {ev['low_confidence_m']} m.** Rule: going up from the nearest bin, a bin counts as "
          f"reliable while it holds at least {P.MIN_BIN_SITES} sites per repeat and its error is at most "
          f"{P.RELIABLE_MAE_FACTOR} times the reference error ({_fmt(ev['reference_mae'])}, all sites closer than "
          f"{LOW_CONFIDENCE_FLOOR_M} m) and its Spearman correlation is at least {P.RELIABLE_SPEARMAN_FACTOR} times the "
          f"reference correlation ({_fmt(ev['reference_spearman'])}); the distance is the upper edge of the last reliable bin before the first "
          f"unreliable one, never below {LOW_CONFIDENCE_FLOOR_M} m.", ""]
    rows = []
    for i, p in enumerate(ev["pooled"]):
        ac, dc = ev["by_class"]["AC"][i], ev["by_class"]["DC"][i]
        rows.append([_label(p["lo"], p["hi"]), f"{p['sites_per_repeat']:.0f}", _fmt(p["mae"]), _fmt(p["spearman"], 2),
                     f"{ac['sites_per_repeat']:.0f}", _fmt(ac["mae"]), _fmt(ac["spearman"], 2),
                     f"{dc['sites_per_repeat']:.0f}", _fmt(dc["mae"]), _fmt(dc["spearman"], 2),
                     f"{ev['candidate_share_by_bin'][i] * 100:.1f} %"])
    L += [_md_table(["Distance (m)", "Sites", "MAE", "Spearman", "AC sites", "AC MAE", "AC Spearman", "DC sites", "DC MAE",
                     "DC Spearman", "Candidates"], rows), "",
          "Sites = mean sites per repeat; Candidates = share of candidate locations whose nearest site (all sites) lies in the bin.", ""]
    far = sum(s for s, p in zip(ev["candidate_share_by_bin"], ev["pooled"]) if p["lo"] >= ev["low_confidence_m"])
    L += [f"{far * 100:.1f} % of the {ev['n_candidates']} candidates are at least {ev['low_confidence_m']} m from every site "
          "and would be flagged low confidence by this distance rule.", "", "![Error vs distance](error_vs_distance.png)", ""]

    L += ["## 2. Feed versus register (coverage bias)", ""]
    if reg is None:
        L += ["Skipped (--skip-register).", ""]
    else:
        L += [f"The occupancy feed covers {reg['n_feed']} site parts; the register lists {reg['n_register']} stations. "
              "The feed sites are themselves part of the register, so the comparison understates the true difference "
              "to the stations outside the feed. SMD = standardized mean difference (difference of means divided by the "
              f"pooled standard deviation); values above {SMD_FLAG} in absolute size are flagged.", ""]
        rows = [[k, _fmt(v["feed_mean"], 2), _fmt(v["feed_median"], 2), _fmt(v["register_mean"], 2),
                 _fmt(v["register_median"], 2), _fmt(v["smd"], 2), "yes" if v["flag"] else ""] for k, v in reg["rows"].items()]
        L += [_md_table(["Feature", "Feed mean", "Feed median", "Register mean", "Register median", "SMD", "Flag"], rows), ""]
        top = sorted((k for k, v in reg["rows"].items() if math.isfinite(v["smd"])), key=lambda k: -abs(reg["rows"][k]["smd"]))[:3]
        n_flag = sum(v["flag"] for v in reg["rows"].values())
        L += [f"{n_flag} of {len(reg['rows'])} features are flagged. Largest differences: "
              + "; ".join(f"{k} (SMD {reg['rows'][k]['smd']:+.2f}, feed {'higher' if reg['rows'][k]['smd'] > 0 else 'lower'})" for k in top) + ".", ""]

    L += ["## 3. Competition check (partial dependence)", ""]
    L += ["For each feature the average prediction is computed with that feature set to a grid between the 5th and 95th "
          "percentile of the class. For the counts and power features more competition should never raise the "
          "prediction; for the distance features more distance should never lower it. A violation is a step larger than "
          f"{PD_TOLERANCE} occupancy share.", ""]
    rows = []
    for feat, d in comp["rises"].items():
        rows.append([feat, "more competition -> lower" if F.COMPETITION_DIRECTION[feat] < 0 else "more distance -> higher"]
                    + ["yes" if d[c]["unconstrained"] else "no" for c in ("AC", "DC")]
                    + ["yes" if d[c]["monotone"] else "no" for c in ("AC", "DC")])
    L += [_md_table(["Feature", "Expected", "Unconstrained violates (AC)", "Unconstrained violates (DC)",
                     "Monotone violates (AC)", "Monotone violates (DC)"], rows), ""]
    viol = [f"{f} ({c})" for f, d in comp["rises"].items() for c in ("AC", "DC") if d[c]["unconstrained"]]
    L += [("The unconstrained model moves against the expected direction for: " + ", ".join(viol) + ". Here the monotone model "
           "removes a pattern the data alone would produce.") if viol else
          "The unconstrained model never moves against the expected direction, so the monotone constraint costs nothing here.", "",
          "![Competition partial dependence](competition_pd.png)", ""]

    L += ["## 4. Grouped permutation importance (new-site test)", ""]
    if imp is None:
        L += ["Not computed: --skip-importance, or the new-site test it uses has not been run.", ""]
    else:
        L += [f"The new-site model ({imp['n_train']} training and {imp['n_test']} test site parts) is scored once; "
              f"all columns of a group are shuffled together over the test sites ({N_SHUFFLES} shuffles, mean). "
              f"Baseline: MAE {_fmt(imp['baseline_mae'])}, Spearman {_fmt(imp['baseline_spearman'], 2)}.", ""]
        g = imp["groups"]
        order = sorted(g, key=lambda k: -g[k]["mae_increase"])
        L += [_md_table(["Group", "Columns", "MAE increase", "Hours per point per day", "Spearman drop"],
                        [[k, g[k]["n_columns"], _fmt(g[k]["mae_increase"], 4), _fmt(g[k]["mae_increase"] * HOURS, 2),
                          _fmt(g[k]["spearman_drop"], 3)] for k in order]), "",
              "Most important groups: " + ", ".join(order[:3]) + ".", "", "![Importance](importance_newsite.png)", ""]
    path.write_text("\n".join(L), encoding="utf-8")


# ---------------------------------------------------------------------------
# Erlang calibration (optimizer_v1 §4)
# ---------------------------------------------------------------------------
def erlang_calibration(sites, profile, ks=P.CALIBRATION_K):
    """Per class and k: measured s_k / s_full of large sites against Erlang S_k(D) / D with D = s_full.

    Large sites are rarely full, so their served hours stand in for the arriving demand D. Relative error = Erlang /
    measured - 1 (negative: Erlang serves less than the virtual k-point station).
    """
    out = {}
    for cls in ("AC", "DC"):
        g = sites[(sites["cls"] == cls) & (sites["s_full"] > 0)]
        if g.empty:
            out[cls] = None
            continue
        D = g["s_full"].to_numpy()
        S = O.served_curves(D, np.ones(1), O.hour_slots(profile, cls), max(ks))[:, 0, :]
        rows = {}
        for k in ks:
            measured = g[f"s_{k}"].to_numpy() / D
            erlang = S[:, k] / D
            rel = erlang / measured - 1
            rows[k] = {"sites": int(len(g)), "measured_median": float(np.median(measured)), "erlang_median": float(np.median(erlang)),
                       "rel_error_median": float(np.median(rel)), "rel_error_mean": float(np.mean(rel)),
                       "share_within_10pct": float(np.mean(np.abs(rel) <= 0.10))}
        out[cls] = rows
    return out


def write_calibration(path, cal, n_sites):
    lines = ["# Erlang calibration", "",
             f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} by `python src/validate.py` (optimizer_v1 §4). "
             f"{n_sites} large existing sites (median of at least {P.CALIBRATION_MIN_POINTS} live points, at least "
             f"{P.MIN_VALID_DAYS} valid days; `{P.VIRTUAL_SITES_OUT.name}` from `src/extract_profile.py`).", "",
             "For each site, the measured share of its served point-hours that a virtual k-point station would have "
             "served (at most k points busy at any moment) is compared with the Erlang loss model run with the class's "
             "hourly profile and the site's served hours as arriving demand. Relative error = Erlang / measured − 1.", "",
             "**How to read it:** the virtual curve counts a driver who would have been turned away once a point frees "
             "up, so it overstates what a real k-point station serves: by a few percent at light demand and up to about "
             "a fifth at heavy demand (optimizer_v1 §4). Erlang somewhat below the measured curve is therefore expected. "
             "Erlang clearly *above* it would mean the profile is too flat and sizes too small. Report only: any change "
             "to the profile is a team decision.", ""]
    for cls, rows in cal.items():
        lines += [f"## {cls}", ""]
        if rows is None:
            lines += ["No large sites of this class.", ""]
            continue
        lines += ["| k points | Sites | Measured share served (median) | Erlang share served (median) | Relative error (median) | Relative error (mean) | Within ±10 % |",
                  "|---|---|---|---|---|---|---|"]
        for k, r in rows.items():
            lines.append(f"| {k} | {r['sites']:,} | {r['measured_median']:.1%} | {r['erlang_median']:.1%} | "
                         f"{r['rel_error_median']:+.1%} | {r['rel_error_mean']:+.1%} | {r['share_within_10pct']:.0%} |")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", default=str(P.MODEL_DIR), help="model directory (default data/processed/model)")
    parser.add_argument("--skip-register", action="store_true", help="skip the feed vs register comparison (about 20 s)")
    parser.add_argument("--skip-importance", action="store_true", help="skip the permutation importance (refits a model)")
    args = parser.parse_args()
    dir_ = Path(args.dir)
    res_dir = P.RESULTS_DIR / "quick" if dir_.name == "quick" else P.RESULTS_DIR
    res_dir.mkdir(parents=True, exist_ok=True)

    cv_path = dir_ / "cv_predictions.parquet"
    if not cv_path.exists():
        raise FileNotFoundError(f"{cv_path} is missing. Run python src/analyze.py first.")
    sites, X = analyze.load_training()
    cand = pd.read_parquet(F._require(P.MODEL_DIR / "candidates.parquet"))
    cv = pd.read_parquet(cv_path)

    print("1/4 Error vs distance")
    ev = error_vs_distance(sites, F._xy(cand["lat"], cand["lon"]), cv, res_dir)
    print(f"Low-confidence distance: {ev['low_confidence_m']} m")
    reg = None
    if not args.skip_register:
        print("2/4 Feed vs register")
        reg = feed_vs_register(X, sites)
    print("3/4 Competition partial dependence")
    comp = competition_check(sites, X, dir_, res_dir)
    imp = None
    if not (dir_ / "newsite_tuning.json").exists():
        print("4/4 Permutation importance skipped: it uses the new-site test, which has not been run")
    elif not args.skip_importance:
        print("4/4 Permutation importance")
        imp = grouped_importance(sites, X, dir_, res_dir)

    print("5/5 Erlang calibration")
    virtual = pd.read_parquet(F._require(P.VIRTUAL_SITES_OUT))
    cal = erlang_calibration(virtual, XP.load_profile())
    write_calibration(res_dir / "erlang_calibration.md", cal, len(virtual))

    write_report(res_dir / "validation.md", ev, reg, comp, imp)
    out = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
           "low_confidence_m": ev["low_confidence_m"], "reference_mae": ev["reference_mae"], "reference_spearman": ev["reference_spearman"],
           "distance_bins": [{"label": _label(p["lo"], p["hi"]), **p} for p in ev["pooled"]],
           "distance_bins_by_class": ev["by_class"],
           "candidate_share_by_bin": ev["candidate_share_by_bin"],
           "smd": None if reg is None else {k: v["smd"] for k, v in reg["rows"].items()},
           "competition_rises_unconstrained": {f: {c: d[c]["unconstrained"] for c in ("AC", "DC")} for f, d in comp["rises"].items()},
           "importance": None if imp is None else imp["groups"],
           "erlang_calibration": {c: None if r is None else {str(k): v for k, v in r.items()} for c, r in cal.items()}}
    (dir_ / "validation.json").write_text(json.dumps(clean(out), indent=1), encoding="utf-8")
    print(f"Saved {res_dir / 'validation.md'}, plots, and {dir_ / 'validation.json'}")


if __name__ == "__main__":
    main()
