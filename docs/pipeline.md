# Pipeline reference

What each step writes and where it comes from. Rules and decisions: `CLAUDE.md`.

## Data pipeline (`src/extract.py`)

Each `save_*()` function skips if its output file already exists. Delete the output to force regeneration.

| Function | Output | Key source |
|---|---|---|
| `save_districts()` | `kreise_bw.geojson` | BKG VG250 |
| `save_states()` | `laender.geojson` | BKG VG250 |
| `save_chargers()` | `ladesaeulen.json` | Bundesnetzagentur |
| `save_population()` | `bevoelkerung_500m.json` | Zensus 2022 (100 m cells summed to 500 m) |
| `save_ev_grid()` | `ev_anteil_5km_bw.geojson` | KBA 5 km grid (EV share, raw CSV added by hand) |
| `save_ev_population_grid()` | `ev_bevoelkerung_500m_bw.json` | 5 km EV share × Zensus 500 m residents (population-weighted) |
| `save_demand_gap_grid()` | `nachfrage_luecke_500m_bw.json` | Supply gap: public EV demand within 1.5 km / register charging points within 1.5 km (no point counts as one). Public demand = EV index × (1 − 0.9 × share of dwellings in 1–2-family houses), Zensus 2022 dwellings by building type (downloaded). Rate 0.9 calibrated against station occupancy: `src/sensitivity_home_charging.py`, `docs/sensitivity_home_charging_rate.md` |
| `save_income_population_grid()` | `einkommen_500m_bw.json` | BA median wage (1 km → 5 km → district fallback) + employees split by residents (`Grunddaten-regionale-Entgelte.zip` and `entgelt_kreise_wohnort_202512.xlsx`, added by hand) |
| `save_census_grid()` | `zensus_merkmale_500m_bw.json` | 6 Zensus 2022 attributes (age, share 65+ / under 18, household size, living space, rent), resident-weighted to 500 m. Model feature group `census` |
| `save_parking()` | `parkplaetze_bw.geojson` | MobiData BW (off-street + street) |
| `save_osm_parking()` | `parkplaetze_osm_bw.geojson` | OpenStreetMap (Overpass API, `amenity=parking`) |
| `save_combined_parking()` | `parkplaetze_kombiniert_bw.geojson` | OSM parking as base, MobiData attributes joined via `sjoin_nearest` within 10 m, unmatched MobiData sites appended (`source` = `osm`, `mobidata`, `osm+mobidata`) |
| `save_osm_roads()` | `strassen_osm_bw.geojson` | OpenStreetMap (Geofabrik PBF): motorway, trunk, primary |
| `save_osm_road_points()` | `strassenpunkte_osm_bw.geojson` | OpenStreetMap (Geofabrik PBF): junctions, rest areas, services |
| `save_osm_pois()` | `poi_osm_bw.geojson` | OpenStreetMap (Geofabrik PBF): supermarket, retail, office, industrial, hospital, university, rail station, park and ride, leisure, tourism, fuel, food; duplicates merged |
| `save_osm_substations()` | `umspannwerke_osm_bw.geojson` | OpenStreetMap (Geofabrik PBF): `power=substation` |
| `save_osm_power_lines()` | `stromleitungen_osm_bw.geojson` | OpenStreetMap (Geofabrik PBF): `power=line` ways; `max_voltage_kv` parsed from `voltage` |
| `update_history()` (`src/extract_history.py`, also `extract.download_historic_weeks()`) | `data/raw/historie/*.csv.gz`, `historie_parquet/{YYYYWW}.parquet`, `data/raw/historie/manifest.json` | MobiData BW weekly history files; a week missing from the weekly archive is rebuilt from its 7 daily files. Rerun any time to add new weeks (`--refresh` re-downloads republished weeks). Not part of `main()` (tens of GB) |
| `save_historic_stations()` | `historie_bw.geojson` | MobiData BW history snapshot |
| `save_daily_occupancy()` (`src/extract_occupancy.py`) | `auslastung_taeglich_bw.parquet`, `auslastung_stationen_bw.parquet` | Weekly history parquet: time-weighted occupancy per BW station and day |
| `save_occupancy_workbook()` (`src/extract_occupancy.py`) | `auslastung_bw.xlsx` | Daily / weekly / weekday / per-station occupancy report |
| `save_future_factors()` (`src/build_future_factors.py`) | `future_demand_now_bw.xlsx` | 2030/2035 demand factors per Kreis: StandortTOOL dashboard values (`data/raw/standorttool_kreise_bw_raw.csv`, read by hand from the chart descriptions, no download) + NOW study (2024) figures. Not skipped if the output exists |
| `save_profile_and_sites()` (`src/extract_profile.py`) | `auslastung_stundenprofil_bw.json`, `virtuelle_standorte_bw.parquet` | One pass over the weekly history parquet (~25 min): hourly usage profile per class (weekday / weekend) for the Erlang sizing, and virtual 2/4/6-point curves of large sites (median >= 6 live points) for the Erlang calibration |
| `save_traffic_counters()` (`src/extract_traffic.py`) | `verkehr_svz_bw.geojson` | Verkehrsmonitoring BW 2024 (`Test_Ergebnisse_2024_Excel.zip`, added by hand) + SVZ station list |

## Model pipeline (`src/run_pipeline.py`)

