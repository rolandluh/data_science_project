# Model diagnostics

Generated 2026-12-10 09:32 UTC. Errors are shown as mean absolute error (MAE) in occupancy share; multiply by 24 for hours per point per day.

## 1. Error versus distance to the nearest training site

**Low-confidence distance: 3000 m.** Rule: going up from the nearest bin, a bin counts as reliable while it holds at least 30 sites per repeat and its error is at most 1.25 times the reference error (0.072, all sites closer than 1000 m) and its Spearman correlation is at least 0.75 times the reference correlation (0.506); the distance is the upper edge of the last reliable bin before the first unreliable one, never below 1000 m.

| Distance (m) | Sites | MAE | Spearman | AC sites | AC MAE | AC Spearman | DC sites | DC MAE | DC Spearman | Candidates |
|---|---|---|---|---|---|---|---|---|---|---|
| 0-250 | 186 | 0.071 | 0.55 | 139 | 0.075 | 0.56 | 47 | 0.056 | 0.55 | 27.2 % |
| 250-500 | 502 | 0.074 | 0.54 | 401 | 0.080 | 0.53 | 102 | 0.052 | 0.50 | 22.5 % |
| 500-1000 | 1377 | 0.072 | 0.49 | 1037 | 0.079 | 0.47 | 339 | 0.052 | 0.44 | 19.5 % |
| 1000-2000 | 1353 | 0.072 | 0.44 | 999 | 0.078 | 0.45 | 354 | 0.055 | 0.37 | 14.2 % |
| 2000-3000 | 564 | 0.069 | 0.38 | 434 | 0.073 | 0.36 | 130 | 0.055 | 0.49 | 7.8 % |
| 3000-5000 | 446 | 0.061 | 0.37 | 341 | 0.065 | 0.33 | 105 | 0.048 | 0.53 | 6.7 % |
| 5000-10000 | 153 | 0.061 | 0.31 | 130 | 0.065 | 0.29 | 23 | 0.041 | 0.45 | 2.2 % |
| 10000+ | 2 | 0.147 | 0.20 | 2 | 0.186 | 0.46 | 1 | 0.041 | -0.50 | 0.1 % |

Sites = mean sites per repeat; Candidates = share of candidate locations whose nearest site (all sites) lies in the bin.

8.9 % of the 115102 candidates are at least 3000 m from every site and would be flagged low confidence by this distance rule.

![Error vs distance](error_vs_distance.png)

## 2. Feed versus register (coverage bias)

The occupancy feed covers 4583 site parts; the register lists 18863 stations. The feed sites are themselves part of the register, so the comparison understates the true difference to the stations outside the feed. SMD = standardized mean difference (difference of means divided by the pooled standard deviation); values above 0.2 in absolute size are flagged.

| Feature | Feed mean | Feed median | Register mean | Register median | SMD | Flag |
|---|---|---|---|---|---|---|
| residents_1km | 7382.70 | 5436.00 | 7044.35 | 5421.00 | 0.05 |  |
| income_1km | 4564.22 | 4504.07 | 4620.14 | 4562.71 | -0.12 |  |
| ev_share_5km | 7.70 | 6.80 | 8.63 | 7.10 | -0.23 | yes |
| house_share_1km | 0.38 | 0.37 | 0.36 | 0.33 | 0.09 |  |
| poi_supermarket_500m | 1.45 | 1.00 | 1.48 | 1.00 | -0.01 |  |
| poi_retail_500m | 1.18 | 0.00 | 1.54 | 0.00 | -0.13 |  |
| poi_office_500m | 9.54 | 2.00 | 12.36 | 3.00 | -0.10 |  |
| dist_major_road_m | 1208.43 | 573.55 | 1120.17 | 452.47 | 0.05 |  |
| dist_motorway_m | 7260.13 | 5093.34 | 6995.11 | 4836.36 | 0.04 |  |
| points_1km | 41.49 | 16.00 | 85.87 | 24.00 | -0.36 | yes |
| dist_station_m | 481.88 | 249.18 | 539.42 | 204.83 | -0.04 |  |
| dist_substation_m | 2611.08 | 1826.06 | 2392.59 | 1621.35 | 0.09 |  |
| dc_share | 0.24 | 0.00 | 0.20 | 0.00 | 0.10 |  |
| points_per_station | 3.64 | 2.00 | 1.87 | 2.00 | 0.42 | yes |

3 of 14 features are flagged. Largest differences: points_per_station (SMD +0.42, feed higher); points_1km (SMD -0.36, feed lower); ev_share_5km (SMD -0.23, feed lower).

## 3. Competition check (partial dependence)

For each feature the average prediction is computed with that feature set to a grid between the 5th and 95th percentile of the class. For the counts and power features more competition should never raise the prediction; for the distance features more distance should never lower it. A violation is a step larger than 0.002 occupancy share.

| Feature | Expected | Unconstrained violates (AC) | Unconstrained violates (DC) | Monotone violates (AC) | Monotone violates (DC) |
|---|---|---|---|---|---|
| points_500m | more competition -> lower | no | no | no | no |
| points_1km | more competition -> lower | no | no | no | no |
| points_5km | more competition -> lower | yes | no | no | no |
| kw_1km | more competition -> lower | no | no | no | no |
| dist_station_m | more distance -> higher | yes | yes | no | no |
| dist_dc_station_m | more distance -> higher | no | no | no | no |

The unconstrained model moves against the expected direction for: points_5km (AC), dist_station_m (AC), dist_station_m (DC). Here the monotone model removes a pattern the data alone would produce.

![Competition partial dependence](competition_pd.png)

## 4. Grouped permutation importance (new-site test)

The new-site model (2510 training and 606 test site parts) is scored once; all columns of a group are shuffled together over the test sites (5 shuffles, mean). Baseline: MAE 0.067, Spearman 0.40.

| Group | Columns | MAE increase | Hours per point per day | Spearman drop |
|---|---|---|---|---|
| residents and demographics | 5 | 0.0140 | 0.34 | 0.374 |
| operator | 6 | 0.0032 | 0.08 | 0.067 |
| competition | 6 | 0.0013 | 0.03 | 0.017 |
| roads | 4 | 0.0011 | 0.03 | 0.047 |
| destinations | 6 | 0.0003 | 0.01 | 0.011 |
| parking and fee | 5 | 0.0001 | 0.00 | 0.011 |
| grid | 4 | 0.0001 | 0.00 | 0.008 |
| power class | 1 | -0.0000 | -0.00 | 0.007 |
| age | 1 | -0.0000 | -0.00 | 0.000 |

Most important groups: residents and demographics, operator, competition.

![Importance](importance_newsite.png)
