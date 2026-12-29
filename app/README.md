# EV charging site recommender (web page)

Interactive page for a charge point operator: choose an area, the charger type and a budget, and get ranked site recommendations with points, investment, lifetime profit and payback. Plain HTML, CSS and JavaScript modules with Leaflet; no build step. The sizing and the greedy optimizer run in the browser (`js/optimizer.js`, the same logic as `src/optimize.py`; a test checks that both agree).

## Run

```bash
python src/extract.py      # once: also builds the hourly usage profile (auslastung_stundenprofil_bw.json)
python src/prepare.py
python src/analyze.py
python src/evaluate.py
python src/validate.py
python src/predict.py
python src/optimize.py
python src/app_data.py     # writes data/processed/app/*.json (the files this page reads)
python src/page_files.py   # writes data/processed/app/borders.geojson (small outlines; optional)
python src/serve.py        # http://localhost:8000/app/   (the data explorer is at /explorer/)
```

`data/` is git-ignored, so everyone generates the files once on their own computer. `src/app_data.py` writes the files; `src/params.py` holds every default (costs, spacing, maximum points, demand growth, low-confidence distance). The page refuses files whose `meta.version` is not 5 and tells you to run `python src/app_data.py`.

## What the page does

- **Guide:** an interactive step-by-step introduction (`js/tour.js`). It opens only from the Guide button, never by itself. Each step highlights one part of the page and waits for the user's own choice. A moving pointer with a speech bubble shows where to click and visits each choice in turn. The choices are made in the normal inputs, so the results are the real ones.
- **Inputs:** area (radius around a town or map click, or one or more Landkreise), charger type (AC, DC, both), budget per type. Inputs start empty; the results panel lists what is still missing.
- **Budget:** simple (euro per type) or detailed (build-type table for AC 11 kW and DC 150 kW: fixed cost per site, grid contribution, free kW, cost per point, running costs, lifetime, discount rate, delivered power, price, energy cost, greenhouse-gas quota; ct and % are converted to the euro per kWh and fractions the optimizer expects). Reset restores `defaults.json`. Each string in `defaults.recheck` is shown as a warning next to the AC energy cost.
- **Advanced:** demand growth over the lifetime (switch, default on; rate per year, default 5 %, hidden when Kreis factors exist), maximum points, spacing between picks, minimum distance to existing stations of the same type, points override per pick, low-confidence distance, hide low-confidence candidates.
- **Optimizer (optimizer_v1 sections 4 to 6), per type, on every input change:** leave out candidates closer than the minimum distance to an existing station of their type (`existing_m`); size each other candidate by the Erlang marginal-pair rule (served point-hours per day at n points from the offered demand `demand`, hour by hour with the class profile of `sizing.json`, grown per year; the size in {2, 4, …, max} with the highest lifetime profit, i.e. net present value); never pick a lifetime profit of zero or less; rank by lifetime profit divided by investment; skip candidates within the spacing distance or that no longer fit the budget. Served curves do not depend on costs, so they are cached per candidate and recomputed only when growth, lifetime, the cap or the area change.
- **Low confidence:** nearest site with usage data further than the chosen distance (`feed_m`), or at least one key feature outside the training range (`out_of_range` > 0). The popup names the reason.
- **Outputs:** numbered picks on the map with point badges, a ranked list per type (rank, place, points, hours per point per day, investment, lifetime profit, average profit per year, payback, low-confidence tag), a budget summary per type (budget, used, picks, total lifetime and average annual profit, profitable candidates and candidates in the area), and a popup with lifetime profit, investment, payback, arriving and served demand with the turn-away share, the expansion year and grid size, a pair-by-pair table (rescued hours, value and cost of each pair), demand over the lifetime, a near-ceiling note, nearby context and Google Street View. Info points (`explain.json`) explain every input and output.
- **Chat:** **Ask** at the bottom right of the map opens a chat window (`js/chat.js`). A sentence such as "top 5 DC, 5 km around Stuttgart, 2 million" (English or German) fills in the normal inputs and shows the best sites; a click on one opens it on the map. The chat asks for a missing town, radius, charger type or budget and offers the standard budget (`js/conversation.js`). After a search it answers questions about the result (`js/results.js`): why a site is ranked there, total cost and profit, payback, comparing two sites or two towns, why there are not more sites, and it saves sites to "My sites" ("save the top 3"). The sentences are fixed and every number is read from the current data files, so nothing in the chat has to change after a data update or a new training of the usage model. Greetings and simple questions ("what is DC?", "is this before tax?") get fixed answers (`js/answers.js`), questions about terms the texts of `explain.json`. The sentences are read by a simple key-word program in the browser (`js/understand.js`), and nothing is sent anywhere. If the trained language model is switched on (`src/assistant.py`), messages with words the rules do not know also go to it on our own server; `js/assistant.js` drops every town and number that is not real or not in the message. Landkreise are also understood without "Kreis" ("Ostalb", "Rems-Murr"). A town or Landkreis that is spelled too differently is never guessed: the chat asks "Do you mean ...?". The last 60 messages are kept in this browser (text only) until "Delete history" or the logout. The model comes from `ai/train_assistant.ipynb`; `node ai/compare_chat.mjs` compares rules and model. All numbers come from the optimizer, never from the chat.
- **Site download:** **Excel** or **CSV** above the list saves all recommended sites of both types (`js/export.js`). CSV uses `;` and a decimal comma.
- **My sites:** the bookmark in a list row or site popup saves a site; the button **My sites** at the top (on phones in the bar at the bottom) opens a window with all saved sites (`js/mySites.js`). Ticked sites are added up: investment, sales, lifetime profit before and after tax, payback, return, two charts and a table per year. The numbers are the sum of the single valuations (`js/combination.js`, checked by `tests/test_combination.py`). Four sliders (usage, price, energy cost, tax) work on all sites. A warning appears if two sites of one type are closer than the distance set under Advanced, because they would share cars. The Excel file has live formulas: a column to switch sites on and off, three scenarios (`SCENARIOS` in `js/combination.js`, own assumptions), sensitivity tables, return and payback of every site, and a sheet of checks.
- **Where saved sites are kept** (`js/savedSites.js`): with an account on the login server (`/auth/saved`, at most 100 sites), otherwise in this browser. Sites saved as a guest are added to the account at the next login. A site is found again by its place and type, because a data refresh numbers the candidates again.
- **Valuation window:** **Show valuation** in a site popup or list row opens a window (`js/valuation.js`) with a verdict, sliders (usage, yearly demand growth, yearly price and cost increases above inflation, tax on profit, required return), two charts and a table per year. As long as no slider moved, the value before tax and the total of the table's last column are the lifetime profit of the list. It uses `valuation()` of `js/dcf.js`, the same calculation as the Excel file, and its download starts with the slider values.
- **Excel valuation:** every site popup and list row has a button that downloads a discounted cash flow valuation of the site (`js/dcf.js`): sheets Valuation, Inputs, Cash flow, Sensitivity, Notes, all with live formulas. The served hours per year and the cost settings come from the page; yearly price and cost increases above inflation (default 0 = as in the model), inflation, tax and depreciation start at the values in `FINANCE` and are input cells in the file. The tax is one flat rate on the profit (`taxRate`, 25 %, own assumption; by law 29.8 % in 2027 falling to 24.6 % from 2032 with a trade tax multiplier of 400 %). Without changes the value before tax equals the page's lifetime profit (`tests/test_dcf.py`). The file is written in the browser with ExcelJS 4.4.0 (MIT licence, from unpkg.com, loaded on the first download).
- **Map:** outside Baden-Württemberg greyed out; pan and zoom out limited to Baden-Württemberg plus 30 km (`VIEW_MARGIN_KM` in `app.js`). Candidate dots are clickable (same popup as a pick, marked "not proposed"); their clicks never toggle a Landkreis or move the radius centre.
- **Layers:** candidates in the area, expected usage of 500 m cells (typical AC or DC station, surface parking, no fee), overused stations, existing register stations.
- **Growth:** Kreis factors come from `data/processed/future_demand_now_bw.xlsx` (`src/build_future_factors.py`). Each candidate's demand changes by its Kreis factor (linear between 2026, 2030 and 2035, held after 2035) and the rate input is hidden. Without the workbook, `scenarios.json` has no Kreis factors and demand grows by the flat rate per year.

