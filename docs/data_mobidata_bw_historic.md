# MobiData BW Historic Charging Data

## Overview

Real-time availability snapshots of EV charging stations across Europe, historized by the MobiData BW platform. Provides dynamic status data (available, charging, out-of-order) over time.

## Source

- **URL:** https://mobidata-bw.de/en/dataset/e-ladesaulen/resource/89fb3a0b-cc42-48a6-b17a-8f1b46abccf1
- **License:** Datenlizenz Deutschland Namensnennung 2.0
- **Historization start:** 28 January 2026 (marked "Work in Progress")
- **Format:** CSV (gzip-compressed), available as daily snapshots and weekly aggregates

## Download and storage (`src/extract_history.py`)

    python src/extract_history.py              # every week from 2026-W05 up to the last complete week
    python src/extract_history.py --refresh    # also re-download weeks the platform republished

- Weekly files: `https://mobidata-bw.de/daten/historisierung/woche/{YYYY}/{YYYYWW}_89fb3a0b-cc42-48a6-b17a-8f1b46abccf1.csv.gz`, saved as `data/raw/historie/{YYYYWW}_ladesaeulen_woche.csv.gz`
- Daily files: `.../historisierung/tag/{YYYY}/{YYYYMMDD}_89fb3a0b-....csv.gz`, saved as `data/raw/historie/{YYYYMMDD}_ladesaeulen.csv.gz`. Weekly and daily files both cut at local midnight (checked: 5 Oct 2026 runs 00:04–23:54 +02, week 39 runs Mon 00:04 – Sun 23:53), so a week missing from the weekly archive is rebuilt from its seven daily files without overlap.
- Each week is converted to `data/processed/historie_parquet/{YYYYWW}.parquet`, all columns as strings, columns as in that week's CSV.
- `data/raw/historie/manifest.json`: per week the source (`weekly`, `daily` or `missing`), files, remote size and date, row count.
- Already downloaded and converted weeks are skipped, so rerunning only adds new weeks. Downloads go to a `.part` file first and are checked against the remote size.

Status on 21 Dec 2026: weeks 05–51 except **week 41** (rebuilt from daily files 5–11 Oct, 7.9 M rows, fits its neighbours) and **week 50** (7–13 Dec; neither weekly nor daily files published: a gap). Weeks 42–51 were published on 21 Dec 2026.

## Contents

### Daily snapshot (20261018_ladesaeulen.csv.gz)

Single-day snapshot used for the map layer. After dedup by station ID (latest record per station) and spatial filter to BW: **6,031 stations**.

### Weekly files (202605–202651)

| Metric | Value |
|---|---|
| Files | 45 weekly gzip CSVs plus 7 daily files for week 41 (~40 GB total), converted to 46 Parquet files (~20 GB) |
| Coverage | Weeks 05–51 of 2026 (28 Jan – 20 Dec) without week 50 |
| Rows per week | 11–28 M (weeks 05–33), 1.6–2.1 M (weeks 34–39), 7–11 M (from week 40), 3–4 M in weeks with a feed outage (43, 46, 49) |
| Sources | 10 providers (datex2_ecomovement, opendata_swiss, datex2_chargecloud, datex2_enbw, datex2_tesla, and 5 smaller) |

### Key columns

| Column | Description |
|---|---|
| id / station_id | Station identifier (identical from week 24 onward) |
| source | Data provider identifier |
| chargepoint_available_count | Number of available charge points |
| chargepoint_charging_count | Number of actively charging points |
| chargepoint_outoforder_count | Out-of-order charge points |
| chargepoint_static_count | Static/fixed charge points |
| datastore_updated_at | Timestamp when the record was stored |
| geometry | WKT point geometry |

### Schema changes

- **Weeks 05–23:** 24 columns, no `station_id`
- **Weeks 24–36:** 23 columns, `station_id` added
- **Weeks 37–51:** 29 columns (adds `status_last_updated`, `realtime_data_outdated`, `last_updated`, `official_region_code`, `max_power_value`, `go_live_date`)

## Data quality issue: switch to change-only deltas

Row counts drop ~90% in mid-August. The first analysis (`docs/comparison_report_historic_mobidata.md`) dated this to week 34 (17 Aug 2026). The exact switch is **14 Aug 2026, 17:04**: the last full snapshot (16:50) has ~36,800 rows, the next one ~4,300. This is a **platform-side archiving change** (not a data loss):

