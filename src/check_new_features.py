"""Value check of the optional feature groups (params.EXTRA_FEATURE_GROUPS) before they enter the model.

Usage: python src/check_new_features.py     (needs data/processed/model/sites.parquet from python src/prepare.py and
                                             the new extract outputs; about 15 min)
Output: docs/results/new_features_check.md

1. Data quality of every new feature: missing share, typical values and range at the training sites and at a sample of
   populated 500 m cells (where the app scores), Spearman correlation with occupancy per class, and the existing
   feature it correlates with most (redundancy).
2. Value for the model: block cross-validation (2 km blocks, 5 repeats x 5 folds, same folds for every set) and the
   new-site test, base features versus base + each group and base + all groups. Main variant only (monotone
   competition, sqrt(valid days) weights). Hyperparameters are tuned once on the current model features and reused for
   every set, which favours the base set slightly: a group has to beat it despite that.
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import time

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import RandomForestRegressor

import analyze as A
import evaluate as E
import features as F
import params as P

OUT = P.RESULTS_DIR / "new_features_check.md"
GROUPS = list(F.EXTRA_GROUP_COLUMNS)
SETS = {"base": [], **{f"+ {g}": [g] for g in GROUPS}, "+ all": GROUPS}
CELL_SAMPLE = 10_000
METRICS = ["spearman", "auc_top20"]


def fit_predict(X_train, y, days, X_test, params):
    cst = F.monotonic_constraints(list(X_train.columns))
    model = RandomForestRegressor(n_estimators=P.N_TREES, monotonic_cst=cst, n_jobs=-1, random_state=P.SEED, **params)
    return model.fit(X_train, y, sample_weight=np.sqrt(days)).predict(X_test)


def per_class(sites, pred, observed):
    out = {}
    for c in ("AC", "DC"):
        m = (sites["cls"] == c).to_numpy()
        out[c] = E.class_metrics(pred[m], observed[m], magnitude=False)
    return out


def md_table(head, rows):
    lines = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    return "\n".join(lines + ["| " + " | ".join(map(str, r)) + " |" for r in rows])


def quality_table(sites, X, cells):
    base = F.feature_columns([])
    location_base = [c for c in base if c in cells.columns]
    rho_base = X[location_base].rank()
    rows = []
    for col in [c for g in GROUPS for c in F.EXTRA_GROUP_COLUMNS[g]]:
        s, c = X[col], cells[col]
        corr = rho_base.corrwith(s.rank()).abs()
        rho = {k: spearmanr(s[sites["cls"] == k], sites.loc[sites["cls"] == k, "occupancy"], nan_policy="omit").statistic
               for k in ("AC", "DC")}
        rows.append([col, f"{s.isna().mean():.1%}", f"{c.isna().mean():.1%}", f"{s.median():.2f}", f"{c.median():.2f}",
                     f"{s.quantile(0.01):.2f} – {s.quantile(0.99):.2f}", f"{rho['AC']:.3f}", f"{rho['DC']:.3f}",
                     f"{corr.idxmax()} ({corr.max():.2f})"])
    return rows


def cross_validation(sites, X, params):
    y, days, blocks = sites["occupancy"].to_numpy(), sites["days"].to_numpy(), A.spatial_blocks(sites)
    scores = []  # one row per set, repeat and class
    for r in range(P.N_REPEATS):
        folds = A.assign_folds(blocks, P.N_FOLDS, P.SEED + r)
        for name, groups in SETS.items():
            cols, pred = F.feature_columns(groups), np.zeros(len(y))
            for k in range(P.N_FOLDS):
                train, test = folds != k, folds == k
                pred[test] = fit_predict(X.loc[train, cols], y[train], days[train], X.loc[test, cols], params)
            for c, m in per_class(sites, pred, y).items():
                scores.append({"set": name, "repeat": r, "cls": c, **{k: m[k] for k in METRICS}})
        print(f"cross-validation repeat {r + 1}/{P.N_REPEATS} done")
    return pd.DataFrame(scores)


def new_site(sites, X, params):
    train, test = A.new_site_split(sites)
    Xtr = X[train].assign(age_days=sites.loc[train, "age_days_pre"].to_numpy())
    Xte = X[test].assign(age_days=sites.loc[test, "age_days_post"].to_numpy())
    ytr, yte = sites.loc[train, "occupancy_pre"].to_numpy(), sites.loc[test, "occupancy_post"].to_numpy()
    rows = []
    for name, groups in SETS.items():
        cols = F.feature_columns(groups)
        pred = fit_predict(Xtr[cols], ytr, sites.loc[train, "days_pre"].to_numpy(), Xte[cols], params)
        for c, m in per_class(sites[test].reset_index(drop=True), pred, yte).items():
            rows.append({"set": name, "cls": c, **{k: m[k] for k in METRICS}})
    return pd.DataFrame(rows)


def write_report(quality, cv, ns, params, n_sites, n_cells):
    base = cv[cv["set"] == "base"].set_index(["repeat", "cls"])
    cv_rows, ns_rows = [], []
    for name in SETS:
        cur = cv[cv["set"] == name].set_index(["repeat", "cls"])
        for c in ("AC", "DC"):
            cells = []
            for k in METRICS:
                vals, diff = cur.xs(c, level="cls")[k], (cur[k] - base[k]).xs(c, level="cls")
                cells.append(f"{vals.mean():.3f} ± {vals.std():.3f}")
                cells.append("–" if name == "base" else f"{diff.mean():+.3f} ± {diff.std():.3f} ({(diff > 0).sum()}/{len(diff)})")
            cv_rows.append([name, c, *cells])
            nsb = ns[(ns["set"] == "base") & (ns["cls"] == c)].iloc[0]
            nsc = ns[(ns["set"] == name) & (ns["cls"] == c)].iloc[0]
            ns_rows.append([name, c, *[f"{nsc[k]:.3f}" + ("" if name == "base" else f" ({nsc[k] - nsb[k]:+.3f})") for k in METRICS]])
    text = f"""# Value check of the new feature groups

