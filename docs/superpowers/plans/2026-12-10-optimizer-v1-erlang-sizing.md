# Optimizer v1 (Erlang sizing, lifetime profit) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the target-utilization sizing with the marginal-pair Erlang sizing and lifetime profit of `optimizer_v1.md`, in the pipeline, the page and the docs, plus the Erlang calibration and the backtest.

**Architecture:**
- **Pipeline:** a new extract step writes hourly profiles and virtual-site curves from one history pass. The pipeline backs out each candidate's offered demand D.
- **Python (`src/optimize.py`)** is vectorized with numpy: Erlang served-hours curves per candidate and year, lifetime profit per size, greedy selection.
- **Browser (`app/js/optimizer.js`)** runs the same algorithm per candidate with a curve cache. `tests/test_optimize.py` checks that both agree.

**Tech Stack:** Python 3 (pandas, numpy, pyarrow), plain ES modules (Leaflet page), pytest, Node for the consistency test.

**Spec:** `docs/superpowers/specs/2026-12-10-optimizer-v1-erlang-sizing-design.md`

## Global Constraints

- **Cost values:** the 9 Dec table in `src/params.py` (unchanged).
- **Existing-station rule:** AC 250 m / DC 1,000 m (unchanged).
- **Profiles:** per class (DC = max power ≥ `P.DC_KW`), weekday (Monday–Friday) and weekend (Saturday, Sunday); public holidays count as weekdays. Normalization: 5/7·Σw(weekday) + 2/7·Σw(weekend) = 1.
- **`SATURATION_SHARE = 0.95`:** occupancy at 2 points ≥ 0.95 is capped there and flagged.
- **Growth:** `GROWTH_ON = True`, `GROWTH_PER_YEAR = 0.05`. Year t = 1 is 2027. Kreis factors are interpolated linearly between 2026 (1.0), 2030 and 2035, and held after 2035.
- **Sizes:** n ∈ {2, 4, …, max points} (if max points < 2: n = max points). Ties go to the smaller n. A site is recommended only if its lifetime profit (NPV) is above 0. Rank by NPV ÷ investment.
- **Expansion year:** first t with 365·m·(S_{n+2} − S_n)(t) ≥ (I(n+2) − I(n))·a + 2·O_p.
- **Grid size:** the best n by annual profit in year 5 (output only).
- **Payback:** undiscounted, the first year whose cumulative cash flow covers the investment.
- **Calibration sites:** median live points ≥ 6; k = 2, 4, 6.
- **Backtest:** picks until 20% of a class's new-site test sites are covered; random baseline = mean of 100 draws.
- **Data and code:** `APP_DATA_VERSION = 4`. The page whole-BW run should take under 1.5 s after the first run. No new dependencies.
- **Writing rules:** no abbreviations in user-facing text; commit messages without Claude attribution.

## Review Focus

1. **Candidate with occupancy 0:** D = 0, every curve 0, never profitable. The page must not divide by zero (hours per point, turn-away share).
2. **Max points set to 1 or an odd number on the page:** sizes stay ≤ the cap, and there is no expansion beyond the cap.
3. **Lifetime edited to 1 or 30 years, or discount rate 0:** the curves cache must rebuild; NPV uses straight sums at rate 0.
4. **Growth off:** the ranking equals annual profit ÷ investment, and NPV = annual profit ÷ annuity factor.
5. **Point override above the cap (up to 40):** the curves must reach override + 2 for that candidate.

---

### Task 1: Merge the virtual-station pilot

**Files:** merge `analysis/virtual-station-pilot` (brings `src/check_virtual_station.py`, `docs/virtual_station_pilot.md`, the refactored `src/extract_occupancy.py`).

- [ ] `git merge --no-ff analysis/virtual-station-pilot`. Expected: no conflicts.
- [ ] `python -m pytest -q`. Expected: all pass.

### Task 2: History pass → hourly profiles and virtual sites