- All providers affected uniformly; no outage
- Polling interval doubled (10 min → 20 min)
- Snapshots switched from full snapshots to change-only deltas. Confirmed from the data: in week 30, 94% of rows repeat the station's previous status; in week 36, 0.3% do.

Consequence: a mean over rows overweights busy stations after the switch, because idle stations write no rows. Occupancy must be time-weighted (see below). The supervisor's decision to use the data as it is still holds: the time weighting only reads the delta feed correctly.

## Other quality notes

- **`bnetza_api` rows:** one or two snapshots per week (e.g. 113,861 rows at 28 Jan 2026, 16:43) are register dumps without live status. They also caused the week 38 "102k stations" anomaly. Dropped for occupancy.
- **All points "unknown":** some sources report every point as unknown for long stretches (e.g. `datex2_ecomovement` in spring, `datex2_tesla` partly). This time is no data, not 0% occupancy.
- **Feed outages in autumn** (no snapshots published, so a new download does not help): 21 Oct 19:07 for 62 h; 25 Oct 02:17 – 26 Oct 10:31; 11 Nov 15:58 – 18 Nov 19:43 (only isolated snapshots in between); 2 Dec 10:40 – 14 Dec 10:04 (includes week 50). The days on which the November and December outages start and end have no valid station-days.
- **New providers:** `datex2_wirelane`, `datex2_smatrics` and `datex2_inergia` appear from 18 Nov 2026, `datex2_ewe` and `datex2_eulektro` by 14 Dec 2026. Stations in the feed per week rise from ~6,000 (week 45) to ~8,800 (week 51), so network-wide averages before and after are not based on the same stations.
- **Geometry axis order:** WKT points are `POINT (lat lon)` for some sources; the larger number is taken as latitude.
- **Low validity in weeks 25–26 and 29–31:** only about half the station-days reach 18 h of live status (> 90% in other weeks). Cause not checked yet.

## Daily occupancy (`src/extract_occupancy.py`)

`save_daily_occupancy()` reads the 46 weekly Parquet files one by one and keeps BW stations (spatial join with the state outline). Each row is a station status (available, charging, reserved points) that holds until the station's next row:

- **Before the switch** (next feed snapshot is full): the status ends at the next snapshot. A station missing from a full snapshot has no data.
- **After the switch** (next snapshot is a delta): the status holds until the station's next row, at most 72 h.
- **Feed outages** (no snapshot at all for more than 60 min, e.g. week 38): every status ends 20 min after the last snapshot.
- The switch is detected from the data: the first snapshot with fewer than 25% of the rows of the median of the previous 100 snapshots.

The status intervals are split at hour boundaries and summed per station and hour, then per station and day (Europe/Berlin):

| Field | Formula |
|---|---|
| `observed_hours` | Hours with a live status (available + charging + reserved > 0) |
| `charging_point_hours` | Σ charging points × hours (summed over points, so it can exceed 24) |
| `capacity_point_hours` | Σ (available + charging + reserved) × hours |
| `occupancy` | `charging_point_hours / capacity_point_hours` |
| `peak_hour_occupancy` | Highest hourly occupancy of the day (hours with ≥ 30 min of data) |
| `session_starts` | Rises in the charging count between two rows (a lower bound; short sessions between polls are missed) |
| `valid` | `observed_hours / 24 ≥ 0.75` |

Out-of-order, inoperative and unknown points are not counted as available.

Result: 11,496 BW stations, 1,256,415 station-days (917,280 valid), 28 Jan – 20 Dec 2026. Weekly occupancy 10–17%, with no jump at the switch (10.3% in week 33, 10.9% in week 34). The station-days up to 4 Oct 2026 are identical to the earlier run on weeks 05–40 (8,189 stations, 866,235 station-days, 611,016 valid). The model outputs still rest on that earlier run until the pipeline is rerun from `prepare.py`.

Outputs:

- `data/processed/auslastung_taeglich_bw.parquet`: one row per station and day
- `data/processed/auslastung_stationen_bw.parquet`: station name, operator, city, postal code, max power
- `data/processed/auslastung_bw.xlsx` (`save_occupancy_workbook()`): sheets Daily (with chart), Weekly and Weekday profile (formulas over Daily), Stations, Stations by week. Station occupancy there is total charging point-hours / total available point-hours over the valid days.

The full run takes about 20 min.

## Usage in project

- Map layer: historic station positions with live status (single-day snapshot)
- Analysis: daily, weekly and weekday occupancy per station; observed demand for validating the placement model
