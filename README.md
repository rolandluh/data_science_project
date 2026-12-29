# data_science_project
Arun, Marko, Roland: Topic: tdb

## Topic 12: Optimizing the placement of EV charging stations (Baden-Württemberg)

Recommender for new public charging sites. A tree-based model predicts the usage (occupancy per charging point) of every
public parking site in Baden-Württemberg, the Erlang loss model sizes each site pair by pair over its lifetime (lifetime
profit with demand growth), and a greedy optimizer picks the most profitable sites per euro within an AC and a DC budget. Everything is shown in an interactive web map.

## Project structure

```
app/                  Recommender page (static HTML/JS, Leaflet; no build step), see app/README.md
  js/optimizer.js     Erlang sizing, lifetime profit and greedy optimizer (mirrors src/optimize.py)
ai/                   Training of the chat's language model and its test messages, see docs/chat_assistant.md
explorer/             Earlier data explorer map (all input layers)
data/
  raw/                Downloaded source files (git-ignored)
  processed/          Processed data (git-ignored)
    model/            Site table, features, trained models, predictions
    app/              Browser files the recommender page reads
docs/                 Data source notes, analysis plan
  security/           Bot protection and its numbers, setup of the login server, HTTPie commands
  results/            Generated reports: metrics, diagnostics, economic sensitivity (with plots)
notes and concepts/   Decision records (demand_estimation_v1.md, _v2.md), implementation log
src/
  params.py           Every tunable value (costs, model, rules), with the command to rerun after a change
  run_pipeline.py     Runs all steps below in order
  extract*.py         Download and prepare all data (occupancy, hourly usage profile, traffic)
  prepare.py          Site table, candidates, 500 m cells and their features (features.py)
  analyze.py          Demand model: spatial block cross-validation, new-site test, final models
  evaluate.py         Baselines (random, supply gap, k-nearest neighbours), metrics, backtest of the pick rule
  validate.py         Diagnostics, the low-confidence distance, Erlang calibration
  robustness.py       Error pattern on the map, block size, feed coverage per Kreis, parking features
  predict.py          Predictions for all candidates and cells
  optimize.py         Erlang sizing and optimizer (mirror of the page), sensitivity check
  app_data.py         Browser files for the page
  page_files.py       Small border file for the page; on the server also ready-compressed copies
  serve.py            Local web server
  assistant.py        Language model of the chat (optional)
server/               Login server (Node.js, Express): accounts, Google login, rate limits, bot protection, monitoring
tests/                pytest tests (python -m pytest tests)
requirements.txt      Python packages (scikit-learn pinned: the saved models need the same version)
```

## Data

| Output in `data/processed/` | Content | Source |
|---|---|---|
| `ladesaeulen.json` | 18,863 charging stations in BW | Bundesnetzagentur Ladesäulenregister (1 Sep 2026) |
| `historie_bw.geojson` | 6,031 BW stations with live status | MobiData BW history, 18 Oct 2026 snapshot |
| `ev_anteil_5km_bw.geojson` | 1,563 5 km cells touching BW with the share of cars with electric drive (%) | KBA 5 km grid (`kba_pkw_elektro_gitterzellen_2025.csv`, added by hand) |
| `bevoelkerung_500m.json` | Population per 500 m cell in BW (Zensus 100 m cells summed) | Zensus 2022 grid |
| `einkommen_500m_bw.json` | 49,074 populated 500 m cells: median monthly gross wage at residence (1 km parent, else 5 km parent, else district), resident employees split by population, `wage_sum` = employees × median | Bundesagentur für Arbeit grid data (Dec 2024 / Dec 2025) and district table by place of residence (sheet 9.1, 31 Dec 2025) |
| `zensus_merkmale_500m_bw.json` | 49,074 populated 500 m cells: average age, share 65+ / under 18, household size, living space per person, net rent per m² (resident-weighted from 100 m cells, else the 1 km value) | Zensus 2022 grids (6 downloads) |
| `ev_bevoelkerung_500m_bw.json` | 49,074 populated 500 m cells with the parent 5 km EV share and `ev_index` = residents × share | KBA 5 km grid and Zensus 2022 |
| `parkplaetze_bw.geojson` | 5,882 off-street parking sites in BW | MobiData BW parking data |
| `kreise_bw.geojson`, `laender.geojson` | District and state outlines | BKG VG250 |
| `parkplaetze_osm_bw.geojson` | 113,728 parking sites in BW | OpenStreetMap (Overpass API) |
| `parkplaetze_kombiniert_bw.geojson` | 139,864 parking sites shown on the map: OSM base (111,389 OSM only, 2,339 with MobiData attributes joined within 10 m) plus 26,136 unmatched MobiData sites; `source` column marks the origin | `parkplaetze_osm_bw.geojson` and `parkplaetze_bw.geojson` |
| `strassen_osm_bw.geojson` | 43,831 road segments in BW: motorway, trunk, primary | OpenStreetMap (Geofabrik extract) |
| `strassenpunkte_osm_bw.geojson` | 1,512 motorway junctions, rest areas and service areas in BW | OpenStreetMap (Geofabrik extract) |
| `poi_osm_bw.geojson` | 82,666 POIs in BW (one point per place: duplicates of the same place removed): supermarket, retail, office, industrial, hospital, university, plus rail_station, park_ride, leisure, tourism, fuel, food | OpenStreetMap (Geofabrik extract) |
| `umspannwerke_osm_bw.geojson` | 12,867 substations in BW, as a rough proxy for grid connection | OpenStreetMap (Geofabrik extract) |
| `verkehr_svz_bw.geojson` | 5,638 counting sites with 2024 traffic, shown on the map | Verkehrsmonitoring BW 2024 and SVZ station list |
| `auslastung_taeglich_bw.parquet` | Time-weighted occupancy per BW station and day (charging point-hours, occupancy, peak hour, session starts) | MobiData BW weekly history |
| `auslastung_bw.xlsx` | Readable report: daily, weekly, weekday profile, per station, station by week | Built from `auslastung_taeglich_bw.parquet` |

