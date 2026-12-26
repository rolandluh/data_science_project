"""Robustness checks of the demand model: error pattern on the map, block size, feed coverage per Kreis, parking features.

Usage: python src/robustness.py    (the first run refits the model 90 times; the refits are kept in robustness_cv.parquet)

Needs the outputs of prepare.py and analyze.py in data/processed/model/. Report only: no later step reads the results.

1. Moran's I (v1 §11) of the out-of-fold residuals per class and distance band, next to the same number for the observed
   occupancy, and the mean residual per Kreis.
2. Block size (v1 §8): the main variant is refitted with other block sizes, always with the settings of the final model.
3. Feed coverage per Kreis (demand_limitations_v1 H1): share of register stations with a feed station within
   params.REGISTER_MATCH_M, before and after the filter on valid days.
4. Parking features: share of training sites with a parking spot within params.OWN_SITE_M, and the model without them.

The spacing between picks is checked in src/optimize.py. The new-site test is not used here.

Outputs: docs/results/robustness.md, docs/results/coverage_kreise.csv, data/processed/model/robustness.json and
robustness_cv.parquet (delete it, or use --rebuild, to refit).
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import json
from datetime import datetime, timezone

import geopandas as gpd
import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy.sparse import coo_matrix
from scipy.spatial import cKDTree
from sklearn.neighbors import KDTree

import analyze
import evaluate as E
import features as F
import params as P
import prepare
from demand_model import assign_folds, fit_variant, spatial_blocks
from validate import _md_table, clean

CV_OUT = P.MODEL_DIR / "robustness_cv.parquet"
CLASSES = ("AC", "DC")
HOURS = 24  # occupancy share -> hours per point per day
NO_BLOCKS, NO_PARKING = "no blocks", "without parking features"


# ---------------------------------------------------------------------------
# Pure functions (tested in tests/test_robustness.py)
# ---------------------------------------------------------------------------
def morans_i(xy, values, lo, hi, permutations=P.MORAN_PERMUTATIONS, seed=P.SEED):
    """Moran's I of each site against the mean of its neighbours at lo <= distance < hi, with a two-sided permutation p-value.

    Every site with a neighbour counts the same (row-standardised weights); with equal weight per pair, a few dense city
    centres would decide the result. About 0 = no pattern, positive = neighbours have similar values. None if there are no
    pairs or no variation."""
    xy, v = np.asarray(xy, float), np.asarray(values, float)
    pairs = cKDTree(xy).query_pairs(hi, output_type="ndarray")
    d = np.hypot(*(xy[pairs[:, 0]] - xy[pairs[:, 1]]).T)
    pairs = pairs[(d >= lo) & (d < hi)]
    keep, idx = np.unique(pairs, return_inverse=True)  # sites with at least one neighbour in this band
    z = v[keep] - v[keep].mean() if len(keep) else np.zeros(0)
    total = float(z @ z)
    if total == 0:
        return None
    a, b = idx.reshape(-1, 2).T
    a, b = np.r_[a, b], np.r_[b, a]
    w = coo_matrix((1 / np.bincount(a)[a], (a, b)), shape=(len(z), len(z))).tocsr()
    observed = float(z @ (w @ z)) / total
    rng = np.random.default_rng(seed)
    simulated = np.empty(permutations)
    for start in range(0, permutations, 100):
        Z = np.column_stack([rng.permutation(z) for _ in range(min(100, permutations - start))])
        simulated[start:start + Z.shape[1]] = (Z * (w @ Z)).sum(axis=0) / total
    centre = simulated.mean()
    extreme = int((np.abs(simulated - centre) >= abs(observed - centre)).sum())
    return {"i": observed, "p": (extreme + 1) / (permutations + 1), "sites": len(keep), "pairs": int(len(pairs))}


def group_bias(residual, group, min_sites):
    """Mean residual per group with at least min_sites sites, and z = mean / standard error, sorted by z."""
    g = pd.DataFrame({"r": np.asarray(residual, float), "g": np.asarray(group)}).groupby("g")["r"].agg(["size", "mean", "std"])
    g = g[g["size"] >= min_sites]
    return g.assign(z=g["mean"] / (g["std"] / np.sqrt(g["size"]))).sort_values("z")


def matched(xy, other_xy, radius):
    """True for every point with at least one other point within radius."""
    if not len(other_xy):
        return np.zeros(len(xy), bool)
    return np.isfinite(cKDTree(other_xy).query(xy, k=1, distance_upper_bound=radius)[0])


# ---------------------------------------------------------------------------
# 1. Residuals on the map
# ---------------------------------------------------------------------------
def kreis_of(xy):
    """Kreis name and type of each point (nearest Kreis for points just outside the generalized borders)."""
    kreise = gpd.read_file(F._require(P.PROCESSED / "kreise_bw.geojson")).to_crs(P.METRIC_CRS)
    pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy(xy[:, 0], xy[:, 1]), crs=P.METRIC_CRS)
    hit = gpd.sjoin_nearest(pts, kreise[["GEN", "BEZ", "geometry"]], how="left")
    hit = hit[~hit.index.duplicated()]
    return (hit["GEN"] + " (" + hit["BEZ"] + ")").to_numpy()


def residual_check(sites):
    cv = pd.read_parquet(F._require(P.MODEL_DIR / "cv_predictions.parquet"))
    pred = cv[cv["variant"] == P.MAIN_VARIANT].groupby("site_id")["pred"].mean()
    s = sites.assign(residual=sites["occupancy"] - sites["site_id"].map(pred), kreis=kreis_of(sites[["x", "y"]].to_numpy()))
    if s["residual"].isna().any():
        raise ValueError("cv_predictions.parquet does not cover every site; rerun python src/analyze.py")
    moran, bias = [], {}
    for cls in CLASSES:
        g = s[s["cls"] == cls]
        xy = g[["x", "y"]].to_numpy()
        for lo, hi in zip(P.MORAN_BANDS_M[:-1], P.MORAN_BANDS_M[1:]):
            moran.append({"cls": cls, "lo": lo, "hi": hi, "occupancy": morans_i(xy, g["occupancy"], lo, hi),
                          "residual": morans_i(xy, g["residual"], lo, hi)})
        bias[cls] = group_bias(g["residual"], g["kreis"], P.KREIS_MIN_SITES)
    return moran, bias


# ---------------------------------------------------------------------------
# 2. and 4. Refits: block sizes, and no parking features
# ---------------------------------------------------------------------------
def _fit_fold(X, y, days, folds, k, best, setting, repeat, site_id):
    tr = folds != k
    pred = fit_variant(P.MAIN_VARIANT, best, X[tr], y[tr], days[tr], threads=1).predict(X[~tr])
    return pd.DataFrame({"site_id": site_id[~tr], "repeat": repeat, "fold": k, "variant": setting, "pred": pred})


def refit(sites, X):
    meta = F._require(P.MODEL_DIR / "model_meta.json")
    if CV_OUT.exists() and CV_OUT.stat().st_mtime >= meta.stat().st_mtime:  # older than the model = from an earlier training
        print(f"{CV_OUT} exists, skipping the refits")
        return pd.read_parquet(CV_OUT)
    best = json.loads(meta.read_text(encoding="utf-8"))["best_params"][P.MAIN_VARIANT]
    y, days, site_id = sites["occupancy"].to_numpy(), sites["days"].to_numpy(), sites["site_id"].to_numpy()
    # A constant column can never be used for a split, so the parking features carry no information here
    without = X.assign(**{c: 0 for c in X.columns if c.startswith("parking_") or c == "fee_yes"})
    # "no blocks": single locations are assigned at random; the AC and DC part of one location stay together
    runs = [(NO_BLOCKS, X, sites["cluster"].to_numpy())]
    runs += [(f"{b} m", X, spatial_blocks(sites, b)) for b in P.BLOCK_SIZES_M]
    runs += [(NO_PARKING, without, spatial_blocks(sites))]
    jobs = [(D, y, days, assign_folds(blocks, P.N_FOLDS, P.SEED + r), k, best, name, r, site_id)
            for name, D, blocks in runs for r in range(P.ROBUSTNESS_REPEATS) for k in range(P.N_FOLDS)]
    # threads share one copy of the data; separate processes need about 0.3 GB each
    out = pd.concat(Parallel(n_jobs=P.MODEL_JOBS, verbose=5, prefer="threads")(delayed(_fit_fold)(*j) for j in jobs), ignore_index=True)
    out.to_parquet(CV_OUT, index=False)
    return out


def refit_scores(sites, cv):
    """Metrics per setting and class (mean and spread over the repeats), with the nearest-neighbour baseline on the same folds."""
    out = {}
    for setting in cv["variant"].unique():
        per = {(c, m): [] for c in CLASSES for m in ("model", "knn")}
        part = cv[cv["variant"] == setting]
        for r in part["repeat"].unique():
            f = E.cv_repeat_frame(sites, part, r, [setting])
            f["knn"] = E.cv_knn(f)
            for c in CLASSES:
                g = f[f["cls"] == c]
                per[c, "model"].append(E.class_metrics(g[setting], g["observed"], True))
                per[c, "knn"].append(E.class_metrics(g["knn"], g["observed"], True))
        out[setting] = {c: {m: E.summarize(per[c, m]) for m in ("model", "knn")} for c in CLASSES}
    return out


# ---------------------------------------------------------------------------
# 3. Feed coverage
# ---------------------------------------------------------------------------
def coverage():
    """Register stations with their Kreis, residents nearby, and whether the feed / the training data has them."""
    reg = F.load_register()
    feed = F.load_feed_stations().dropna(subset=["lat", "lon"])
    used = prepare.station_table()
    used = used[used["days"] >= P.MIN_VALID_DAYS]
    xy = reg[["x", "y"]].to_numpy()
    reg["in_feed"] = matched(xy, F._xy(feed["lat"], feed["lon"]), P.REGISTER_MATCH_M)
    reg["in_training"] = matched(xy, used[["x", "y"]].to_numpy(), P.REGISTER_MATCH_M)
    reg["kreis"] = kreis_of(xy)
    pop = np.array(json.loads(F._require(P.PROCESSED / "bevoelkerung_500m.json").read_text(encoding="utf-8")), float)
    residents = F._radius_sum(KDTree(F._xy(pop[:, 0], pop[:, 1])), xy, pop[:, 2], P.RESIDENTS_M)
    reg["density"] = pd.qcut(residents, 3, labels=["1 fewest (bottom third)", "2 middle third", "3 most (top third)"]).astype(str)
    reg["cls"] = np.where(reg["is_dc"], "DC", "AC")
    return reg


def coverage_table(reg, by):
    return reg.groupby(by).agg(stations=("in_feed", "size"), in_feed=("in_feed", "mean"), in_training=("in_training", "mean"))


# ---------------------------------------------------------------------------
# 4. Parking match
# ---------------------------------------------------------------------------
def parking_match(sites):
    park = gpd.read_file(F._require(P.PROCESSED / "parkplaetze_kombiniert_bw.geojson"), columns=[])
    tree = cKDTree(F._geom_xy(park[park.geometry.notna()]))
    d = tree.query(sites[["x", "y"]].to_numpy(), k=1)[0]
    known = (sites["parking_kind"] != "unknown").to_numpy()
    out = {}
    for c in CLASSES:
        m = (sites["cls"] == c).to_numpy()
        out[c] = {"sites": int(m.sum()), "within": float((d[m] <= P.OWN_SITE_M).mean()), "kind_known": float(known[m].mean()),
                  "median_m": float(np.median(d[m]))}
    return out


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def _score(s, metric, d=3):
    return f"{s[metric]['mean']:.{d}f} ± {s[metric]['sd']:.{d}f}"


def write_report(moran, bias, scores, reg, parking):
    pct = "{:.0%}".format
    lines = ["# Robustness checks of the demand model", "",
             f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} by `python src/robustness.py`. Block cross-validation "
             "only; the new-site test is not used. The spacing between picks is in `economic_sensitivity.md`.", "",
             "## 1. Error pattern on the map (Moran's I)", "",
             "Residual = observed minus predicted occupancy (out-of-fold, mean over the repeats). Moran's I is about 0 without "
             "a pattern and positive when nearby sites have similar values; every site counts the same. The observed column shows the pattern in the data "
             f"itself, the residual column what the model leaves over. p-values from {P.MORAN_PERMUTATIONS} random "
             "permutations. A model tested on held-out blocks cannot know about local effects inside a block, so some "
             f"pattern below {P.BLOCK_M} m is expected.", ""]
    rows = []
    for m in moran:
        o, r = m["occupancy"], m["residual"]
        if o and r:
            rows.append([m["cls"], f"{m['lo']}-{m['hi']}", f"{r['sites']:,}", f"{r['pairs']:,}", f"{o['i']:.3f}", f"{r['i']:.3f}", f"{r['p']:.3f}"])
    lines += [_md_table(["Class", "Distance (m)", "Sites with a neighbour", "Pairs", "Observed", "Residual", "p (residual)"], rows), "",
              f"### Mean residual per Kreis (at least {P.KREIS_MIN_SITES} sites)", "",
              "In hours per point per day; positive = the model predicts too little there. z = mean divided by its standard "
              f"error; listed if above {P.KREIS_BIAS_Z} in size. Sites in a Kreis are not independent, so z is somewhat too large.", ""]
    for cls in CLASSES:
        b = bias[cls]
        flagged = b[b["z"].abs() > P.KREIS_BIAS_Z]
        lines += [f"**{cls}:** {len(flagged)} of {len(b)} Kreise.", ""]
        if len(flagged):
            lines += [_md_table(["Kreis", "Sites", "Mean residual (h)", "z"],
                                [[k, int(r["size"]), f"{r['mean'] * HOURS:+.2f}", f"{r['z']:+.1f}"] for k, r in flagged.iterrows()]), ""]
    lines += ["## 2. Block size", "",
              f"Same model settings in every row (those of the final model, not tuned again), {P.ROBUSTNESS_REPEATS} repeats of "
              f"{P.N_FOLDS} folds; ± = spread over the repeats. The project uses {P.BLOCK_M} m. `{NO_BLOCKS}` mixes neighbouring "
              "sites between training and test, so it is too optimistic for new places. kNN = nearest-neighbour baseline on the "
              "same folds.", ""]
    head = ["Blocks", "Spearman", "Area under the curve, top 20 %", "Mean absolute error (h)", "Spearman kNN"]
    for cls in CLASSES:
        rows = [[name, _score(s[cls]["model"], "spearman"), _score(s[cls]["model"], "auc_top20"),
                 f"{s[cls]['model']['mae']['mean'] * HOURS:.2f}", _score(s[cls]["knn"], "spearman")]
                for name, s in scores.items() if name != NO_PARKING]
        lines += [f"**{cls}**", "", _md_table(head, rows), ""]
    lines += ["## 3. Feed coverage of the register", "",
              f"Share of the {len(reg):,} register stations with a feed station within {P.REGISTER_MATCH_M} m: in the feed at any "
              f"time, and in the training data (at least {P.MIN_VALID_DAYS} valid days, without the excluded operators). Positions are the last ones the feed "
              "reported. The match ignores power class and operator, so a neighbouring station can count as a match.", ""]
    for title, by in (("Power class", "cls"), (f"Residents within {P.RESIDENTS_M} m", "density")):
        t = coverage_table(reg, by)
        lines += [_md_table([title, "Register stations", "In the feed", "In the training data"],
                            [[k, f"{int(r.stations):,}", pct(r.in_feed), pct(r.in_training)] for k, r in t.iterrows()]), ""]
    k = coverage_table(reg, "kreis").sort_values("in_training")
    k.round(3).to_csv(P.RESULTS_DIR / "coverage_kreise.csv", encoding="utf-8")
    lines += [f"The eight lowest and five highest of {len(k)} Kreise by share in the training data; all are in `coverage_kreise.csv`.", "",
              _md_table(["Kreis", "Register stations", "In the feed", "In the training data"],
                        [[n, f"{int(r.stations):,}", pct(r.in_feed), pct(r.in_training)]
                         for n, r in pd.concat([k.head(8), k.tail(5)]).iterrows()]), "",
              "## 4. Parking features", "",
              _md_table(["Class", "Training sites", f"Parking spot within {P.OWN_SITE_M} m", "Parking kind known", "Median distance (m)"],
                        [[c, f"{r['sites']:,}", pct(r["within"]), pct(r["kind_known"]), f"{r['median_m']:.0f}"]
                         for c, r in parking.items()]), "",
              "The candidates are parking spots themselves, so all of them match. The model with and without the parking and fee "
              f"features, on the same {P.BLOCK_M} m folds:", ""]
    rows = [[c, name, _score(scores[key][c]["model"], "spearman"), _score(scores[key][c]["model"], "auc_top20"),
             f"{scores[key][c]['model']['mae']['mean'] * HOURS:.3f}"]
            for c in CLASSES for name, key in (("with", f"{P.BLOCK_M} m"), ("without", NO_PARKING))]
    lines += [_md_table(["Class", "Parking features", *head[1:4]], rows), ""]
    (P.RESULTS_DIR / "robustness.md").write_text("\n".join(lines), encoding="utf-8")
    payload = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "moran": moran,
               "kreis_bias": {c: b.reset_index().to_dict("records") for c, b in bias.items()}, "refits": scores,
               "coverage_kreise": k.reset_index().to_dict("records"), "parking": parking}
    (P.MODEL_DIR / "robustness.json").write_text(json.dumps(clean(payload), indent=1), encoding="utf-8")
    print(f"Saved {P.RESULTS_DIR / 'robustness.md'}, coverage_kreise.csv and {P.MODEL_DIR / 'robustness.json'}")


def main():
    sites, X = analyze.load_training()
    print("1/4 Residuals on the map")
    moran, bias = residual_check(sites)
    print("2/4 Feed coverage")
    reg = coverage()
    print("3/4 Parking match")
    parking = parking_match(sites)
    print("4/4 Refits with other block sizes and without parking features")
    scores = refit_scores(sites, refit(sites, X))
    write_report(moran, bias, scores, reg, parking)


if __name__ == "__main__":
    main()
