"""Demand model: random forest with nested 2 km spatial block cross-validation (v1 §5, §8; v2 §4).

Usage: python src/analyze.py [--quick]     (--quick: 1 repeat, 2 folds, for a smoke test; writes to model/quick/)

Outputs in data/processed/model/ (each part skips if its output exists; delete it to rerun):
- cv_predictions.parquet   out-of-fold predictions: site_id, repeat, fold, variant, pred
- cv_tuning.json           tuned parameters per outer fold
- newsite.parquet          new-site + later-months test (cut NEW_SITE_CUT): train rows (y before the cut) and test
                           rows (y after the cut, pred per variant); scored once
- rf_<variant>.joblib      final models, tuned by block cross-validation and refit on all sites and days
- model_meta.json          features, tuned parameters, operator mix, occupancy percentiles, library versions

The target is mean occupancy per point (share 0-1). Predictions inside the experiments use each site's real
operator and age; candidates are scored later with the operator marginalized and age fixed (src/predict.py).
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import argparse
import json
import time
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import GridSearchCV, GroupKFold

import features as F
import params as P

COLUMNS = F.feature_columns()


def load_training():
    """Site table and feature matrix in the same row order; fails if they do not line up."""
    sites = pd.read_parquet(F._require(P.MODEL_DIR / "sites.parquet"))
    feats = pd.read_parquet(F._require(P.MODEL_DIR / "site_features.parquet"))
    if not (sites["site_id"].to_numpy() == feats["site_id"].to_numpy()).all():
        raise ValueError("sites.parquet and site_features.parquet are not in the same order; rerun python src/prepare.py")
    return sites, feats[COLUMNS].reset_index(drop=True)


def spatial_blocks(sites):
    """2 km grid square of each site; AC and DC parts of one location share the square (and so the fold)."""
    centre = sites.groupby("cluster")[["x", "y"]].transform("mean")
    bx = np.floor(centre["x"] / P.BLOCK_M).astype(int).astype(str)
    by = np.floor(centre["y"] / P.BLOCK_M).astype(int).astype(str)
    return (bx + "_" + by).to_numpy()


def assign_folds(blocks, n_folds, seed):
    """Random assignment of whole blocks to folds (v1 §8)."""
    unique = np.unique(blocks)
    order = np.random.default_rng(seed).permutation(len(unique))
    fold_of = dict(zip(unique[order], np.arange(len(unique)) % n_folds))
    return np.array([fold_of[b] for b in blocks])


def forest(variant, params, n_trees):
    cst = F.monotonic_constraints(COLUMNS) if P.VARIANTS[variant]["monotone"] else None
    return RandomForestRegressor(n_estimators=n_trees, monotonic_cst=cst, n_jobs=-1, random_state=P.SEED, **params)


def sample_weight(variant, days):
    """sqrt(valid days) for weighted variants (v1 §10), None otherwise."""
    return np.sqrt(np.asarray(days, float)) if P.VARIANTS[variant]["weighted"] else None


def tune(X, y, groups, seed, days):
    """Inner grid search on 2 km blocks for the main variant; returns the best parameters and the score table.
    A weighted main variant is fitted with its weights inside the search; the score (squared error) stays unweighted."""
    search = GridSearchCV(forest(P.MAIN_VARIANT, {}, P.TUNE_TREES), P.PARAM_GRID,
                          cv=GroupKFold(n_splits=P.INNER_FOLDS, shuffle=True, random_state=seed),
                          scoring="neg_mean_squared_error", refit=False, n_jobs=1)
    weight = sample_weight(P.MAIN_VARIANT, days)
    search.fit(X, y, groups=groups, **({} if weight is None else {"sample_weight": weight}))
    table = [{"params": p, "mse": round(-float(s), 6)} for p, s in zip(search.cv_results_["params"], search.cv_results_["mean_test_score"])]
    return search.best_params_, table


def fit_variant(variant, params, X, y, days):
    return forest(variant, params, P.N_TREES).fit(X, y, sample_weight=sample_weight(variant, days))


def cross_validate(sites, X, out_dir, n_repeats, n_folds):
    out, tuning_out = out_dir / "cv_predictions.parquet", out_dir / "cv_tuning.json"
    if out.exists():
        print(f"{out} exists, skipping")
        return
    y, days, blocks = sites["occupancy"].to_numpy(), sites["days"].to_numpy(), spatial_blocks(sites)
    rows, tuning = [], []
    for r in range(n_repeats):
        folds = assign_folds(blocks, n_folds, P.SEED + r)
        for k in range(n_folds):
            t = time.time()
            train, test = folds != k, folds == k
            best, table = tune(X[train], y[train], blocks[train], seed=P.SEED + 100 * r + k, days=days[train])
            tuning.append({"repeat": r, "fold": k, "best": best, "grid": table, "n_train": int(train.sum()), "n_test": int(test.sum())})
            for v in P.VARIANTS:
                model = fit_variant(v, best, X[train], y[train], days[train])
                rows.append(pd.DataFrame({"site_id": sites.loc[test, "site_id"].to_numpy(), "repeat": r, "fold": k,
                                          "variant": v, "pred": model.predict(X[test])}))
            print(f"repeat {r + 1}/{n_repeats} fold {k + 1}/{n_folds}: {test.sum()} test sites, best {best}, {time.time() - t:.0f} s")
    out_dir.mkdir(parents=True, exist_ok=True)
    pd.concat(rows, ignore_index=True).to_parquet(out, index=False)
    tuning_out.write_text(json.dumps(tuning, indent=1), encoding="utf-8")
    print(f"Saved {out} and {tuning_out}")


def new_site_split(sites):
    """v1 §8: train = opened before 2025 with >= 14 valid days before the cut; test = opened 2025-26 with >= 14 after."""
    opened = sites["opened"]
    train = (opened < pd.Timestamp(P.NEW_SITE_TRAIN_OPENED_BEFORE)) & (sites["days_pre"] >= P.MIN_VALID_DAYS)
    test = (opened >= pd.Timestamp(P.NEW_SITE_TEST_OPENED_FROM)) & (sites["days_post"] >= P.MIN_VALID_DAYS)
    return train.to_numpy(), test.to_numpy()


def new_site_test(sites, X, out_dir):
    out = out_dir / "newsite.parquet"
    if out.exists():
        print(f"{out} exists, skipping")
        return
    train, test = new_site_split(sites)
    print(f"New-site test: {train.sum()} training site parts ({sites.loc[train, 'is_dc'].sum()} DC), "
          f"{test.sum()} test site parts ({sites.loc[test, 'is_dc'].sum()} DC)")
    if train.sum() < 500 or test.sum() < 100:
        raise ValueError("New-site split too small; check opening dates in sites.parquet")
    Xtr = X[train].assign(age_days=sites.loc[train, "age_days_pre"].to_numpy())  # real age in each period
    Xte = X[test].assign(age_days=sites.loc[test, "age_days_post"].to_numpy())
    ytr, yte = sites.loc[train, "occupancy_pre"].to_numpy(), sites.loc[test, "occupancy_post"].to_numpy()
    best, table = tune(Xtr, ytr, spatial_blocks(sites)[train], seed=P.SEED, days=sites.loc[train, "days_pre"].to_numpy())
    frame = pd.concat([
        pd.DataFrame({"site_id": sites.loc[train, "site_id"].to_numpy(), "part": "train", "y": ytr}),
        pd.DataFrame({"site_id": sites.loc[test, "site_id"].to_numpy(), "part": "test", "y": yte}),
    ], ignore_index=True)
    for v in P.VARIANTS:
        model = fit_variant(v, best, Xtr, ytr, sites.loc[train, "days_pre"].to_numpy())
        frame[f"pred_{v}"] = np.r_[np.full(train.sum(), np.nan), model.predict(Xte)]
    out_dir.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out, index=False)
    (out_dir / "newsite_tuning.json").write_text(json.dumps({"best": best, "grid": table}, indent=1), encoding="utf-8")
    print(f"Saved {out} (best {best})")


def operator_mix(sites):
    """Share of site parts per operator group and class: the reference mix candidates are averaged over (v1 §4)."""
    mix = sites.groupby("cls")["operator_group"].value_counts(normalize=True)
    return {c: {g: round(float(mix.get((c, g), 0.0)), 4) for g in P.OPERATOR_GROUPS} for c in ("AC", "DC")}


def final_models(sites, X, out_dir):
    meta_path = out_dir / "model_meta.json"
    if meta_path.exists():
        print(f"{meta_path} exists, skipping")
        return
    y, days = sites["occupancy"].to_numpy(), sites["days"].to_numpy()
    best, table = tune(X, y, spatial_blocks(sites), seed=P.SEED, days=days)
    out_dir.mkdir(parents=True, exist_ok=True)
    for v in P.VARIANTS:
        joblib.dump(fit_variant(v, best, X, y, days), out_dir / f"rf_{v}.joblib", compress=3)
    occ = {c: sites.loc[sites["cls"] == c, "occupancy"] for c in ("AC", "DC")}
    meta = {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "sklearn": sklearn.__version__, "main_variant": P.MAIN_VARIANT, "variants": P.VARIANTS,
        "features": COLUMNS, "monotonic_cst": F.monotonic_constraints(COLUMNS),
        "best_params": best, "n_trees": P.N_TREES, "tuning_grid": table,
        "n_sites": {c: int(len(o)) for c, o in occ.items()},
        "operator_mix": operator_mix(sites),
        "occupancy_percentiles": {c: {str(q): round(float(o.quantile(q)), 4) for q in [0.5, 0.75, 0.9, 0.95, 0.99]}
                                  for c, o in occ.items()},
        "candidate_age_days": P.CANDIDATE_AGE_DAYS,
    }
    meta_path.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"Saved final models rf_<variant>.joblib and {meta_path} (best {best})")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--quick", action="store_true", help="1 repeat, 2 folds, output in model/quick/")
    args = parser.parse_args()
    out_dir = P.MODEL_DIR / "quick" if args.quick else P.MODEL_DIR
    if sklearn.__version__ != "1.9.0":
        print(f"Warning: scikit-learn {sklearn.__version__} installed, results were pinned with 1.9.0 (requirements.txt)")
    sites, X = load_training()
    print(f"Training data: {len(sites)} site parts, {len(COLUMNS)} features")
    t = time.time()
    cross_validate(sites, X, out_dir, n_repeats=1 if args.quick else P.N_REPEATS, n_folds=2 if args.quick else P.N_FOLDS)
    new_site_test(sites, X, out_dir)
    final_models(sites, X, out_dir)
    print(f"Done in {(time.time() - t) / 60:.1f} min")


if __name__ == "__main__":
    main()
