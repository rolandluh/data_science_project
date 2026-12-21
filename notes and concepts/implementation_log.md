# Implementation log (steps 2–10)

Progress of the model implementation agreed on 9 Dec 2026, so a new session can resume. Work stays local on branch
`test/v1-v2-implementation-test`, no git actions. Decisions live in `demand_estimation_v1.md` / `demand_estimation_v2.md`;
this file records what was built, how to run it, results and deviations.

Run everything: `python src/run_pipeline.py` (options: `--list`, `--from`, `--only`, `--skip`, `--rebuild`, `--tests`).
Order: extract → prepare → analyze → evaluate → validate → predict → optimize → app_data. Tests: `python -m pytest tests`.

## Step 2: parameters ✅ (9 Dec 2026)

- `src/params.py`: every tunable value with its source. Costs by build type (v2 §9), AC energy 20 ct marked RECHECK,
  DC energy 27 ct, DC running costs 600 + 16.52 × 150 = €3,078, quota 0, annuity at 4 %, 8 years.
- v2 updated: user decisions of 9 Dec 2026 marked ✅ (monotone competition, Standard = 90th percentile, annuity 4 %,
  no quota, DC energy 27 ct, demand charge in DC running costs, no case without a nearby grid transformer);
  AC energy 20 ct with a recheck note in the cost table and in §10; break-even recomputed: AC 17 % (4.1 h/day),
  DC 14 % (3.4 h/day).
- `requirements.txt`: `scikit-learn==1.9.0`, `pytest>=9`.

## Step 3: site table ✅

- `src/prepare.py` → `data/processed/model/sites.parquet`: 5,069 feed stations with ≥ 14 valid days →
  4,583 site parts (3,483 AC, 1,100 DC) at 4,519 locations. Register match within 50 m: 81 % (opening date known);
  the other 19 % have a missing station age (the random forest handles missing values).
- Mean occupancy AC 0.144, DC 0.109. Sums before and after the cut (1 Jul 2026) stored for the new-site test.
- Operator groups (site parts): EnBW 1,102, city 961, regional 863, statewide 837, fast-charging network 420, other 400.
- Deviation noted: 8 sites have occupancy > 0.8 (likely stuck "charging" status); kept, no special handling
  (consistent with the supervisor's "use the data as it is").

## Step 4: shared features ✅

- `src/features.py`: `load_context()` reads every source once; `build_features()` is used for sites, candidates and
  cells alike. 38 model features: residents, EVs, home-charging share, income (1 km), EV share (5 km), 6 POI counts
  (500 m), 4 road features, 6 competition features (own points within 50 m excluded), 4 grid features (distance to
  110 kV+ substation, substations within 5 km, distance to local transformer station, distance to 110 kV+ line),
  power class, station age, parking kind, fee, 6 operator groups.
- Lines are densified to 25 m points; distances are capped at 20 km.
- Candidates (115,102; 13.8 % DC by the context rule) and cells (49,074) features stored in `data/processed/model/`.
- `tests/test_features.py`: 7 tests pass (same place → same features as site or candidate; stored = recomputed;
  own points excluded; ranges).

## Step 5: model ✅ (full run 11.3 min)

- `src/analyze.py`: random forest, nested 2 km block cross-validation (5 repeats × 5 outer folds, 3 inner folds,
  random block assignment; AC and DC parts of one location share a block), new-site test, final refit.
  `--quick` = 1 repeat × 2 folds into `model/quick/` (0.9 min).
- Grid: `max_features` 0.33 / 0.6 × `min_samples_leaf` 2 / 5 / 10 / 20 (5 was the edge of the first grid
  [5, 20]); 300 trees, 150 inside the tuning folds; scored by mean squared error.
- Variants: `monotone` (main, decided), `unconstrained`, `monotone_weighted` (sample weight √valid days, v1 §10).
  To stay under ~30 min, the variants reuse the main variant's tuned parameters per fold (documented limitation:
  slightly favours the main variant).