**Files:** create `src/extract_profile.py`, `tests/test_extract_profile.py`; modify `src/params.py`, `src/run_pipeline.py`.

**Interfaces:**
- Consumes: `extract_occupancy.iter_status_intervals`; the site-building helpers of `check_virtual_station.py`.
- Produces:
  - `P.PROFILE_OUT = PROCESSED / "auslastung_stundenprofil_bw.json"`, format `{"meta":…, "day_weights": {"weekday": 5/7, "weekend": 2/7}, "profiles": {"AC": {"weekday": [24 floats], "weekend": [24]}, "DC": {…}}}`.
  - `P.VIRTUAL_SITES_OUT = PROCESSED / "virtuelle_standorte_bw.parquet"`, columns `site_id, cls, valid_days, median_points, s_full, s_2, s_4, s_6` (point-hours per valid day).
  - `extract_profile.load_profile() -> dict` (raises with an actionable message if missing).

- [ ] Test `test_hour_profile_normalization`: synthetic hourly charging sums → the profiles satisfy the normalization within 1e-12, and a hand case (all charging in weekday hour 18) gives w_weekday[18] = 7/5.
- [ ] Implement `hour_profile(hourly: DataFrame[cls, weekend: bool, hour: int, charging_h: float, day_count]) -> dict` and `save_hour_profile_and_sites()`. Skip if both outputs exist; error if the history files are missing and the outputs are absent.
- [ ] Run `python src/extract_profile.py` (about 23 min). Check: 24 values per array, every value ≥ 0, the normalization holds, AC and DC peaks are plausible.

### Task 3: Erlang sizing and lifetime profit in Python

**Files:** modify `src/optimize.py`, `src/params.py` (remove `TARGET_LEVELS` and `DEFAULT_LEVEL`; add `SATURATION_SHARE`, `GROWTH_ON`, `GROWTH_PER_YEAR`, sensitivity growth entries); rewrite `tests/test_optimize.py`.

**Interfaces (produced):**
- `erlang_served(A: ndarray, n_top: int) -> ndarray[..., n_top+1]`: served Erlangs at 0…n_top points.
- `served_curves(D: ndarray[N], g: ndarray[N, L] | ndarray[L], prof: dict, n_top: int) -> ndarray[N, L, n_top+1]`: point-hours per day.
- `offered_demand(occ: ndarray, prof: dict) -> (D: ndarray, sat: ndarray[bool])`.
- `growth_path(L: int, on: bool, rate: float, kreis_factors: dict | None) -> ndarray[L]`.
- `size_sites(cands: list[dict{id, lat, lon, demand, growth}], s: dict) -> list[dict]`, where s = {cost, profile, maxPoints, spacing, budget, overrides}. Each site dict has: n, npv, profit (average per year), investment, ratio, served, hoursPerPoint, kwhPerDay, sales, energyCost, margin, running, annualCost, demand (year 1), turnAway, paybackYear, expansionYear, gridPoints, pairs [{k, rescued1, rescuedL, value, cost, pays}], capped, override.
- `optimize(cands, s) -> dict` (same result keys as today; picks carry the site fields).

- [ ] Tests:
  - `test_erlang_b_known_values`: B(1, 1) = 0.5; served at 1 point with A = 1 is 0.5.
  - `test_served_rises_with_points_and_demand_with_shrinking_steps`.
  - `test_inversion_returns_predicted_served`: S_2(D) = occ·48 within 1e-6 for occ in (0.01, 0.2, 0.5, 0.9).
  - `test_saturation_cap_flags`: occ 0.97 → sat True, S_2 = 0.95·48.
  - `test_zero_occupancy_is_never_profitable`.
  - `test_growth_off_npv_equals_annual_profit_over_annuity`.
  - `test_kreis_growth_interpolation`: factors 2030 = 1.4, 2035 = 2.0 → g(2028) = 1.2, g(2034) = 1.88, g(2036) = 2.0.
  - `test_best_size_is_argmax_npv_and_ties_take_smaller`.
  - `test_expansion_year_hand_case`.
  - `test_odd_and_tiny_caps`.
  - `test_override_above_cap`.
  - Kept: annuity and investment examples, budget / spacing / profit, never picks unprofitable, the empty area.
