"""Compare the model with baselines and write metrics per power class (v1 §8).

Usage: python src/evaluate.py                                  ->  docs/results/{metrics.json, metrics.md, decile_*.png}
       python src/evaluate.py --dir data/processed/model/quick  ->  docs/results/quick/...

Reads sites.parquet and site_features.parquet from P.MODEL_DIR, and cv_predictions.parquet and newsite.parquet from
--dir (default P.MODEL_DIR); run python src/analyze.py first. Always overwrites its outputs.

Models: every variant in P.VARIANTS, plus three baselines: random scores, supply gap (no training), and the mean
occupancy of the nearest training sites of the same class (k nearest neighbours).
Metrics per class: Spearman rank correlation, area under the curve for the top 20 % of observed occupancy,
precision and lift at k, mean absolute error and root mean squared error (magnitude models only).
Cross-validation: metrics per repeat on the pooled out-of-fold predictions, then mean and standard deviation.
Rule E: if the main variant does not beat the neighbour baseline on Spearman or area under the curve, a warning
is printed and written into the report.
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import spearmanr  # noqa: E402
from sklearn.metrics import roc_auc_score  # noqa: E402
from sklearn.neighbors import KDTree  # noqa: E402

import extract_profile as XP  # noqa: E402
import optimize as O  # noqa: E402
import params as P  # noqa: E402

# ---------------------------------------------------------------------------
# Constants not in params.py
# ---------------------------------------------------------------------------
CLASSES = ["AC", "DC"]
BASELINES = ["random", "supply_gap", "knn"]
MAGNITUDE_MODELS_EXTRA = {"knn"}  # baselines that predict a magnitude (MAE and RMSE apply)
DECILES = 10
# ---------------------------------------------------------------------------

METRICS = ["spearman", "auc_top20", "precision@50", "lift@50", "precision@100", "lift@100", "mae", "rmse"]
HEADERS = ["Spearman", "AUC top 20 %", "precision@50", "lift@50", "precision@100", "lift@100", "MAE", "RMSE"]


# ---------------------------------------------------------------------------
# Pure metric functions
# ---------------------------------------------------------------------------
def top_labels(observed, share=P.TOP_SHARE):
    """1 for exactly ceil(share * n) sites with the highest observed value (ties broken by order), else 0."""
    observed = np.asarray(observed, dtype=float)
    n_top = math.ceil(share * len(observed) - 1e-9)
    ranks = pd.Series(observed).rank(method="first", ascending=False).to_numpy()
    return (ranks <= n_top).astype(int)


def precision_lift_at_k(score, observed, k, share=P.TOP_SHARE):
    """(precision, lift) of the k highest-scored sites; (None, None) if k > n / 2."""
    score, observed = np.asarray(score, dtype=float), np.asarray(observed, dtype=float)
    if k > len(score) / 2:
        return None, None
    order = pd.Series(score).rank(method="first", ascending=False).to_numpy().argsort()[:k]  # indices of the k best
    labels = top_labels(observed, share)
    mean_all = observed.mean()
    lift = observed[order].mean() / mean_all if mean_all > 0 else None
    return float(labels[order].mean()), None if lift is None else float(lift)


def class_metrics(score, observed, magnitude):
    """All metrics of one model on one class. `magnitude` = score is an occupancy prediction (MAE, RMSE apply)."""
    score, observed = np.asarray(score, dtype=float), np.asarray(observed, dtype=float)
    out = dict.fromkeys(METRICS)
    if len(score) < 2:
        return out
    labels = top_labels(observed)
    rho = spearmanr(score, observed).statistic
    out["spearman"] = None if np.isnan(rho) else float(rho)
    out["auc_top20"] = float(roc_auc_score(labels, score)) if 0 < labels.sum() < len(labels) else None
    for k in P.TOP_K:
        out[f"precision@{k}"], out[f"lift@{k}"] = precision_lift_at_k(score, observed, k)
    if magnitude:
        out["mae"] = float(np.abs(score - observed).mean())
        out["rmse"] = float(np.sqrt(((score - observed) ** 2).mean()))
    return out


def knn_scores(train_xy, train_y, test_xy, k=P.KNN_K):
    """Mean observed value of the k nearest training points (Euclidean) for each test point."""
    train_xy, test_xy = np.asarray(train_xy, dtype=float), np.asarray(test_xy, dtype=float)
    train_y = np.asarray(train_y, dtype=float)
    if len(train_xy) == 0:
        raise ValueError("kNN baseline needs at least one training site")
    kk = min(k, len(train_xy))
    _, idx = KDTree(train_xy).query(test_xy, k=kk)
    return train_y[idx.reshape(len(test_xy), kk)].mean(axis=1)


def knn_by_class(train, test, k=P.KNN_K, ycol="y"):
    """kNN scores for each test row from training rows of the SAME class. Frames need cls, x, ycol (northing); train needs target."""
    out = np.full(len(test), np.nan)
    for cls in CLASSES:
        tr, te = train[train["cls"] == cls], (test["cls"] == cls).to_numpy()
        if te.any():
            out[te] = knn_scores(tr[["x", ycol]], tr["target"], test.loc[te, ["x", ycol]], k)
    return out


def summarize(per_repeat):
    """list of metric dicts (one per repeat) -> {metric: {"mean", "sd"}}; None where undefined."""
    out = {}
    for m in METRICS:
        vals = np.array([d[m] for d in per_repeat if d[m] is not None], dtype=float)
        if len(vals) == 0:
            out[m] = {"mean": None, "sd": None}
        else:
            out[m] = {"mean": float(vals.mean()), "sd": float(vals.std(ddof=1)) if len(vals) > 1 else None}
    return out


def rule_e(table, label):
    """Flags for classes where the main variant does not beat knn on Spearman or AUC. table: {cls: {model: {metric: value}}}."""
    flags = []
    for cls, models in table.items():
        main, knn = models.get(P.MAIN_VARIANT), models.get("knn")
        if main is None or knn is None:
            continue
        for metric, name in [("spearman", "Spearman"), ("auc_top20", "AUC top 20 %")]:
            a, b = main[metric], knn[metric]
            if a is None or b is None or not a > b:
                flags.append(f"{label}, {cls}: main variant '{P.MAIN_VARIANT}' {name} "
                             f"({_fmt(a)}) is not higher than the nearest-neighbour baseline ({_fmt(b)}).")
    return flags


def _fmt(v):
    return "n/a" if v is None else f"{v:.3f}"


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
def load_inputs(model_dir):
    """sites (with baseline_supply_gap), cv predictions, new-site table (None before the final test). Fails with an actionable message."""
    need = [P.MODEL_DIR / "sites.parquet", P.MODEL_DIR / "site_features.parquet",
            model_dir / "cv_predictions.parquet"]
    missing = [str(p) for p in need if not p.exists()]
    if missing:
        raise FileNotFoundError(f"Missing: {', '.join(missing)}. Run python src/prepare.py and python src/analyze.py first.")
    sites = pd.read_parquet(need[0], columns=["site_id", "cls", "x", "y", "occupancy"])
    gap = pd.read_parquet(need[1], columns=["site_id", "baseline_supply_gap"])
    sites = sites.merge(gap, on="site_id", how="left")
    newsite = model_dir / "newsite.parquet"  # exists only after python src/analyze.py --final-test
    cv, new = pd.read_parquet(need[2]), pd.read_parquet(newsite) if newsite.exists() else None
    unknown = set(cv["site_id"]) - set(sites["site_id"])
    if unknown:
        raise ValueError(f"{len(unknown)} site ids in cv_predictions.parquet are not in sites.parquet; rerun analyze.py")
    variants = [v for v in P.VARIANTS if v in set(cv["variant"])]
    if P.MAIN_VARIANT not in variants:
        raise ValueError(f"Main variant '{P.MAIN_VARIANT}' missing in cv_predictions.parquet; rerun analyze.py")
    return sites, cv, new, variants


# ---------------------------------------------------------------------------
# The two tests
# ---------------------------------------------------------------------------
def cv_repeat_frame(sites, cv, repeat, variants):
    """One row per site for one repeat: cls, x, y, observed, fold, supply gap, one column per variant."""
    part = cv[cv["repeat"] == repeat]
    base = part[part["variant"] == variants[0]][["site_id", "fold"]]
    frame = base.merge(sites, on="site_id", how="left")
    for v in variants:
        p = part[part["variant"] == v].set_index("site_id")["pred"]
        frame[v] = frame["site_id"].map(p)
    frame["observed"] = frame["occupancy"]
    return frame.reset_index(drop=True)


def cv_knn(frame):
    """Out-of-fold kNN score: training sites = same repeat, other folds, same class."""
    out = np.full(len(frame), np.nan)
    for fold in frame["fold"].unique():
        te = (frame["fold"] == fold).to_numpy()
        tr = frame[~te].assign(target=lambda d: d["observed"])
        out[te] = knn_by_class(tr, frame[te])
    return out


def evaluate_cv(sites, cv, variants):
    """Returns (summary {cls: {model: {metric: {mean, sd}}}}, repeat-0 frame, counts)."""
    repeats = sorted(cv["repeat"].unique())
    per = {c: {m: [] for m in variants + BASELINES} for c in CLASSES}
    first, counts = None, {}
    for r in repeats:
        f = cv_repeat_frame(sites, cv, r, variants)
        f["random"] = np.random.default_rng(P.SEED + int(r)).random(len(f))
        f["supply_gap"] = f["baseline_supply_gap"]
        f["knn"] = cv_knn(f)
        if first is None:
            first = f
        for c in CLASSES:
            g = f[f["cls"] == c]
            counts[c] = int(len(g))
            for m in variants + BASELINES:
                magnitude = m in variants or m in MAGNITUDE_MODELS_EXTRA
                per[c][m].append(class_metrics(g[m].to_numpy(), g["observed"].to_numpy(), magnitude))
    summary = {c: {m: summarize(per[c][m]) for m in per[c]} for c in CLASSES}
    return summary, first, counts, len(repeats)


def evaluate_newsite(sites, new, variants):
    """Returns (table {cls: {model: {metric: value}}}, test frame, counts)."""
    meta = sites.drop_duplicates("site_id").set_index("site_id")[["cls", "x", "y", "baseline_supply_gap"]]
    new = new.join(meta.rename(columns={"y": "y_coord"}), on="site_id")  # "y" is already the observed occupancy
    new["target"] = new["y"]
    train = new[new["part"] == "train"]
    test = new[new["part"] == "test"].reset_index(drop=True)
    if test.empty or train.empty:
        raise ValueError("newsite.parquet has no train or no test rows; rerun analyze.py")
    test["random"] = np.random.default_rng(P.SEED).random(len(test))
    test["supply_gap"] = test["baseline_supply_gap"]
    test["knn"] = knn_by_class(train, test, ycol="y_coord")
    for v in variants:
        test[v] = test[f"pred_{v}"]
    table, counts = {}, {}
    for c in CLASSES:
        g = test[test["cls"] == c]
        counts[c] = {"train": int((train["cls"] == c).sum()), "test": int(len(g))}
        table[c] = {m: class_metrics(g[m].to_numpy(), g["y"].to_numpy(), m in variants or m in MAGNITUDE_MODELS_EXTRA)
                    for m in variants + BASELINES}
    return table, test, counts


def newsite_ranges(test, draws=P.BOOTSTRAP_DRAWS):
    """Main scores of the new-site test with 95 % ranges: 2 km blocks of test sites are drawn again with replacement.

    Returns {cls: {ranking: {metric: (value, low, high)}}}; "gain" = rank correlation of the model minus that of the ranking."""
    names = {P.MAIN_VARIANT: P.MAIN_VARIANT, "as in the app": "pred_app", "random_forest": "random_forest",
             "nearest neighbours": "knn", "supply gap": "supply_gap"}
    names = {n: c for n, c in names.items() if c in test}
    rng, out = np.random.default_rng(P.SEED), {}
    for cls in CLASSES:
        g = test[test["cls"] == cls].reset_index(drop=True)
        rows = list(g.groupby([g["x"] // P.BLOCK_M, g["y_coord"] // P.BLOCK_M]).indices.values())

        def score(i):
            y = g["y"].to_numpy()[i]
            rho = {n: spearmanr(g[c].to_numpy()[i], y).statistic for n, c in names.items()}
            return {n: {"spearman": rho[n], "auc_top20": roc_auc_score(top_labels(y), g[c].to_numpy()[i]),
                        "gain": rho[P.MAIN_VARIANT] - rho[n]} for n, c in names.items()}

        full = score(np.arange(len(g)))
        runs = [score(np.concatenate([rows[j] for j in rng.integers(len(rows), size=len(rows))])) for _ in range(draws)]
        out[cls] = {n: {m: (float(full[n][m]), *(float(q) for q in np.percentile([r[n][m] for r in runs], [2.5, 97.5])))
                        for m in full[n]} for n in names}
    return out


# ---------------------------------------------------------------------------
# Outputs
# ---------------------------------------------------------------------------
def decile_plot(pred, observed, title, path):
    """Mean predicted vs mean observed per prediction decile, in hours per point per day."""
    pred, observed = np.asarray(pred, dtype=float), np.asarray(observed, dtype=float)
    if len(pred) < DECILES:
        print(f"Skipped {path.name}: fewer than {DECILES} sites")
        return
    bins = pd.qcut(pd.Series(pred).rank(method="first"), DECILES, labels=False)
    mp = pd.Series(pred).groupby(bins).mean().to_numpy() * 24
    mo = pd.Series(observed).groupby(bins).mean().to_numpy() * 24
    hi = max(mp.max(), mo.max()) * 1.05
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.plot([0, hi], [0, hi], color="grey", linestyle="--", label="perfect (45 degree line)")
    ax.plot(mp, mo, marker="o", color="tab:blue", label="prediction deciles")
    ax.set_xlabel("Mean predicted occupancy (hours per point per day)")
    ax.set_ylabel("Mean observed occupancy (hours per point per day)")
    ax.set_title(title)
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def _cell(v, sd=None, with_sd=False):
    if v is None:
        return "n/a"
    if with_sd:
        return f"{v:.3f} ± {sd:.3f}" if sd is not None else f"{v:.3f} ± 0.000"
    return f"{v:.3f}"


def _table_md(models, order, cv):
    lines = ["| Model | " + " | ".join(HEADERS) + " |", "|---|" + "---|" * len(HEADERS)]
    for m in order:
        cells = []
        for metric in METRICS:
            d = models[m][metric]
            cells.append(_cell(d["mean"], d["sd"], True) if cv else _cell(d))
        lines.append(f"| {m} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def variant_paragraph(cv_summary, ns_table, variants):
    """Sentences comparing main vs unconstrained vs weighted on Spearman and AUC, generated from the numbers."""
    others = [v for v in variants if v != P.MAIN_VARIANT]
    parts = []
    tests = [("Cross-validation", lambda c, v, m: cv_summary[c][v][m]["mean"])]
    if ns_table:
        tests.append(("New-site test", lambda c, v, m: ns_table[c][v][m]))
    for label, get in tests:
        for c in CLASSES:
            for o in others:
                bits = []
                for m, name in [("spearman", "Spearman correlation"), ("auc_top20", "area under the curve")]:
                    a, b = get(c, P.MAIN_VARIANT, m), get(c, o, m)
                    if a is None or b is None:
                        bits.append(f"{name} not available")
                    else:
                        side = "higher" if a > b else "lower" if a < b else "equal"
                        bits.append(f"{name} {side} by {abs(a - b):.3f}")
                parts.append(f"{label}, {c}: main variant '{P.MAIN_VARIANT}' versus '{o}': " + ", ".join(bits) + ".")
    return " ".join(parts)


def write_report(out_dir, model_dir, cv_summary, ns_table, counts, flags, variants, n_repeats, ranges):
    order = variants + BASELINES
    md = ["# Model evaluation", "",
          f"Compares the model variants with three baselines (random scores, supply gap, mean of the "
          f"{P.KNN_K} nearest training sites of the same class), separately for alternating current (AC) and "
          f"direct current (DC) sites. Model directory: `{model_dir}`. Top share = {P.TOP_SHARE:.0%} of observed "
          "occupancy; precision and lift at k use the k highest-scored sites; MAE and RMSE only for models that "
          "predict magnitudes.", ""]
    md += ["## Spatial block cross-validation", "",
           f"Mean ± standard deviation over {n_repeats} repeat(s); each repeat pools all out-of-fold predictions.", ""]
    for c in CLASSES:
        md += [f"### {c} (n = {counts['cv'][c]})", "", _table_md(cv_summary[c], order, True), ""]
    md += ["## New-site + later-months test", ""]
    if not ns_table:
        md += ["Not run yet (`python src/analyze.py --final-test`, once, for the final model).", ""]
    if ranges:
        md += ["Main results with 95 % ranges (2 km blocks of test sites drawn again with replacement, "
               f"{P.BOOTSTRAP_DRAWS:,} times). \"As in the app\" = the same model with the operator unknown and the age fixed, as "
               "the app scores candidates. Lead = rank correlation of the main variant minus that of the row.", "",
               "| Class | Ranking | Rank correlation (Spearman) | Area under curve, top 20 % | Lead of the main variant |", "|---|---|---|---|---|"]
        for c in CLASSES:
            for name, r in ranges[c].items():
                cells = [f"{r[m][0]:.3f} ({r[m][1]:.3f} to {r[m][2]:.3f})" for m in ("spearman", "auc_top20", "gain")]
                md.append(f"| {c} | {name} | {cells[0]} | {cells[1]} | {'–' if name == P.MAIN_VARIANT else cells[2]} |")
        md.append("")
    for c in CLASSES if ns_table else []:
        n = counts["newsite"][c]
        md += [f"### {c} (training sites = {n['train']}, test sites = {n['test']})", "",
               _table_md(ns_table[c], order, False), ""]
    md += ["## Flags", ""]
    md += [f"- {f}" for f in flags] if flags else ["No flags: the main variant beats the nearest-neighbour baseline "
                                                     "on Spearman correlation and area under the curve in every test and class."]
    md += ["", "## Variant comparison", "", variant_paragraph(cv_summary, ns_table, [v for v in variants]), ""]
    (out_dir / "metrics.md").write_text("\n".join(md), encoding="utf-8")


# ---------------------------------------------------------------------------
# Backtest of the pick rule (optimizer_v1 §8)
# ---------------------------------------------------------------------------
def spaced_picks(order, xy, spacing, k):
    """First k indices of order that keep at least spacing metres to every earlier pick."""
    picks = []
    for i in order:
        if all(math.hypot(*(xy[i] - xy[j])) >= spacing for j in picks):
            picks.append(int(i))
            if len(picks) == k:
                break
    return picks


def lifetime_profit(occ, cls, profile):
    """Lifetime profit and investment at the best size, default costs and growth (the optimizer's sizing)."""
    slots = O.hour_slots(profile, cls)
    D, _ = O.offered_demand(np.nan_to_num(np.asarray(occ, float)), slots)
    cands = [{"id": i, "lat": 0.0, "lon": 0.0, "demand": float(d)} for i, d in enumerate(D)]
    prep = O.prepare_sites(cands, {"cost": O.cost_settings(cls), "slots": slots, "growth": O.default_growth(),
                                   "maxPoints": P.MAX_POINTS[cls]})
    return prep["npv"], prep["investment"]


def backtest(test, profile, draws=P.BACKTEST_DRAWS, share=P.TOP_SHARE):
    """Per class: pick the new-site test sites by each ranking (with the class's spacing) until share of them are
    picked; observed mean occupancy and observed lifetime profit of each pick set.

    Rankings: the model and nearest neighbours by lifetime profit / investment of their predicted occupancy (the
    optimizer's rule, no budget), the supply gap by its score, random as the mean of draws orders.
    """
    out = {}
    rng = np.random.default_rng(P.SEED)
    for cls in CLASSES:
        g = test[test["cls"] == cls].reset_index(drop=True)
        if g.empty:
            continue
        k = max(1, math.ceil(share * len(g)))
        xy = g[["x", "y_coord"]].to_numpy(float)
        spacing = P.SPACING_M[cls]
        observed_npv, _ = lifetime_profit(g["y"], cls, profile)

        def outcome(picks):
            return {"picks": len(picks), "mean_occupancy": float(g["y"].iloc[picks].mean()),
                    "mean_lifetime_profit": float(observed_npv[picks].mean()),
                    "share_profitable": float((observed_npv[picks] > 0).mean())}

        rows = {}
        for name, col in (("model (pick rule)", P.MAIN_VARIANT), ("model as in the app", "pred_app"), ("nearest neighbours", "knn")):
            if col not in g:
                continue
            npv, inv = lifetime_profit(g[col], cls, profile)
            order = np.lexsort((np.arange(len(g)), -(npv / inv)))
            rows[name] = outcome(spaced_picks(order, xy, spacing, k))
        gap = g["supply_gap"].fillna(-np.inf).to_numpy()
        rows["supply gap"] = outcome(spaced_picks(np.lexsort((np.arange(len(g)), -gap)), xy, spacing, k))
        runs = [outcome(spaced_picks(rng.permutation(len(g)), xy, spacing, k)) for _ in range(draws)]
        rows[f"random (mean of {draws})"] = {key: float(np.mean([r[key] for r in runs])) for key in runs[0]}
        rows["all test sites"] = outcome(list(range(len(g))))
        out[cls] = {"test_sites": int(len(g)), "k": int(k), "spacing_m": spacing, "rows": rows}
    return out


def write_backtest(path, bt):
    lines = ["# Backtest of the pick rule", "",
             f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} by `python src/evaluate.py` (optimizer_v1 §8). "
             "Sites of the new-site test (opened late, never seen by the model) are picked by each ranking until "
             f"{P.TOP_SHARE:.0%} of the class's test sites are picked, keeping the class's spacing between picks. The model "
             "and nearest neighbours rank by lifetime profit ÷ investment of their predicted occupancy (the optimizer's "
             "rule with the default costs and growth, no budget); \"as in the app\" = operator unknown, fixed age; the supply gap ranks by its score; random is the mean "
             "of many random orders. Outcomes use what the picked sites really did: their observed occupancy, and the "
             "lifetime profit the same sizing gives for that observed occupancy.", "",
             "Limits: the test sites are places operators already chose, so the backtest checks the ranking among "
             "plausible sites, not the search over all parking lots; observed occupancy is served, not arriving, demand.", ""]
    for cls, r in bt.items():
        lines += [f"## {cls}", "", f"{r['test_sites']:,} test sites, {r['k']} picks, spacing {r['spacing_m']:,} m.", "",
                  "| Ranking | Picks | Observed mean occupancy | Observed lifetime profit per site | Share profitable |",
                  "|---|---|---|---|---|"]
        for name, o in r["rows"].items():
            lines.append(f"| {name} | {o['picks']:.0f} | {o['mean_occupancy']:.1%} ({o['mean_occupancy'] * 24:.1f} h) | "
                         f"€{o['mean_lifetime_profit']:,.0f} | {o['share_profitable']:.0%} |")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dir", type=Path, default=P.MODEL_DIR, help="model directory with cv_predictions and newsite")
    model_dir = ap.parse_args().dir
    is_quick = model_dir.resolve() != P.MODEL_DIR.resolve()
    out_dir = P.RESULTS_DIR / "quick" if is_quick else P.RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    sites, cv, new, variants = load_inputs(model_dir)
    cv_summary, frame0, cv_counts, n_repeats = evaluate_cv(sites, cv, variants)
    ns_table, test, ns_counts = evaluate_newsite(sites, new, variants) if new is not None else ({}, None, {})

    cv_main = {c: {m: {k: v["mean"] for k, v in d.items()} for m, d in cv_summary[c].items()} for c in CLASSES}
    flags = rule_e(cv_main, "Cross-validation") + rule_e(ns_table, "New-site test")
    for f in flags:
        print("WARNING: " + f)

    ranges = newsite_ranges(test) if test is not None else {}
    result = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"), "model_dir": str(model_dir),
              "cv": cv_summary, "newsite": ns_table, "newsite_ranges": ranges,
              "n": {"cv": cv_counts, "cv_repeats": n_repeats, "newsite": ns_counts}, "flags": flags}
    (out_dir / "metrics.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    write_report(out_dir, model_dir, cv_summary, ns_table, {"cv": cv_counts, "newsite": ns_counts}, flags,
                 variants, n_repeats, ranges)

    for c in CLASSES:
        g = frame0[frame0["cls"] == c]
        decile_plot(g[P.MAIN_VARIANT], g["observed"], f"Cross-validation, {c} (repeat 0)", out_dir / f"decile_cv_{c}.png")
        if test is not None:
            g = test[test["cls"] == c]
            decile_plot(g[P.MAIN_VARIANT], g["y"], f"New-site test, {c}", out_dir / f"decile_newsite_{c}.png")

    bt = {}
    if test is None:
        print("New-site test not run yet: no test table and no backtest (backtest.md, if present, is from an earlier model)")
    else:
        bt = backtest(test, XP.load_profile())
        write_backtest(out_dir / "backtest.md", bt)
        (out_dir / "backtest.json").write_text(json.dumps(bt, indent=1), encoding="utf-8")
    for c, r in bt.items():
        m, rnd = r["rows"]["model (pick rule)"], next(v for k, v in r["rows"].items() if k.startswith("random"))
        print(f"  backtest {c}: model picks {m['mean_occupancy']:.1%} occupancy vs random {rnd['mean_occupancy']:.1%}")

    print(f"Evaluation written to {out_dir} (variants: {', '.join(variants)}; {n_repeats} repeat(s))")
    for c in CLASSES:
        for label, tab in [("cv", cv_main[c])] + ([("newsite", ns_table[c])] if ns_table else []):
            print(f"  {c} {label:7s} " + "  ".join(
                f"{m}: rho={_fmt(tab[m]['spearman'])} auc={_fmt(tab[m]['auc_top20'])}" for m in [P.MAIN_VARIANT, "knn", "supply_gap"]))


if __name__ == "__main__":
    main()