- New-site test: real age in each period (age at the median day before / after the cut); 2,510 training site parts
  (484 DC), 606 test site parts (323 DC). Competition features come from the 1 Sep 2026 register, so training sites
  "see" stations opened after the cut (small leak, accepted).
- Final models `rf_<variant>.joblib`, `model_meta.json` (features, parameters, operator mix per class, occupancy
  percentiles used for u_target and the scenario cap).

## Step 6: evaluation ✅

- `src/evaluate.py` (+ `tests/test_evaluate.py`, 13 pass): baselines random, supply gap, kNN (k = 5, same class);
  Spearman, top-20 % area under the curve, precision and lift at 50 / 100, mean absolute error, root mean squared
  error; per class; cross-validation as mean ± standard deviation over repeats; decile plots. Rule E warnings.
  Output `docs/results/metrics.md|json`, `decile_*.png`.
- Full run (`docs/results/metrics.md`), Spearman / top-20 % area under the curve:

  | Test | Class | Model (monotone) | Unconstrained | Weighted | kNN | Supply gap |
  |---|---|---|---|---|---|---|
  | Block cross-validation | AC | 0.472 / 0.752 | 0.474 / 0.757 | 0.472 / 0.754 | 0.291 / 0.681 | 0.173 / 0.558 |
  | Block cross-validation | DC | 0.445 / 0.738 | 0.467 / 0.753 | 0.447 / 0.740 | 0.156 / 0.608 | −0.005 / 0.490 |
  | New-site test | AC | 0.368 / 0.676 | 0.366 / 0.664 | 0.376 / 0.678 | 0.195 / 0.673 | 0.213 / 0.609 |
  | New-site test | DC | 0.399 / 0.715 | 0.434 / 0.719 | 0.410 / 0.711 | 0.140 / 0.587 | 0.022 / 0.524 |

- Rule E: the model beats every baseline; no switch. Weak spot: AC new-site area under the curve barely above kNN.
- The monotone constraint costs DC 0.02–0.035 Spearman. Kept (decided); the unconstrained model rewards closeness to
  existing stations (`dist_station_m` violates for AC and DC, `points_5km` for AC), which the constraint prevents.
- Sample weights by √valid days: differences ≤ 0.01 → not used (simpler). **Proposal, not yet agreed by the team**
  (v1 §10 "leaning yes").

## Step 7: diagnostics ✅

- `src/validate.py` (+ `tests/test_validate.py`, 11 pass) → `docs/results/validation.md`, plots,
  `model/validation.json`.
- Error vs distance: the error hardly grows with distance (predictions are pulled toward the mean), but the rank
  correlation falls from 0.55 (< 250 m) to 0.31 (5–10 km). Rule extended (9 Dec 2026, assumed): a distance bin is
  reliable while error ≤ 1.25 × and Spearman ≥ 0.75 × the values below 1 km → **low-confidence distance 3 km**
  (error alone gave 10 km). Low confidence: 15.9 % of candidates (8.9 % distance, 9.6 % feature out of range).
- Feed vs register (standardized mean difference > 0.2): points per station +0.42 (feed sites larger), points
  within 1 km −0.36, EV share within 5 km −0.23; all other compared features below 0.2.
- Importance (new-site test, grouped permutation): residents and demographics dominate (Spearman drop 0.37), then
  operator 0.07, roads 0.04; competition, destinations, grid features ≈ 0.01 each.

## Step 8: predictions ✅

- `src/predict.py`: operator marginalized over the class mix, age 1 year; candidates scored with their rule class,
  cells as AC and DC. Low confidence = further than the validated distance from every training site, or one of
  `RANGE_FEATURES` outside the training 1st–99th percentile of the class.

## Step 9: optimizer ✅

- `app/js/optimizer.js` (page) and `src/optimize.py` (tests, sensitivity) implement the same v2 rules: target
  utilization sizing, cap, profit check (drop the last pair while it does not add profit), profit, greedy by
  profit ÷ investment (ties by id), spacing check with 3 × 3 buckets scaled at 50° N, budget skip, profit ≤ 0 never
  picked. `tests/test_optimize.py` (6 pass) includes a Python-vs-JavaScript agreement test through Node.js.
