"""Training sites, candidates and cells must get their features from the same function (v1 §4, §9).

Run: python -m pytest tests/test_features.py   (loads every feature source once, about a minute)
"""
import numpy as np
import pandas as pd
import pytest

import features as F
import params as P

MODEL = P.MODEL_DIR


def test_parking_kind_and_fee_rules():
    assert F.parking_kind("surface") == "surface"
    assert F.parking_kind(None, "ON_STREET") == "street"
    assert F.parking_kind("underground") == "garage"
    assert F.parking_kind(None, None) == "unknown"
    assert F.fee_value("yes") == "yes"
    assert F.fee_value("Mo-Fr 8:00-17:00") == "unknown"
    assert F.fee_value(None, True) == "yes"


def test_monotone_vector_only_on_competition_features():
    cols = F.feature_columns()
    cst = F.monotonic_constraints(cols)
    constrained = {c for c, v in zip(cols, cst) if v != 0}
    assert constrained == set(F.COMPETITION_DIRECTION)
    assert all(v in (-1, 0, 1) for v in cst)


def test_optional_groups_only_add_columns():
    base = F.feature_columns([])
    every = F.feature_columns(list(F.EXTRA_GROUP_COLUMNS))
    assert [c for c in every if c in base] == base
    assert set(every) - set(base) == {c for cols in F.EXTRA_GROUP_COLUMNS.values() for c in cols}
    with pytest.raises(ValueError):
        F.feature_columns(["no_such_group"])


@pytest.fixture(scope="module")
def ctx():
    return F.load_context()


@pytest.fixture(scope="module")
def tables():
    needed = ["sites", "site_features", "candidates", "candidate_features"]
    if not all((MODEL / f"{n}.parquet").exists() for n in needed):
        pytest.skip("Run python src/prepare.py first")
    return {n: pd.read_parquet(MODEL / f"{n}.parquet") for n in needed}


def test_saved_tables_match_feature_columns(tables):
    cols = F.feature_columns()
    for name in ["site_features", "candidate_features"]:
        assert [c for c in tables[name].columns if c in cols] == cols, name


def test_same_place_same_location_features(ctx, tables):
    """A training site scored as a candidate (same coordinates) gets identical location features."""
    sites = tables["sites"].sample(200, random_state=0)
    as_site = F.build_features(sites, ctx)
    as_candidate = F.build_features(
        sites[["lat", "lon", "is_dc", "parking_kind", "fee"]].assign(age_days=P.CANDIDATE_AGE_DAYS, operator_group="other"), ctx)
    location = [c for c in F.feature_columns() if not c.startswith(("op_", "age_days"))]
    pd.testing.assert_frame_equal(as_site[location].reset_index(drop=True), as_candidate[location].reset_index(drop=True))


def test_saved_features_reproducible(ctx, tables):
    """Recomputing features for stored rows gives the stored values (no hidden state between the pipeline runs)."""
    cols = F.feature_columns()
    for rows, feats, key in [("sites", "site_features", "site_id"), ("candidates", "candidate_features", "cand_id")]:
        sample = tables[rows].sample(300, random_state=1)
        if rows == "candidates":
            sample = sample.assign(is_dc=sample["cls"] == "DC", age_days=P.CANDIDATE_AGE_DAYS, operator_group="other")
        fresh = F.build_features(sample, ctx).reset_index(drop=True)
        stored = tables[feats].set_index(key).loc[sample[key], cols].reset_index(drop=True)
        pd.testing.assert_frame_equal(fresh, stored, check_dtype=False)


def test_own_points_excluded_from_competition(ctx, tables):
    """Competition counts leave out register points within OWN_SITE_M, so a site does not compete with itself."""
    X = tables["site_features"]
    assert (X["points_500m"] >= 0).all() and (X["dist_station_m"] > P.OWN_SITE_M).all()


def test_feature_ranges(tables):
    for name in ["site_features", "candidate_features"]:
        X = tables[name]
        assert X["residents_1km"].between(0, 100_000).all()
        assert X["dist_major_road_m"].between(0, P.MAX_DISTANCE_M).all()
        assert X["house_share_1km"].dropna().between(0, 1).all()
        assert X["residents_1km"].isna().mean() == 0


def test_same_class_station_m_uses_only_stations_of_the_candidates_class():
    """Existing-station spacing input: an AC candidate on a DC site still measures to the nearest AC station."""
    reg = pd.DataFrame({"lat": [48.0, 48.0], "lon": [9.0, 9.01], "is_dc": [True, False]})
    reg[["x", "y"]] = F._xy(reg["lat"], reg["lon"])
    d = F.same_class_station_m([48.0, 48.0], [9.0, 9.0], [False, True], reg=reg)
    assert 700 < d[0] < 800  # AC candidate: 0.01 degree of longitude at 48 N is about 744 m to the AC station
    assert d[1] < 1  # DC candidate on the DC station: no own-site exclusion
