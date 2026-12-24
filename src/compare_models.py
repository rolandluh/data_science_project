"""Compare learners, targets and feature sets for the demand model by nested spatial block cross-validation.

Usage: python src/compare_models.py                    all recipes in RECIPES (finished ones are skipped)
       python src/compare_models.py --only rf xgb      some recipes
       python src/compare_models.py --repeats 2        fewer repeated partitions (screening)

Same 2 km blocks and folds as src/analyze.py. Settings are tuned inside each training part (P.INNER_FOLDS block folds,
squared error), so no recipe sees its test sites. The sites of the new-site test are left out completely, so that test
stays untouched by every choice made here; it is scored once, for the final model, by src/analyze.py. Every recipe keeps
the rule that competition may only lower a prediction: tree models by a monotone constraint, the others by leaving the
competition features out. xgboost, lightgbm and catboost are needed for the recipes xgb, lgbm and cat only; they are not
in requirements.txt because the final model does not use them.

Outputs: data/processed/model/experiments/<recipe>.parquet (out-of-fold predictions) and docs/results/model_comparison.md.
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import argparse
import time
import warnings

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.neighbors import KDTree
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import QuantileTransformer
from sklearn.svm import SVR

import analyze as A
import demand_model as M
import evaluate as E
import features as F
import params as P

OUT_DIR = P.MODEL_DIR / "experiments"
REPORT = P.RESULTS_DIR / "model_comparison.md"
REFERENCE = "rf"
# Learners tested here only; those of the final model are in params.MODEL_GRIDS
GRIDS = {
    "xgb": {"learning_rate": [0.02, 0.05], "n_estimators": [200, 400], "max_depth": [3, 5, 7], "min_child_weight": [10, 40, 100],
            "subsample": [0.7], "colsample_bynode": [0.3, 0.6], "reg_lambda": [1, 10]},
    "lgbm": {"learning_rate": [0.02, 0.05], "n_estimators": [200, 400], "num_leaves": [8, 16, 32], "min_child_samples": [20, 50],
             "subsample": [0.7], "subsample_freq": [1], "colsample_bytree": [0.3, 0.6], "reg_lambda": [1, 10]},
    "cat": {"learning_rate": [0.03, 0.06], "iterations": [300, 600], "depth": [4, 6], "l2_leaf_reg": [3, 10, 30], "rsm": [0.5]},
    "ridge": {"alpha": [1, 10, 100, 1000]},
    "svr": {"C": [0.03, 0.1, 0.3], "gamma": [0.003, 0.01, 0.03], "epsilon": [0.03]},
}
# Recipe: learner + options. per_class, target: see src/demand_model.py; drop: feature groups left out; neighbours: usage
# at nearby training sites as features; operator_level: the operator's own usage level as a feature; operator_offset: the
# operator's level is taken out of the target and added back, so the learner only explains the location; weight: how
# valid days count (WEIGHTS); average: plain mean of recipes.
PAIRS = [("extra_hist", "extra_final"), ("extra_cat", "extra_final"), ("extra_final", "extra_final_no_dist")]  # compared directly
OLD = {"drop": ["destination_distances"]}  # feature set before the distances were added
RECIPES = {
    "rf": {"learner": "rf", **OLD},  # the method used so far
    "rf_base_features": {"learner": "rf", "drop": list(F.EXTRA_GROUP_COLUMNS)},
    "rf_per_class": {"learner": "rf", "per_class": True, **OLD},
    "rf_sqrt": {"learner": "rf", "target": "sqrt", **OLD},
    "rf_neighbours": {"learner": "rf", "neighbours": True, **OLD},
    "extra": {"learner": "extra", **OLD},
    "extra_per_class": {"learner": "extra", "per_class": True, **OLD},
    "hist": {"learner": "hist", **OLD},
    "xgb": {"learner": "xgb", **OLD},
    "lgbm": {"learner": "lgbm", **OLD},
    "cat": {"learner": "cat", **OLD},
    "ridge": {"learner": "ridge", **OLD},
    "svr": {"learner": "svr", **OLD},
    "extra_pc_op": {"learner": "extra", "per_class": True, "operator_level": True, **OLD},
    "extra_pc_offset": {"learner": "extra", "per_class": True, "operator_offset": True, **OLD},
    "extra_pc_w_linear": {"learner": "extra", "per_class": True, "weight": "linear", **OLD},
    "extra_pc_w_saturating": {"learner": "extra", "per_class": True, "weight": "saturating", **OLD},
    "extra_pc_w_none": {"learner": "extra", "per_class": True, "weight": "none", **OLD},
    "extra_final": {"learner": "extra", "per_class": True, "target": "sqrt"},
    "hist_final": {"learner": "hist"},
    "cat_final": {"learner": "cat"},
    "extra_hist": {"average": ["extra_final", "hist_final"]},
    "extra_final_no_dist": {"learner": "extra", "per_class": True, "target": "sqrt", **OLD},
    "extra_hist_no_dist": {"average": ["extra_final_no_dist", "hist"]},
    "extra_cat": {"average": ["extra_final", "cat_final"]},
}


def make_learner(name, params, columns, monotone, threads):
    if name in P.MODEL_GRIDS:
        return M.make_learner(name, params, columns, monotone, threads)
    cst = F.monotonic_constraints(columns)
    if name == "xgb":
        from xgboost import XGBRegressor
        return XGBRegressor(monotone_constraints=tuple(cst), n_jobs=threads, random_state=P.SEED, **params)
    if name == "lgbm":
        from lightgbm import LGBMRegressor
        return LGBMRegressor(monotone_constraints=cst, n_jobs=threads, random_state=P.SEED, verbose=-1, **params)
    if name == "cat":
        from catboost import CatBoostRegressor
        return CatBoostRegressor(monotone_constraints=cst, thread_count=threads, random_seed=P.SEED, verbose=0,
                                 allow_writing_files=False, **params)
    scale = [SimpleImputer(strategy="median"), QuantileTransformer(n_quantiles=200, output_distribution="normal", random_state=P.SEED)]
    return make_pipeline(*scale, Ridge(**params) if name == "ridge" else SVR(**params))


# Read by hand from the results; update when RECIPES or the data change
DECISION = """**Chosen: `extra_final`**, extra trees with separate AC and DC models on the square-root scale (`extra_trees` in
`src/params.py`). Deciding measure: rank correlation as new site (operator unknown, age one year), which is how the app uses
the model. Rule set before this run: take the simplest model unless a mean of two models is clearly better in both classes;
CatBoost would also add a package. Neither mean is clearly better on that measure. What this gives up: both means have a
slightly lower error, and they rank fast chargers of the same operator better.

