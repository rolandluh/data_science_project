# Model evaluation

Compares the model variants with three baselines (random scores, supply gap, mean of the 5 nearest training sites of the same class), separately for alternating current (AC) and direct current (DC) sites. Model directory: `data\processed\model`. Top share = 20% of observed occupancy; precision and lift at k use the k highest-scored sites; MAE and RMSE only for models that predict magnitudes.

## Spatial block cross-validation

Mean ± standard deviation over 5 repeat(s); each repeat pools all out-of-fold predictions.

### AC (n = 4027)

| Model | Spearman | AUC top 20 % | precision@50 | lift@50 | precision@100 | lift@100 | MAE | RMSE |
|---|---|---|---|---|---|---|---|---|
| extra_trees | 0.523 ± 0.004 | 0.773 ± 0.002 | 0.936 ± 0.017 | 3.259 ± 0.073 | 0.916 ± 0.013 | 3.025 ± 0.044 | 0.073 ± 0.000 | 0.103 ± 0.000 |
| extra_trees_unconstrained | 0.521 ± 0.003 | 0.772 ± 0.002 | 0.940 ± 0.014 | 3.265 ± 0.095 | 0.912 ± 0.015 | 3.019 ± 0.044 | 0.073 ± 0.000 | 0.103 ± 0.000 |
| random_forest | 0.502 ± 0.004 | 0.774 ± 0.002 | 0.952 ± 0.023 | 3.317 ± 0.111 | 0.916 ± 0.005 | 3.002 ± 0.010 | 0.075 ± 0.000 | 0.103 ± 0.000 |
| random | -0.000 ± 0.007 | 0.498 ± 0.003 | 0.224 ± 0.036 | 1.034 ± 0.079 | 0.190 ± 0.023 | 0.990 ± 0.087 | n/a | n/a |
| supply_gap | 0.178 ± 0.000 | 0.569 ± 0.000 | 0.300 ± 0.000 | 1.225 ± 0.000 | 0.260 ± 0.000 | 1.205 ± 0.000 | n/a | n/a |
| knn | 0.285 ± 0.008 | 0.685 ± 0.008 | 0.752 ± 0.023 | 2.739 ± 0.067 | 0.724 ± 0.018 | 2.519 ± 0.064 | 0.088 ± 0.000 | 0.120 ± 0.001 |

### DC (n = 1271)

| Model | Spearman | AUC top 20 % | precision@50 | lift@50 | precision@100 | lift@100 | MAE | RMSE |
|---|---|---|---|---|---|---|---|---|
| extra_trees | 0.572 ± 0.005 | 0.788 ± 0.002 | 0.764 ± 0.017 | 2.017 ± 0.031 | 0.640 ± 0.025 | 1.822 ± 0.038 | 0.047 ± 0.000 | 0.067 ± 0.000 |
| extra_trees_unconstrained | 0.575 ± 0.006 | 0.790 ± 0.002 | 0.740 ± 0.020 | 1.980 ± 0.027 | 0.636 ± 0.027 | 1.807 ± 0.028 | 0.047 ± 0.000 | 0.067 ± 0.000 |
| random_forest | 0.465 ± 0.006 | 0.753 ± 0.007 | 0.716 ± 0.041 | 1.943 ± 0.076 | 0.614 ± 0.015 | 1.759 ± 0.015 | 0.053 ± 0.000 | 0.072 ± 0.000 |
| random | -0.022 ± 0.029 | 0.488 ± 0.024 | 0.164 ± 0.009 | 0.896 ± 0.039 | 0.170 ± 0.020 | 0.924 ± 0.035 | n/a | n/a |
| supply_gap | -0.024 ± 0.000 | 0.498 ± 0.000 | 0.140 ± 0.000 | 0.901 ± 0.000 | 0.150 ± 0.000 | 0.937 ± 0.000 | n/a | n/a |
| knn | 0.172 ± 0.005 | 0.616 ± 0.009 | 0.380 ± 0.042 | 1.280 ± 0.081 | 0.368 ± 0.013 | 1.312 ± 0.035 | 0.063 ± 0.000 | 0.085 ± 0.001 |

## New-site + later-months test

Main results with 95 % ranges (2 km blocks of test sites drawn again with replacement, 1,000 times). "As in the app" = the same model with the operator unknown and the age fixed, as the app scores candidates. Lead = rank correlation of the main variant minus that of the row.

