# Optimizer v1 in code: Erlang sizing, lifetime profit, calibration and backtest

Date: 10 Dec 2026 · Branch: `test/v1-v2-implementation-test` · Status: **design, waiting for approval**

## Intent and why

The optimizer concept agreed with the supervisor is `notes and concepts/optimizer_v1.md`. The code still sizes sites with the
target-utilization rule of `demand_estimation_v2.md` §5 ("2 points unless busier than today's 90th percentile"). An investor
cannot defend a percentile in euros. The goal is that code, page and docs follow `optimizer_v1.md`. Every recommended point is
then justified in money: *a site gets another pair of points only if the charging sessions that pair rescues from being turned
away pay for it over its lifetime, at the operator's own costs and prices.*

## Goals

1. **Marginal-pair sizing** (`optimizer_v1.md` §4).
   - Erlang loss model with an hourly profile per class, weekday and weekend.
   - Inversion from the predicted occupancy at 2 points to the demand that actually arrives.
   - Cap and flag near the ceiling.
2. **Lifetime version** (§4, option B).
   - Profit over the 8-year life with demand growth.
   - Outputs: size to build now, expansion year, and the size to connect the grid for (year 5, output only).
   - On by default; the page has a switch.
3. **Demand growth.**
   - Kreis factors from StandortTOOL when `data/raw/standorttool_kreise.csv` exists.
   - Otherwise a flat 5% per year per point, editable on the page.
4. **Erlang calibration:** measured virtual 2/4/6-point curves at large existing sites, compared with the Erlang curves (report).
5. **Backtest:** the pick rule on the new-site test sites against random, supply-gap and nearest-neighbour picks (report).
6. **Page changes.**
   - The Comfortable / Standard / Lean selector goes.
   - New growth controls.
   - The site popup shows the pair-by-pair justification and the expansion year.
7. **Docs follow the code.**

## Non-goals

These stay postponed (`optimizer_v1.md` §11):
- size uncertainty range;
- revealed-operator-decisions check;
- joint capital allocation;
- standard build formats;
- waiting model for DC;
- accessibility mode;
- low-confidence filter.

Also out of scope: no change to the demand model (features, training, metrics), no hosting, no push.

## Anti-goals (failure even if it runs)

- A size that depends on a judgement percentile.
- Cost edits on the page that no longer change sizes.
- Teammates needing the 44 GB history data to run the pipeline.
- Python and browser optimizers that disagree.

## Decided in the conversation (10 Dec 2026)

| Item | Decision |
|---|---|
| Cost values | Keep the 9 Dec table in `src/params.py` (`demand_estimation_v2.md` §9). `optimizer_v1.md` §5 is updated to match. |
| Minimum distance to existing stations | Keep AC 250 m / DC 1,000 m (page-editable). `optimizer_v1.md` §6 gets the rule. |
| Hourly profile | Two per class: weekday and weekend. |
| Optional parts | Lifetime version, Erlang calibration and backtest are in. The size uncertainty range is out. |
| Lifetime on the page | On by default, with a switch "Demand growth" (on / off). |
| Growth without the Kreis file | Flat 5% per year per point, from BDEW: average occupancy of public points was about 12% in 2025 and about 13% in Dec 2026. 0% and 10% go in the sensitivity report. |
| Build approach | A below. |

## Approaches considered

- **A (chosen): split the calculation between pipeline and browser.**
  - The pipeline backs out each candidate's arriving demand once; this depends only on the prediction and the profile.
  - The browser runs the Erlang served hours, the lifetime profit, the pair rule and the greedy selection with the user's costs and growth.
  - Python mirrors the browser code and a consistency test compares the two, as today.
  - Costs stay live on the page.
- **B: everything in the pipeline, the browser only filters.** Simpler page code, but a cost edit on the page would not change any size. That breaks an anti-goal.
- **C: everything in the browser, including the inversion.** About 117,000 root searches on every input change, and the profile logic duplicated, for no gain.

## Design

### 1. One pass over the history data (new extract step)

- Merge the branch `analysis/virtual-station-pilot`. It brings:
  - `iter_status_intervals` in `src/extract_occupancy.py`;
  - `src/check_virtual_station.py`;
  - `docs/virtual_station_pilot.md`.

  Our branch has not touched `extract_occupancy.py` since the pilot split, so the merge is clean. The pilot checked that `save_daily_occupancy` output is unchanged.
