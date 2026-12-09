# Economic sensitivity check

Generated 2026-12-09 12:14 UTC by `python src/optimize.py`. Whole of Baden-Württemberg, placeholder budgets AC €500,000 and DC €2,000,000, target utilization standard (AC 30.7%, DC 20.5%), existing-station spacing AC 250 m and DC 1,000 m (candidates closer to an existing station of their class are not eligible). One value changed at a time; everything else at the defaults in `src/params.py` (decision record v2 §8, §9).

Columns: picks; overlap = share of the default picks that are picked again; profitable = candidates with annual profit above 0 among the eligible candidates; flips = candidates that became unprofitable / profitable (or ineligible / eligible) compared with the default; mean points of the picks; total annual profit of the picks; break-even = occupancy per point at which a 2-point site covers its annual cost.

## AC

| Setting | Picks | Overlap | Profitable | Flips (− / +) | Mean points | Total profit € | Break-even |
|---|---|---|---|---|---|---|---|
| default | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| delivered_kw_AC low (2.9) | 45 | 100% | 885 | 357 / 0 | 2.0 | 14,066 | 20.2% (4.9 h) |
| delivered_kw_AC high (5.4) | 45 | 100% | 27,854 | 0 / 26,612 | 2.0 | 109,546 | 10.9% (2.6 h) |
| delivered_kw_DC low (15.0) | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| delivered_kw_DC high (46.0) | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| energy_AC low (0.2) | 45 | 100% | 3,275 | 0 / 2,033 | 2.0 | 34,332 | 17.1% (4.1 h) |
| energy_AC high (0.27) | 11 | 24% | 64 | 1,178 / 0 | 2.0 | 3,254 | 24.2% (5.8 h) |
| energy_DC low (0.199) | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| energy_DC high (0.27) | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| price_AC low (0.3512) | 0 | 0% | 0 | 1,242 / 0 | – | 0 | 33.7% (8.1 h) |
| price_AC high (0.439) | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| price_DC low (0.4736) | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| price_DC high (0.592) | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| point_eur_AC low (3200) | 63 | 100% | 7,556 | 0 / 6,314 | 2.0 | 48,946 | 15.2% (3.7 h) |
| point_eur_AC high (6400) | 11 | 24% | 65 | 1,177 / 0 | 2.0 | 4,390 | 23.9% (5.7 h) |
| point_eur_DC low (50000) | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| point_eur_DC high (105000) | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| quota low (0.0) | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| quota high (0.09) | 45 | 100% | 12,736 | 0 / 11,494 | 2.0 | 67,224 | 13.7% (3.3 h) |
| dc_demand_charge low (0) | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| dc_demand_charge high (2478) | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 17,886 | 19.6% (4.7 h) |
| target level comfortable | 44 | 24% | 1,242 | 0 / 0 | 2.05 | 1,542 | 19.6% (4.7 h) |
| target level lean | 45 | 100% | 1,242 | 0 / 0 | 2.0 | 19,668 | 19.6% (4.7 h) |
| existing-station spacing off (0 m) | 45 | 9% | 3,381 | 0 / 2,139 | 2.0 | 36,749 | 19.6% (4.7 h) |
| existing-station spacing = pick spacing (500 / 3000 m) | 9 | 2% | 40 | 1,202 / 0 | 2.0 | 1,215 | 19.6% (4.7 h) |

## DC

| Setting | Picks | Overlap | Profitable | Flips (− / +) | Mean points | Total profit € | Break-even |
|---|---|---|---|---|---|---|---|
| default | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| delivered_kw_AC low (2.9) | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| delivered_kw_AC high (5.4) | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| delivered_kw_DC low (15.0) | 0 | 0% | 0 | 566 / 0 | – | 0 | 37.7% (9.0 h) |
| delivered_kw_DC high (46.0) | 11 | 100% | 1,394 | 0 / 828 | 2.0 | 179,663 | 12.3% (2.9 h) |
| energy_AC low (0.2) | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| energy_AC high (0.27) | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| energy_DC low (0.199) | 11 | 100% | 1,876 | 0 / 1,310 | 2.0 | 212,184 | 11.6% (2.8 h) |
| energy_DC high (0.27) | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| price_AC low (0.3512) | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| price_AC high (0.439) | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| price_DC low (0.4736) | 0 | 0% | 0 | 566 / 0 | – | 0 | 22.4% (5.4 h) |
| price_DC high (0.592) | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| point_eur_AC low (3200) | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| point_eur_AC high (6400) | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| point_eur_DC low (50000) | 13 | 100% | 1,122 | 0 / 556 | 2.0 | 160,718 | 12.8% (3.1 h) |
| point_eur_DC high (105000) | 3 | 27% | 30 | 536 / 0 | 2.0 | 2,989 | 20.1% (4.8 h) |
| quota low (0.0) | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| quota high (0.09) | 11 | 100% | 2,317 | 0 / 1,751 | 2.0 | 239,405 | 11.1% (2.7 h) |
| dc_demand_charge low (0) | 11 | 100% | 1,648 | 0 / 1,082 | 2.0 | 164,981 | 11.9% (2.9 h) |
| dc_demand_charge high (2478) | 11 | 100% | 566 | 0 / 0 | 2.0 | 110,465 | 14.1% (3.4 h) |
| target level comfortable | 10 | 0% | 566 | 0 / 0 | 2.2 | 18,449 | 14.1% (3.4 h) |
| target level lean | 11 | 73% | 566 | 0 / 0 | 2.0 | 132,755 | 14.1% (3.4 h) |
| existing-station spacing off (0 m) | 11 | 9% | 3,058 | 0 / 2,492 | 2.0 | 158,002 | 14.1% (3.4 h) |
| existing-station spacing = pick spacing (500 / 3000 m) | 11 | 0% | 89 | 477 / 0 | 2.0 | 26,777 | 14.1% (3.4 h) |

## Distance of the picks to the nearest existing station of the same class

Competition check (v2 §8). Picks and profitable candidates are the eligible ones, so their distance is at least the existing-station spacing; all candidates include the ineligible ones.

| Class | Group | Median distance (m) | Share within 500 m |
|---|---|---|---|
| AC | picks | 291 | 98% |
| AC | profitable candidates | 330 | 97% |
| AC | all candidates | 369 | 61% |
| DC | picks | 1035 | 0% |
| DC | profitable candidates | 1354 | 0% |
| DC | all candidates | 609 | 45% |
