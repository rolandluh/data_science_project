# Economic sensitivity check

Generated 2026-12-26 14:34 UTC by `python src/optimize.py`. Whole of Baden-Württemberg, placeholder budgets AC €500,000 and DC €2,000,000. Sizing by the Erlang marginal-pair rule over the lifetime (AC 10 / DC 10 years, optimizer_v1 §4), demand growth Kreis scenario factors 2030 / 2035 (StandortTOOL, own Kreis supply trend), existing-station spacing AC 250 m and DC 1,000 m (candidates closer to an existing station of their class are not eligible). One value changed at a time; everything else at the defaults in `src/params.py` (optimizer_v1 §8, cost table: notes and concepts/charging_cost_table.md).

Columns: picks; overlap = share of the default picks that are picked again; profitable = candidates with a lifetime profit above 0 among the eligible candidates; flips = candidates that became unprofitable / profitable (or ineligible / eligible) compared with the default; mean points of the picks; share of the picks with more than 2 points; total lifetime profit and average profit per year of the picks; break-even = predicted occupancy per point at 2 points at which a 2-point site has a lifetime profit of 0 (with the row's growth; with Kreis factors for a Kreis with the median factor per year).

## AC

| Setting | Picks | Overlap | Profitable | Flips (− / +) | Mean points | > 2 points | Lifetime profit € | Profit per year € | Break-even |
|---|---|---|---|---|---|---|---|---|---|
| default | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| delivered_kw_AC low (2.9) | 45 | 100% | 797 | 531 / 0 | 2.0 | 0% | 119,281 | 14,706 | 20.3% (4.9 h) |
| delivered_kw_AC high (5.4) | 45 | 100% | 31,690 | 0 / 30,362 | 2.0 | 0% | 806,157 | 99,392 | 10.9% (2.6 h) |
| delivered_kw_DC low (15.0) | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| delivered_kw_DC high (46.0) | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| energy_AC low (0.2) | 45 | 100% | 14,488 | 0 / 13,160 | 2.0 | 0% | 460,330 | 56,755 | 14.2% (3.4 h) |
| energy_AC high (0.31) | 5 | 11% | 77 | 1,251 / 0 | 2.0 | 0% | 7,688 | 948 | 25.1% (6.0 h) |
| energy_DC low (0.199) | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| energy_DC high (0.27) | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| price_AC low (0.437) | 45 | 100% | 420 | 908 / 0 | 2.0 | 0% | 70,603 | 8,705 | 21.6% (5.2 h) |
| price_AC high (0.454) | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| price_DC low (0.513) | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| price_DC high (0.622) | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| point_eur_AC low (1500) | 83 | 100% | 19,743 | 0 / 18,415 | 2.0 | 0% | 611,332 | 75,372 | 13.1% (3.1 h) |
| point_eur_AC high (6500) | 3 | 7% | 51 | 1,277 / 0 | 2.0 | 0% | 5,827 | 718 | 26.1% (6.3 h) |
| point_eur_DC low (30000) | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| point_eur_DC high (150000) | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| quota low (0.0) | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| quota high (0.09) | 45 | 100% | 19,392 | 0 / 18,064 | 2.0 | 0% | 549,923 | 67,800 | 13.2% (3.2 h) |
| dc_demand_charge low (0) | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| dc_demand_charge high (2478) | 45 | 100% | 1,328 | 0 / 0 | 2.0 | 0% | 146,756 | 18,094 | 19.6% (4.7 h) |
| demand growth off (today's demand every year) | 45 | 38% | 1,210 | 718 / 600 | 2.0 | 0% | 153,296 | 18,900 | 19.2% (4.6 h) |
| Kreis factors with the Baden-Württemberg supply trend | 45 | 71% | 1,120 | 374 / 166 | 2.0 | 0% | 116,140 | 14,319 | 19.5% (4.7 h) |
| growth 5% per year (no Kreis factors) | 45 | 38% | 6,453 | 102 / 5,227 | 2.0 | 0% | 349,185 | 43,051 | 15.2% (3.6 h) |
| growth 10% per year (no Kreis factors) | 45 | 38% | 22,845 | 0 / 21,517 | 2.0 | 0% | 563,645 | 69,492 | 11.9% (2.8 h) |
| existing-station spacing off (0 m) | 45 | 11% | 3,912 | 0 / 2,584 | 2.0 | 0% | 234,409 | 28,900 | 19.6% (4.7 h) |
| existing-station spacing = pick spacing (500 / 3000 m) | 45 | 18% | 215 | 1,113 / 0 | 2.0 | 0% | 52,601 | 6,485 | 19.6% (4.7 h) |
| spacing between picks 0 / 0 m | 45 | 7% | 1,328 | 0 / 0 | 2.0 | 0% | 294,712 | 36,335 | 19.6% (4.7 h) |
| spacing between picks 250 / 1500 m | 45 | 62% | 1,328 | 0 / 0 | 2.0 | 0% | 168,463 | 20,770 | 19.6% (4.7 h) |
| spacing between picks 1000 / 6000 m | 45 | 62% | 1,328 | 0 / 0 | 2.0 | 0% | 125,250 | 15,442 | 19.6% (4.7 h) |

## DC

| Setting | Picks | Overlap | Profitable | Flips (− / +) | Mean points | > 2 points | Lifetime profit € | Profit per year € | Break-even |
|---|---|---|---|---|---|---|---|---|---|
| default | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| delivered_kw_AC low (2.9) | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| delivered_kw_AC high (5.4) | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| delivered_kw_DC low (15.0) | 7 | 58% | 75 | 4,566 / 0 | 2.0 | 0% | 148,009 | 18,248 | 18.7% (4.5 h) |
| delivered_kw_DC high (46.0) | 12 | 100% | 4,993 | 0 / 352 | 2.0 | 0% | 4,477,838 | 552,077 | 6.1% (1.5 h) |
| energy_AC low (0.2) | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| energy_AC high (0.31) | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| energy_DC low (0.199) | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| energy_DC high (0.27) | 12 | 100% | 3,806 | 835 / 0 | 2.0 | 0% | 2,693,841 | 332,126 | 8.4% (2.0 h) |
| price_AC low (0.437) | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| price_AC high (0.454) | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| price_DC low (0.513) | 12 | 100% | 3,043 | 1,598 / 0 | 2.0 | 0% | 2,189,624 | 269,961 | 9.4% (2.3 h) |
| price_DC high (0.622) | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| point_eur_AC low (1500) | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| point_eur_AC high (6500) | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| point_eur_DC low (30000) | 21 | 100% | 5,436 | 0 / 795 | 2.0 | 0% | 7,043,890 | 868,448 | 4.5% (1.1 h) |
| point_eur_DC high (150000) | 5 | 42% | 336 | 4,305 / 0 | 2.0 | 0% | 830,296 | 102,368 | 14.7% (3.5 h) |
| quota low (0.0) | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| quota high (0.09) | 12 | 100% | 5,106 | 0 / 465 | 2.0 | 0% | 4,830,127 | 595,511 | 5.8% (1.4 h) |
| dc_demand_charge low (0) | 12 | 100% | 4,641 | 0 / 0 | 2.0 | 0% | 3,635,929 | 448,277 | 7.0% (1.7 h) |
| dc_demand_charge high (2478) | 12 | 100% | 3,599 | 1,042 / 0 | 2.0 | 0% | 3,153,558 | 388,805 | 8.7% (2.1 h) |
| demand growth off (today's demand every year) | 12 | 50% | 4,882 | 252 / 493 | 2.0 | 0% | 2,914,267 | 359,303 | 6.9% (1.6 h) |
| Kreis factors with the Baden-Württemberg supply trend | 12 | 75% | 4,599 | 132 / 90 | 2.0 | 0% | 3,390,751 | 418,049 | 7.0% (1.7 h) |
| growth 5% per year (no Kreis factors) | 12 | 50% | 5,441 | 16 / 816 | 2.0 | 0% | 4,133,908 | 509,673 | 5.3% (1.3 h) |
| growth 10% per year (no Kreis factors) | 12 | 50% | 5,517 | 0 / 876 | 2.0 | 0% | 5,525,500 | 681,244 | 4.1% (1.0 h) |
| existing-station spacing off (0 m) | 12 | 25% | 14,415 | 0 / 9,774 | 2.0 | 0% | 4,561,806 | 562,429 | 7.0% (1.7 h) |
| existing-station spacing = pick spacing (500 / 3000 m) | 12 | 0% | 1,669 | 2,972 / 0 | 2.0 | 0% | 2,271,015 | 279,996 | 7.0% (1.7 h) |
| spacing between picks 0 / 0 m | 12 | 33% | 4,641 | 0 / 0 | 2.0 | 0% | 4,097,891 | 505,233 | 7.0% (1.7 h) |
| spacing between picks 250 / 1500 m | 12 | 92% | 4,641 | 0 / 0 | 2.0 | 0% | 3,651,759 | 450,229 | 7.0% (1.7 h) |
| spacing between picks 1000 / 6000 m | 12 | 75% | 4,641 | 0 / 0 | 2.0 | 0% | 3,535,784 | 435,930 | 7.0% (1.7 h) |

## Distance of the picks to the nearest existing station of the same class

Competition check (v2 §8). Picks and profitable candidates are the eligible ones, so their distance is at least the existing-station spacing; all candidates include the ineligible ones.

| Class | Group | Median distance (m) | Share within 500 m |
|---|---|---|---|
| AC | picks | 316 | 82% |
| AC | profitable candidates | 355 | 84% |
| AC | all candidates | 369 | 61% |
| DC | picks | 1127 | 0% |
| DC | profitable candidates | 2241 | 0% |
| DC | all candidates | 609 | 45% |
