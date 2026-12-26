"""Tests of the pure functions in src/robustness.py on tiny synthetic data."""
import numpy as np
import pandas as pd
import pytest

import params as P
import robustness as R
from demand_model import spatial_blocks

GRID = np.array([[x, y] for x in range(10) for y in range(10)], float)


def test_morans_i_by_hand():
    # three points on a line: I = sum z_i * (mean z of the neighbours) / sum z^2
    line = [[0, 0], [1, 0], [2, 0]]
    assert R.morans_i(line, [1, 2, 3], 0, 1.5, permutations=9)["i"] == pytest.approx(0)
    out = R.morans_i(line, [2, 2, -1], 0, 1.5, permutations=9)  # z = 1, 1, -2: (1 - 0.5 - 2) / 6
    assert out["i"] == pytest.approx(-0.25) and out["pairs"] == 2


def test_morans_i_weights_every_site_the_same():
    # a triangle and a separate pair: (3 * 1 * 1 + 2 * 1 * 2) / 8; one weight per pair would give 0.78
    xy = [[0, 0], [1, 0], [0, 1], [10, 0], [11, 0], [50, 50]]  # the last site has no neighbour and is left out
    out = R.morans_i(xy, [1, 1, 1, -1, -2, 99], 0, 1.5, permutations=9)
    assert out["i"] == pytest.approx(0.875) and out["sites"] == 5


def test_morans_i_finds_a_gradient_but_not_noise():
    gradient = R.morans_i(GRID, GRID[:, 0], 0, 1.1)
    assert gradient["i"] > 0.8 and gradient["p"] < 0.01
    noise = R.morans_i(GRID, np.random.default_rng(1).normal(size=100), 0, 1.1)
    assert abs(noise["i"]) < 0.2 and noise["p"] > 0.05


def test_morans_i_undefined_without_pairs_or_variation():
    assert R.morans_i(GRID, GRID[:, 0], 0, 0.5) is None
    assert R.morans_i(GRID, np.ones(100), 0, 1.1) is None


def test_group_bias_drops_small_groups_and_sorts():
    b = R.group_bias([1, 2, 3, -1, -2, -3, 9], list("aaabbbc"), 3)
    assert list(b.index) == ["b", "a"]
    assert b.loc["a", "z"] == pytest.approx(2 / (1 / np.sqrt(3)))


def test_matched_uses_the_radius():
    xy = np.array([[0, 0], [100, 0]], float)
    assert R.matched(xy, np.array([[40, 0]], float), 50).tolist() == [True, False]
    assert R.matched(xy, np.empty((0, 2)), 50).tolist() == [False, False]


def test_block_size_changes_blocks_and_default_is_the_project_value():
    sites = pd.DataFrame({"cluster": [0, 1, 2], "x": [100.0, 1100.0, 9000.0], "y": [0.0, 0.0, 0.0]})
    assert len(set(spatial_blocks(sites, 1000))) == 3
    assert len(set(spatial_blocks(sites, 10000))) == 1
    assert list(spatial_blocks(sites)) == list(spatial_blocks(sites, P.BLOCK_M))
    assert P.BLOCK_M in P.BLOCK_SIZES_M