Raw files that are not used: the KBA stock tables (FZ3, FZ13, FZ27). The weekly history files feed the occupancy step but are not shown on the map.

Data source details: `docs/data_*.md` (one file per source) and `docs/data_sources_summary.md`.

## Model outputs

| Output | Content | Step |
|---|---|---|
| `model/sites.parquet`, `site_features.parquet` | Training sites: stations within 50 m with at least 14 valid days, split into AC and DC parts, mean occupancy per point, 58 features | `prepare.py` |
| `model/candidates.parquet`, `candidate_features.parquet` | 115,102 public parking candidates, AC or DC by context rule | `prepare.py` |
| `model/model_<variant>.joblib`, `model_meta.json` | Final models (main variant: extra trees, separate for AC and DC, monotone competition constraint, sample weights √valid days), tuned parameters, occupancy percentiles | `analyze.py` |
| `model/cv_predictions.parquet`, `newsite.parquet` | Out-of-fold and new-site test predictions | `analyze.py` |
| `model/validation.json` | Low-confidence distance and diagnostics | `validate.py` |
| `model/candidate_predictions.parquet`, `cell_predictions.parquet` | Predicted occupancy at 2 points, low-confidence flag | `predict.py` |
| `app/*.json` | Browser files (data contract in `app/README.md`) | `app_data.py` |
| `app/borders.geojson` | Outlines of the districts and of Baden-Württemberg, rounded for the page | `page_files.py` |

Results: `docs/results/metrics.md` (model against baselines), `backtest.md` (pick rule against baselines),
`validation.md` (diagnostics), `erlang_calibration.md` (sizing model against large sites),
`economic_sensitivity.md` (optimizer under low / high cost values and growth).

## How to run

1. Install the packages: `pip install -r requirements.txt`
2. Run the whole pipeline: `python src/run_pipeline.py` (downloads raw files if missing; every step skips outputs that
   already exist). `--list` shows the steps, `--from <step>` starts later, `--rebuild` recomputes, `--tests` runs the
   tests at the end. After changing `src/params.py`, run the command written next to the value.
3. Start the server from the project root: `python src/serve.py`
4. Open http://localhost:8000/app/ (recommender) or http://localhost:8000/explorer/ (data explorer)

With login, rate limits and bot protection (needs Node.js 24.5 or newer) use this server instead of step 3:
`cd server`, `npm install`, `npm start`, then open http://localhost:3000/. Google login, Arcjet and monitoring need
your own keys: `docs/security/setup.md`.

Without the history data (about 78 GB) the model steps still run from `data/processed/` and `data/raw/vg250.zip`:
`python src/run_pipeline.py --skip extract`. For the page alone, `data/processed/app/`, `kreise_bw.geojson` and
`laender.geojson` are enough.

