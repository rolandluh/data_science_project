"""The demand model: learners, tuning and spatial folds, shared by src/analyze.py and src/compare_models.py.

A model variant (params.VARIANTS) is the plain mean of one or more parts. A part is one learner, fitted for both power
classes together or separately (per_class), on the occupancy or its square root (target "sqrt": predictions are squared
and rescaled to the training mean per class, so the level stays an occupancy). With "monotone", more competition can
never raise a prediction; the mean of monotone parts keeps that property.
"""
import numpy as np
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.model_selection import ParameterGrid

import features as F
import params as P

COLUMNS = F.feature_columns()


def spatial_blocks(sites, size=P.BLOCK_M):
    """Grid square (default 2 km) of each site; AC and DC parts of one location share the square (and so the fold)."""
    centre = sites.groupby("cluster")[["x", "y"]].transform("mean")
    bx = np.floor(centre["x"] / size).astype(int).astype(str)
    by = np.floor(centre["y"] / size).astype(int).astype(str)
    return (bx + "_" + by).to_numpy()


def assign_folds(blocks, n_folds, seed):
    """Random assignment of whole blocks to folds (v1 §8)."""
    unique = np.unique(blocks)
    order = np.random.default_rng(seed).permutation(len(unique))
    fold_of = dict(zip(unique[order], np.arange(len(unique)) % n_folds))
    return np.array([fold_of[b] for b in blocks])


def make_learner(name, params, columns, monotone, threads):
    cst = F.monotonic_constraints(columns) if monotone else None
    if name == "rf":
        return RandomForestRegressor(n_estimators=P.N_TREES, monotonic_cst=cst, n_jobs=threads, random_state=P.SEED, **params)
    if name == "extra":
        return ExtraTreesRegressor(n_estimators=P.N_TREES, monotonic_cst=cst, n_jobs=threads, random_state=P.SEED, **params)
    if name == "hist":
        return HistGradientBoostingRegressor(monotonic_cst=cst, early_stopping=False, random_state=P.SEED, **params)
    raise ValueError(f"Unknown learner '{name}'")


class Part:
    """One learner with fixed settings. fit and predict take a table that has the feature columns."""

    learner = staticmethod(make_learner)

    def __init__(self, spec, params, monotone=True, threads=1):
        self.spec, self.params, self.monotone, self.threads = spec, params, monotone, threads

    def matrix(self, D):
        return D[COLUMNS]

    def weights(self, days):
        """sqrt(valid days): a mean over more days is more reliable (v1 §10)."""
        return np.sqrt(np.asarray(days, float))

    def _groups(self, D):
        if self.spec.get("per_class"):
            return [(dc, (D["is_dc"] == dc).to_numpy()) for dc in (0, 1)]
        return [("all", np.ones(len(D), bool))]

    def _back(self, z):
        return np.clip(z, 0, None) ** 2 if self.spec.get("target") == "sqrt" else np.asarray(z, float)

    def fit(self, D, y, days):
        X, w = self.matrix(D), self.weights(days)
        target = np.sqrt(y) if self.spec.get("target") == "sqrt" else y
        self.models, self.scale = {}, {0: 1.0, 1: 1.0}
        for group, rows in self._groups(D):
            m = self.learner(self.spec["learner"], self.params, list(X.columns), self.monotone, self.threads)
            self.models[group] = m.fit(X[rows], target[rows], **self.fit_arguments(w[rows]))
            for dc in (0, 1):
                sel = rows & (D["is_dc"] == dc).to_numpy()
                if self.spec.get("target") == "sqrt" and sel.any():
                    self.scale[dc] = y[sel].mean() / self._back(m.predict(X[sel])).mean()
        return self

    def fit_arguments(self, w):
        return {"sample_weight": w}

    def predict(self, D):
        X, out = self.matrix(D), np.zeros(len(D))
        for group, rows in self._groups(D):
            if rows.any():
                out[rows] = self._back(self.models[group].predict(X[rows]))
        return np.clip(out * D["is_dc"].map(self.scale).to_numpy(), 0, 1)


def tune(spec, D, y, days, blocks, seed, monotone=True, threads=1, kind=Part, grid=None):
    """Settings with the lowest squared error over P.INNER_FOLDS block folds (at most P.TUNE_CONFIGS of the grid)."""
    grid = list(ParameterGrid(grid or P.MODEL_GRIDS[spec["learner"]]))
    if len(grid) > P.TUNE_CONFIGS:
        grid = [grid[i] for i in np.random.default_rng(seed).choice(len(grid), P.TUNE_CONFIGS, replace=False)]
    folds, table = assign_folds(blocks, P.INNER_FOLDS, seed), []
    for params in grid:
        errors = []
        for k in range(P.INNER_FOLDS):
            tr = folds != k
            pred = kind(spec, params, monotone, threads).fit(D[tr], y[tr], days[tr]).predict(D[~tr])
            errors.append(((pred - y[~tr]) ** 2).mean())
        table.append({"params": params, "mse": float(np.mean(errors))})
    return min(table, key=lambda t: t["mse"])["params"]


class Average:
    """Plain mean of fitted parts."""

    def __init__(self, parts):
        self.parts, self.feature_names_in_ = parts, np.array(COLUMNS)

    def predict(self, D):
        return np.mean([p.predict(D) for p in self.parts], axis=0)


def tune_variant(variant, D, y, days, blocks, seed, threads=1):
    """Tuned settings for every part of a variant."""
    v = P.VARIANTS[variant]
    return [tune(spec, D, y, days, blocks, seed, v["monotone"], threads) for spec in v["parts"]]


def fit_variant(variant, params, D, y, days, threads=-1):
    v = P.VARIANTS[variant]
    return Average([Part(spec, p, v["monotone"], threads).fit(D, y, days) for spec, p in zip(v["parts"], params)])
