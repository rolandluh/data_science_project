"""Season correction of the target (src/prepare.py)."""
import numpy as np
import pandas as pd

import prepare


def test_day_levels_ignore_stations_joining_late():
    """Day 2 is twice as busy; a quiet station joins on day 2. The level must be 1:2, not pulled down by the newcomer."""
    rows = [("a", 1, 2.0), ("b", 1, 4.0), ("a", 2, 4.0), ("b", 2, 8.0), ("quiet", 2, 0.4)]
    daily = pd.DataFrame(rows, columns=["id", "date", "charging_point_hours"]).assign(capacity_point_hours=24.0)
    level = prepare.day_levels(daily)
    assert np.isclose(level.mean(), 1) and np.isclose(level[2] / level[1], 2)


def test_stuck_days_need_a_long_run_without_sessions():
    """Three full days without a new session are stuck; two such days, or a day with a session, are not."""
    rows = [("a", d, 0, 24.0) for d in (1, 2, 3)] + [("a", 4, 1, 24.0)] + [("b", d, 0, 24.0) for d in (1, 2)] + [("b", 3, 0, 0.0)]
    daily = pd.DataFrame(rows, columns=["id", "day", "session_starts", "charging_point_hours"]).assign(observed_hours=24.0)
    daily["date"] = pd.Timestamp("2026-06-01") + pd.to_timedelta(daily["day"], unit="D")
    assert prepare.stuck_days(daily, 3).tolist() == [True] * 3 + [False] * 4

def test_idle_gaps_fill_only_quiet_gaps_after_the_switch():
    """A gap after an idle day is filled with zero usage; a gap after a charging day, or before the switch, is not."""
    def days(sid, start, offsets, charging):
        return pd.DataFrame({"id": sid, "date": pd.Timestamp(start) + pd.to_timedelta(offsets, unit="D"), "charging_point_hours": charging})
    full = [days(f"s{i}", "2026-07-01", range(80), 5.0) for i in range(5)]  # stations without gaps: the feed runs every day
    gaps = [days("idle", "2026-09-01", [0, 1, 5], 0.0), days("busy", "2026-09-01", [0, 1, 5], 5.0), days("early", "2026-07-10", [0, 1, 5], 0.0)]
    daily = pd.concat(full + gaps, ignore_index=True).assign(mean_points=2.0, capacity_point_hours=48.0, observed_hours=24.0, session_starts=1)
    out = prepare.idle_gaps(daily)
    assert set(out["id"]) == {"idle"} and out["date"].dt.day.tolist() == [3, 4, 5]
    assert (out["charging_point_hours"] == 0).all() and (out["capacity_point_hours"] == 48).all()
