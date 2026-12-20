"""Hourly profile normalization (src/extract_profile.py, optimizer_v1 §4)."""
import pandas as pd
import pytest

import extract_profile as XP
import params as P


def _frames(charging, days):
    hours = pd.DataFrame([(c, w, h, v) for (c, w, h), v in charging.items()], columns=["cls", "weekend", "hour", "charging_h"])
    counts = pd.DataFrame([(c, w, d) for (c, w), d in days.items()], columns=["cls", "weekend", "days"])
    return hours, counts


def test_hour_profile_normalization_and_hand_case():
    # AC: 10 weekday station-days with 2 point-hours at 18:00, 4 weekend days without charging
    # DC: charging spread over the day on both day types
    charging = {("AC", False, 18): 20.0, ("AC", True, 18): 0.0}
    charging.update({("DC", w, h): 1.0 + h + 3 * w for w in (False, True) for h in range(24)})
    hours, counts = _frames(charging, {("AC", False): 10, ("AC", True): 4, ("DC", False): 50, ("DC", True): 20})
    prof = XP.hour_profile(hours, counts)
    assert prof["AC"]["weekday"][18] == pytest.approx(7 / 5)
    assert sum(prof["AC"]["weekend"]) == 0
    for cls in ("AC", "DC"):
        p = prof[cls]
        assert len(p["weekday"]) == len(p["weekend"]) == 24
        total = P.DAY_WEIGHTS["weekday"] * sum(p["weekday"]) + P.DAY_WEIGHTS["weekend"] * sum(p["weekend"])
        assert total == pytest.approx(1, abs=1e-12)
        assert min(p["weekday"] + p["weekend"]) >= 0


def test_hour_profile_needs_both_classes():
    hours, counts = _frames({("AC", False, 1): 1.0}, {("AC", False): 1, ("AC", True): 1})
    with pytest.raises(ValueError, match="DC"):
        XP.hour_profile(hours, counts)


def test_load_profile_names_the_step_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "PROFILE_OUT", tmp_path / "missing.json")
    with pytest.raises(FileNotFoundError, match="extract_profile.py"):
        XP.load_profile()