Distance features: kept. They help for DC and make no difference for AC.

Level: with a site's own operator and age, `extra_final` predicts 97 % of the observed mean in both classes. "As new site" is
lower for AC because the sites in this table are older and usage rises with age. No correction is applied.

How to read the tables: 5 repeats. About 45 variants were tried in total, so the lead of the best ones is slightly
flattering. The usage target was corrected on 23 Dec 2026 (idle days missing from the change-only feed) and the recipes below
were fitted again. The screening of the others (XGBoost, LightGBM, ridge, support vector regression, weights, operator level,
neighbours) and of ideas whose code was not kept (traffic, other radii, map coordinates, logarithmic target, weighted
superlearner, TabPFN version 2) was done on the earlier target and not repeated; none was clearly better there.

Earlier looks at the reserved sites: a first screening included the sites of the new-site test by mistake; it was discarded,
but its scores were seen and influenced which recipes were tried. The census and destination features were adopted from a check
that included an earlier new-site test on sites opened from 2025. The final test (run once on 23 Dec 2026, results in
`metrics.md`) is therefore new in time, not a first look.
Its main results are rank correlation and area under curve; the level between October and December contains a seasonal offset."""
WEIGHTS = {"sqrt": np.sqrt, "linear": lambda d: d, "saturating": lambda d: d / (d + 30), "none": np.ones_like}
OPERATOR_PRIOR = 10  # sites of an average operator added to each operator's mean, so small operators stay near 0


def operator_level(train, y, query):
    """Usage of the operator's training sites above or below the class mean, pulled towards 0 for few sites."""
    dev = pd.Series(y, index=train.index) - pd.Series(y, index=train.index).groupby(train["is_dc"]).transform("mean")
    g = dev.groupby([train["is_dc"], train["operator"]]).agg(["sum", "size"])
    level = g["sum"] / (g["size"] + OPERATOR_PRIOR)
    keys = pd.MultiIndex.from_frame(query[["is_dc", "operator"]])
    return pd.DataFrame({"operator_level": level.reindex(keys).fillna(0).to_numpy()}, index=query.index)


