"""v2 sizing, profit and optimizer (src/optimize.py) and its agreement with the page's app/js/optimizer.js."""
import json
import shutil
import subprocess

import numpy as np
import pytest

import optimize as O
import params as P

U = {"AC": 0.308, "DC": 0.207}


def test_annuity_and_investment_examples():
    assert O.annuity_factor(0.04, 8) == pytest.approx(0.14853, abs=1e-5)
    assert O.annuity_factor(0, 8) == 1 / 8
    assert O.economics(0.1, 2, O.cost_settings("AC"), U["AC"])["investment"] == pytest.approx(11_100)  # v2 cost table
    assert O.economics(0.1, 2, O.cost_settings("DC"), U["DC"])["investment"] == pytest.approx(173_301)
    assert O.economics(0.1, 8, O.cost_settings("AC"), U["AC"])["investment"] == pytest.approx(1_500 + 1_740 + 8 * 4_800)


def test_sizing_rule_examples():
    """v2 §5 example: AC 10 h per day -> 2 points, 20 h per day -> 4 points (u = 30.8 %), before the profit check."""
    cheap = {**O.cost_settings("AC"), "point_eur": 0, "site_eur": 0, "running_eur": 0}
    assert O.size_site(10 / 48, cheap, U["AC"], 8)["n"] == 2
    assert O.size_site(20 / 48, cheap, U["AC"], 8)["n"] == 4
    assert O.size_site(0.99, cheap, U["AC"], 8)["rule"] == 8  # 47.5 h / 14.8 h per pair -> 4 pairs
    assert O.size_site(0.99, cheap, U["AC"], 6)["capped"] and O.size_site(0.99, cheap, U["AC"], 6)["n"] == 6


def test_profit_check_drops_pairs_that_do_not_pay():
    costly = {**O.cost_settings("AC"), "point_eur": 1e6}
    site = O.size_site(20 / 48, costly, U["AC"], 8)
    assert site["rule"] == 4 and site["n"] == 2 and site["dropped"] == 1


def _case(seed=3, n=400):
    rng = np.random.default_rng(seed)
    cands = [{"id": i, "lat": float(48.0 + rng.random() * 0.5), "lon": float(8.5 + rng.random() * 0.7),
              "occ": float(rng.beta(2, 9))} for i in range(n)]
    return cands, {"cost": O.cost_settings("AC"), "u": U["AC"], "maxPoints": 8, "spacing": 2000, "budget": 150_000,
                   "overrides": {5: 6}}


def test_greedy_respects_budget_spacing_and_profit():
    cands, s = _case()
    res = O.optimize(cands, s)
    assert res["used"] <= s["budget"]
    assert all(p["profit"] > 0 for p in res["picks"])
    picks = res["picks"]
    for i, a in enumerate(picks):
        for b in picks[i + 1:]:
            assert O.distance_m(a["lat"], a["lon"], b["lat"], b["lon"]) >= s["spacing"]
    ratios = [p["ratio"] for p in picks]
    assert ratios == sorted(ratios, reverse=True)


def test_never_picks_unprofitable():
    cands, s = _case()
    s = {**s, "cost": {**s["cost"], "price": 0.0}}
    assert O.optimize(cands, s)["picks"] == []


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
def test_python_and_javascript_agree(tmp_path):
    cands, s = _case()
    case = {"cands": cands, "settings": s, "sizing": [[o, m] for o in (0.05, 0.2, 0.4, 0.7) for m in (2, 8, 12)]}
    path = tmp_path / "case.json"
    path.write_text(json.dumps(case), encoding="utf-8")
    js = json.loads(subprocess.run(["node", "tests/js/run_optimizer.mjs", str(path)], capture_output=True, text=True, check=True).stdout)
    py = O.optimize(cands, s)
    assert [p["id"] for p in js["result"]["picks"]] == [p["id"] for p in py["picks"]]
    for a, b in zip(js["result"]["picks"], py["picks"]):
        assert a["n"] == b["n"] and a["profit"] == pytest.approx(b["profit"], rel=1e-12)
    for key in ("used", "profitable", "skippedSpacing", "skippedBudget"):
        assert js["result"][key] == pytest.approx(py[key])
    for (occ, m), a in zip(case["sizing"], js["sized"]):
        b = O.size_site(occ, s["cost"], s["u"], m)
        assert (a["n"], a["dropped"]) == (b["n"], b["dropped"]) and a["profit"] == pytest.approx(b["profit"], rel=1e-12)
    assert js["annuity"] == pytest.approx(O.annuity_factor(0.04, 8), rel=1e-15)
