"""Tests of the pure metric functions in src/evaluate.py on tiny synthetic data."""
import math

import numpy as np
import pandas as pd
import pytest

import evaluate as E
import params as P


@pytest.mark.parametrize("n", [5, 10, 11, 23])
def test_top_labels_exact_count_with_ties(n):
    labels = E.top_labels(np.full(n, 0.3))  # all tied
    assert labels.sum() == math.ceil(0.2 * n)


def test_top_labels_picks_highest():
    obs = np.arange(10, dtype=float)
    assert list(np.flatnonzero(E.top_labels(obs))) == [8, 9]


def test_precision_lift_hand_example():
    obs = np.array([0.9, 0.8, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1])  # top 20 % = first two
    score = np.array([10, 1, 9, 2, 3, 4, 5, 6, 7, 8], dtype=float)  # best two scored: site 0 and site 2
    p, lift = E.precision_lift_at_k(score, obs, 2)
    assert p == 0.5
    assert lift == pytest.approx(((0.9 + 0.1) / 2) / obs.mean())


def test_k_larger_than_half_gives_none():
    assert E.precision_lift_at_k(np.arange(10.0), np.arange(10.0), 6) == (None, None)


def test_perfect_score():
    obs = np.linspace(0.01, 0.5, 300)
    m = E.class_metrics(obs, obs, True)
    assert m["spearman"] == pytest.approx(1.0)
    assert m["auc_top20"] == pytest.approx(1.0)
    assert m["mae"] == 0 and m["rmse"] == 0
    assert m["precision@50"] == 1.0


def test_non_magnitude_has_no_mae():
    m = E.class_metrics(np.arange(100.0), np.arange(100.0), False)
    assert m["mae"] is None and m["rmse"] is None


def test_knn_uses_only_same_class_training_and_not_test_site():
    train = pd.DataFrame({"cls": ["AC", "AC", "DC"], "x": [0.0, 10.0, 1.0], "y": [0.0, 0.0, 0.0],
                          "target": [0.2, 0.4, 0.9]})
    test = pd.DataFrame({"cls": ["AC", "DC"], "x": [1.0, 5.0], "y": [0.0, 0.0], "target": [0.99, 0.99]})
    out = E.knn_by_class(train, test, k=5)
    assert out[0] == pytest.approx(0.3)  # AC test: mean of the two AC training sites only
    assert out[1] == pytest.approx(0.9)  # DC test: the only DC training site


def test_cv_knn_leaves_out_own_fold():
    frame = pd.DataFrame({"cls": ["AC"] * 4, "x": [0.0, 1.0, 100.0, 101.0], "y": [0.0] * 4,
                          "observed": [0.1, 0.9, 0.3, 0.5], "fold": [0, 1, 0, 1]})
    out = E.cv_knn(frame)
    assert out[0] == pytest.approx(0.7)  # fold 0 sites are scored from fold 1 only (0.9 and 0.5)
    assert out[1] == pytest.approx(0.2)  # fold 1 sites from fold 0 only (0.1 and 0.3)


def test_summarize_single_repeat_sd_none():
    s = E.summarize([E.class_metrics(np.arange(50.0), np.arange(50.0), True)])
    assert s["spearman"]["mean"] == pytest.approx(1.0) and s["spearman"]["sd"] is None


def test_rule_e_flags_when_not_better():
    good = {m: None for m in E.METRICS}
    table = {"AC": {P.MAIN_VARIANT: {**good, "spearman": 0.5, "auc_top20": 0.8},
                    "knn": {**good, "spearman": 0.6, "auc_top20": 0.7}}}
    flags = E.rule_e(table, "Test")
    assert len(flags) == 1 and "Spearman" in flags[0]


# --- Backtest of the pick rule (optimizer_v1 §8) ---
def test_spaced_picks_keeps_spacing_and_count():
    xy = np.array([[0, 0], [100, 0], [600, 0], [1200, 0], [1250, 0]], float)
    assert E.spaced_picks(range(5), xy, 500, 10) == [0, 2, 3]
    assert E.spaced_picks(range(5), xy, 500, 2) == [0, 2]
    assert E.spaced_picks([4, 3, 2, 1, 0], xy, 500, 10) == [4, 2, 1]  # 3 is 50 m from 4; 1 is exactly 500 m from 2


def test_backtest_perfect_model_beats_random():
    flat = [1 / 24] * 24
    profile = {"day_weights": {"weekday": 5 / 7, "weekend": 2 / 7}, "profiles": {c: {"weekday": flat, "weekend": flat} for c in ("AC", "DC")}}
    rng = np.random.default_rng(0)
    n = 60
    occ = rng.uniform(0.02, 0.4, n)
    test = pd.DataFrame({"cls": "AC", "x": np.arange(n) * 1000.0, "y_coord": 0.0, "y": occ, P.MAIN_VARIANT: occ,
                         "knn": 0.42 - occ, "supply_gap": rng.random(n)})
    bt = E.backtest(test, profile, draws=20)
    rows = bt["AC"]["rows"]
    assert bt["AC"]["k"] == math.ceil(P.TOP_SHARE * n)
    model, rnd = rows["model (pick rule)"], rows["random (mean of 20)"]
    assert model["picks"] == bt["AC"]["k"]
    assert model["mean_occupancy"] > rnd["mean_occupancy"] > rows["nearest neighbours"]["mean_occupancy"]
    assert model["mean_lifetime_profit"] >= rows["all test sites"]["mean_lifetime_profit"]
    assert "DC" not in bt


def test_newsite_ranges_contain_the_score_and_rank_a_perfect_model_first():
    rng = np.random.default_rng(0)
    n = 120
    y = rng.random(2 * n)
    test = pd.DataFrame({"cls": ["AC"] * n + ["DC"] * n, "x": rng.uniform(0, 5e4, 2 * n), "y_coord": rng.uniform(0, 5e4, 2 * n),
                         "y": y, E.P.MAIN_VARIANT: y, "knn": rng.random(2 * n), "supply_gap": rng.random(2 * n)})
    ranges = E.newsite_ranges(test, draws=50)
    for cls in ("AC", "DC"):
        assert ranges[cls][E.P.MAIN_VARIANT]["spearman"][0] == pytest.approx(1)
        value, low, high = ranges[cls]["nearest neighbours"]["spearman"]
        assert low <= value <= high
        assert ranges[cls]["nearest neighbours"]["gain"][1] > 0
        assert "as in the app" not in ranges[cls]  # column missing: row left out