- Economic sensitivity: whole BW, placeholder budgets, each `params.SENSITIVITY` value low / high plus the
  Comfortable and Lean levels → `docs/results/economic_sensitivity.md`.
- Defaults (whole BW, AC €500k, DC €2M): AC 8,496 profitable candidates, 45 picks; DC 3,472 profitable, 11 picks;
  all picks 2 points. Break-even AC 17.1 % (4.1 h), DC 14.1 % (3.4 h).
- Most sensitive: AC energy cost (27 ct → 544 profitable instead of 8,496; overlap 58 %), AC price −20 % (140),
  AC delivered power 5.4 kW (70,963); DC delivered power 15 kW or DC price −20 % → no profitable DC site.
- Competition check: AC picks median 178 m from an existing station (98 % within 500 m), DC 331 m (64 %). The model
  puts demand where stations already are (residents dominate; competition effect small). Open point for the team:
  decay / spacing rule against existing stations (v1 §12) or accept as "add capacity where demand is".

## Step 10: frontend ✅

- Old explorer moved unchanged: `app/` → `explorer/` (served at /explorer/). `app/style.css` copied from it (the
  mock-up and the new page use it as base style).
- StandortTOOL (2030/2035 factors): no file download; the district figures sit in a dashboard behind a cookie
  banner, and probing its data interface was blocked. Fallback as agreed: years hidden. `src/app_data.py` computes
  the factors if `data/raw/standorttool_kreise.csv` (ags, demand_2026, demand_2030, demand_2035) is added by hand.
- `src/app_data.py` writes `data/processed/app/*.json` (mock-up contract, real values, costs from params.py).
- `app/` = the real recommender (from the mock-up): `index.html`, `app.js`, `app.css`, `explain.json`, `README.md`
  (data contract), `js/optimizer.js`, plus `js/util.js`, `js/status.js`, `js/errorlog.js` copied from the explorer.
  Synthetic banner and tags removed; v2 sizing (target utilization levels shown as hours per point per day), profit,
  detailed cost table per build type (ct and % inputs, AC energy "to be rechecked" warning), results with
  investment / profit / payback, low-confidence reason (distance or feature range), usage layer AC/DC switch,
  year UI hidden while `scenarios.json` has no years. `mockup/` left unchanged as reference.
- Checked in the browser: Stuttgart, 15 km, both types, AC €200k / DC €1M → 18 AC picks (36 points, €199,800 used,
  €28,148 annual profit), 5 DC picks (10 points, €866,505, €71,819). Page loads with no console errors (recheck
  9 Dec 2026 after the last edit); /explorer/ loads without errors.
- Not tested in the browser: version-mismatch message, Landkreis area mode, years path.

## Follow-ups (9 Dec 2026)

