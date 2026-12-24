"""Precomputed predictions for every candidate and every 500 m cell (v1 §7, §9; step 8).

Usage: python src/predict.py    ->  data/processed/model/candidate_predictions.parquet, cell_predictions.parquet

- Model: the main variant (params.MAIN_VARIANT), refit on all sites by src/analyze.py.
- Operator marginalized (v1 §4): each place is scored once per operator group and the predictions are averaged with
  the class's training mix (model_meta.json "operator_mix"). Age fixed at params.CANDIDATE_AGE_DAYS.
- Candidates: scored with the class given by the AC/DC context rule (v1 §6). Cells: scored as AC and as DC.
- Low confidence (v1 §7): further than the error-vs-distance threshold (validation.json from src/validate.py, else
  params.LOW_CONFIDENCE_DEFAULT_M) from every training site, or a key feature (params.RANGE_FEATURES) outside the
  1st-99th percentile of the training sites of the class.
Each output skips if it exists (delete it to regenerate).
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import json

import joblib
import numpy as np
import pandas as pd
from sklearn.neighbors import KDTree

import features as F
import params as P

OUT_CANDIDATES = P.MODEL_DIR / "candidate_predictions.parquet"
OUT_CELLS = P.MODEL_DIR / "cell_predictions.parquet"


def load_model():
    meta = json.loads(F._require(P.MODEL_DIR / "model_meta.json").read_text(encoding="utf-8"))
    model = joblib.load(F._require(P.MODEL_DIR / f"model_{meta['main_variant']}.joblib"))
    return model, meta


def low_confidence_distance():
    path = P.MODEL_DIR / "validation.json"
    if path.exists():
        value = json.loads(path.read_text(encoding="utf-8")).get("low_confidence_m")
        if value:
            return int(value), "validation.json (error vs distance, src/validate.py)"
    return P.LOW_CONFIDENCE_DEFAULT_M, "params.LOW_CONFIDENCE_DEFAULT_M (run python src/validate.py to set it from the data)"


def marginal_prediction(model, X, cls, mix):
    """Average prediction over operator groups, weighted by the training mix of the class."""
    X = X[model.feature_names_in_].copy()
    X["is_dc"] = int(cls == "DC")
    total = np.zeros(len(X))
    for g, w in mix[cls].items():
        if w == 0:
            continue
        for h in P.OPERATOR_GROUPS:
            X[f"op_{h}"] = int(h == g)
        total += w * model.predict(X)
    return total / sum(mix[cls].values())


def range_flags(X, cls_of_row, sites, site_X):
    """Number of key features outside the 1st-99th percentile of the training sites of the same class."""
    lo_q, hi_q = P.FEATURE_RANGE_Q
    count = np.zeros(len(X), int)
    for cls in ("AC", "DC"):
        train = site_X[sites["cls"].to_numpy() == cls]
        rows = cls_of_row == cls
        for f in P.RANGE_FEATURES:
            lo, hi = train[f].quantile(lo_q), train[f].quantile(hi_q)
            v = X.loc[rows, f]
            count[rows] += ((v < lo) | (v > hi)).to_numpy().astype(int)
    return count


def save_candidate_predictions(model, meta, out=OUT_CANDIDATES):
    if out.exists():
        print(f"{out} exists, skipping")
        return
    cand = pd.read_parquet(F._require(P.MODEL_DIR / "candidates.parquet"))
    X = pd.read_parquet(F._require(P.MODEL_DIR / "candidate_features.parquet"))
    if not (cand["cand_id"].to_numpy() == X["cand_id"].to_numpy()).all():
        raise ValueError("candidates.parquet and candidate_features.parquet are out of order; rerun python src/prepare.py")
    occ = np.zeros(len(cand))
    for cls in ("AC", "DC"):
        rows = (cand["cls"] == cls).to_numpy()
        occ[rows] = marginal_prediction(model, X[rows], cls, meta["operator_mix"])
    sites = pd.read_parquet(P.MODEL_DIR / "sites.parquet")
    site_X = pd.read_parquet(P.MODEL_DIR / "site_features.parquet")
    feed_m = KDTree(sites[["x", "y"]].to_numpy()).query(F._xy(cand["lat"], cand["lon"]), k=1)[0][:, 0]
    threshold, source = low_confidence_distance()
    out_of_range = range_flags(X, cand["cls"].to_numpy(), sites, site_X)
    pred = pd.DataFrame({"cand_id": cand["cand_id"], "occ": occ.round(5), "feed_m": feed_m.round().astype(int),
                         "out_of_range": out_of_range, "low_conf": ((feed_m > threshold) | (out_of_range > 0)).astype(int)})
    check(pred["occ"], "candidates")
    pred.to_parquet(out, index=False)
    print(f"Saved {out}: mean occupancy AC {pred.loc[cand['cls'] == 'AC', 'occ'].mean():.3f}, "
          f"DC {pred.loc[cand['cls'] == 'DC', 'occ'].mean():.3f}; low confidence {pred['low_conf'].mean():.1%} "
          f"(distance > {threshold} m from {source}: {(feed_m > threshold).mean():.1%}; "
          f"feature out of range: {(out_of_range > 0).mean():.1%})")


def save_cell_predictions(model, meta, out=OUT_CELLS):
    if out.exists():
        print(f"{out} exists, skipping")
        return
    X = pd.read_parquet(F._require(P.MODEL_DIR / "cell_features.parquet"))
    pred = pd.DataFrame({"cell_id": X["cell_id"]})
    for cls in ("AC", "DC"):
        pred[f"occ_{cls}"] = marginal_prediction(model, X, cls, meta["operator_mix"]).round(5)
        check(pred[f"occ_{cls}"], f"cells {cls}")
    pred.to_parquet(out, index=False)
    print(f"Saved {out}: mean AC {pred['occ_AC'].mean():.3f}, DC {pred['occ_DC'].mean():.3f}")


def check(values, what):
    if values.isna().any() or not values.between(0, 1).all():
        raise ValueError(f"Predictions for {what} are missing or outside 0-1")


def main():
    model, meta = load_model()
    save_candidate_predictions(model, meta)
    save_cell_predictions(model, meta)


if __name__ == "__main__":
    main()