## Data files

All files are in `data/processed/app/`. Tables use `{meta, columns, rows}`; every `meta` has `version` (4), `generated`, `source`, `synthetic` (empty).

### `candidates.json`
```
meta:    { ..., low_confidence_m, dc_rule_m, range_features, model: { variant, sklearn, trained, candidate_age_days } }
kreise:  [ { ags, name, type }, ... ]          # index = row.kreis
gemeinden: [ { ags, name }, ... ]            # index = row.gemeinde (VG250 municipalities)
columns: [ id, lat, lon, kreis, type, occ, low_conf, feed_m, out_of_range, dc_reason,
           residents_1km, destinations_500m, major_road_m, station_m, parking, source, gemeinde, existing_m, demand, sat ]
```
| Column | Meaning |
|---|---|
| `type` | "AC" or "DC" (context rule, decision record v2 section 6) |
| `occ` | predicted mean occupancy per point at 2 points (extra trees model) |
| `demand` | offered point-hours per average day today: the Erlang inversion of `occ` with the class profile (served hours at 2 points = `occ` × 48) |
| `sat` | 1 = `occ` at or above `sizing.saturation_share` (0.95): offered demand capped there, size may be too small |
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
reference_points: 2                  # a prediction is occupancy at 2 points
saturation_share: 0.95               # predictions at or above are capped (candidates.sat)
day_weights: { weekday: 5/7, weekend: 2/7 }
profiles: { AC|DC: { weekday: [24], weekend: [24] } }   # share of a day's point-hours per hour; 5/7·Σweekday + 2/7·Σweekend = 1
max_points: { AC: 8, DC: 12 }
```

### `defaults.json`
```
budget_eur: { AC, DC }                 # input placeholders only
build_types: { AC: {...}, DC: {...} }  # label, site_eur, grid_eur_per_kw, grid_free_kw, kw_per_point, point_eur,
                                       # running_eur, lifetime, rate, delivered_kw, price, energy, quota
