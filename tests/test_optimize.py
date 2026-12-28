"""Erlang marginal-pair sizing, lifetime profit and optimizer (src/optimize.py, optimizer_v1 §4-§6) and its
agreement with the page's app/js/optimizer.js."""
import json
import shutil
import subprocess

import numpy as np
import pytest

import optimize as O
import params as P

FLAT = {"day_weights": P.DAY_WEIGHTS, "profiles": {c: {"weekday": [1 / 24] * 24, "weekend": [1 / 24] * 24} for c in ("AC", "DC")}}
# Peaky profile: weekday evenings busy, weekends quieter; normalized to 5/7 sum(weekday) + 2/7 sum(weekend) = 1
_wd = np.array([0.2] * 7 + [1.0] * 10 + [2.5] * 4 + [0.6] * 3)
_we = 0.6 * _wd
_scale = P.DAY_WEIGHTS["weekday"] * _wd.sum() + P.DAY_WEIGHTS["weekend"] * _we.sum()
PEAKY = {"day_weights": P.DAY_WEIGHTS, "profiles": {c: {"weekday": list(_wd / _scale), "weekend": list(_we / _scale)} for c in ("AC", "DC")}}
SLOTS = O.hour_slots(PEAKY, "AC")
GROWTH_OFF = {"on": False, "rate": 0.05, "factors": None}
GROWTH_5 = {"on": True, "rate": 0.05, "factors": None}


def _settings(**kw):
    s = {"cost": O.cost_settings("AC"), "slots": SLOTS, "growth": GROWTH_5, "maxPoints": 8, "spacing": 2000, "budget": 150_000}
    return {**s, **kw}


def _cand(i, occ, lat=48.5, lon=9.0, kreis="08416"):
    D, sat = O.offered_demand([occ], SLOTS)
    return {"id": i, "lat": lat, "lon": lon, "demand": float(D[0]), "sat": bool(sat[0]), "kreis": kreis}


def test_annuity_and_investment_examples():
    assert O.annuity_factor(0.04, 8) == pytest.approx(0.14853, abs=1e-5)
    assert O.annuity_factor(0, 8) == 1 / 8
    assert O.investment(2, O.cost_settings("AC")) == pytest.approx(11_000)  # charging_cost_table.md
    assert O.investment(2, O.cost_settings("DC")) == pytest.approx(155_000)
    assert O.investment(8, O.cost_settings("AC")) == pytest.approx(3_000 + 1_740 + 8 * 4_000)
    assert O.investment(10, O.cost_settings("DC")) == pytest.approx(200_000 + 10 * 60_000)  # 10-point hub site cost


def test_erlang_b_known_values():
    served = O.erlang_served(1.0, 2)
    assert served[1] == pytest.approx(0.5)  # B(1, 1) = 0.5
    assert served[2] == pytest.approx(0.8)  # B(2, 1) = 0.5 / 2.5 = 0.2
    assert O.erlang_served(0.0, 3).tolist() == [0, 0, 0, 0]


def test_served_rises_with_points_and_demand_with_shrinking_steps():
    S = O.served_curves([5.0, 20.0], np.ones(1), SLOTS, 10)[:, 0, :]
    steps = np.diff(S, axis=1)
    assert (steps > 0).all() and (np.diff(steps, axis=1) <= 1e-12).all()
    assert (S[1, 1:] > S[0, 1:]).all()
    assert (S[:, -1] <= np.array([5.0, 20.0]) + 1e-9).all()  # never serves more than is offered


@pytest.mark.parametrize("slots", [O.hour_slots(FLAT, "AC"), SLOTS])
def test_inversion_returns_predicted_served(slots):
    occ = np.array([0.0, 0.01, 0.2, 0.5, 0.9])
    D, sat = O.offered_demand(occ, slots)
    assert not sat.any()
    assert O.served_curves(D, np.ones(1), slots, 2)[:, 0, 2] == pytest.approx(occ * 48, abs=1e-6)
    assert (D >= occ * 48 - 1e-9).all()  # offered demand includes the drivers a full site turned away


def test_saturation_cap_flags():
    D, sat = O.offered_demand([0.97, 0.95, 0.5], SLOTS)
    assert sat.tolist() == [True, True, False]
    assert O.served_curves(D[:1], np.ones(1), SLOTS, 2)[0, 0, 2] == pytest.approx(P.SATURATION_SHARE * 48, abs=1e-6)


