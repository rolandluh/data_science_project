"""Tests of the pure functions in src/validate.py on tiny synthetic data."""
import math

import numpy as np
import pytest

import validate as V


def _bins(rows):
    return [{"lo": lo, "hi": hi, "sites_per_repeat": n, "mae": m} for lo, hi, n, m in rows]


def test_threshold_stops_at_first_unacceptable_bin():
    bins = _bins([(0, 250, 50, 0.10), (250, 500, 50, 0.10), (500, 1000, 50, 0.11), (1000, 2000, 50, 0.12),
                  (2000, 3000, 50, 0.20), (3000, 5000, 50, 0.10)])  # last bin is fine again but comes after a bad one
    assert V.choose_low_confidence(bins, 0.10, 30, 1.25) == 2000


def test_threshold_needs_enough_sites():
    bins = _bins([(0, 500, 50, 0.10), (500, 1000, 50, 0.10), (1000, 2000, 10, 0.10), (2000, 3000, 50, 0.10)])
    assert V.choose_low_confidence(bins, 0.10, 30, 1.25) == 1000


def test_threshold_never_below_floor():
    bins = _bins([(0, 250, 50, 0.10), (250, 500, 50, 0.50), (500, 1000, 50, 0.10)])
    assert V.choose_low_confidence(bins, 0.10, 30, 1.25) == 1000
    assert V.choose_low_confidence(_bins([(0, 250, 1, 0.1)]), 0.10, 30, 1.25) == 1000


def test_threshold_open_last_bin_uses_lower_edge():
    bins = _bins([(0, 1000, 50, 0.10), (1000, 5000, 50, 0.11), (5000, 1e9, 50, 0.12)])
    assert V.choose_low_confidence(bins, 0.10, 30, 1.25) == 5000


def test_threshold_nan_mae_is_unacceptable():
    bins = _bins([(0, 1000, 50, 0.10), (1000, 2000, 50, float("nan")), (2000, 3000, 50, 0.10)])
    assert V.choose_low_confidence(bins, 0.10, 30, 1.25) == 1000


def test_standardized_mean_difference():
    a, b = [1.0, 2.0, 3.0], [2.0, 3.0, 4.0]  # both sd 1
    assert V.standardized_mean_difference(a, b) == pytest.approx(-1.0)
    assert V.standardized_mean_difference(b, a) == pytest.approx(1.0)
    assert V.standardized_mean_difference([1, np.nan, 3], [2, 3, 4]) == pytest.approx(-1.0 / math.sqrt(1.5))  # nan dropped
    assert math.isnan(V.standardized_mean_difference([1, 1, 1], [1, 1, 1]))
    assert math.isnan(V.standardized_mean_difference([1.0], [1.0, 2.0]))


def test_rises_count_feature():
    assert not V.rises_with_competition([0.30, 0.25, 0.20, 0.20], -1)  # falling: fine
    assert V.rises_with_competition([0.20, 0.25, 0.20], -1)  # rises between points
    assert V.rises_with_competition([0.20, 0.2005, 0.2015, 0.2025, 0.2035], -1)  # small steps, total above tolerance
    assert not V.rises_with_competition([0.20, 0.201, 0.2005], -1)  # below tolerance


def test_rises_distance_feature_opposite_direction():
    assert not V.rises_with_competition([0.20, 0.25, 0.30], 1)  # more distance, higher: expected
    assert V.rises_with_competition([0.30, 0.25, 0.30], 1)  # drops with more distance: violation
    assert V.rises_with_competition([0.20, 0.25, 0.30], -1)  # same curve is a violation for a count feature


def test_nearest_training_distance_excludes_same_fold():
    xy = [[0, 0], [10, 0], [100, 0], [1000, 0]]
    folds = [0, 0, 1, 1]
    d = V.nearest_training_distance(xy, folds)
    # site 0: other fold = x 100 and 1000 -> 100 (not 10, which is the same fold)
    assert d[0] == pytest.approx(100)
    assert d[1] == pytest.approx(90)
    assert d[2] == pytest.approx(90)
    assert d[3] == pytest.approx(990)


def test_resolve_groups_covers_all_features_and_fails_on_unknown():
    import features as F
    groups = V.resolve_groups(F.feature_columns())
    assert sorted(c for cols in groups.values() for c in cols) == sorted(F.feature_columns())
    with pytest.raises(ValueError):
        V.resolve_groups(F.feature_columns() + ["brand_new_feature"])


def test_clean_replaces_nan():
    assert V.clean({"a": float("nan"), "b": np.float64(1.5), "c": [np.int64(2)]}) == {"a": None, "b": 1.5, "c": [2]}


# --- Erlang calibration (optimizer_v1 §4) ---
def _flat_profile():
    w = [1 / 24] * 24
    return {"day_weights": {"weekday": 5 / 7, "weekend": 2 / 7}, "profiles": {c: {"weekday": w, "weekend": w} for c in ("AC", "DC")}}


def test_erlang_calibration_zero_error_when_sites_follow_erlang():
    import optimize as O
    import pandas as pd
    profile = _flat_profile()
    D = np.array([6.0, 20.0, 45.0])
    S = O.served_curves(D, np.ones(1), O.hour_slots(profile, "AC"), 6)[:, 0, :]
    sites = pd.DataFrame({"cls": "AC", "s_full": D, "s_2": S[:, 2], "s_4": S[:, 4], "s_6": S[:, 6]})
    cal = V.erlang_calibration(sites, profile)
    assert cal["DC"] is None  # no large DC sites
    for k in (2, 4, 6):
        assert cal["AC"][k]["sites"] == 3
        assert abs(cal["AC"][k]["rel_error_median"]) < 1e-12
        assert cal["AC"][k]["share_within_10pct"] == 1.0
    assert cal["AC"][2]["erlang_median"] < cal["AC"][4]["erlang_median"] < cal["AC"][6]["erlang_median"] <= 1


def test_erlang_calibration_sign_when_virtual_curve_serves_more():
    import pandas as pd
    profile = _flat_profile()
    sites = pd.DataFrame({"cls": ["DC"], "s_full": [30.0], "s_2": [30.0], "s_4": [30.0], "s_6": [30.0]})
    cal = V.erlang_calibration(sites, profile)
    assert cal["DC"][2]["rel_error_median"] < 0  # Erlang serves less than a virtual station that never turns anyone away
