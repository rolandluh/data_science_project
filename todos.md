# To-dos

**Deadlines:** 25 Nov 2026 interim presentation · 22 Jan 2027 submission · 29 Jan 2027 final presentation.
**Plan:** `notes and concepts/demand_estimation_v1.md` with changes in `demand_estimation_v2.md` (§ = section there); optimizer: `notes and concepts/optimizer_v1.md` (opt. §). **Built so far:** `notes and concepts/implementation_log.md` (updated 9 Dec 2026). **Limits:** `notes and concepts/demand_limitations_v1.md`.

## P0: now

- [x] Interim presentation (plan and first steps). Include the coverage caveat: observed usage covers about half of register stations, favouring large operators and fast charging.
- [ ] Commit the analysis docs on `docs/analysis-plan` and open a PR.
- [x] Decide how to scale predictions to future demand → StandortTOOL district factors (v1 §9); hidden in the page until `data/raw/standorttool_kreise.csv` is filled by hand. (discussion pending; limitation H4).

## P1: login server (`server/`, 26 Dec 2026, branch `feature/auth`)

- [x] Accounts, guest login, Google login, rate limits, Arcjet, error handling, monitoring, ESLint, tests. Guides: `docs/security/`.
- [x] Email confirmation by link (`server/src/mail.js`), list of accounts (`npm run accounts`), login requests in the server log, welcome card.
- [x] Arcjet and healthchecks.io keys set and tried on this computer (26 Dec 2026). Arcjet runs in DRY_RUN there.
- [ ] healthchecks.io: set the check to period 5 minutes, grace time 10 minutes (it is 30 days and 5 days), then see one alert email arrive.
- [ ] Create the keys for Google and the Gmail app password and try each once for real.
- [x] Before going live (26 Dec 2026, branch `feature/go-live-protection`): daily backup of the accounts, limits for `/api/`, `/log-error` and pages, delete my account, privacy page, forgot password, browser rules on the map pages, SSH only with keys, automatic security updates, licence.
- [ ] Team: agree on the MIT licence, read the privacy page and set `CONTACT` in the server's `.env`.
- [ ] On the hosted server: run `bash deploy/harden-server.sh` once, try one restore (`docs/security/setup.md`), download a backup now and then.
- [ ] First start in Docker: not tested on a team computer; the pull request check starts everything and opens the page.
- [ ] Decide: the results interface `/api/` (`src/api.py`) is open without login on the hosted site, the pages are not.
- [ ] Before merging: in `/opt/ev-charging` on an existing server run `echo "JWT_SECRET=$(openssl rand -hex 32)" >> .env` once (otherwise the first update is undone), and a domain (HTTPS) before people create accounts.

## P1: data before modelling

- [x] Rerun `save_demand_gap_grid()`: `Wohnungen_nach_Gebaeudetyp_Groesse.zip` and `nachfrage_luecke_500m_bw.json` are missing on this machine (the supply-gap baseline needs them).
- [x] Download the Zensus 2022 grids (without ownership rate): average age, household size, share 65+ and under 18, living space per person (optional: net rent). Check the resolution per file.
- [ ] OSM re-extracts from the local PBF: rail stations and P+R (`park_ride=yes`); leisure and tourism POIs; local roads (secondary, tertiary, residential); fuel stations, fast food and restaurants along roads (DC context; not in the v1 feature list yet). Confirm discounters are tagged `shop=supermarket` with a brand.
- [x] Cost list with sources → v2 §9 cost table, `src/params.py`. (the budgets depend on it): hardware and installation per AC point (11 / 22 kW) and DC point (50 / 150 kW / HPC), grid connection, civil works, annual O&M, subsidies. One parameter file, each value marked sourced or assumed. (opt. §5 holds the older 8 Dec table; the code uses the 9 Dec v2 §9 values. Still weak: CPO roaming fees.)
- [x] Hourly demand profile per class (AC / DC, weekday / weekend) from the weekly parquet files; same pass: virtual k-point curves at large sites for the Erlang calibration (opt. §4). → `src/extract_profile.py` (10 Dec 2026).

## P1: site table and features (`src/prepare.py`)

- [x] Match feed stations to register rows within 50 m. The opening date is the earliest date at the site; flag batch-registered and company or dealer sites.
- [x] Merge stations into 50 m sites; split mixed sites into AC and DC parts.
- [ ] Parking-feature check: the share of training sites that match a combined-parking spot within 50 m. If the share is low, drop the parking features or derive them the same way for sites and candidates. (Checked 26 Dec 2026, `docs/results/robustness.md`: 62 % of AC and 65 % of DC sites match; the model is equally good without the features. Open: decide whether to drop them, needs a retrain.)
- [x] Site target table: mean occupancy, saturation share, valid days, station age.
- [x] Operator groups (6, by the data rule in §4).
- [x] One feature function for sites, candidates and 500 m cells, with a unit test for train / score consistency.
- [x] Split config: 2 km blocks (re-checked by distance matching), new-site test (cut 5 Oct 2026, was 1 Jul), 5 repeats.

