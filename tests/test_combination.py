"""Saved sites together (app/js/combination.js): the sum of the single valuations, sites that are too close, and the merge of
the list in the browser with the list of the account (app/js/savedSites.js)."""
import json
import shutil
import subprocess

import numpy as np
import pytest

import optimize as O

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
SPACING = {"AC": 500, "DC": 3000}


def _site(cls, points, served, lat=48.5, lon=9.0, **cost):
    return {"type": cls, "points": points, "served": served, "lat": lat, "lon": lon, "cost": {**O.cost_settings(cls), **cost}}


def _run(tmp_path, sites, finance=None, lists=((), ())):
    path = tmp_path / "case.json"
    path.write_text(json.dumps({"sites": sites, "finance": finance or {}, "spacing": SPACING, "lists": lists}), encoding="utf-8")
    return json.loads(subprocess.run(["node", "tests/js/run_combination.mjs", str(path)], capture_output=True, text=True, check=True).stdout)


def test_the_combination_is_the_sum_of_its_sites(tmp_path):
    sites = [_site("DC", 4, [20.0] * 10), _site("AC", 2, [9.0] * 10), _site("AC", 6, [5.0] * 10)]  # the last one loses money
    r = _run(tmp_path, sites, {"usage": 0.9, "taxRate": 0.3})
    single, together = r["single"], r["together"]
    for key in ("inv", "npvBefore", "npvAfter"):
        assert together[key] == pytest.approx(sum(v[key] for v in single), rel=1e-9)
    for key in ("revenue", "tax", "flowAfter"):
        assert together[key] == pytest.approx(np.sum([v[key] for v in single], axis=0), rel=1e-9)
    # The return of all sites together is a rate of its own, not the average: it makes the summed cash flow worth zero
    flow = np.array(together["flowAfter"])
    assert (flow / (1 + together["irrAfter"]) ** np.arange(len(flow))).sum() == pytest.approx(0, abs=1e-3)
    assert min(v["irrAfter"] for v in single if v["irrAfter"] is not None) < together["irrAfter"] < max(v["irrAfter"] for v in single if v["irrAfter"] is not None)


def test_scenarios_change_the_inputs_by_their_factors(tmp_path):
    """The scenario Expected is the page itself; Careful equals the same site with the factors put into its inputs by hand."""
    site = _site("DC", 4, [20.0] * 10)
    r = _run(tmp_path, [site])
    assert set(r["expected"].values()) == {1}
    f, c = r["factors"], site["cost"]
    by_hand = {"price": c["price"] * f["price"], "quota": c["quota"] * f["price"], "energy": c["energy"] * f["energy"],
               **{key: c[key] * f["invest"] for key in ("site_eur", "grid_eur_per_kw", "point_eur")}}
    changed = _run(tmp_path, [_site("DC", 4, [20.0] * 10, **by_hand)], {"usage": f["usage"]})["single"][0]
    for key in ("inv", "npvBefore", "npvAfter", "irrAfter", "payback"):
        assert r["careful"][0][key] == pytest.approx(changed[key], rel=1e-9)
    assert r["careful"][0]["npvAfter"] < r["single"][0]["npvAfter"]


def test_a_shorter_lifetime_ends_without_a_rebuild(tmp_path):
    r = _run(tmp_path, [_site("DC", 2, [20.0] * 10), _site("AC", 2, [9.0] * 6)])
    assert r["together"]["L"] == 10
    assert r["together"]["revenue"][7:] == pytest.approx(r["single"][0]["revenue"][7:])
    assert r["together"]["revenue"][6] > r["single"][0]["revenue"][6]


def test_no_site_chosen(tmp_path):
    r = _run(tmp_path, [])["together"]
    assert (r["L"], r["inv"], r["npvAfter"], r["payback"], r["irrAfter"]) == (0, 0, 0, None, None)


def test_sites_of_one_type_that_are_too_close_are_reported(tmp_path):
    km = 1 / 111.2  # degrees of latitude
    sites = [_site("DC", 2, [20.0] * 10), _site("DC", 2, [20.0] * 10, lat=48.5 + 2 * km), _site("AC", 2, [9.0] * 10, lat=48.5 + 0.1 * km),
             _site("AC", 2, [9.0] * 10, lat=48.5 + 1 * km), _site("DC", 2, [20.0] * 10, lat=48.5 + 6 * km)]
    assert _run(tmp_path, sites)["overlaps"] == [[0, 1]]  # AC next to DC is fine, and so are far sites


def test_the_list_of_the_browser_is_added_to_the_account(tmp_path):
    def saved(lat, **more):
        return {"id": 1, "lat": lat, "lon": 9.0, "type": "AC", "points": None, "on": True, **more}
    account = [saved(48.1, points=4), saved(48.2)]
    browser = [saved(48.1, id=99, points=8), saved(48.3), saved(48.2, type="DC")]
    assert _run(tmp_path, [], lists=[account, browser])["merged"] == [*account, saved(48.3), saved(48.2, type="DC")]
    many = [saved(47.5 + i / 1000) for i in range(130)]
    assert len(_run(tmp_path, [], lists=[many, []])["merged"]) == 100  # the most the server accepts
