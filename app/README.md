# EV charging site recommender (web page)

Interactive page for a charge point operator: choose an area, the charger type and a budget, and get ranked site recommendations with points, investment, annual profit and payback. Plain HTML, CSS and JavaScript modules with Leaflet; no build step. The sizing and the greedy optimizer run in the browser (`js/optimizer.js`, the same logic as `src/optimize.py`; a test checks that both agree).

## Run

```bash
python src/prepare.py
python src/analyze.py
python src/evaluate.py
python src/validate.py
python src/predict.py
python src/optimize.py
python src/app_data.py     # writes data/processed/app/*.json (the files this page reads)
python src/serve.py        # http://localhost:8000/app/   (the data explorer is at /explorer/)
```

`data/` is git-ignored, so everyone generates the files once on their own computer. `src/app_data.py` writes the files; `src/params.py` holds every default (costs, spacing, maximum points, sizing levels, low-confidence distance). The page refuses files whose `meta.version` is not 3 and tells you to run `python src/app_data.py`.

## What the page does

- **Inputs:** area (radius around a town or map click, or one or more Landkreise), charger type (AC, DC, both), budget per type. Inputs start empty; the results panel lists what is still missing.
- **Budget:** simple (euro per type) or detailed (build-type table for AC 11 kW and DC 150 kW: fixed cost per site, grid contribution, free kW, cost per point, running costs, lifetime, discount rate, delivered power, price, energy cost, greenhouse-gas quota; ct and % are converted to the euro per kWh and fractions the optimizer expects). Reset restores `defaults.json`. Each string in `defaults.recheck` is shown as a warning next to the AC energy cost.
- **Advanced:** target utilization level (Comfortable / Standard / Lean, shown as hours per point per day), maximum points, spacing between picks, minimum distance to existing stations of the same type, points override per pick, low-confidence distance, hide low-confidence candidates.
- **Optimizer (decision record v2 section 5 and 9), per type, on every input change:** leave out candidates closer than the minimum distance to an existing station of their type (`existing_m`), size each other candidate (points by target utilization, capped, then drop pairs that add no profit), never pick profit of zero or less, rank by profit divided by investment, skip candidates within the spacing distance or that no longer fit the budget.
- **Low confidence:** nearest site with usage data further than the chosen distance (`feed_m`), or at least one key feature outside the training range (`out_of_range` > 0). The popup names the reason.
- **Outputs:** numbered picks on the map with point badges, a ranked list per type (rank, place, points, hours per point per day, investment, annual profit, payback, low-confidence tag), a budget summary per type (budget, used, picks, total annual profit, profitable candidates and candidates in the area), and a popup with demand, served hours, energy, money figures, nearby context and Google Street View. Info points (`explain.json`) explain every input and output.
- **Map:** outside Baden-Württemberg greyed out; pan and zoom out limited to Baden-Württemberg plus 30 km (`VIEW_MARGIN_KM` in `app.js`). Candidate dots are clickable (same popup as a pick, marked "not proposed"); their clicks never toggle a Landkreis or move the radius centre.
- **Layers:** candidates in the area, expected usage of 500 m cells (typical AC or DC station, surface parking, no fee), overused stations, existing register stations.
- **Years:** `scenarios.json` has no future district factors yet (`years` is empty), so all year-related display is hidden. It appears automatically when `years` is filled.

## Data files

All files are in `data/processed/app/`. Tables use `{meta, columns, rows}`; every `meta` has `version` (3), `generated`, `source`, `synthetic` (empty).

### `candidates.json`
```
meta:    { ..., low_confidence_m, dc_rule_m, range_features, model: { variant, sklearn, trained, candidate_age_days } }
kreise:  [ { ags, name, type }, ... ]          # index = row.kreis
gemeinden: [ { ags, name }, ... ]            # index = row.gemeinde (VG250 municipalities)
columns: [ id, lat, lon, kreis, type, occ, low_conf, feed_m, out_of_range, dc_reason,
           residents_1km, destinations_500m, major_road_m, station_m, parking, source, gemeinde, existing_m ]
```
| Column | Meaning |
|---|---|
| `type` | "AC" or "DC" (context rule, decision record v2 section 6) |
| `occ` | predicted mean occupancy per point at 2 points (random forest) |
| `low_conf` | low-confidence flag at the default distance; the page recomputes it from `feed_m` and `out_of_range` |
| `feed_m` | metres to the nearest site with usage data (training site) |
| `out_of_range` | number of key features outside the training range (0 = none) |
| `station_m` | metres to the nearest existing register station (other than itself) |
| `existing_m` | metres to the nearest existing register station of the same type (no own-site exclusion); candidates below `defaults.existing_spacing_m` are not eligible |
| `dc_reason` | `motorway`, `primary road`, `supermarket` or empty (AC) |
| `residents_1km`, `destinations_500m`, `major_road_m` | context shown per pick |
| `parking`, `source` | OpenStreetMap parking tag; `osm`, `mobidata` or `osm+mobidata` |
| `gemeinde` | municipality the candidate lies in (index into `gemeinden`); used for place names and the "close to profitable" list |

### `cells.json`
`columns: [lat, lon, occ, occ_dc]`: 500 m cell centres; expected occupancy of a typical AC (`occ`) and DC (`occ_dc`) station.

### `sizing.json`
```
reference_points: 2
levels: { comfortable: 0.75, standard: 0.9, lean: 0.95 }     # percentiles of today's occupancy per point
default_level: "standard"
u_target: { <level>: { AC, DC } }    # target utilization per point (share of the day)
max_points: { AC: 8, DC: 12 }
```

### `defaults.json`
```
budget_eur: { AC, DC }                 # input placeholders only
build_types: { AC: {...}, DC: {...} }  # label, site_eur, grid_eur_per_kw, grid_free_kw, kw_per_point, point_eur,
                                       # running_eur, lifetime, rate, delivered_kw, price, energy, quota
spacing_m: { AC, DC },  existing_spacing_m: { AC, DC },  max_points: { AC, DC },  low_confidence_m
recheck: [string],  notes: {...}       # money net of VAT; price, energy, quota in euro per kWh; rate as a fraction
```

### `scenarios.json`
`years` (empty now), `occ_cap: { AC, DC }`, `supply: { points_today, added_per_year, trend_years }`, `factors: { "<AGS>": { "<year>": f } }`. With years present, each pick shows demand per year (today x Kreis factor, capped at `occ_cap`); years never change the picks.

### `stations.json`, `overused.json`, `places.json`
`stations`: `[lat, lon, points, kw, operator, city]`. `overused`: `meta.targets`, `[id, lat, lon, type, full_share, occ, days, overused, name, operator]`. `places`: `[name, kreis_ags, lat, lon]` for the place search.

## Files

`index.html`, `app.js`, `app.css` (additions to `style.css`), `explain.json` (info texts), `js/optimizer.js` (sizing and optimizer, pure functions), `js/util.js`, `js/status.js`, `js/errorlog.js` (helpers; errors are logged to `logs/error.log` by `src/serve.py`).

## Close to profitable, not proposed

Below the picks of each type, the page lists, for up to 10 municipalities in the area without a pick of that type,
their best candidate: either profitable but blocked by the spacing rule or the budget, or unprofitable with the hours
per point per day it would need to break even (needed = annual cost ÷ (margin per point-hour × 365) ÷ points). They
appear as dashed markers with a question mark. Display only: the optimizer (`js/optimizer.js`) is unchanged and never
picks a site with a profit of zero or less.