- New `src/extract_profile.py`, run once on this machine (about 23 min for 36 weekly files). It writes two files:
  - **`data/processed/auslastung_stundenprofil_bw.json`**: hourly profiles per class and day type.
    - Class: DC if max power ≥ `params.DC_KW` (50 kW).
    - Day type: weekday = Monday–Friday, weekend = Saturday and Sunday.
    - 24 values per class and day type, in local hours.
    - Value w_h = mean charging point-hours in hour h on a day of that type ÷ mean charging point-hours per day over all days.
    - So 5/7 · Σ w(weekday) + 2/7 · Σ w(weekend) = 1, and one array holds both the shape and the weekday / weekend level.
    - Pooled over valid station-days (coverage ≥ `MIN_COVERAGE`, as for the daily file) and time-weighted from the status intervals.
  - **`data/processed/virtuelle_standorte_bw.parquet`**: one row per large site (median live points ≥ 6), using the pilot's 50 m site merge. Columns:
    - class and valid days;
    - observed served point-hours per day with all points (S_full);
    - the same capped at k = 2, 4, 6 busy points (S_2, S_4, S_6).
- Pattern as in `extract.py`: skip when both outputs exist. Without the history data and without the outputs, fail with a message naming the files. Both outputs are small and are shared with the team like the other processed files.
- Add a row to the pipeline table in `CLAUDE.md`. `run_pipeline.py` runs the step in its extract phase.

### 2. Erlang sizing math (`src/optimize.py` and `app/js/optimizer.js`, same algorithm)

- **Erlang B:** B(0, A) = 1, B(k, A) = A·B(k−1, A) / (k + A·B(k−1, A)).
- **Served point-hours per day at n points**, with D = offered point-hours per average day:

  S_n(D) = 5/7 · Σ_h A_h(1 − B(n, A_h)) over weekday hours + 2/7 · the same over weekend hours, where A_h = D · w_h of that day type.
- **Inversion (pipeline only, Python):**
  - Solve S_2(D) = p · 2 · 24 for D by bisection (p = predicted occupancy at 2 points).
  - If p ≥ 0.95 (S_2 at 95% of its ceiling of 48), D is capped there and the site is flagged "near ceiling".
  - `params.SATURATION_SHARE = 0.95`.
- **Where it runs:** `optimize.load_inputs` and `app_data.save_candidates` call the same `offered_demand()`. `candidates.json` gains the columns `demand` (D) and `sat` (flag).

### 3. Lifetime profit and the pair rule

- **Margin per point-hour:** m = delivered kW × (price + quota − energy cost).
- **Investment and running costs:** I(n) and O_p as now (build types, grid contribution per kW).
- **Growth factor g_t for t = 1…L (t = 1 is 2027):**
  - Growth on, Kreis factors present: linear interpolation of the candidate's Kreis factor between 2026 (1.0), 2030 and 2035; after 2035 the 2035 value holds.
  - Growth on, no Kreis factors: (1 + rate)^t, rate default 5%.
  - Growth off: 1.
- **Lifetime profit:** NPV(n) = Σ_t [365 · m · S_n(D · g_t) − n · O_p] / (1 + r)^t − I(n).
- **Size now:** n* = the n in {2, 4, …, cap} with the highest NPV (ties: smaller). A user override replaces n*. A site is recommended only if NPV(n*) > 0.
- **Ranking:** NPV ÷ I within each budget (the profit-per-euro rule of §6).
  - With growth off this equals today's ranking, because NPV = annual profit ÷ annuity factor.
  - Spacing, the existing-station rule and budgets are unchanged.
- **Per-site outputs:**
  - points now;
  - lifetime profit, and average profit per year (NPV × annuity factor);
  - energy per day and revenue in year 1;
  - turn-away share in year 1, 1 − S_n/D;
  - payback year: first year whose cumulative undiscounted cash flow covers I, else "not within the lifetime";
  - expansion year: first t where the next pair pays, i.e. 365 · m · (S_{n*+2} − S_{n*})(D·g_t) ≥ (I(n*+2) − I(n*)) · a + 2 · O_p;
  - grid size: n at year 5;
  - "near ceiling" flag.
- **Speed:** S_n(D·g_t) does not depend on costs. The browser caches the served-hours arrays per candidate and recomputes them only when growth or the cap changes; cost edits redo only the cheap economics. Target: whole BW in under 1.5 s on this machine.

### 4. Python pipeline and parameters

- **`params.py`:**
  - Remove `TARGET_LEVELS` and `DEFAULT_LEVEL`.
  - Add the profile and virtual-site paths, `SATURATION_SHARE`, `GROWTH_ON = True`, `GROWTH_PER_YEAR = 0.05` (with its source), `CALIBRATION_MIN_POINTS = 6`, `CALIBRATION_K = (2, 4, 6)`, and backtest settings.
  - Sensitivity gets growth 0% / 10% and growth off.
  - `RERUN:` comments throughout.