The history download is separate and large (about 20 GB for all weeks in 2026). Run it only when needed: `download_historic_weeks()` in `src/extract.py`.

## Hosting on a server (Docker)

The app runs on one Linux server in Docker containers (web server with automatic HTTPS, scheduler, error log,
Postgres) and refreshes its data on its own about every month: newest charging register, parking and
OpenStreetMap data; candidates are scored again with the trained model, every release is checked before it goes
online, and the old data is replaced in one step on the website and in the database. Setup, commands and limits:
`docs/deployment.md`; overview with diagrams: `docs/deployment_workflow.pdf`.

```bash
bash deploy/setup-server.sh                                    # once, as root on a fresh Ubuntu server
docker compose exec scheduler python src/refresh.py status     # releases online, last result, next refresh
```

## Licence

The code is under the MIT licence (`LICENSE`). The data is not part of it: every source keeps its own licence, see
`docs/data_sources_summary.md`.

## Known limits

- The map is checked for syntax and served correctly; layout and speed have not been verified in every browser.
- OSM data depends on volunteer mapping. Tags can be incomplete: only 21% of substations have a voltage, and 6,100 of the 12,867 are tagged `minor_distribution`.
- Usage is a snapshot, not a session record: utilisation is estimated from charge-point status.
- The historic feed covers stations across Europe; the BW subset is biased toward networks with live feeds. It covers only about a third of the stations in the register and over-represents larger networks, so utilisation estimates from it may not hold for smaller operators or for regions they serve.
- The historic data is used as it is (agreed with the supervisor). The feed switched to change-only deltas on 14 Aug 2026, 17:04, so occupancy is time-weighted per station rather than averaged over rows. Static `bnetza_api` rows (the cause of the week 38 anomaly) are dropped.
- In weeks 25–26 and 29–31 only about half the station-days reach 18 h of live status; the cause has not been checked.
- The EV share and income are published per 5 km and 1 km cell. Within a cell they are assigned evenly to all populated 500 m cells; only population varies at 500 m.
- Income covers full-time employees only. Sparse cells without a published median take the 5 km or district median.
- The model learns only from places where operators chose to build, and from the third of stations in the live feed.
  Candidates far from training sites or outside their feature range are flagged as low confidence.
- Profit rests on assumed costs and prices (decision record v2 §9), not on observed revenue. Demand growth over the
  lifetime is a scenario (flat 5 % per year by default, or Kreis factors), not a forecast. The Erlang sizing assumes
  drivers who find every point busy leave and arrivals are random within the hour; the hourly profile is of served,
  not arriving, usage (optimizer_v1 §9). The optimizer is greedy, not a proven optimum, and its spacing distances are judgement.

## Different ideas

Ideas raised during development, not yet implemented.

**Demand and placement**
- Simple demand model: EV cars per area × sessions per EV, minus the charging capacity within access distance; highest gap = candidate site.
- Machine learning: gradient-boosted regression of station utilisation on area features, validated with region-grouped cross-validation; clustering of areas as a first step.
- Scenario comparison: save input sets (radius, budget, objective) and compare the results side by side.

**Road network**
- Road length and share of major roads (motorway, trunk, primary) per cell or municipality.
- Distance from each cell to the nearest major road, for highway charging sites.
- Travel-time accessibility on a routing graph, instead of straight-line distance.

**Grid connection**
- Distance to the nearest substation or high-voltage line, from OpenStreetMap, as an indicative check for a clicked location.
- A real connection check would need grid-operator data (capacity, connection requests), which is not public.
- The check needs a backend server, which would need approval as a new library.

**Usage**
- Daily or weekly utilisation per station from the historic feed (charge points charging ÷ total).
- Validate the biased 6,031-station feed against the register by operator and location.
- Merge variant operator names (e.g. "EnBW mobility+" and "EnBW Ostwürttemberg") before analysis.

**Social factors and user inputs**
- Equity weight, favouring low-income or underserved areas.
- Share of residents without private parking, who usually cannot charge at home.
- Age focus, rural-versus-urban balance, commuter versus local charging.
- Target user groups: fleets, private drivers, visitors.
- Peak-time focus and a grid-capacity limit per site.
- Areas to avoid (e.g. protected zones) and phased rollout (stations per year).

**Map layers**
- On-street parking from OpenStreetMap `parking:lane` tags, which the MobiData download excludes.
- Area-weighted aggregation of the 5 km share to municipalities, as a cross-check.

**Data sources**
- Mobilithek and daten.bw for further BW datasets.
