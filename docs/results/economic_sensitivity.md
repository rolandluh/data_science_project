# Economic sensitivity check

Generated 2026-12-20 09:30 UTC by `python src/optimize.py`. Whole of Baden-Württemberg, placeholder budgets AC €500,000 and DC €2,000,000. Sizing by the Erlang marginal-pair rule over the lifetime (optimizer_v1 §4), demand growth 5% per year, existing-station spacing AC 250 m and DC 1,000 m (candidates closer to an existing station of their class are not eligible). One value changed at a time; everything else at the defaults in `src/params.py` (optimizer_v1 §8, cost table: notes and concepts/charging_cost_table.md).

Columns: picks; overlap = share of the default picks that are picked again; profitable = candidates with a lifetime profit above 0 among the eligible candidates; flips = candidates that became unprofitable / profitable (or ineligible / eligible) compared with the default; mean points of the picks; share of the picks with more than 2 points; total lifetime profit and average profit per year of the picks; break-even = predicted occupancy per point at 2 points at which a 2-point site has a lifetime profit of 0 (with the row's growth).

## AC

| Setting | Picks | Overlap | Profitable | Flips (− / +) | Mean points | > 2 points | Lifetime profit € | Profit per year € | Break-even |
|---|---|---|---|---|---|---|---|---|---|
| default | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| delivered_kw_AC low (2.9) | 45 | 100% | 1,493 | 614 / 0 | 2.0 | 0% | 147,227 | 21,867 | 18.9% (4.5 h) |
| delivered_kw_AC high (5.4) | 43 | 96% | 35,411 | 0 / 33,304 | 2.09 | 5% | 812,558 | 120,688 | 10.0% (2.4 h) |
| delivered_kw_DC low (15.0) | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| delivered_kw_DC high (46.0) | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| energy_AC low (0.2) | 43 | 96% | 14,959 | 0 / 12,852 | 2.09 | 5% | 473,670 | 70,353 | 13.1% (3.1 h) |
| energy_AC high (0.31) | 13 | 29% | 79 | 2,028 / 0 | 2.0 | 0% | 32,973 | 4,897 | 23.6% (5.7 h) |
| energy_DC low (0.199) | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| energy_DC high (0.27) | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| price_AC low (0.437) | 45 | 100% | 887 | 1,220 / 0 | 2.0 | 0% | 98,735 | 14,665 | 20.2% (4.9 h) |
| price_AC high (0.454) | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| price_DC low (0.513) | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| price_DC high (0.622) | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| point_eur_AC low (1500) | 82 | 100% | 21,706 | 0 / 19,599 | 2.05 | 2% | 632,358 | 93,923 | 11.8% (2.8 h) |
| point_eur_AC high (6500) | 11 | 24% | 37 | 2,070 / 0 | 2.0 | 0% | 30,920 | 4,592 | 25.0% (6.0 h) |
| point_eur_DC low (30000) | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| point_eur_DC high (150000) | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| quota low (0.0) | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| quota high (0.09) | 43 | 96% | 19,530 | 0 / 17,423 | 2.09 | 5% | 561,465 | 83,393 | 12.1% (2.9 h) |
| dc_demand_charge low (0) | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| dc_demand_charge high (2478) | 45 | 100% | 2,107 | 0 / 0 | 2.0 | 0% | 174,596 | 25,932 | 18.3% (4.4 h) |
| demand growth off (today's demand every year) | 23 | 51% | 303 | 1,804 / 0 | 2.0 | 0% | 56,445 | 8,384 | 22.1% (5.3 h) |
| growth 10% per year (no Kreis factors) | 43 | 96% | 7,988 | 0 / 5,881 | 2.09 | 5% | 309,657 | 45,993 | 15.1% (3.6 h) |
| existing-station spacing off (0 m) | 45 | 9% | 5,464 | 0 / 3,357 | 2.0 | 0% | 364,438 | 54,129 | 18.3% (4.4 h) |
| existing-station spacing = pick spacing (500 / 3000 m) | 26 | 2% | 121 | 1,986 / 0 | 2.0 | 0% | 23,766 | 3,530 | 18.3% (4.4 h) |

## DC

| Setting | Picks | Overlap | Profitable | Flips (− / +) | Mean points | > 2 points | Lifetime profit € | Profit per year € | Break-even |
|---|---|---|---|---|---|---|---|---|---|
| default | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| delivered_kw_AC low (2.9) | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| delivered_kw_AC high (5.4) | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| delivered_kw_DC low (15.0) | 7 | 42% | 50 | 5,427 / 0 | 2.0 | 0% | 255,321 | 37,922 | 18.2% (4.4 h) |
| delivered_kw_DC high (46.0) | 12 | 100% | 5,518 | 0 / 41 | 2.0 | 0% | 4,365,196 | 648,353 | 5.8% (1.4 h) |
| energy_AC low (0.2) | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| energy_AC high (0.31) | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| energy_DC low (0.199) | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| energy_DC high (0.27) | 12 | 92% | 4,802 | 675 / 0 | 2.0 | 0% | 2,723,535 | 404,521 | 8.0% (1.9 h) |
| price_AC low (0.437) | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| price_AC high (0.454) | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| price_DC low (0.513) | 12 | 83% | 4,019 | 1,458 / 0 | 2.0 | 0% | 2,346,466 | 348,516 | 9.0% (2.2 h) |
| price_DC high (0.622) | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| point_eur_AC low (1500) | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| point_eur_AC high (6500) | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| point_eur_DC low (30000) | 21 | 83% | 5,520 | 0 / 43 | 2.0 | 0% | 6,840,711 | 1,016,036 | 4.2% (1.0 h) |
| point_eur_DC high (150000) | 5 | 25% | 550 | 4,927 / 0 | 2.0 | 0% | 1,119,495 | 166,276 | 14.2% (3.4 h) |
| quota low (0.0) | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| quota high (0.09) | 12 | 100% | 5,520 | 0 / 43 | 2.0 | 0% | 4,710,253 | 699,604 | 5.5% (1.3 h) |
| dc_demand_charge low (0) | 12 | 100% | 5,477 | 0 / 0 | 2.0 | 0% | 3,540,568 | 525,873 | 6.6% (1.6 h) |
| dc_demand_charge high (2478) | 12 | 92% | 4,784 | 693 / 0 | 2.0 | 0% | 3,267,201 | 485,270 | 8.0% (1.9 h) |
| demand growth off (today's demand every year) | 12 | 83% | 4,642 | 835 / 0 | 2.0 | 0% | 2,919,973 | 433,697 | 8.2% (2.0 h) |
| growth 10% per year (no Kreis factors) | 12 | 83% | 5,520 | 0 / 43 | 2.0 | 0% | 4,474,014 | 664,516 | 5.4% (1.3 h) |
| existing-station spacing off (0 m) | 12 | 8% | 15,758 | 0 / 10,281 | 2.0 | 0% | 4,667,123 | 693,198 | 6.6% (1.6 h) |
| existing-station spacing = pick spacing (500 / 3000 m) | 12 | 0% | 2,192 | 3,285 / 0 | 2.0 | 0% | 2,431,865 | 361,200 | 6.6% (1.6 h) |

## Distance of the picks to the nearest existing station of the same class

Competition check (v2 §8). Picks and profitable candidates are the eligible ones, so their distance is at least the existing-station spacing; all candidates include the ineligible ones.

| Class | Group | Median distance (m) | Share within 500 m |
|---|---|---|---|
| AC | picks | 291 | 98% |
| AC | profitable candidates | 332 | 94% |
| AC | all candidates | 369 | 61% |
| DC | picks | 1041 | 0% |
| DC | profitable candidates | 2398 | 0% |
| DC | all candidates | 609 | 45% |