- **`optimize.py`:**
  - New sizing and economics; the break-even occupancy at 2 points comes from NPV = 0.
  - Sensitivity report: target-level rows removed, growth rows added. It reports mean size, share of DC sites above 2 points, and sites that flip to unprofitable.
- **`app_data.py`:**
  - `APP_DATA_VERSION = 4`.
  - `sizing.json` holds profiles, day weights, saturation share and cap (no levels, no target utilization).
  - `defaults.json` gains `growth: {on, rate}`.
  - `scenarios.json` is unchanged; the Kreis factors appear once the file is added.
- **Backtest:** extends `evaluate.py`, which already holds the new-site test and the baselines.
  - Per class: pick by the model's NPV ÷ investment with spacing, until the picks cover 20% of the class's test sites (as the existing top-20% metric).
  - Compare with random (mean of 100 draws), supply gap and nearest neighbours.
  - Report the observed mean occupancy, and the observed lifetime profit (the same sizing fed with observed occupancy), of each pick set.
  - Output: `docs/results/backtest.md`.
- **Calibration:** in `validate.py`. Output: `docs/results/erlang_calibration.md`.
  - Per class and k = 2, 4, 6: observed S_k / S_full against Erlang S_k(D) / D, with D ≈ S_full (large sites are rarely full).
  - Median and mean error, share within ±10%.
  - Caveat in the report: virtual curves overstate a real k-point station by a few percent to about a fifth.
  - Report only; any profile change is a team decision afterwards.

### 5. Tests

- **Python:**
  - Erlang B known values (B(1, 1) = 0.5);
  - S_n rises in n and D, with shrinking steps in n;
  - inversion returns served = predicted within 1e-6;
  - saturation flag;
  - growth off gives NPV = annual profit ÷ annuity factor;
  - n* = argmax NPV;
  - expansion year on a hand-made case;
  - existing budget and spacing tests kept;
  - the empty-area test added.
- **JavaScript:** `tests/js/run_optimizer.mjs` is updated. The existing pytest compares Python and browser results on random candidates and settings, with growth on and off.

### 6. Page

Sketch of the changed parts:

```
Advanced ▸ Demand growth      [■ on]  Growth per year [ 5 ] %   (i)
          (with Kreis file:   "Kreis scenario (StandortTOOL)" instead of the rate field)
          Max points per site  AC [8]  DC [12]          (target-utilization block removed)

Popup  AC · PROPOSED · TÜBINGEN
       2 points now · expand to 4 in year 6 · connect grid for 4
       Lifetime profit €14,200 (avg €2,100 per year) · payback year 5
       Pair   rescued h/day (yr 1 → yr 8)   value / cost over life   pays?
       1–2    9.1 → 13.4                    €31,000 / €16,800        yes
       3–4    0.6 → 2.0                     €6,200 / €11,900         no
       Turned away in year 1: 7% · near ceiling: no
```

- The results list shows lifetime profit and average per year.
- The 2030 / 2035 values per site use the growth path; without the Kreis file they are labelled "at 5% per year".
- `explain.json`: drop `adv_level`; add growth and sizing texts.

### 7. Docs

- `optimizer_v1.md`:
  - status and implementation note;
  - §4 profile split, lifetime adopted;
  - §5 cost table replaced by the 9 Dec values;
  - §6 existing-station rule;
  - §7 scenarios now an input when growth is on;
  - §10 resolved rows.
- Also: `demand_estimation_v2.md` pointers, `user_input.md` (growth inputs; level already removed), `app/README.md` (schema v4), `README.md`, `CLAUDE.md`, `implementation_log.md`, `todos.md`.

## Calls I made (correct any)

- Large site for calibration = median live points ≥ 6.
- Public holidays count as weekdays.
- Year 1 = 2027.
- Expansion cost includes the extra grid contribution.
- The grid-size output (year 5) is information only, with no passive-infrastructure surcharge.
- Payback is undiscounted.
- Backtest picks cover 20% of test sites.
- Random = mean of 100 draws.

## Risks and limits

- **Profile from served occupancy:** the profile is measured from what sites *served*, not what arrived, so peaks are flattened a little and sizes lean small. It is documented, and the calibration shows how much.
- **Browser speed:** if the whole-BW run is slower than 1.5 s, cache harder or precompute S_n per candidate for growth off.
- **Growth:** 5% is a scenario, not a forecast. The page and the docs say so.
- **Calibration may show Erlang is too flat:** no automatic fix; the team decides.

## Effort

About 4 days of work: history pass and profile 0.5, sizing and lifetime 1.5, calibration 0.5, backtest 0.5, page 0.5, docs and tests 0.5. The pipeline then needs `--rebuild --from optimize` plus the new extract step. The model is not retrained.
