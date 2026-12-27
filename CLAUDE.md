# CLAUDE.md

EV charging station placement for Baden-Württemberg: Python pipeline (data → usage model → profit check → greedy optimizer) and a Leaflet recommender page. University project (DS500, Winter 2026/2027), team: Arun, Marko, Roland. Submission 22 Jan 2027.

## Commands

```bash
pip install -r requirements.txt
python src/run_pipeline.py     # All steps in order (extract -> prepare -> analyze -> evaluate -> validate -> predict -> optimize -> app_data -> page_files)
python src/run_pipeline.py --rebuild --from optimize   # recompute from a step (asks before deleting its outputs; --yes skips)
python src/extract.py          # Download raw data (if missing) and generate processed files (skips if output exists)
python src/serve.py            # Recommender at http://localhost:8000/app/, data explorer at /explorer/ (logs frontend errors to logs/error.log)
python -m pytest tests         # Tests (features consistency, metrics, diagnostics, optimizer incl. JavaScript agreement via node)
docker compose up -d --build   # Hosted stack (web, scheduler, api, db); refresh every month via src/refresh.py (docs/deployment.md)
```

Order: extract → prepare → analyze → evaluate → validate → predict → optimize → app_data → page_files. Hosted stack: `docs/deployment.md`.
python src/run_pipeline.py                              # all steps; a step skips outputs that already exist
python src/run_pipeline.py --rebuild --from analyze     # recompute from a step (deletes its outputs, asks first; --yes skips)
python src/analyze.py --quick                           # model smoke test (1 repeat, 2 folds)
python -m pytest tests                                  # all tests; one file: python -m pytest tests/test_features.py
cd server && npm start                                  # same pages with login, http://localhost:3000 (npm install once)
cd server && npm run check                              # ESLint and tests of the login server
python src/serve.py                                     # recommender http://localhost:8000/app/, explorer /explorer/
docker compose up -d --build                            # Hosted stack (web, auth, scheduler, api, db); refresh every month via src/refresh.py (docs/deployment.md)
```

Order: extract → prepare → analyze → evaluate → validate → robustness → predict → optimize → app_data. Hosted stack: `docs/deployment.md`.

## Where to look

- `docs/pipeline.md`: every output file, its function and source, and the history data notes. Read it before changing a pipeline step.
- `src/params.py`: every tunable value, with its source and rerun command. Put new tunables there.
- `notes and concepts/`: decision records. Model: `demand_estimation_v1.md`, changes in `demand_estimation_v2.md`, limits in `demand_limitations_v1.md`. Optimizer: `optimizer_v1.md`. Built so far: `implementation_log.md`. Edit this folder only with the user's approval.
- `docs/security/`: login server (`server/`), rate limits and bot rules. The numbers are in `server/src/limits.js`; change both together.
- `todos.md`: open items. `docs/results/`: generated reports, never edited by hand.

## Easy to get wrong

- A changed parameter or source has no effect until the old outputs are deleted (`--rebuild`, or by hand for `extract` outputs).
- Raw CSVs may use `;` as separator and `,` as decimal mark. Map coordinates are EPSG:4326, distances are computed in EPSG:25832.
- Baden-Württemberg = AGS prefix `08`, or a spatial join with `laender.geojson`.
- The usage history switched to change-only rows on 14 Aug 2026, 17:04. Averages must be time-weighted (a status holds until the next row), never row means.
- The usage feed covers only part of the stations and favours large networks. State this limit with any result built on it.
- `app/js/optimizer.js` and `src/optimize.py` implement the same rules; change both together (`tests/test_optimize.py` compares them).
- `APP_DATA_VERSION` in `src/app_data.py` must match `DATA_VERSION` in `app/app.js`.
- The new-site test is scored once per final model and only runs with `--final-test`. Choose models and settings by block cross-validation only.

## Git

- `data/` is git-ignored; shared separately
- Branch protections (PR required, signed commits)
- Never push to main, always create a branch first, and then commit thourgh it and create a pull request
- Commit messages don't include claude participation
- The repository is public. Once per computer: `python src/check_secrets.py --install`, then every push is checked for passwords, keys and private data files

## Analysis phase (demand estimation → recommendation → spatial optimization)

Implemented end to end (steps and results: `notes and concepts/implementation_log.md`; open items: `todos.md`). Plan: `docs/analysis_plan.md`. Decision record: `notes and concepts/demand_estimation_v1.md` (reasoning in `Analysis Q&A.md`). Limits: `notes and concepts/demand_limitations_v1.md`. Optimizer (AC/DC rule, sizing, economics, selection): `notes and concepts/optimizer_v1.md` (reasoning for sizing: `sizing_options.md`, `archived/sizing_plan_A.md`; implemented 10 Dec 2026 as Erlang marginal-pair sizing over the lifetime, see `implementation_log.md`), `optimization_ideas.md`, `optimization_limitations_v1.md`. User inputs: `user_input.md`. Inputs: `docs/model_inputs.md`. Literature: `literature/`.

## Working rules

- Scope: 3 students, about 8 weeks to submission. Every method must be explainable by the team; prefer standard pandas / geopandas / scikit-learn approaches and flag new dependencies or anything adding more than ~2 days of work.
- Be pragmatic: simplest defensible method first, with a baseline before anything more complex.
- For a non-trivial method choice, give 2–3 options with trade-offs and a recommendation instead of silently picking one.
- State assumptions and parameters explicitly and keep tunable ones in one place, not buried in code. Record non-obvious decisions (what, why, limits) in `notes and concepts/` once the user approves the edit; only mark something decided once the user agreed.
- Say when unsure or when a claim isn't backed by our data or `literature/`. Don't invent citations or numbers.
- Every model or output needs a validation: baseline comparison, time split and/or spatial hold-out, sensitivity check.
- Grading rewards automation, error handling, validation and readable documentation. Prefer scripts in `src/` over notebooks, plug new steps into the existing structure (`prepare.py`, `analyze.py`, `evaluate.py`, `validate.py`, `predict.py`, `optimize.py`, `app_data.py`, registered in `run_pipeline.py`), and put new tunables in `src/params.py` with their rerun command.
- No abbreviations or acronyms in explanations. Write terms out in full (RF = Random forest, AUC = Area under curve). Only explain technical terms if i ask to do so.

Personal overrides go in `CLAUDE.local.md` / `.claude/settings.local.json` (git-ignored).