def test_zero_occupancy_is_never_profitable():
    s = _settings()
    cands = [_cand(1, 0.0)]
    res = O.optimize(cands, s)
    assert res["picks"] == [] and res["profitable"] == 0
    site = O.site_of(O.prepare_sites(cands, s), 0, cands[0], s)
    assert site["hoursPerPoint"] == 0 and site["turnAway"] == 0 and site["payback"] is None


def test_growth_off_npv_equals_annual_profit_over_annuity():
    s = _settings(growth=GROWTH_OFF)
    cands = [_cand(1, 0.3)]
    site = O.site_of(O.prepare_sites(cands, s), 0, cands[0], s)
    c = s["cost"]
    annual = site["margin"] - site["running"] - site["investment"] * O.annuity_factor(c["rate"], c["lifetime"])
    assert site["profit"] == pytest.approx(annual, rel=1e-12)
    assert site["npv"] == pytest.approx(annual / O.annuity_factor(c["rate"], c["lifetime"]), rel=1e-12)


def test_kreis_growth_interpolation():
    growth = {"on": True, "rate": 0.05, "factors": {"08416": {"2030": 1.4, "2035": 2.0}}}
    g = O.growth_path(10, growth, "08416")  # 2027 .. 2036
    assert g[1] == pytest.approx(1.2) and g[7] == pytest.approx(1.88) and g[9] == pytest.approx(2.0)
    assert O.growth_path(3, growth, "08999") == pytest.approx([1.05, 1.05 ** 2, 1.05 ** 3])  # Kreis without factors: rate
    assert O.growth_path(3, GROWTH_OFF).tolist() == [1, 1, 1]


def _workbook(path, rows):
    import pandas as pd  # noqa: PLC0415
    cols = ["ars", "kreis", "factor_2030", "factor_2035", "factor_state_supply_2030", "factor_state_supply_2035",
            "points_total_2026", "points_added_per_year"]
    pd.DataFrame(rows, columns=cols).to_excel(path, sheet_name="kreise", index=False)
    return path


def test_kreis_factors_from_workbook(tmp_path):
    path = _workbook(tmp_path / "f.xlsx", [["08", "Baden-Württemberg", 0.85, 1.09, 0.85, 1.09, 60000, 5860.4],
                                           ["08111", "Stuttgart", 0.6852, 0.6912, 0.7112, 0.75, 3000, 200],
                                           ["08416", "Tübingen", 1.2, 1.5, 1.1, 1.4, 900, 80]])
    own = O.kreis_factors(["08111", "08416"], "kreis", path)
    assert own == {"08111": {"2030": 0.685, "2035": 0.691}, "08416": {"2030": 1.2, "2035": 1.5}}  # state row dropped
    assert O.kreis_factors(None, "state", path)["08111"] == {"2030": 0.711, "2035": 0.75}
    assert O.supply_summary(path) == {"points_2026": 60000, "added_per_year": 5860, "trend_years": P.SUPPLY_TREND_YEARS,
                                      "trend": P.KREIS_SUPPLY_TREND}
    with pytest.raises(ValueError, match="lacks 1 BW Kreise"):
        O.kreis_factors(["08111", "08999"], "kreis", path)
    with pytest.raises(ValueError, match="must be 'kreis' or 'state'"):
        O.kreis_factors(None, "bw", path)
    assert O.kreis_factors(None, "kreis", tmp_path / "missing.xlsx") is None  # flat rate fallback


def test_kreis_factors_reject_missing_or_non_positive(tmp_path):
    path = _workbook(tmp_path / "f.xlsx", [["08111", "Stuttgart", 0.0, 0.69, 0.71, 0.75, 3000, 200]])
    with pytest.raises(ValueError, match="positive"):
        O.kreis_factors(None, "kreis", path)


def test_break_even_uses_the_median_kreis():
    c = O.cost_settings("AC")
    factors = {"a": {"2030": 0.6, "2035": 0.8}, "b": {"2030": 0.9, "2035": 1.1}, "c": {"2030": 1.5, "2035": 2.0}}
    with_factors = O.break_even_occupancy(c, SLOTS, {"on": True, "rate": 0.05, "factors": factors})
    median_only = O.break_even_occupancy(c, SLOTS, {"on": True, "rate": 0.05, "factors": {"b": factors["b"]}})
    flat = O.break_even_occupancy(c, SLOTS, GROWTH_5)
    assert with_factors == pytest.approx(median_only) and with_factors != pytest.approx(flat)


