# Model diagnostics

Generated 2026-12-23 16:25 UTC. Errors are shown as mean absolute error (MAE) in occupancy share; multiply by 24 for hours per point per day.

## 1. Error versus distance to the nearest training site

**Low-confidence distance: 10000 m.** Rule: going up from the nearest bin, a bin counts as reliable while it holds at least 30 sites per repeat and its error is at most 1.25 times the reference error (0.070, all sites closer than 1000 m) and its Spearman correlation is at least 0.75 times the reference correlation (0.544); the distance is the upper edge of the last reliable bin before the first unreliable one, never below 1000 m.

| Distance (m) | Sites | MAE | Spearman | AC sites | AC MAE | AC Spearman | DC sites | DC MAE | DC Spearman | Candidates |
|---|---|---|---|---|---|---|---|---|---|---|
| 0-250 | 232 | 0.068 | 0.61 | 174 | 0.075 | 0.62 | 58 | 0.049 | 0.61 | 30.1 % |
| 250-500 | 629 | 0.071 | 0.57 | 488 | 0.077 | 0.58 | 141 | 0.049 | 0.48 | 23.4 % |
| 500-1000 | 1656 | 0.069 | 0.52 | 1245 | 0.077 | 0.49 | 411 | 0.046 | 0.58 | 19.0 % |
| 1000-2000 | 1581 | 0.067 | 0.52 | 1180 | 0.073 | 0.51 | 401 | 0.049 | 0.55 | 12.7 % |
| 2000-3000 | 590 | 0.062 | 0.46 | 459 | 0.067 | 0.42 | 131 | 0.047 | 0.59 | 7.1 % |
| 3000-5000 | 469 | 0.057 | 0.46 | 366 | 0.062 | 0.43 | 103 | 0.041 | 0.59 | 5.8 % |
| 5000-10000 | 139 | 0.051 | 0.45 | 114 | 0.053 | 0.43 | 25 | 0.040 | 0.57 | 1.7 % |
| 10000+ | 2 | 0.132 | 0.17 | 1 | 0.158 | 0.67 | 0 | 0.042 | n/a | 0.1 % |

Sites = mean sites per repeat; Candidates = share of candidate locations whose nearest site (all sites) lies in the bin.

0.1 % of the 115102 candidates are at least 10000 m from every site and would be flagged low confidence by this distance rule.

![Error vs distance](error_vs_distance.png)

## 2. Feed versus register (coverage bias)

The occupancy feed covers 5298 site parts; the register lists 18863 stations. The feed sites are themselves part of the register, so the comparison understates the true difference to the stations outside the feed. SMD = standardized mean difference (difference of means divided by the pooled standard deviation); values above 0.2 in absolute size are flagged.

| Feature | Feed mean | Feed median | Register mean | Register median | SMD | Flag |
|---|---|---|---|---|---|---|
| residents_1km | 7443.28 | 5560.50 | 7044.35 | 5421.00 | 0.06 |  |
| income_1km | 4563.37 | 4505.62 | 4620.14 | 4562.71 | -0.12 |  |
| ev_share_5km | 7.70 | 6.70 | 8.63 | 7.10 | -0.23 | yes |
| house_share_1km | 0.38 | 0.37 | 0.36 | 0.33 | 0.09 |  |
| poi_supermarket_500m | 1.48 | 1.00 | 1.48 | 1.00 | 0.00 |  |
| poi_retail_500m | 1.12 | 0.00 | 1.37 | 0.00 | -0.10 |  |
| poi_office_500m | 9.62 | 2.00 | 12.20 | 3.00 | -0.09 |  |
| dist_major_road_m | 1183.71 | 558.45 | 1120.17 | 452.47 | 0.03 |  |
| dist_motorway_m | 7332.30 | 5148.03 | 6995.11 | 4836.36 | 0.05 |  |
| points_1km | 42.92 | 16.00 | 85.87 | 24.00 | -0.34 | yes |
| dist_station_m | 476.77 | 248.53 | 539.42 | 204.83 | -0.05 |  |
| dist_substation_m | 2578.93 | 1812.96 | 2392.59 | 1621.35 | 0.08 |  |
| dc_share | 0.24 | 0.00 | 0.20 | 0.00 | 0.10 |  |
| points_per_station | 3.54 | 2.00 | 1.87 | 2.00 | 0.51 | yes |

3 of 14 features are flagged. Largest differences: points_per_station (SMD +0.51, feed higher); points_1km (SMD -0.34, feed lower); ev_share_5km (SMD -0.23, feed lower).

## 3. Competition check (partial dependence)

For each feature the average prediction is computed with that feature set to a grid between the 5th and 95th percentile of the class. For the counts and power features more competition should never raise the prediction; for the distance features more distance should never lower it. A violation is a step larger than 0.002 occupancy share.

| Feature | Expected | Unconstrained violates (AC) | Unconstrained violates (DC) | Monotone violates (AC) | Monotone violates (DC) |
|---|---|---|---|---|---|
| points_500m | more competition -> lower | no | no | no | no |
| points_1km | more competition -> lower | no | yes | no | no |
| points_5km | more competition -> lower | no | yes | no | no |
| kw_1km | more competition -> lower | no | no | no | no |
| dist_station_m | more distance -> higher | no | no | no | no |
| dist_dc_station_m | more distance -> higher | no | no | no | no |

The unconstrained model moves against the expected direction for: points_1km (DC), points_5km (DC). Here the monotone model removes a pattern the data alone would produce.

![Competition partial dependence](competition_pd.png)

## 4. Grouped permutation importance (new-site test)

The new-site model (3182 training and 696 test site parts) is scored once; all columns of a group are shuffled together over the test sites (5 shuffles, mean). Baseline: MAE 0.067, Spearman 0.45.

| Group | Columns | MAE increase | Hours per point per day | Spearman drop |
|---|---|---|---|---|
| operator | 6 | 0.0102 | 0.24 | 0.231 |
| residents and demographics | 11 | 0.0074 | 0.18 | 0.185 |
| destinations | 20 | 0.0030 | 0.07 | 0.070 |
| roads | 4 | 0.0010 | 0.02 | 0.020 |
| parking and fee | 5 | 0.0007 | 0.02 | 0.018 |
| power class | 1 | 0.0006 | 0.01 | 0.045 |
| competition | 6 | 0.0002 | 0.01 | -0.000 |
| grid | 4 | 0.0001 | 0.00 | 0.000 |
| age | 1 | -0.0000 | -0.00 | -0.000 |

Most important groups: operator, residents and demographics, destinations.

![Importance](importance_newsite.png)