- "Close to profitable, not proposed" list (user request after Landkreis Tübingen showed AC picks only in Tübingen
  city: Rottenburg's best AC site predicts 4.0 h per point per day, break-even 4.1 h). Display only, optimizer
  unchanged. `candidates.json` got the municipality per candidate (`APP_DATA_VERSION` 2); places in the list and
  popups are named by municipality.
- Results header pills overflowed (text wrapped inside a 28 px pill): `white-space: nowrap`, shorter labels
  (Method / Model / Limits, full names as tooltips).
- `src/serve.py` sends `Cache-Control: no-cache`, so the browser never mixes a cached old page with new data.
- `explain.json` "Limits" corrected: picks lie close to existing stations, not in gaps.

## Team decisions applied (9 Dec 2026)

- AC energy cost 23 ct (was 20). Break-even AC 19.6 % (4.7 h per point per day), DC 14.1 % (3.4 h).
- Sample weights √valid days in the main model: `MAIN_VARIANT = "monotone_weighted"`; comparison variants
  `unconstrained_weighted` (constraint only) and `monotone` (weights only). Tuning fits with weights.
  Spearman / area under curve, main vs unweighted: block CV AC 0.472 / 0.754 vs 0.471 / 0.752, DC 0.449 / 0.740 vs
  0.444 / 0.738; new-site AC 0.376 / 0.678 vs 0.368 / 0.676, DC 0.410 / 0.711 vs 0.399 / 0.715. Beats k-nearest
  neighbours everywhere (no flags). Low-confidence distance unchanged at 3 km (15.9 % of candidates flagged).
- Low-confidence rank condition kept (decided).
- New rule: minimum distance to existing register stations of the same class, AC 250 m, DC 1,000 m (values decided
  9 Dec 2026, changeable in the page; `EXISTING_SPACING_M`). Whole of BW: AC 1,242 eligible profitable candidates (3,381 without the
  rule, 40 at 500 m), DC 566 (3,058 without, 89 at 3,000 m). Picks: AC 45, DC 11; median distance of the picks to a
  same-class station AC 291 m, DC 1,035 m. App data version 3 (`existing_m` column, `existing_spacing_m` default).
- Docs updated: `CLAUDE.md`, `README.md`, `app/README.md`, `todos.md`, decision records v1 / v2.
- Pipeline rerun from analyze: 16 min; 38 tests pass.

## Optimizer v1: Erlang sizing over the lifetime (10 Dec 2026)

Brings the code to `optimizer_v1.md` §4–§8 as agreed with the supervisor. Design and plan:
`docs/superpowers/specs/2026-12-10-optimizer-v1-erlang-sizing-design.md`, `docs/superpowers/plans/2026-12-10-optimizer-v1-erlang-sizing.md`.

- **Hourly profile** (`src/extract_profile.py`, one pass over the 36 weekly history files, 28 min): point-hours per
  local hour on valid station-days, per class, weekday and weekend, normalized so 5/7 × weekday sum + 2/7 × weekend
  sum = 1. Station-days: AC 329,250 weekday / 147,668 weekend, DC 92,691 / 41,407. AC is flat with an overnight base
  (peak 11:00, 1.43 × the hourly mean); DC peaks at midday (1.63 ×) and is busier at weekends. The same pass writes
  virtual 2/4/6-point curves of 749 large sites (median ≥ 6 live points; 436 AC, 313 DC).
- **Sizing** (`src/optimize.py`, mirrored in `app/js/optimizer.js`): Erlang loss model per hour slot; offered demand
  backed out from the predicted occupancy at 2 points by bisection (capped and flagged at 95 %; no candidate reaches
  it); lifetime profit (net present value) over 8 years with demand growth (Kreis factors when
  `data/raw/standorttool_kreise.csv` exists, else 5 % per year, switch in the page); size = the n in {2, 4, …, cap}
  with the highest lifetime profit; ranking by lifetime profit ÷ investment. Per pick: payback, expansion year, grid
  size (best size in year 5), pair table, cap flag. The Comfortable / Standard / Lean levels are removed.
- **Result:** sizes stay at 2 almost everywhere. AC: no candidate above 2 (highest prediction 41.8 %: the 3rd and 4th
  point rescue about 5 h per day, worth about €1,170 per year against about €2,000 per year for the pair). DC: 24
  candidates at 4 points (prediction ≥ 36 %). Whole BW with the placeholder budgets: AC 5,148 profitable, 45 picks;
  DC 1,866 profitable, 11 picks; break-even AC 16.1 % (3.9 h), DC 11.6 % (2.8 h) with growth; 19.6 % / 14.1 % without
  growth (= the old annual break-even). Growth roughly quadruples the AC profitable set (1,242 → 5,148).
- **Erlang calibration** (`docs/results/erlang_calibration.md`): median relative error of the served share at 2 / 4 /
  6 points: AC −0.2 % / −0.0 % / −0.0 %, DC −4.6 % / −0.2 % / −0.0 %. Erlang below the virtual curve is expected (the
  virtual curve counts drivers who would have been turned away); it is not above it, so the profile is not too flat.
- **Backtest** (`docs/results/backtest.md`, new-site test, top 20 % with spacing): observed mean occupancy of the
  picks, model / nearest neighbours / supply gap / random: AC 15.8 % / 14.5 % / 14.6 % / 11.1 %; DC 13.5 % / 9.0 % /
  9.2 % / 10.1 %. Share of picks profitable with their observed occupancy: AC 47 % vs random 24 %; DC 55 % vs 29 %.
- **Page:** data version 4 (`candidates.json` gets `demand`, `sat`; `sizing.json` the profiles; `defaults.json`
  `growth`). Served curves are cached per candidate and computed up to 4 points first, extended only when 4 points
  beat 2 (exact: lifetime profit is concave in the number of points). The "close to profitable" list builds the full
  detail only for its 10 entries. Whole BW: growth change 1.2–1.3 s, budget change 0.3 s.
- Tests: 57 pass (Python–JavaScript agreement for growth on, off, and Kreis factors with a 3-year lifetime; Erlang,
  inversion, growth, sizes, expansion year, calibration, backtest).

## New cost table applied (20 Dec 2026)

`charging_cost_table.md` (14 Dec 2026) replaces the v2 §9 values in `src/params.py`; mapping and decisions in
`optimizer_v1.md` §5.

- Investment: AC €3,000 per site + €4,000 per point (2-point site €11,000, was €11,100); DC €35,000 per site +
  €137.50 per kW above 300 kW + €60,000 per point (2-point site €155,000, was €173,301; 10-point hub site cost €200,000).
- Running costs AC €250, DC €600 (DC demand charge dropped, was €3,078). Price net AC 45.4 ct, DC 62.2 ct (was 43.9 /
  59.2). Energy AC 27 ct, DC 19.9 ct (was 23 / 27). Sensitivity ranges from the table.
- Rerun `--rebuild --from optimize` (6.4 min) and `--only evaluate` (backtest). Whole BW, placeholder budgets, growth on:
  AC 2,107 profitable (was 5,148), 45 picks, break-even 18.3 % (was 16.1 %); DC 5,477 profitable (was 1,866), 12 picks
  (was 11), break-even 6.6 % (was 11.6 %). Without growth AC 22.1 %, DC 8.2 %, as in the table's own check. Sizes stay
  at 2.
- Backtest, share of picks profitable with their observed occupancy, model vs random: AC 35 % vs 19 % (was 47 / 24),
  DC 82 % vs 63 % (was 55 / 29).
- `tests/test_optimize.py`: investment examples updated; the expansion-year hand case uses demand 20 (at 40 the cheaper
  DC site now fills the 12-point cap, so there is no expansion year). 64 tests pass, 9 skipped (symbolic links on
  Windows).

## Kreis scenario factors as model input, lifetime 10 years (20 Dec 2026)

Decided 20 Dec 2026: the 2030 / 2035 Kreis factors (`optimizer_v1.md` §7) replace the flat 5 % per year growth in
sizing, lifetime profit and ranking; each Kreis's own supply trend; lifetime 10 years for AC and DC (was 8).

- `src/params.py`: `LIFETIME_YEARS` 10 / 10; `FUTURE_FACTORS_XLSX`, `KREIS_SUPPLY_TREND = "kreis"`;
  `SENSITIVITY_GROWTH` [5 %, 10 %]; `SCENARIO_YEARS` and `SUPPLY_TREND_YEARS` now also feed `src/build_future_factors.py`.
- `src/optimize.py`: `kreis_factors()` reads sheet `kreise` of `data/processed/future_demand_now_bw.xlsx`
  (`factor_2030` / `factor_2035`, state row dropped, every candidate Kreis must be present, factors must be positive).
  Without the workbook: warning and flat 5 %. Replaces the never-created `data/raw/standorttool_kreise.csv` and the
  register-based state supply trend. Sensitivity report: new row with the state supply trend, flat 5 % and 10 % rows.
  Break-even with Kreis factors uses the median factor per year (it fell back to 5 % before, as it has no Kreis).
- `src/app_data.py`: `APP_DATA_VERSION` 5 (`app/app.js` `DATA_VERSION` 5); `scenarios.json` gets the 44 factors and
  `supply` from the workbook. Page: demand table adds 2035, flat-rate note uses the lifetime instead of a fixed 8,
  help texts updated.
- Rerun `--rebuild --from optimize` (6.1 min) and `--only evaluate`. Whole BW, placeholder budgets: AC 1,856 profitable
  (5 % and 10 years: 7,751; 5 % and 8 years before: 2,107), 45 picks, break-even 19.6 %; DC 5,063 profitable (5,520;
  5,477), 12 picks, break-even 7.0 %. Separating the two changes (8 → 10 years with 5 %: AC 2,107 → 7,751 profitable;
  5 % → Kreis factors at 10 years: 7,751 → 1,856): the longer lifetime raises profitability, the factors lower it,
  because demand per point falls until about 2033 in the median Kreis. Sizes stay at 2. 33 % (AC) and 42 % (DC) of
  the picks are the same as with 5 %.
- Backtest (flat 5 %: the new-site test sites carry no Kreis), share of picks profitable with their observed
  occupancy, model vs random: AC 49 % vs 25 % (was 35 / 19), DC 91 % vs 73 % (was 82 / 63); the higher shares come
  from the longer lifetime.
- Tests: Kreis factors from a test workbook (state row, supply variants, missing Kreis, non-positive factors, missing
  file), the real workbook covers all 44 Kreise, break-even uses the median Kreis. 68 pass, 9 skipped.

## New data sources: census and extra destinations (21 Dec 2026)

Brings in the v1 §4 sources marked "to download / re-extract". Switched on 21 Dec 2026:
`params.EXTRA_FEATURE_GROUPS = ["census", "destinations_extra"]` (the model must be retrained: `--rebuild --from prepare`).

- `save_census_grid()` → `zensus_merkmale_500m_bw.json`: 6 Zensus 2022 100 m grids (direct Destatis zip URLs, 107 MB):
  average age, share 65+ / under 18, household size, living space per person, net rent per m²; resident-weighted to
  500 m, 1 km value where the 100 m value is withheld. Missing cells hold ≤ 1 % of residents. Ownership rate tested and
  dropped (rank correlation 0.91 with the home-charging share).
- `poi_osm_bw.geojson` gains rail_station, park_ride, leisure, tourism, fuel, food. Duplicates removed in
  `_dedupe_pois()` (all categories, so the base features change slightly): points inside a same-category area
  (1,354) and extra pieces of single-site facilities, merged within `OSM_MERGE_M` (1,126). 82,666 POIs; removed share
  park_ride 40 %, university 22 %, hospital 18 %, tourism 5 %, fuel 4 %, rail 4 %, all others ≤ 3.5 %.
- Groups in `features.EXTRA_GROUP_COLUMNS`: `census` (6 features, 1 km resident-weighted), `destinations_extra`
  (6 counts within 500 m). Local roads (secondary, tertiary, residential lengths within 1 km) tested and dropped:
  no gain, rank correlation 0.86 with residents.
- `src/check_new_features.py` → `docs/results/new_features_check.md` (2–4 min; not the full pipeline: site table,
  features, block cross-validation and new-site test of the main variant, hyperparameters tuned once and reused).
  Spearman change versus the previous features, cross-validation / new-site test, both groups together:
  AC +0.015 / +0.019, DC +0.007 / +0.027 (cross-validation better in 5 of 5 repeats for both classes). Alone: census
  AC +0.010 / +0.019, DC −0.008 / +0.012; destinations AC +0.008 / +0.006, DC +0.012 / −0.002.

## Open points for the team

1. Sizes stay at 2 almost everywhere with the current costs and predictions (see above). Expected given the costs,
   but worth discussing: is a pair of AC points really €2,000 per year, and does the model's shrinking of high
   predictions hide sites that would need 4?
2. 2030 / 2035 factors are in use (20 Dec 2026). `data/raw/standorttool_kreise_bw_raw.csv` is needed to rebuild the
   workbook; share it with `data/` so everyone can rerun `src/build_future_factors.py`.
3. Hosting not started (not needed for now).