Every tunable value lives in `src/params.py`; each block there names the rerun command. Model outputs go to `data/processed/model/`, browser files to `data/processed/app/`, reports to `docs/results/`.

| Step | Output | Content |
|---|---|---|
| `prepare.py` | `sites`, `site_features`, `candidates`, `candidate_features`, `cells`, `cell_features` (.parquet) | Training sites (stations within 50 m, >= 14 valid days, AC/DC parts; usage corrected for the season, idle gaps of the change-only feed counted as idle, stuck days and mixed car-sharing operator left out), public parking candidates with AC/DC context rule, 500 m cells; features from `features.build_features()` (one function for all three) |
| `analyze.py` | `cv_predictions.parquet`, `newsite.parquet`, `model_<variant>.joblib`, `model_meta.json` | Demand model (`demand_model.py`), nested 2 km spatial block cross-validation (5 x 5), final models; new-site test (cut 5 Oct 2026) only with `--final-test`, once. Main variant `extra_trees`: extra trees, separate AC and DC models, square-root scale (competition may only lower a prediction; sample weights sqrt(valid days)); chosen in `docs/results/model_comparison.md` |
| `evaluate.py` | `docs/results/metrics.md`, `docs/results/backtest.md` | Baselines random, supply gap, k-nearest neighbours; Spearman, area under curve (top 20%), lift; 95 % ranges and a score with the operator unknown (as in the app) for the new-site test; backtest of the pick rule on the same test |
| `validate.py` | `docs/results/validation.md`, `docs/results/erlang_calibration.md`, `model/validation.json` | Error vs distance -> low-confidence distance, feed vs register comparison, competition partial dependence, grouped permutation importance, Erlang calibration against virtual k-point curves |
| `robustness.py` | `docs/results/robustness.md`, `docs/results/coverage_kreise.csv`, `model/robustness.json`, `model/robustness_cv.parquet` | Report only: Moran's I and mean residual per Kreis, other block sizes, feed coverage of the register per Kreis, parking match and the model without parking features (90 refits, ~10 min; kept in `robustness_cv.parquet`) |
| `predict.py` | `candidate_predictions.parquet`, `cell_predictions.parquet` | Occupancy at 2 points, operator averaged over the training mix, low-confidence flag |
| `optimize.py` | `docs/results/economic_sensitivity.md`, `model/sensitivity.json` | Erlang marginal-pair sizing over the lifetime (10 years, net present value, demand growth by the 2030 / 2035 Kreis factors from `future_demand_now_bw.xlsx`, flat rate without it) and greedy selection; Python mirror of `app/js/optimizer.js` (keep both identical; `tests/test_optimize.py` checks); sensitivity of picks to cost values and growth |
| `app_data.py` | `data/processed/app/*.json` | Browser files; `APP_DATA_VERSION` must match `DATA_VERSION` in `app/app.js` (contract in `app/README.md`) |
| `page_files.py` | `data/processed/app/borders.geojson` | Outlines the page draws: 44 districts and Baden-Württemberg from `kreise_bw.geojson` and `laender.geojson`, rounded to 4 decimals (at most about 7 m); without it the page reads the two large files. On the server also a `.gz` copy of every file the pages read |

## Historic data notes

- Weekly parquet files in `data/processed/historie_parquet/`, built by `src/extract_history.py` (weeks 202605 up to the last complete week)
- Raw gzip CSVs in `data/raw/historie/`; `manifest.json` there lists per week the source (weekly / daily) or why it is missing
- Week 41 (5–11 Oct 2026) is not in the weekly archive and is rebuilt from daily files. Week 50 (7–13 Dec 2026) has neither weekly nor daily files: a gap (occupancy treats it as no data)
- Feed outages in autumn 2026: 21–24 Oct, 25–26 Oct, 11–18 Nov, 2–14 Dec. New providers from 18 Nov raise the BW stations per week from ~6,000 to ~8,800 (see `docs/data_mobidata_bw_historic.md`)
- Occupancy files and hourly profile cover 28 Jan – 20 Dec 2026
- From week 40 the feed writes about four times as many rows per week as in weeks 34–39 (7.4 M vs ~2 M) and covers more BW stations (~6,150 vs ~5,600). Still change-only deltas (median ~6,500 rows per snapshot of ~45,000 stations, some snapshots up to ~30,000), so the delta rules of `extract_occupancy.py` still apply
- **Switch to change-only deltas: 14 Aug 2026, 17:04** (first snapshot with ~4k instead of ~37k rows; detected in `extract_occupancy.py`). Averages must be time-weighted (status holds until the next row), not row means.
- **Data drop (first dated week 34, 17 Aug 2026):** Platform-side archiving change — polling interval doubled, snapshots switched to change-only deltas. Not a data loss. See `docs/comparison_report_historic_mobidata.md`. Decision (supervisor): use the data as it is, no special handling.
- Week 38 is an anomaly (102k stations, 1404 min gap); also used as it is. The 102k rows are static `bnetza_api` register dumps (also once in week 05), dropped for occupancy
- All columns stored as strings in parquet — casting numerics would improve compression; deliberately left as is for now
- Coverage bias: the feed covers only about a third of stations and favours larger networks. Documented as a limitation in `README.md` and `docs/data_sources_summary.md`