- [ ] Implement it; vectorize over candidates in chunks of 20,000.
- [ ] `python -m pytest tests/test_optimize.py -q` passes, except the JavaScript agreement test (Task 4).

### Task 4: Browser mirror

**Files:** modify `app/js/optimizer.js`, `tests/js/run_optimizer.mjs`, `tests/test_optimize.py::test_python_and_javascript_agree`.

**Interfaces:** the same names in camelCase: `servedCurves(D, g, prof, nTop)` (Float64Array L·(nTop+1)), `growthPath(L, on, rate, kreisFactors)`, `sizeSite(cand, s, curves)`, `optimize(cands, s)`. `s.cache` (Map id → curves) is optional; the caller clears it when growth, rate, lifetime or the cap change.

- [ ] The agreement test covers 400 random candidates, growth on and off, one override above the cap, and lifetime 8 and 3. Same pick ids, n, NPV (relative 1e-9), expansion year, payback year.
- [ ] Implement it; the test passes.

### Task 5: App data v4, the page and its texts

**Files:** modify `src/app_data.py`, `app/app.js`, `app/index.html`, `app/explain.json`, `app/README.md`.

- [ ] `candidates.json` gets `demand` (D, 3 decimals) and `sat` (0/1). `sizing.json` = {reference_points, saturation_share, day_weights, profiles, max_points}. `defaults.json` gets `growth: {on, rate}`.
- [ ] Page:
  - remove the level block;
  - add the growth switch and rate (rate hidden when Kreis factors exist);
  - curve cache keyed by `growthOn|rate|lifetime|maxPts`;
  - popup shows points now, expansion year, grid size, lifetime and average profit, payback year, the pair table, the turn-away share and the near-ceiling note;
  - the list and summary show lifetime and average profit;
  - the near-profitable entries use lifetime profit;
  - the 2030 / 2035 rows use the growth path.
- [ ] Rebuild the app data (`python src/run_pipeline.py --rebuild --from app_data`), serve, check in the browser: no console errors, the whole-BW run time logged, a popup opens.

### Task 6: Sensitivity, calibration, backtest, pipeline wiring

**Files:** modify `src/optimize.py` (report), `src/validate.py` (calibration → `docs/results/erlang_calibration.md`), `src/evaluate.py` (backtest → `docs/results/backtest.md`), `src/run_pipeline.py`, tests in `tests/test_validate.py` and `tests/test_evaluate.py`.

- [ ] Sensitivity:
  - drop the level rows;
  - add rows for growth off, 0% and 10%;
  - add columns for the share of DC sites above 2 points and the mean size;
  - break-even at 2 points from NPV = 0, with growth off and on.
- [ ] Calibration: per class and k, the observed S_k / S_full vs Erlang S_k(D)/D with D = S_full. Report the median and mean error and the share within ±10%, plus the caveat text. Test: Erlang ratio on a synthetic site equals `served_curves` output.
- [ ] Backtest: per class, the pick rule on new-site test sites vs random (100 draws), supply gap and nearest neighbours. Report observed mean occupancy and observed lifetime profit. Test: the pick count equals the 20% coverage rule.
- [ ] Run `python src/run_pipeline.py --rebuild --from validate` and the full test suite.

### Task 7: Docs

**Files:** `notes and concepts/optimizer_v1.md`, `demand_estimation_v2.md`, `user_input.md`, `implementation_log.md`, `todos.md`, `README.md`, `CLAUDE.md`, `src/params.py` `RERUN:` comments.

- [ ] Update every place the old rule or the target levels appear (`grep -rn "target utilization\|TARGET_LEVELS\|Comfortable" src app "notes and concepts" README.md CLAUDE.md`); record results and decisions in the implementation log.