@pytest.mark.skipif(not P.FUTURE_FACTORS_XLSX.exists(), reason="scenario workbook not built")
def test_real_workbook_covers_every_kreis():
    import geopandas as gpd  # noqa: PLC0415
    ags = gpd.read_file(P.PROCESSED / "kreise_bw.geojson")["AGS"] if (P.PROCESSED / "kreise_bw.geojson").exists() else None
    factors = O.kreis_factors(ags)
    assert len(factors) == 44
    assert all(0.3 < f[str(y)] < 3 for f in factors.values() for y in P.SCENARIO_YEARS)  # plausible range


def test_best_size_is_argmax_npv_and_ties_take_smaller():
    s = _settings(cost={**O.cost_settings("DC")}, slots=O.hour_slots(PEAKY, "DC"), maxPoints=12)
    cands = [{"id": i, "lat": 48.5, "lon": 9.0, "demand": d} for i, d in enumerate([5.0, 30.0, 80.0, 200.0])]
    prep = O.prepare_sites(cands, s)
    table = O.npv_table(prep["S"], s["cost"], O.sizes(12))
    assert prep["n"].tolist() == [O.sizes(12)[j] for j in table.argmax(axis=1)]
    assert len(set(prep["n"].tolist())) > 1  # the busier sites get more points
    free = {**s["cost"], "point_eur": 0, "running_eur": 0, "grid_eur_per_kw": 0}
    tie = O.prepare_sites([{"id": 9, "lat": 48.5, "lon": 9.0, "demand": 0.0}], {**s, "cost": free})
    assert tie["n"].tolist() == [2]


def test_expansion_year_hand_case():
    s = _settings(cost=O.cost_settings("DC"), slots=O.hour_slots(PEAKY, "DC"), maxPoints=12,
                  growth={"on": True, "rate": 0.25, "factors": None})
    cands = [{"id": 1, "lat": 48.5, "lon": 9.0, "demand": 20.0}]
    prep = O.prepare_sites(cands, s)
    site = O.site_of(prep, 0, cands[0], s)
    n, S, c = site["n"], prep["S"][0], s["cost"]
    assert n + 2 <= 12  # the next pair must fit under the cap, else there is no expansion year by design
    m, a = O.margin_per_hour(c), O.annuity_factor(c["rate"], c["lifetime"])
    need = (O.investment(n + 2, c) - O.investment(n, c)) * a + 2 * c["running_eur"]
    years = [t + 1 for t in range(S.shape[0]) if 365 * m * (S[t, n + 2] - S[t, n]) >= need]
    assert site["expansionYear"] == (years[0] if years else None)
    assert site["expansionYear"] is not None  # 25 % growth makes the next pair pay within the lifetime


def test_odd_and_tiny_caps():
    cands = [_cand(1, 0.6)]
    one = O.site_of(O.prepare_sites(cands, _settings(maxPoints=1)), 0, cands[0], _settings(maxPoints=1))
    assert one["n"] == 1 and one["expansionYear"] is None and one["pairs"] == []
    s5 = _settings(maxPoints=5, cost={**O.cost_settings("AC"), "point_eur": 0, "running_eur": 0})
    five = O.site_of(O.prepare_sites(cands, s5), 0, cands[0], s5)
    assert five["n"] == 4 and five["expansionYear"] is None and five["capped"]


def test_override_above_cap():
    s = _settings(overrides={1: 14})
    cands = [_cand(1, 0.3)]
    prep = O.prepare_sites(cands, s)
    site = O.site_of(prep, 0, cands[0], s)
    assert prep["S"].shape[2] == 17 and site["n"] == 14 and site["override"]
    assert site["expansionYear"] is None and [p["k"] for p in site["pairs"]] == [2, 4, 6, 8, 10, 12, 14]


def _case(seed=3, n=400):
    rng = np.random.default_rng(seed)
    occ = rng.beta(2, 7, n)
    D, sat = O.offered_demand(occ, SLOTS)
    kreise = ["08416", "08115", "08111"]
    cands = [{"id": i, "lat": float(48.0 + rng.random() * 0.5), "lon": float(8.5 + rng.random() * 0.7),
              "demand": float(D[i]), "sat": bool(sat[i]), "kreis": kreise[i % 3]} for i in range(n)]
    return cands, _settings(overrides={5: 6, 7: 14})


