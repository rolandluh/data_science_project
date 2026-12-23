"""Demand model (src/demand_model.py, variants in params.VARIANTS) with nested 2 km spatial block cross-validation (v1 §5, §8; v2 §4).

Usage: python src/analyze.py [--quick] [--final-test]
(--quick: 1 repeat, 2 folds, for a smoke test; writes to model/quick/. --final-test: also score the new-site test;
use it once, after every model choice is made)

Outputs in data/processed/model/ (each part skips if its output exists; delete it to rerun):
- cv_predictions.parquet   out-of-fold predictions: site_id, repeat, fold, variant, pred
- cv_tuning.json           tuned parameters per outer fold
- newsite.parquet          new-site + later-months test (cut NEW_SITE_CUT): train rows (y before the cut) and test
                           rows (y after the cut, pred per variant); only with --final-test
- model_<variant>.joblib   final models, tuned by block cross-validation and refit on all sites and days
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
from joblib import Parallel, delayed

import features as F
import params as P
from demand_model import COLUMNS, assign_folds, fit_variant, spatial_blocks, tune_variant
from predict import marginal_prediction


def load_training():
    """Site table and feature matrix in the same row order; fails if they do not line up."""
    sites = pd.read_parquet(F._require(P.MODEL_DIR / "sites.parquet"))
    feats = pd.read_parquet(F._require(P.MODEL_DIR / "site_features.parquet"))
    if not (sites["site_id"].to_numpy() == feats["site_id"].to_numpy()).all():
        raise ValueError("sites.parquet and site_features.parquet are not in the same order; rerun python src/prepare.py")
    return sites, feats[COLUMNS].reset_index(drop=True)


def tune_all(X, y, days, blocks, seed, threads=1):
    """Tuned settings per variant; variants with the same parts as the main one reuse its settings."""
    out = {P.MAIN_VARIANT: tune_variant(P.MAIN_VARIANT, X, y, days, blocks, seed, threads)}
    for v, spec in P.VARIANTS.items():
        same = spec["parts"] == P.VARIANTS[P.MAIN_VARIANT]["parts"]
        out.setdefault(v, out[P.MAIN_VARIANT] if same else tune_variant(v, X, y, days, blocks, seed, threads))
    return out


def run_fold(X, y, days, blocks, site_id, folds, r, k):
    train, test = folds != k, folds == k
    best = tune_all(X[train], y[train], days[train], blocks[train], seed=P.SEED + 100 * r + k)
    rows = [pd.DataFrame({"site_id": site_id[test], "repeat": r, "fold": k, "variant": v,
                          "pred": fit_variant(v, best[v], X[train], y[train], days[train], threads=1).predict(X[test])})
            for v in P.VARIANTS]
    return pd.concat(rows), {"repeat": r, "fold": k, "best": best, "n_train": int(train.sum()), "n_test": int(test.sum())}


def cross_validate(sites, X, out_dir, n_repeats, n_folds):
    out, tuning_out = out_dir / "cv_predictions.parquet", out_dir / "cv_tuning.json"
    if out.exists():
        print(f"{out} exists, skipping")
        return
    y, days, blocks = sites["occupancy"].to_numpy(), sites["days"].to_numpy(), spatial_blocks(sites)
    folds = [assign_folds(blocks, n_folds, P.SEED + r) for r in range(n_repeats)]
    results = Parallel(n_jobs=P.MODEL_JOBS, verbose=5)(
        delayed(run_fold)(X, y, days, blocks, sites["site_id"].to_numpy(), folds[r], r, k)
        for r in range(n_repeats) for k in range(n_folds))
    rows, tuning = [a for a, _ in results], [b for _, b in results]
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
    days = sites.loc[train, "days_pre"].to_numpy()
    best = tune_all(Xtr, ytr, days, spatial_blocks(sites)[train], seed=P.SEED, threads=P.MODEL_JOBS)
    frame = pd.concat([
        pd.DataFrame({"site_id": sites.loc[train, "site_id"].to_numpy(), "part": "train", "y": ytr}),
        pd.DataFrame({"site_id": sites.loc[test, "site_id"].to_numpy(), "part": "test", "y": yte}),
    ], ignore_index=True)
    for v in P.VARIANTS:
        model = fit_variant(v, best[v], Xtr, ytr, days)
        frame[f"pred_{v}"] = np.r_[np.full(train.sum(), np.nan), model.predict(Xte)]
        if v == P.MAIN_VARIANT:  # as the app scores candidates: operator unknown, fixed age (src/predict.py)
            app, mix, is_dc = np.zeros(len(Xte)), operator_mix(sites[train]), Xte["is_dc"].to_numpy() == 1
            for cls, rows in (("AC", ~is_dc), ("DC", is_dc)):
                app[rows] = marginal_prediction(model, Xte[rows].assign(age_days=P.CANDIDATE_AGE_DAYS), cls, mix)
            frame["pred_app"] = np.r_[np.full(train.sum(), np.nan), app]
    out_dir.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out, index=False)
    (out_dir / "newsite_tuning.json").write_text(json.dumps({"best": best}, indent=1), encoding="utf-8")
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
    best = tune_all(X, y, days, spatial_blocks(sites), seed=P.SEED, threads=P.MODEL_JOBS)
    out_dir.mkdir(parents=True, exist_ok=True)
    for v in P.VARIANTS:
        joblib.dump(fit_variant(v, best[v], X, y, days), out_dir / f"model_{v}.joblib", compress=3)
    occ = {c: sites.loc[sites["cls"] == c, "occupancy"] for c in ("AC", "DC")}
    meta = {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "sklearn": sklearn.__version__, "main_variant": P.MAIN_VARIANT, "variants": P.VARIANTS,
        "features": COLUMNS, "monotonic_cst": F.monotonic_constraints(COLUMNS),
        "best_params": best, "n_trees": P.N_TREES,
        "n_sites": {c: int(len(o)) for c, o in occ.items()},
        "operator_mix": operator_mix(sites),
        "occupancy_percentiles": {c: {str(q): round(float(o.quantile(q)), 4) for q in [0.5, 0.75, 0.9, 0.95, 0.99]}
                                  for c, o in occ.items()},
        "candidate_age_days": P.CANDIDATE_AGE_DAYS,
    }
    meta_path.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"Saved final models model_<variant>.joblib and {meta_path} (best {best})")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--quick", action="store_true", help="1 repeat, 2 folds, output in model/quick/")
    parser.add_argument("--final-test", action="store_true", help="also score the new-site test (once, for the final model)")
    args = parser.parse_args()
    out_dir = P.MODEL_DIR / "quick" if args.quick else P.MODEL_DIR
    if sklearn.__version__ != "1.9.0":
        print(f"Warning: scikit-learn {sklearn.__version__} installed, results were pinned with 1.9.0 (requirements.txt)")
    sites, X = load_training()
    print(f"Training data: {len(sites)} site parts, {len(COLUMNS)} features")
    t = time.time()
    cross_validate(sites, X, out_dir, n_repeats=1 if args.quick else P.N_REPEATS, n_folds=2 if args.quick else P.N_FOLDS)
    if args.final_test:
        new_site_test(sites, X, out_dir)
    final_models(sites, X, out_dir)
    print(f"Done in {(time.time() - t) / 60:.1f} min")


if __name__ == "__main__":
    main()