def neighbour_features(train, y, query, ks=(5, 20)):
    """Mean usage of the nearest training sites (same class, all classes) and the distance to them."""
    out = {}
    for label, same in (("same", True), ("any", False)):
        for k in ks:
            values = np.full(len(query), np.nan)
            for dc in (0, 1):
                tr = (train["is_dc"] == dc).to_numpy() if same else np.ones(len(train), bool)
                te = (query["is_dc"] == dc).to_numpy()
                if te.any() and tr.any():
                    dist, idx = KDTree(train.loc[tr, ["x", "y"]].to_numpy()).query(query.loc[te, ["x", "y"]].to_numpy(), k=min(k, tr.sum()))
                    w = 1 / (dist + 500)
                    values[te] = (y[tr][idx] * w).sum(axis=1) / w.sum(axis=1)
            out[f"near_{label}_{k}"] = values
    return pd.DataFrame(out, index=query.index)


class Part(M.Part):
    """A part of the demand model plus the options tested here. `D` = features plus x, y, operator and block."""

    learner = staticmethod(make_learner)

    def fit(self, D, y, days):
        dropped = {c for g in self.spec.get("drop", []) for c in F.EXTRA_GROUP_COLUMNS[g]}
        if self.spec["learner"] in ("ridge", "svr"):
            dropped |= set(F.COMPETITION_DIRECTION)
        self.columns = [c for c in M.COLUMNS if c not in dropped]
        self.learned = [f for key, f in (("neighbours", neighbour_features), ("operator_level", operator_level)) if self.spec.get(key)]
        self.train, self.y, self.fitting = D[["x", "y", "is_dc", "operator", "block"]], y, True
        super().fit(D, y, days)
        self.fitting = False
        return self

    def matrix(self, D):
        X = D[self.columns]
        for f in self.learned:
            if self.fitting:  # training rows get values from other blocks only, as test sites do
                folds = M.assign_folds(self.train["block"].to_numpy(), 5, P.SEED)
                X = X.join(pd.concat([f(self.train[folds != k], self.y[folds != k], self.train[folds == k]) for k in range(5)]))
            else:
                X = X.join(f(self.train, self.y, D[["x", "y", "is_dc", "operator"]]))
        return X

    def weights(self, days):
        return WEIGHTS[self.spec.get("weight", "sqrt")](days.astype(float))

    def fit_arguments(self, w):
        return {{"ridge": "ridge__sample_weight", "svr": "svr__sample_weight"}.get(self.spec["learner"], "sample_weight"): w}


class OffsetPart:
    """Usage = location part (the learner) + operator part (one number per operator and class, pulled towards 0).

    Both are estimated by turns: the operator part from errors on held-out blocks, the learner from the usage without
    the operator part. A new location without a known operator simply gets the location part."""

    def __init__(self, spec, params, rounds=2):
        self.spec, self.params, self.rounds = spec, params, rounds

    def fit(self, D, y, days):
        folds, offset = M.assign_folds(D["block"].to_numpy(), 5, P.SEED), np.zeros(len(y))
        for _ in range(self.rounds):
            error = np.zeros(len(y))
            for k in range(5):
                tr = folds != k
                error[~tr] = y[~tr] - Part(self.spec, self.params).fit(D[tr], (y - offset)[tr], days[tr]).predict(D[~tr])
            offset = operator_level(D, error, D)["operator_level"].to_numpy()
        self.D, self.error = D[["is_dc", "operator"]], error
        self.location = Part(self.spec, self.params).fit(D, y - offset, days)
        return self

    def predict(self, D):
        return np.clip(self.location.predict(D) + operator_level(self.D, self.error, D)["operator_level"].to_numpy(), 0, 1)


def fit_recipe(name, D, y, days, seed):
    """Tune on the given rows and fit."""
    r = RECIPES[name]
    params = M.tune(r, D, y, days, D["block"].to_numpy(), seed, kind=Part, grid=GRIDS.get(r["learner"]))
    return (OffsetPart if r.get("operator_offset") else Part)(r, params).fit(D, y, days)


def load():
    sites, X = A.load_training()
    keep = ~A.new_site_split(sites)[1]
    sites, X = sites[keep].reset_index(drop=True), X[keep].reset_index(drop=True)
    gap = pd.read_parquet(P.MODEL_DIR / "site_features.parquet").set_index("site_id")["baseline_supply_gap"]
    D = X.assign(site_id=sites["site_id"], supply_gap=sites["site_id"].map(gap), x=sites["x"], y=sites["y"], operator=sites["operator"], block=A.spatial_blocks(sites))
    return sites, D, sites["occupancy"].to_numpy(), sites["days"].to_numpy()


def as_new_site(model, train, D):
    """Predictions as candidates get them (src/predict.py): operator unknown, averaged over the training mix, at one year."""
    groups = [f"op_{g}" for g in P.OPERATOR_GROUPS]
    mix = train.groupby("is_dc")[groups].mean()
    Z, out = D.assign(age_days=P.CANDIDATE_AGE_DAYS, operator="new"), np.zeros(len(D))
    for g in groups:
        Z[groups] = np.eye(len(groups), dtype=int)[groups.index(g)]
        out += D["is_dc"].map(mix[g]).to_numpy() * model.predict(Z)
    return out


