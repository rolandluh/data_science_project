# Economic sensitivity check

Generated 2026-12-10 09:36 UTC by `python src/optimize.py`. Whole of Baden-Württemberg, placeholder budgets AC €500,000 and DC €2,000,000. Sizing by the Erlang marginal-pair rule over the lifetime (optimizer_v1 §4), demand growth 5% per year, existing-station spacing AC 250 m and DC 1,000 m (candidates closer to an existing station of their class are not eligible). One value changed at a time; everything else at the defaults in `src/params.py` (optimizer_v1 §8, cost table: demand_estimation_v2 §9).

Columns: picks; overlap = share of the default picks that are picked again; profitable = candidates with a lifetime profit above 0 among the eligible candidates; flips = candidates that became unprofitable / profitable (or ineligible / eligible) compared with the default; mean points of the picks; share of the picks with more than 2 points; total lifetime profit and average profit per year of the picks; break-even = predicted occupancy per point at 2 points at which a 2-point site has a lifetime profit of 0 (with the row's growth).

## AC

| Setting | Picks | Overlap | Profitable | Flips (− / +) | Mean points | > 2 points | Lifetime profit € | Profit per year € | Break-even |
|---|---|---|---|---|---|---|---|---|---|
| default | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| delivered_kw_AC low (2.9) | 45 | 100% | 3,790 | 1,358 / 0 | 2.0 | 0% | 250,568 | 37,216 | 16.7% (4.0 h) |
| delivered_kw_AC high (5.4) | 43 | 96% | 45,488 | 0 / 40,340 | 2.09 | 5% | 1,002,597 | 148,914 | 8.8% (2.1 h) |
| delivered_kw_DC low (15.0) | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| delivered_kw_DC high (46.0) | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| energy_AC low (0.2) | 45 | 100% | 11,300 | 0 / 6,152 | 2.0 | 0% | 415,529 | 61,718 | 14.0% (3.4 h) |
| energy_AC high (0.27) | 45 | 100% | 957 | 4,191 / 0 | 2.0 | 0% | 103,160 | 15,322 | 20.1% (4.8 h) |
| energy_DC low (0.199) | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| energy_DC high (0.27) | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| price_AC low (0.3512) | 3 | 7% | 3 | 5,145 / 0 | 2.0 | 0% | 10,364 | 1,539 | 28.6% (6.9 h) |
| price_AC high (0.439) | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| price_DC low (0.4736) | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| price_DC high (0.592) | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| point_eur_AC low (3200) | 62 | 100% | 17,675 | 0 / 12,527 | 2.03 | 2% | 539,602 | 80,146 | 12.5% (3.0 h) |
| point_eur_AC high (6400) | 34 | 76% | 1,123 | 4,025 / 0 | 2.0 | 0% | 128,484 | 19,083 | 19.9% (4.8 h) |
| point_eur_DC low (50000) | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| point_eur_DC high (105000) | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| quota low (0.0) | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| quota high (0.09) | 43 | 96% | 25,747 | 0 / 20,599 | 2.09 | 5% | 663,708 | 98,579 | 11.2% (2.7 h) |
| dc_demand_charge low (0) | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| dc_demand_charge high (2478) | 45 | 100% | 5,148 | 0 / 0 | 2.0 | 0% | 281,656 | 41,834 | 16.1% (3.9 h) |
| demand growth off (today's demand every year) | 45 | 100% | 1,242 | 3,906 / 0 | 2.0 | 0% | 132,531 | 19,685 | 19.6% (4.7 h) |
| growth 10% per year (no Kreis factors) | 43 | 96% | 14,357 | 0 / 9,209 | 2.09 | 5% | 431,367 | 64,070 | 13.2% (3.2 h) |
| existing-station spacing off (0 m) | 45 | 9% | 11,612 | 0 / 6,464 | 2.0 | 0% | 497,291 | 73,862 | 16.1% (3.9 h) |
| existing-station spacing = pick spacing (500 / 3000 m) | 45 | 2% | 879 | 4,269 / 0 | 2.0 | 0% | 100,833 | 14,977 | 16.1% (3.9 h) |

## DC

| Setting | Picks | Overlap | Profitable | Flips (− / +) | Mean points | > 2 points | Lifetime profit € | Profit per year € | Break-even |
|---|---|---|---|---|---|---|---|---|---|
| default | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| delivered_kw_AC low (2.9) | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| delivered_kw_AC high (5.4) | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| delivered_kw_DC low (15.0) | 0 | 0% | 0 | 1,866 / 0 | – | – | 0 | 0 | 32.7% (7.8 h) |
| delivered_kw_DC high (46.0) | 11 | 100% | 3,075 | 0 / 1,209 | 2.0 | 0% | 2,358,333 | 350,278 | 10.1% (2.4 h) |
| energy_AC low (0.2) | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| energy_AC high (0.27) | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| energy_DC low (0.199) | 11 | 100% | 3,656 | 0 / 1,790 | 2.0 | 0% | 2,647,711 | 393,259 | 9.4% (2.3 h) |
| energy_DC high (0.27) | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| price_AC low (0.3512) | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| price_AC high (0.439) | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| price_DC low (0.4736) | 6 | 55% | 37 | 1,829 / 0 | 2.0 | 0% | 294,113 | 43,684 | 18.7% (4.5 h) |
| price_DC high (0.592) | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| point_eur_AC low (3200) | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| point_eur_AC high (6400) | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| point_eur_DC low (50000) | 13 | 100% | 2,704 | 0 / 838 | 2.0 | 0% | 2,187,731 | 324,939 | 10.5% (2.5 h) |
| point_eur_DC high (105000) | 7 | 64% | 78 | 1,788 / 0 | 2.0 | 0% | 702,347 | 104,318 | 16.7% (4.0 h) |
| quota low (0.0) | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| quota high (0.09) | 11 | 100% | 3,997 | 0 / 2,131 | 2.0 | 0% | 2,889,921 | 429,234 | 9.0% (2.2 h) |
| dc_demand_charge low (0) | 11 | 100% | 3,311 | 0 / 1,445 | 2.0 | 0% | 2,109,650 | 313,342 | 9.8% (2.3 h) |
| dc_demand_charge high (2478) | 11 | 100% | 1,866 | 0 / 0 | 2.0 | 0% | 1,742,608 | 258,826 | 11.6% (2.8 h) |
| demand growth off (today's demand every year) | 11 | 100% | 566 | 1,300 / 0 | 2.0 | 0% | 1,093,958 | 162,483 | 14.1% (3.4 h) |
| growth 10% per year (no Kreis factors) | 11 | 82% | 3,622 | 0 / 1,756 | 2.0 | 0% | 2,199,309 | 326,659 | 9.5% (2.3 h) |
| existing-station spacing off (0 m) | 11 | 9% | 7,415 | 0 / 5,549 | 2.0 | 0% | 2,511,417 | 373,015 | 11.6% (2.8 h) |
| existing-station spacing = pick spacing (500 / 3000 m) | 11 | 0% | 397 | 1,469 / 0 | 2.0 | 0% | 708,972 | 105,302 | 11.6% (2.8 h) |

## Distance of the picks to the nearest existing station of the same class

Competition check (v2 §8). Picks and profitable candidates are the eligible ones, so their distance is at least the existing-station spacing; all candidates include the ineligible ones.

| Class | Group | Median distance (m) | Share within 500 m |
|---|---|---|---|
| AC | picks | 291 | 98% |
| AC | profitable candidates | 356 | 83% |
| AC | all candidates | 369 | 61% |
| DC | picks | 1045 | 0% |
| DC | profitable candidates | 1792 | 0% |
| DC | all candidates | 609 | 45% |
