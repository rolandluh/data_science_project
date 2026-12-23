# Model Inputs

Data available for the charging station placement model. All files are in `data/processed/` unless noted otherwise.

This file lists what each data source offers. The features the model uses are built in `src/features.py`; how they were tested is in `docs/results/new_features_check.md`.

## Existing supply

| Data | Usable features |
|---|---|
| `ladesaeulen.json` (18,863 rows) | Location, charge points, power (`Nennleistung`), fast vs slow, operator, `Inbetriebnahmedatum` |

Derived features: distance to the nearest charger and kW per area. `Inbetriebnahmedatum` also provides the validation split.

## Observed usage

| Data | Usable features |
|---|---|
| `auslastung_taeglich_bw.parquet` (11,496 stations, 1,256,415 station-days) | Time-weighted daily occupancy, charging point-hours, peak-hour occupancy, session starts, validity flag (see `data_mobidata_bw_historic.md`) |
| `historie_parquet/` (weeks 05–51, week 50 missing) | Raw status history, e.g. for hourly profiles or out-of-order share |
| `auslastung_stationen_bw.parquet` (11,496 stations) | Last known position, operator, source, max power |

Usage and location are joined by station id. Positions come from the history itself: the one-day snapshot `historie_bw.geojson` (6,031 stations) lacks 2,778 of the 8,572 stations with enough usage days.

## Demand

| Data | Usable features |
|---|---|
| `bevoelkerung_500m.json` (49,074 cells) | Population per 500 m cell (Zensus 100 m cells summed) |
| `ev_anteil_5km_bw.geojson` (1,563 cells) | Share of cars with electric drive per 5 km cell (%) |
| `ev_bevoelkerung_500m_bw.json` (49,074 cells) | Parent 5 km EV share per populated 500 m cell; `ev_index` = residents × share / 100. Each 500 m cell lies fully inside one 5 km cell, so no area split is needed |
| `zensus_merkmale_500m_bw.json` (49,074 cells) | Average age, share 65+ / under 18, household size, living space per person, net rent per m² (resident-weighted from 100 m cells, else the 1 km value; see `data_zensus_attributes.md`). Model: `census` feature group |
| `einkommen_500m_bw.json` (49,074 cells) | Median monthly gross wage at residence (`median_income`, from the 1 km parent, else the 5 km parent, else the district, see `income_source`), resident employees split by population (`employees`), `wage_sum` = employees × median |

The BA publishes a median only for cells with at least 500 employees; 0 in the raw file means "not published". 8,800 cells (406k residents) have neither a 1 km nor a 5 km median and take their district median (BA table by place of residence, sheet 9.1 of `entgelt_kreise_wohnort_202512.xlsx`). The district table also confirms the grid covers full-time employees of the core group only: both add up to 21.45 M for Germany.

Cells marked `-` by the KBA (267 in Germany, 7 in BW) have no published value and are stored as no data.

## Destinations

Places where cars park for a while.

| Data | Usable features |
|---|---|
| `poi_osm_bw.geojson` (82,666 POIs) | POI count or distance per cell, by category: supermarket, retail, office, industrial, hospital, university; since 21 Dec 2026 also rail_station, park_ride, leisure, tourism, fuel, food (model: `destinations_extra` and `destination_distances` feature groups) |

Offices and food places are half of all POIs, so weight the categories instead of using a plain count.

Duplicates are removed at extraction (`_dedupe_pois()`): a point inside an area of the same category is the same place, and the pieces of single-site facilities (fuel 50 m, P+R and rail stations 100 m, hospitals and universities 150 m) are merged into one. Removed: P+R 40 %, universities 22 %, hospitals 18 %, tourism 5 %, fuel and rail 4 %, all others ≤ 3.5 %.

## Through traffic

| Data | Usable features |
|---|---|
| `strassen_osm_bw.geojson` (43,831 segments) | Distance to the nearest major road, road length per cell, road class, lanes, speed limit |
| `strassenpunkte_osm_bw.geojson` (1,512 points) | Distance to motorway junctions, rest areas and services |
| `verkehr_svz_bw.geojson` (5,638 sites) | Traffic in 2024 on motorways, federal, state and county roads: all vehicles, cars and vans, heavy vehicles, day types |

Traffic counts exist only at the counting sites, so traffic between them has to be estimated. See `docs/data_mobidata_bw_traffic.md`.

## Candidate sites

| Data | Usable features |
|---|---|
| `parkplaetze_bw.geojson` (28,475 sites) | Location, capacity, `capacity_charging`, fees, opening hours, max stay |
| `parkplaetze_osm_bw.geojson` (113,728 sites) | Location, access, capacity (21% filled), fee |
| `parkplaetze_kombiniert_bw.geojson` (139,864 sites) | Union of both: OSM base with MobiData attributes joined within 10 m (`source` = `osm`, `mobidata`, `osm+mobidata`); capacity 36% filled |

Exclude the 22,422 OSM sites tagged `access=private` (also in the combined file).

## Infrastructure constraint

| Data | Usable features |
|---|---|
| `umspannwerke_osm_bw.geojson` (12,867 substations) | Distance to the nearest substation, by type and voltage (21% filled) |
| `stromleitungen_osm_bw.geojson` (5,715 line segments, 8,125 km) | Distance to the nearest high-voltage line: `max_voltage_kv` readable for 98%; 7,940 km are ≥ 110 kV (110 / 220 / 380 kV) |

This is a rough proxy for grid connection. It shows where substations are, not their spare capacity. Filter by type first: 6,100 are `minor_distribution` and 5,667 have no type.

Local distribution transformers (Ortsnetzstationen) are mostly mapped as `power=substation` + `substation=minor_distribution` in the substation file; use those for a distribution-grid distance (`power=transformer` is too sparsely mapped in BW and is not extracted). `power=line` holds the high-voltage network; medium-voltage lines (`power=minor_line`, `power=cable`) are not extracted. 55 line segments carry `voltage=0` (`max_voltage_kv` = 0).

## Aggregation and boundaries

| Data | Usable features |
|---|---|
| `kreise_bw.geojson`, `laender.geojson` | Results per district, equity checks, Baden-Württemberg filter. Municipality outlines are in the raw VG250 ZIP (`VG250_GEM.shp`) but not processed |

## Still missing

- **Home-charging proxy:** no direct data yet for the parking-space correction. Zensus building data has not been checked.