spacing_m: { AC, DC },  existing_spacing_m: { AC, DC },  max_points: { AC, DC },  low_confidence_m
growth: { on, rate }                   # demand growth over the lifetime; rate per year as a fraction
recheck: [string],  notes: {...}       # money net of VAT; price, energy, quota in euro per kWh; rate as a fraction
```

### `scenarios.json`
`years` (empty without the scenario workbook), `supply: { points_2026, added_per_year, trend_years, trend }` (Baden-Württemberg totals from the workbook; `trend` = `kreis` or `state`, `params.KREIS_SUPPLY_TREND`; null without the workbook), `factors: { "<AGS>": { "<year>": f } }` (empty without the workbook). With factors, the lifetime sizing grows each candidate's demand by its Kreis factor instead of the flat rate.

### `stations.json`, `overused.json`, `places.json`
`stations`: `[lat, lon, points, kw, operator, city]`. `overused`: `meta.targets`, `[id, lat, lon, type, full_share, occ, days, overused, name, operator]`. `places`: `[name, kreis_ags, lat, lon]` for the place search.

### `borders.geojson`
GeoJSON with the 44 districts (`properties.AGS`) and `state`, the outline of Baden-Württemberg (`src/page_files.py`). Without it the page reads `kreise_bw.geojson` and `laender.geojson`.

## Files

`index.html`, `app.js`, `app.css` (additions to `style.css`), `mobile.css` (phone layout with a tab bar, up to 640 px), `explain.json` (info texts), `js/optimizer.js` (sizing and optimizer, pure functions), `js/tour.js` (guide), `js/chat.js`, `js/conversation.js`, `js/understand.js`, `js/answers.js`, `js/results.js`, `js/assistant.js` (chat, see `docs/chat_assistant.md`), `js/dcf.js` (valuation and Excel file), `js/valuation.js` (valuation window), `js/savedSites.js`, `js/mySites.js`, `js/combination.js` (saved sites, their window and sum), `js/util.js`, `js/status.js`, `js/errorlog.js` (helpers; errors are logged to `logs/error.log` by `src/serve.py`).

## Close to profitable, not proposed

Below the picks of each type, the page lists, for up to 10 municipalities in the area without a pick of that type,
their best candidate: either profitable but blocked by the spacing rule or the budget, or unprofitable with about the
hours per point per day it would need in the first year to break even over its lifetime (needed = served hours per
point × lifetime cost ÷ lifetime margin, where lifetime cost = investment + discounted running costs). They appear as
dashed markers with a question mark. Display only: the optimizer (`js/optimizer.js`) never picks a site with a
lifetime profit of zero or less.