Generated by `src/check_new_features.py`. Groups: {", ".join(f"`{g}`" for g in GROUPS)} (columns in
`features.EXTRA_GROUP_COLUMNS`); they enter the model only when listed in `params.EXTRA_FEATURE_GROUPS`.
Training site parts: {n_sites}; populated 500 m cells sampled: {n_cells}. Hyperparameters (tuned once on the current
model features, reused for every set): `{params}`.

## 1. Data quality

Missing = no published value within the buffer. Spearman = rank correlation with mean occupancy per class.
Most similar = existing location feature with the highest absolute rank correlation (redundancy).

{md_table(["Feature", "Missing (sites)", "Missing (cells)", "Median (sites)", "Median (cells)", "1st – 99th percentile (sites)",
        "Spearman AC", "Spearman DC", "Most similar existing feature"], quality)}

## 2. Spatial block cross-validation

{P.N_REPEATS} repeats × {P.N_FOLDS} folds of {P.BLOCK_M} m blocks; every set uses the same folds. Mean ± standard
deviation over repeats; change = paired difference to the base set in the same repeat (repeats where it is higher).

{md_table(["Set", "Class", "Spearman", "Change", "AUC top 20 %", "Change"], cv_rows)}

## 3. New-site test

Trained on sites opened before {P.NEW_SITE_TRAIN_OPENED_BEFORE} (data before {P.NEW_SITE_CUT}), tested once on sites
opened from {P.NEW_SITE_TEST_OPENED_FROM} (data after the cut). Change to the base set in brackets.

{md_table(["Set", "Class", "Spearman", "AUC top 20 %"], ns_rows)}
"""
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"Saved {OUT}")


def main():
    t = time.time()
    sites = pd.read_parquet(F._require(P.MODEL_DIR / "sites.parquet"))
    ctx = F.load_context(groups=GROUPS)
    X = F.build_features(sites, ctx)
    idx = np.random.default_rng(P.SEED).choice(len(ctx["cell_lat"]), CELL_SAMPLE, replace=False)
    cells = F.location_features(ctx["cell_lat"][idx], ctx["cell_lon"][idx], ctx)
    print(f"Features built ({time.time() - t:.0f} s)")
    params, _ = A.tune(X[A.COLUMNS], sites["occupancy"].to_numpy(), A.spatial_blocks(sites), seed=P.SEED,
                       days=sites["days"].to_numpy())
    print(f"Tuned on the current model features: {params}")
    quality = quality_table(sites, X, cells)
    cv = cross_validation(sites, X, params)
    ns = new_site(sites, X, params)
    write_report(quality, cv, ns, params, len(sites), CELL_SAMPLE)
    print(f"Done in {(time.time() - t) / 60:.1f} min")


if __name__ == "__main__":
    main()
