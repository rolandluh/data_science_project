# Model diagnostics

Generated 2026-12-09 09:29 UTC. Errors are shown as mean absolute error (MAE) in occupancy share; multiply by 24 for hours per point per day.

## 1. Error versus distance to the nearest training site

**Low-confidence distance: 10000 m.** Rule: going up from the nearest bin, a bin counts as reliable while it holds at least 30 sites per repeat and its error is at most 1.25 times the reference error (0.074, all sites closer than 1000 m); the distance is the upper edge of the last reliable bin before the first unreliable one, never below 1000 m.

| Distance (m) | Sites | MAE | Spearman | AC sites | AC MAE | AC Spearman | DC sites | DC MAE | DC Spearman | Candidates |
|---|---|---|---|---|---|---|---|---|---|---|
| 0-250 | 108 | 0.083 | 0.59 | 81 | 0.091 | 0.58 | 27 | 0.059 | 0.61 | 27.2 % |
| 250-500 | 311 | 0.072 | 0.54 | 243 | 0.075 | 0.56 | 68 | 0.058 | 0.38 | 22.5 % |
| 500-1000 | 980 | 0.073 | 0.48 | 740 | 0.080 | 0.47 | 240 | 0.053 | 0.41 | 19.5 % |
| 1000-2000 | 1335 | 0.073 | 0.45 | 1001 | 0.078 | 0.46 | 334 | 0.057 | 0.35 | 14.2 % |
| 2000-3000 | 775 | 0.067 | 0.41 | 593 | 0.070 | 0.43 | 182 | 0.056 | 0.39 | 7.8 % |
| 3000-5000 | 732 | 0.072 | 0.35 | 556 | 0.079 | 0.34 | 176 | 0.049 | 0.39 | 6.7 % |
| 5000-10000 | 318 | 0.057 | 0.34 | 253 | 0.062 | 0.31 | 65 | 0.039 | 0.44 | 2.2 % |
| 10000+ | 24 | 0.074 | -0.01 | 16 | 0.090 | 0.04 | 8 | 0.042 | -0.02 | 0.1 % |

Sites = mean sites per repeat; Candidates = share of candidate locations whose nearest site (all sites) lies in the bin.

0.1 % of the 115102 candidates are at least 10000 m from every site and would be flagged low confidence by this distance rule.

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

The new-site model (2510 training and 606 test site parts) is scored once; all columns of a group are shuffled together over the test sites (5 shuffles, mean). Baseline: MAE 0.068, Spearman 0.39.

| Group | Columns | MAE increase | Hours per point per day | Spearman drop |
|---|---|---|---|---|
| residents and demographics | 5 | 0.0140 | 0.34 | 0.371 |
| operator | 6 | 0.0031 | 0.07 | 0.065 |
| competition | 6 | 0.0013 | 0.03 | 0.011 |
| roads | 4 | 0.0012 | 0.03 | 0.041 |
| destinations | 6 | 0.0003 | 0.01 | 0.011 |
| grid | 4 | 0.0002 | 0.01 | 0.006 |
| parking and fee | 5 | 0.0002 | 0.00 | 0.014 |
| power class | 1 | 0.0000 | 0.00 | 0.011 |
| age | 1 | -0.0001 | -0.00 | 0.000 |

Most important groups: residents and demographics, operator, competition.

![Importance](importance_newsite.png)