| Class | Ranking | Rank correlation (Spearman) | Area under curve, top 20 % | Lead of the main variant |
|---|---|---|---|---|
| AC | extra_trees | 0.455 (0.352 to 0.539) | 0.734 (0.640 to 0.785) | – |
| AC | as in the app | 0.425 (0.323 to 0.512) | 0.725 (0.632 to 0.778) | 0.029 (-0.007 to 0.070) |
| AC | random_forest | 0.433 (0.323 to 0.520) | 0.748 (0.657 to 0.800) | 0.022 (-0.025 to 0.072) |
| AC | nearest neighbours | 0.205 (0.087 to 0.311) | 0.682 (0.575 to 0.743) | 0.250 (0.143 to 0.360) |
| AC | supply gap | 0.232 (0.115 to 0.327) | 0.678 (0.589 to 0.733) | 0.223 (0.108 to 0.341) |
| DC | extra_trees | 0.566 (0.485 to 0.638) | 0.775 (0.711 to 0.839) | – |
| DC | as in the app | 0.266 (0.160 to 0.368) | 0.674 (0.583 to 0.735) | 0.300 (0.219 to 0.386) |
| DC | random_forest | 0.422 (0.318 to 0.514) | 0.758 (0.678 to 0.824) | 0.144 (0.072 to 0.219) |
| DC | nearest neighbours | 0.146 (0.031 to 0.254) | 0.599 (0.497 to 0.666) | 0.421 (0.304 to 0.543) |
| DC | supply gap | 0.049 (-0.055 to 0.147) | 0.562 (0.479 to 0.627) | 0.518 (0.392 to 0.633) |

### AC (training sites = 2553, test sites = 353)

| Model | Spearman | AUC top 20 % | precision@50 | lift@50 | precision@100 | lift@100 | MAE | RMSE |
|---|---|---|---|---|---|---|---|---|
| extra_trees | 0.455 | 0.734 | 0.420 | 1.547 | 0.380 | 1.452 | 0.076 | 0.103 |
| extra_trees_unconstrained | 0.459 | 0.736 | 0.420 | 1.564 | 0.390 | 1.444 | 0.076 | 0.103 |
| random_forest | 0.433 | 0.748 | 0.460 | 1.572 | 0.390 | 1.457 | 0.079 | 0.105 |
| random | 0.014 | 0.497 | 0.220 | 1.014 | 0.180 | 0.986 | n/a | n/a |
| supply_gap | 0.232 | 0.678 | 0.360 | 1.420 | 0.370 | 1.332 | n/a | n/a |
| knn | 0.205 | 0.682 | 0.360 | 1.409 | 0.360 | 1.370 | 0.092 | 0.120 |

### DC (training sites = 629, test sites = 343)

| Model | Spearman | AUC top 20 % | precision@50 | lift@50 | precision@100 | lift@100 | MAE | RMSE |
|---|---|---|---|---|---|---|---|---|
| extra_trees | 0.566 | 0.775 | 0.560 | 1.626 | 0.450 | 1.498 | 0.057 | 0.080 |
| extra_trees_unconstrained | 0.568 | 0.779 | 0.540 | 1.597 | 0.450 | 1.502 | 0.057 | 0.080 |
| random_forest | 0.422 | 0.758 | 0.620 | 1.668 | 0.440 | 1.396 | 0.059 | 0.081 |
| random | -0.031 | 0.461 | 0.180 | 0.963 | 0.170 | 0.938 | n/a | n/a |
| supply_gap | 0.049 | 0.562 | 0.220 | 0.997 | 0.230 | 0.999 | n/a | n/a |
| knn | 0.146 | 0.599 | 0.340 | 1.259 | 0.250 | 1.096 | 0.072 | 0.096 |

## Flags

No flags: the main variant beats the nearest-neighbour baseline on Spearman correlation and area under the curve in every test and class.

## Variant comparison

Cross-validation, AC: main variant 'extra_trees' versus 'extra_trees_unconstrained': Spearman correlation higher by 0.001, area under the curve higher by 0.001. Cross-validation, AC: main variant 'extra_trees' versus 'random_forest': Spearman correlation higher by 0.020, area under the curve lower by 0.001. Cross-validation, DC: main variant 'extra_trees' versus 'extra_trees_unconstrained': Spearman correlation lower by 0.003, area under the curve lower by 0.003. Cross-validation, DC: main variant 'extra_trees' versus 'random_forest': Spearman correlation higher by 0.107, area under the curve higher by 0.035. New-site test, AC: main variant 'extra_trees' versus 'extra_trees_unconstrained': Spearman correlation lower by 0.004, area under the curve lower by 0.002. New-site test, AC: main variant 'extra_trees' versus 'random_forest': Spearman correlation higher by 0.022, area under the curve lower by 0.014. New-site test, DC: main variant 'extra_trees' versus 'extra_trees_unconstrained': Spearman correlation lower by 0.002, area under the curve lower by 0.003. New-site test, DC: main variant 'extra_trees' versus 'random_forest': Spearman correlation higher by 0.144, area under the curve higher by 0.017.