def saved(name, D, y):
    """Saved predictions of a recipe; fails if they were made for other training sites or another usage target."""
    path = OUT_DIR / f"{name}.parquet"
    p = pd.read_parquet(path)
    first = p[p["repeat"] == p["repeat"].min()].sort_values("row")
    if "site_id" not in p or not np.array_equal(first["site_id"], D["site_id"]) or not np.allclose(first["observed"], y):
        raise ValueError(f"{path} was made for other training data. Delete the folder {OUT_DIR} and run this script again.")
    return p


def run_fold(name, D, y, days, folds, k, r):
    warnings.filterwarnings("ignore")
    tr = folds != k
    model = fit_recipe(name, D[tr], y[tr], days[tr], seed=P.SEED + 100 * r + k)
    return pd.DataFrame({"row": np.flatnonzero(~tr), "repeat": r, "fold": k, "site_id": D.loc[~tr, "site_id"].to_numpy(), "observed": y[~tr],
                         "pred": model.predict(D[~tr]), "pred_new": as_new_site(model, D[tr], D[~tr])})


def run(names, D, y, days, repeats):
    """Run the missing repeats of all recipes in one pool; each recipe is saved as soon as it is complete."""
    tasks, old = [], {}
    folds = {r: A.assign_folds(D["block"].to_numpy(), P.N_FOLDS, P.SEED + r) for r in range(repeats)}
    for n in [m for m in names if "average" not in RECIPES[m]]:  # averages come from the saved parts
        path = OUT_DIR / f"{n}.parquet"
        old[n] = [saved(n, D, y)] if path.exists() else []
        done = set(old[n][0]["repeat"]) if old[n] else set()
        tasks += [(n, k, r) for r in range(repeats) if r not in done for k in range(P.N_FOLDS)]
    t, left = time.time(), pd.Series([n for n, _, _ in tasks]).value_counts().to_dict()
    results = Parallel(n_jobs=P.MODEL_JOBS, return_as="generator")(
        delayed(run_fold)(n, D, y, days, folds[r], k, r) for n, k, r in tasks)
    for (n, _, _), part in zip(tasks, results):
        old[n].append(part)
        left[n] -= 1
        if left[n] == 0:
            pd.concat(old[n], ignore_index=True).to_parquet(OUT_DIR / f"{n}.parquet", index=False)
            print(f"{n} saved after {(time.time() - t) / 60:.1f} min", flush=True)


def within_operator(pred, y, operator, min_sites=20):
    """Rank correlation among sites of the same operator (mean over operators, weighted by sites): pure location skill."""
    g = pd.DataFrame({"p": pred, "y": y, "o": operator})
    g = g[g.groupby("o")["y"].transform("size") >= min_sites].groupby("o")
    rank = g[["p", "y"]].corr("spearman").iloc[0::2, 1].droplevel(1)
    return float(np.average(rank.fillna(0), weights=g.size()))


METRICS = [("new_site", "Rank correlation as new site"), ("spearman", "Rank correlation"), ("within_operator", "Rank correlation within operator"), ("auc_top20", "Area under curve, top 20 %"), ("lift@100", "Lift, best 100"), ("rmse", "Root mean squared error"), ("level", "Mean predicted / observed, as new site")]
BASELINES = ["nearest_neighbours", "supply_gap"]


def baseline(name, D, y):
    """Nearest training sites of the same class (as in src/evaluate.py) or the supply gap, on the same folds."""
    rows = []
    for r in range(P.N_REPEATS):
        frame = pd.DataFrame({"cls": np.where(D["is_dc"] == 1, "DC", "AC"), "x": D["x"], "y": D["y"], "observed": y,
                              "fold": A.assign_folds(D["block"].to_numpy(), P.N_FOLDS, P.SEED + r)})
        score = E.cv_knn(frame) if name == "nearest_neighbours" else D["supply_gap"].fillna(D["supply_gap"].min()).to_numpy()
        rows.append(pd.DataFrame({"repeat": r, "row": np.arange(len(D)), "pred": score, "pred_new": score}))
    return pd.concat(rows)