def test_greedy_respects_budget_spacing_and_profit():
    cands, s = _case()
    res = O.optimize(cands, s)
    assert res["picks"] and res["used"] <= s["budget"]
    assert all(p["npv"] > 0 for p in res["picks"])
    picks = res["picks"]
    for i, a in enumerate(picks):
        for b in picks[i + 1:]:
            assert O.distance_m(a["lat"], a["lon"], b["lat"], b["lon"]) >= s["spacing"]
    ratios = [p["ratio"] for p in picks]
    assert ratios == sorted(ratios, reverse=True)


def test_never_picks_unprofitable_and_handles_an_empty_area():
    cands, s = _case()
    assert O.optimize(cands, {**s, "cost": {**s["cost"], "price": 0.0}})["picks"] == []
    empty = O.optimize([], s)
    assert empty["picks"] == [] and empty["inArea"] == 0 and empty["used"] == 0


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
@pytest.mark.parametrize("rate", [-0.05, 0.0, 0.02, 0.2, None])
def test_served_hours_of_the_valuation_window_match_python(rate):
    """Demand growth slider: same served hours as the Erlang curves of optimize.py, never above 24 h per point. The page's
    scenario (here uneven growth) is tilted to the chosen average; its own average (None) changes nothing."""
    path = np.array([1.1, 1.15, 1.2, 1.25, 1.35, 1.45, 1.55, 1.65, 1.75, 1.75])
    average = path[-1] ** (1 / 10) - 1
    own = rate is None
    rate = float(average) if own else rate
    code = ("import { servedPerYear } from './app/js/optimizer.js';"
            f"const slots = {json.dumps({k: list(map(float, v)) for k, v in SLOTS.items()})};"
            f"process.stdout.write(JSON.stringify(servedPerYear(9, 2, {path.tolist()}, {rate}, slots)));")
    js = json.loads(subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, check=True).stdout)
    growth = path if own else path * ((1 + rate) / (1 + average)) ** np.arange(1, 11)
    assert growth[-1] == pytest.approx((1 + rate) ** 10)
    assert js == pytest.approx(list(O.served_curves([9.0], growth, SLOTS, 2)[0, :, 2]), rel=1e-9)
    assert max(js) <= 48


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
@pytest.mark.parametrize("variant", ["growth on", "growth off", "kreis factors, lifetime 3"])
def test_python_and_javascript_agree(tmp_path, variant):
    cands, s = _case()
    if variant == "growth off":
        s = {**s, "growth": GROWTH_OFF}
    if variant.startswith("kreis"):
        s = {**s, "growth": {"on": True, "rate": 0.05, "factors": {"08416": {"2030": 1.4, "2035": 2.0}}},
             "cost": {**s["cost"], "lifetime": 3, "rate": 0.0}}
    js_s = {**s, "slots": {k: list(v) for k, v in s["slots"].items()}}
    path = tmp_path / "case.json"
    path.write_text(json.dumps({"cands": cands, "settings": js_s}), encoding="utf-8")
    js = json.loads(subprocess.run(["node", "tests/js/run_optimizer.mjs", str(path)], capture_output=True, text=True,
                                   check=True).stdout)
    py = O.optimize(cands, s)
    assert [p["id"] for p in js["result"]["picks"]] == [p["id"] for p in py["picks"]]
    for a, b in zip(js["result"]["picks"], py["picks"]):
        assert (a["n"], a["expansionYear"], a["gridPoints"], a["capped"]) == (b["n"], b["expansionYear"], b["gridPoints"], b["capped"])
        for key in ("npv", "profit", "investment", "served", "turnAway"):
            assert a[key] == pytest.approx(b[key], rel=1e-9, abs=1e-9)
        assert (a["payback"] is None) == (b["payback"] is None)
        if a["payback"] is not None:
            assert a["payback"] == pytest.approx(b["payback"], rel=1e-9)
        assert [(p["k"], p["pays"]) for p in a["pairs"]] == [(p["k"], p["pays"]) for p in b["pairs"]]
    for key in ("used", "profitable", "skippedSpacing", "skippedBudget"):
        assert js["result"][key] == pytest.approx(py[key])