## P1: model and validation (`src/analyze.py`, `src/evaluate.py`, `src/validate.py`)

- [x] Demand model (random forest, since 23 Dec 2026 extra trees) with nested block-CV tuning (pin the scikit-learn version); final model refit on all sites.
- [x] Baselines: random, supply gap, kNN.
- [x] Metrics per AC and DC: Spearman, top-20% AUC, lift@k, decile plot. (By operator group and size class: not in the report.)
- [x] Combined new-site test, scored once.
- [x] Error-vs-distance plot, which sets the "Low confidence" threshold. (Threshold done: 10 km since 23 Dec 2026, was 3 km; operator-type flag not done.) Also flag candidates near operator types absent from the feed.
- [x] Feed-vs-register diagnostic as an automated report: redo with full-year coordinates (weekly parquet files), per Kreis; check rural coverage and what the ≥ 14-day filter drops. → `docs/results/robustness.md` §3 and `coverage_kreise.csv` (26 Dec 2026).
- [x] Sensitivity checks: block size. (Growth off / 10 % per year: done in `docs/results/economic_sensitivity.md`; target levels removed with the Erlang sizing.) (Block size: `docs/results/robustness.md` §2, 26 Dec 2026.)
- [ ] Settle the open items in §10: ramp-up filter, batch sites, 923 unmatched stations. Tie-breaker thresholds: opt. §10. (√days weights: decided yes, 9 Dec 2026.)
- [x] Moran's I on the residuals (§11). → `docs/results/robustness.md` §1 (26 Dec 2026). Open: DC errors within 1 km are alike (0.30).
- [x] Decide where the optimizer runs → browser (`app/js/optimizer.js`), mirrored in `src/optimize.py`. (browser or `serve.py`) before app work starts.

## P2: hand-off, optimizer, map

- [x] Sizing lookup table and saturation rule (§5). → replaced by the v2 target-utilization rule.
- [x] Sizing: Erlang loss model, inversion and marginal-pair rule (opt. §4), lifetime version with demand growth; calibration against virtual k-point curves (`docs/results/erlang_calibration.md`). (10 Dec 2026)
- [x] AC/DC context rule (opt. §3). Extract built-up areas only if the primary-road rule must be restricted.
- [x] Precompute predictions for parking candidates (~117k) and 500 m cells (~49k) into `data/processed/`.
- [x] Profit per candidate (opt. §5) and greedy optimizer by profit ÷ investment (deliberately simple): area filter, separate AC and DC € budgets, spacing rule (opt. §6). Plus minimum distance to existing stations (9 Dec 2026).
- [x] Optimizer unit tests, built alongside: (`tests/test_optimize.py`; empty area not tested.) budget never exceeded, spacing respected, AC and DC kept apart, empty area handled. (Inversion returns served = predicted: tested, 10 Dec 2026.)
- [x] Optimizer validation (opt. §8): sensitivity of the spacing between picks done in `docs/results/economic_sensitivity.md` (26 Dec 2026). (Backtest of the picks: `docs/results/backtest.md`; sizing check: Erlang calibration; done 10 Dec 2026.) (Where picks land, economic sensitivity and the existing-station rule off / on: done in `docs/results/economic_sensitivity.md`.)
- [x] Value assumptions for the energy and returns display: delivered kW per class, price and energy cost per kWh, lifetime, discount rate.
- [x] Map: recommendation layer with budget and cost controls, cell heatmap, overused-stations layer. → `app/`.
- [ ] Usability check with non-technical users.

## P2: course requirements

- [x] Single entry point (`src/run_pipeline.py`) (Retraining cadence not decided.) with error handling and output plausibility checks; decide the retraining cadence (§11).
- [ ] Host the app on bwCloud.
- [ ] Rebuild `docs/deployment_workflow.pdf` with `python docs/make_deployment_pdf.py` (needs the package reportlab; the PDF still says "random forest").
- [x] README with run order and architecture.
- [ ] Move final decisions into `docs/analysis_plan.md` (still a skeleton); update the stale `docs/project_outline.md` and the summary at the top of `Analysis Q&A.md`.
- [ ] 3-minute video, 3-sentence summary, final presentation.
- [ ] Clear per-person commit history (grading is individual).

## P3: if time is left

- [ ] Find out why only about half of station-days are valid in weeks 25–26 and 29–31.
- [ ] Update the VG250 boundaries (from 2020; municipal mergers may break joins).
- [ ] Optimizer validation: compare greedy with an exact solver on a small area; check picks against sites built since.
- [ ] Future additions: §12 of the v1 record (demand model) and opt. §11 (optimizer: decay rule, accessibility mode, joint allocation).
