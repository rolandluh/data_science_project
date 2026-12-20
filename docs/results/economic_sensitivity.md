# Economic sensitivity check

Generated 2026-12-20 10:55 UTC by `python src/optimize.py`. Whole of Baden-Württemberg, placeholder budgets AC €500,000 and DC €2,000,000. Sizing by the Erlang marginal-pair rule over the lifetime (AC 10 / DC 10 years, optimizer_v1 §4), demand growth Kreis scenario factors 2030 / 2035 (StandortTOOL, own Kreis supply trend), existing-station spacing AC 250 m and DC 1,000 m (candidates closer to an existing station of their class are not eligible). One value changed at a time; everything else at the defaults in `src/params.py` (optimizer_v1 §8, cost table: notes and concepts/charging_cost_table.md).

Columns: picks; overlap = share of the default picks that are picked again; profitable = candidates with a lifetime profit above 0 among the eligible candidates; flips = candidates that became unprofitable / profitable (or ineligible / eligible) compared with the default; mean points of the picks; share of the picks with more than 2 points; total lifetime profit and average profit per year of the picks; break-even = predicted occupancy per point at 2 points at which a 2-point site has a lifetime profit of 0 (with the row's growth; with Kreis factors for a Kreis with the median factor per year).

## AC

| Setting | Picks | Overlap | Profitable | Flips (− / +) | Mean points | > 2 points | Lifetime profit € | Profit per year € | Break-even |
|---|---|---|---|---|---|---|---|---|---|
| default | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| delivered_kw_AC low (2.9) | 45 | 100% | 1,247 | 609 / 0 | 2.0 | 0% | 124,887 | 15,397 | 20.3% (4.9 h) |
| delivered_kw_AC high (5.4) | 45 | 100% | 33,081 | 0 / 31,225 | 2.0 | 0% | 816,595 | 100,679 | 10.9% (2.6 h) |
| delivered_kw_DC low (15.0) | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| delivered_kw_DC high (46.0) | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| energy_AC low (0.2) | 45 | 100% | 14,426 | 0 / 12,570 | 2.0 | 0% | 468,335 | 57,741 | 14.2% (3.4 h) |
| energy_AC high (0.31) | 9 | 20% | 27 | 1,829 / 0 | 2.0 | 0% | 10,972 | 1,353 | 25.1% (6.0 h) |
| energy_DC low (0.199) | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| energy_DC high (0.27) | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| price_AC low (0.437) | 45 | 100% | 740 | 1,116 / 0 | 2.0 | 0% | 75,865 | 9,354 | 21.6% (5.2 h) |
| price_AC high (0.454) | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| price_DC low (0.513) | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| price_DC high (0.622) | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| point_eur_AC low (1500) | 83 | 100% | 19,399 | 0 / 17,543 | 2.0 | 0% | 622,985 | 76,808 | 13.1% (3.1 h) |
| point_eur_AC high (6500) | 3 | 7% | 8 | 1,848 / 0 | 2.0 | 0% | 9,767 | 1,204 | 26.1% (6.3 h) |
| point_eur_DC low (30000) | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| point_eur_DC high (150000) | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| quota low (0.0) | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| quota high (0.09) | 45 | 100% | 19,025 | 0 / 17,169 | 2.0 | 0% | 558,558 | 68,865 | 13.2% (3.2 h) |
| dc_demand_charge low (0) | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| dc_demand_charge high (2478) | 45 | 100% | 1,856 | 0 / 0 | 2.0 | 0% | 152,555 | 18,809 | 19.6% (4.7 h) |
| demand growth off (today's demand every year) | 45 | 33% | 1,358 | 1,116 / 618 | 2.0 | 0% | 153,497 | 18,925 | 19.2% (4.6 h) |
| Kreis factors with the Baden-Württemberg supply trend | 45 | 76% | 1,776 | 365 / 285 | 2.0 | 0% | 128,594 | 15,855 | 19.5% (4.7 h) |
| growth 5% per year (no Kreis factors) | 44 | 33% | 7,751 | 175 / 6,070 | 2.05 | 2% | 342,541 | 42,232 | 15.2% (3.6 h) |
| growth 10% per year (no Kreis factors) | 43 | 33% | 20,923 | 0 / 19,067 | 2.09 | 5% | 551,540 | 68,000 | 11.9% (2.9 h) |
| existing-station spacing off (0 m) | 45 | 31% | 4,125 | 0 / 2,269 | 2.0 | 0% | 236,461 | 29,154 | 19.6% (4.7 h) |
| existing-station spacing = pick spacing (500 / 3000 m) | 45 | 9% | 332 | 1,524 / 0 | 2.0 | 0% | 68,105 | 8,397 | 19.6% (4.7 h) |

## DC

| Setting | Picks | Overlap | Profitable | Flips (− / +) | Mean points | > 2 points | Lifetime profit € | Profit per year € | Break-even |
|---|---|---|---|---|---|---|---|---|---|
| default | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| delivered_kw_AC low (2.9) | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| delivered_kw_AC high (5.4) | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| delivered_kw_DC low (15.0) | 12 | 100% | 155 | 4,908 / 0 | 2.0 | 0% | 345,358 | 42,580 | 18.7% (4.5 h) |
| delivered_kw_DC high (46.0) | 12 | 100% | 5,285 | 0 / 222 | 2.0 | 0% | 5,144,480 | 634,268 | 6.1% (1.5 h) |
| energy_AC low (0.2) | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| energy_AC high (0.31) | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| energy_DC low (0.199) | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| energy_DC high (0.27) | 12 | 100% | 4,486 | 577 / 0 | 2.0 | 0% | 3,176,229 | 391,600 | 8.4% (2.0 h) |
| price_AC low (0.437) | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| price_AC high (0.454) | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| price_DC low (0.513) | 12 | 100% | 3,846 | 1,217 / 0 | 2.0 | 0% | 2,619,936 | 323,014 | 9.4% (2.3 h) |
| price_DC high (0.622) | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| point_eur_AC low (1500) | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| point_eur_AC high (6500) | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| point_eur_DC low (30000) | 21 | 100% | 5,512 | 0 / 449 | 2.0 | 0% | 8,024,249 | 989,317 | 4.5% (1.1 h) |
| point_eur_DC high (150000) | 5 | 42% | 848 | 4,215 / 0 | 2.0 | 0% | 1,052,414 | 129,753 | 14.7% (3.5 h) |
| quota low (0.0) | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| quota high (0.09) | 12 | 100% | 5,333 | 0 / 270 | 2.0 | 0% | 5,533,152 | 682,188 | 5.8% (1.4 h) |
| dc_demand_charge low (0) | 12 | 100% | 5,063 | 0 / 0 | 2.0 | 0% | 4,215,617 | 519,747 | 7.0% (1.7 h) |
| dc_demand_charge high (2478) | 12 | 100% | 4,318 | 745 / 0 | 2.0 | 0% | 3,733,246 | 460,275 | 8.7% (2.1 h) |
| demand growth off (today's demand every year) | 12 | 42% | 5,428 | 42 / 407 | 2.0 | 0% | 3,712,546 | 457,723 | 6.9% (1.6 h) |
| Kreis factors with the Baden-Württemberg supply trend | 12 | 75% | 5,113 | 41 / 91 | 2.0 | 0% | 3,994,232 | 492,453 | 7.0% (1.7 h) |
| growth 5% per year (no Kreis factors) | 12 | 42% | 5,520 | 0 / 457 | 2.0 | 0% | 4,889,344 | 602,812 | 5.3% (1.3 h) |
| growth 10% per year (no Kreis factors) | 11 | 33% | 5,520 | 0 / 457 | 2.18 | 9% | 6,042,612 | 744,999 | 4.1% (1.0 h) |
| existing-station spacing off (0 m) | 12 | 33% | 14,938 | 0 / 9,875 | 2.0 | 0% | 4,796,975 | 591,424 | 7.0% (1.7 h) |
| existing-station spacing = pick spacing (500 / 3000 m) | 12 | 8% | 1,972 | 3,091 / 0 | 2.0 | 0% | 3,244,256 | 399,987 | 7.0% (1.7 h) |

## Distance of the picks to the nearest existing station of the same class

Competition check (v2 §8). Picks and profitable candidates are the eligible ones, so their distance is at least the existing-station spacing; all candidates include the ineligible ones.

| Class | Group | Median distance (m) | Share within 500 m |
|---|---|---|---|
| AC | picks | 347 | 87% |
| AC | profitable candidates | 383 | 82% |
| AC | all candidates | 369 | 61% |
| DC | picks | 1152 | 0% |
| DC | profitable candidates | 2372 | 0% |
| DC | all candidates | 609 | 45% |