def pair_table(s):
    """Direct comparison of recipe pairs in the same repeats: mean difference (repeats where the first is better)."""
    head = ["Pair", "Class", "Rank correlation as new site", "Rank correlation", "Within operator", "Root mean squared error"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for a, b in PAIRS:
        if not {a, b} <= set(s["recipe"]):
            continue
        d = s[s["recipe"] == a].set_index(["cls", "repeat"])[["new_site", "spearman", "within_operator", "rmse"]]
        d = (d - s[s["recipe"] == b].set_index(["cls", "repeat"])[d.columns]).dropna()
        for cls in ("AC", "DC"):
            g = d.loc[cls]
            cells = [f"{g[m].mean():+.4f} ({int(((g[m] < 0) if m == 'rmse' else (g[m] > 0)).sum())}/{len(g)})" for m in d.columns]
            lines.append(f"| `{a}` against `{b}` | {cls} | " + " | ".join(cells) + " |")
    return lines + [""]


def scores(names, D, y):
    rows = []
    for n in names:
        if n in BASELINES:
            p = baseline(n, D, y)
        else:
            parts = [saved(m, D, y).set_index(["repeat", "row"])[["pred", "pred_new"]] for m in RECIPES[n].get("average", [n])]
            common = parts[0].index if len(parts) == 1 else parts[0].index.intersection(parts[1].index)
            p = (sum(q.loc[common] for q in parts) / len(parts)).reset_index()
        for r, g in p.groupby("repeat"):
            g = g.sort_values("row")
            pred, new = g["pred"].to_numpy(), g["pred_new"].to_numpy()
            for cls, dc in (("AC", 0), ("DC", 1)):
                m = (D["is_dc"] == dc).to_numpy()
                rows.append({"recipe": n, "repeat": r, "cls": cls, **E.class_metrics(pred[m], y[m], magnitude=True),
                             "new_site": E.class_metrics(new[m], y[m], magnitude=False)["spearman"], "level": new[m].mean() / y[m].mean(),
                             "within_operator": within_operator(pred[m], y[m], D.loc[m, "operator"].to_numpy())})
    return pd.DataFrame(rows)


def report(D, y):
    names = [n for n, r in RECIPES.items() if all((OUT_DIR / f"{m}.parquet").exists() for m in r.get("average", [n]))] + BASELINES
    s = scores(names, D, y)
    ref = s[s["recipe"] == REFERENCE].set_index(["repeat", "cls"])
    lines = ["# Model comparison", "", "Generated by `python src/compare_models.py`. Nested block cross-validation "
             f"({P.BLOCK_M / 1000:.0f} km blocks, {P.N_FOLDS} folds, repeated partitions as listed); every recipe uses the same folds. "
             f"Change = difference to `{REFERENCE}` in the same repeats (repeats where it is better). The sites of the new-site test are left out.", "", DECISION, "", "## Direct comparisons", ""] + pair_table(s)
    for cls in ("AC", "DC"):
        n_sites = int((D["is_dc"] == int(cls == "DC")).sum())
        lines += [f"## {cls} ({n_sites:,} sites)", "", "| Recipe | Repeats | " + " | ".join(h for _, h in METRICS) + " | Change in rank correlation | Change in error |",
                  "|---|---|" + "---|" * (len(METRICS) + 2)]
        table = []
        for n in names:
            g = s[(s["recipe"] == n) & (s["cls"] == cls)].set_index(["repeat", "cls"])
            d, e = (g["spearman"] - ref["spearman"]).dropna(), (g["rmse"] - ref["rmse"]).dropna()
            change = ("–", "–") if n == REFERENCE else (f"{d.mean():+.3f} ({(d > 0).sum()}/{len(d)})", f"{e.mean():+.4f} ({(e < 0).sum()}/{len(e)})")
            if n == "supply_gap":  # a score, not an occupancy: no error
                change = (change[0], "–")
            level = "–" if n == "supply_gap" else f"{g['level'].mean():.2f}"
            table.append((g["new_site"].mean(), f"| {n} | {len(g)} | " + " | ".join(level if m == "level" else "–" if m == "rmse" and n == "supply_gap" else f"{g[m].mean():.4f}" if m == "rmse" else f"{g[m].mean():.3f}" for m, _ in METRICS) + f" | {change[0]} | {change[1]} |"))
        lines += [row for _, row in sorted(table, reverse=True)] + [""]
    lines += ["## Recipes", ""] + [f"- `{n}`: {RECIPES[n]}" for n in names if n in RECIPES]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", nargs="+", choices=list(RECIPES))
    ap.add_argument("--repeats", type=int, default=P.N_REPEATS)
    args = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    _, D, y, days = load()
    run(args.only or list(RECIPES), D, y, days, args.repeats)
    report(D, y)


if __name__ == "__main__":
    main()
