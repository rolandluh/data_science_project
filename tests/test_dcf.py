"""Excel valuation of a site (app/js/dcf.js): agreement with the lifetime profit of src/optimize.py and an independent
calculation after tax."""
import json
import shutil
import subprocess

import numpy as np
import pytest

import optimize as O

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
SERVED = {"AC": [8.0, 8.4, 9.0, 9.5, 10.1, 10.8, 11.3, 11.9, 12.2, 12.4], "DC": [6.0] * 10}


def _run(tmp_path, cls, finance=None, points=2, served=None, **cost):
    site = {"points": points, "served": served or SERVED[cls], "cost": {**O.cost_settings(cls), **cost}}
    path = tmp_path / "case.json"
    path.write_text(json.dumps({"site": site, "finance": finance or {}}), encoding="utf-8")
    out = subprocess.run(["node", "tests/js/run_dcf.mjs", str(path)], capture_output=True, text=True, check=True).stdout
    return site, json.loads(out)


def _page_npv(site):
    """Lifetime profit as on the page: constant prices, real discount rate, no tax (optimizer_v1 section 4)."""
    c = site["cost"]
    margin = 365 * c["delivered_kw"] * (c["price"] + c["quota"] - c["energy"])
    cash = margin * np.array(site["served"]) - site["points"] * c["running_eur"]
    t = np.arange(1, len(cash) + 1)
    return (cash / (1 + c["rate"]) ** t).sum() - O.investment(site["points"], c)


@pytest.mark.parametrize("cls", ["AC", "DC"])
@pytest.mark.parametrize("inflation", [0.0, 0.02, 0.05])
def test_value_before_tax_equals_the_page_with_the_default_increases(tmp_path, cls, inflation):
    """The increases above inflation start at 0, so the valuation agrees with the model at any inflation."""
    site, v = _run(tmp_path, cls, {"inflation": inflation})
    assert v["npvBefore"] == pytest.approx(_page_npv(site), rel=1e-9)


def test_value_after_tax_by_hand(tmp_path):
    fin = {"priceGrowth": 0.01, "energyGrowth": 0.04, "runningGrowth": 0.03, "inflation": 0.02, "usage": 0.9, "residual": 0.1,
           "depreciationYears": 6, "taxRate": 0.3}
    site, v = _run(tmp_path, "DC", fin)
    c, n = site["cost"], site["points"]
    inv = O.investment(n, c)
    total = -inv
    for t in range(1, 11):
        kwh = site["served"][t - 1] * 0.9 * 365 * c["delivered_kw"]
        cash = kwh * (c["price"] * (1.02 * 1.01) ** t - c["energy"] * (1.02 * 1.04) ** t) - n * c["running_eur"] * (1.02 * 1.03) ** t + (0.1 * inv if t == 10 else 0)
        tax = 0.3 * (cash - (inv / 6 if t <= 6 else 0))
        total += (cash - tax) / (1.04 * 1.02) ** t
    assert v["npvAfter"] == pytest.approx(total, rel=1e-9)


@pytest.mark.parametrize("cls", ["AC", "DC"])
def test_flat_tax_starts_at_25_percent_and_zero_gives_the_page(tmp_path, cls):
    """The tax changes only the value after tax; without tax both values are the lifetime profit of the page."""
    site, start = _run(tmp_path, cls)
    without = _run(tmp_path, cls, {"taxRate": 0})[1]
    assert start["taxRate"][1:] == [0.25] * 10
    assert start["npvBefore"] == without["npvBefore"] == pytest.approx(_page_npv(site), rel=1e-9)
    assert without["npvAfter"] == pytest.approx(_page_npv(site), rel=1e-9)
    assert start["npvAfter"] < without["npvAfter"]


def test_rate_of_return_and_break_even_values_give_zero(tmp_path):
    site, v = _run(tmp_path, "DC")
    flow = np.array(v["flowAfter"])
    assert (flow / (1 + v["irrAfter"]) ** np.arange(len(flow))).sum() == pytest.approx(0, abs=1e-4)
    assert _run(tmp_path, "DC", price=v["breakEvenPrice"])[1]["npvAfter"] == pytest.approx(0, abs=1e-6)
    assert _run(tmp_path, "DC", {"usage": v["breakEvenUsage"]})[1]["npvAfter"] == pytest.approx(0, abs=1e-6)


def test_higher_price_increase_raises_the_value(tmp_path):
    base, higher = _run(tmp_path, "DC")[1], _run(tmp_path, "DC", {"priceGrowth": 0.02})[1]
    assert higher["npvAfter"] > base["npvAfter"]
    assert higher["price"][10] == pytest.approx(base["price"][10] * 1.02 ** 10)


def test_higher_cost_increase_lowers_the_value_and_a_bad_site_never_pays_back(tmp_path):
    base = _run(tmp_path, "AC")[1]["npvAfter"]
    assert _run(tmp_path, "AC", {"energyGrowth": 0.05})[1]["npvAfter"] < base
    assert _run(tmp_path, "AC", {"runningGrowth": 0.05})[1]["npvAfter"] < base
    bad = _run(tmp_path, "AC", served=[0.1] * 10)[1]
    assert bad["npvAfter"] < 0 and bad["payback"] is None and bad["discountedPayback"] is None
