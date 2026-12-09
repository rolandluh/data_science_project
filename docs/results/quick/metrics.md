# Model evaluation

Compares the random forest variants with three baselines (random scores, supply gap, mean of the 5 nearest training sites of the same class), separately for alternating current (AC) and direct current (DC) sites. Model directory: `data\processed\model\quick`. Top share = 20% of observed occupancy; precision and lift at k use the k highest-scored sites; MAE and RMSE only for models that predict magnitudes.

## Spatial block cross-validation

Mean ± standard deviation over 1 repeat(s); each repeat pools all out-of-fold predictions.

### AC (n = 3483)

| Model | Spearman | AUC top 20 % | precision@50 | lift@50 | precision@100 | lift@100 | MAE | RMSE |
|---|---|---|---|---|---|---|---|---|
| monotone | 0.459 ± 0.000 | 0.742 ± 0.000 | 0.900 ± 0.000 | 3.047 ± 0.000 | 0.860 ± 0.000 | 2.789 ± 0.000 | 0.076 ± 0.000 | 0.108 ± 0.000 |
| unconstrained | 0.459 ± 0.000 | 0.746 ± 0.000 | 0.900 ± 0.000 | 3.063 ± 0.000 | 0.860 ± 0.000 | 2.800 ± 0.000 | 0.076 ± 0.000 | 0.107 ± 0.000 |
| monotone_weighted | 0.456 ± 0.000 | 0.742 ± 0.000 | 0.900 ± 0.000 | 3.054 ± 0.000 | 0.860 ± 0.000 | 2.794 ± 0.000 | 0.077 ± 0.000 | 0.108 ± 0.000 |
| random | 0.008 ± 0.000 | 0.493 ± 0.000 | 0.180 ± 0.000 | 0.918 ± 0.000 | 0.180 ± 0.000 | 0.942 ± 0.000 | n/a | n/a |
| supply_gap | 0.173 ± 0.000 | 0.558 ± 0.000 | 0.240 ± 0.000 | 1.155 ± 0.000 | 0.230 ± 0.000 | 1.156 ± 0.000 | n/a | n/a |
| knn | 0.229 ± 0.000 | 0.654 ± 0.000 | 0.760 ± 0.000 | 2.571 ± 0.000 | 0.710 ± 0.000 | 2.394 ± 0.000 | 0.091 ± 0.000 | 0.123 ± 0.000 |

### DC (n = 1100)

| Model | Spearman | AUC top 20 % | precision@50 | lift@50 | precision@100 | lift@100 | MAE | RMSE |
|---|---|---|---|---|---|---|---|---|
| monotone | 0.400 ± 0.000 | 0.713 ± 0.000 | 0.740 ± 0.000 | 1.753 ± 0.000 | 0.530 ± 0.000 | 1.556 ± 0.000 | 0.054 ± 0.000 | 0.073 ± 0.000 |
| unconstrained | 0.425 ± 0.000 | 0.724 ± 0.000 | 0.660 ± 0.000 | 1.644 ± 0.000 | 0.590 ± 0.000 | 1.654 ± 0.000 | 0.054 ± 0.000 | 0.073 ± 0.000 |
| monotone_weighted | 0.410 ± 0.000 | 0.720 ± 0.000 | 0.680 ± 0.000 | 1.674 ± 0.000 | 0.540 ± 0.000 | 1.581 ± 0.000 | 0.054 ± 0.000 | 0.073 ± 0.000 |
| random | -0.000 ± 0.000 | 0.515 ± 0.000 | 0.160 ± 0.000 | 0.935 ± 0.000 | 0.150 ± 0.000 | 0.907 ± 0.000 | n/a | n/a |
| supply_gap | -0.005 ± 0.000 | 0.490 ± 0.000 | 0.140 ± 0.000 | 0.927 ± 0.000 | 0.170 ± 0.000 | 0.969 ± 0.000 | n/a | n/a |
| knn | 0.142 ± 0.000 | 0.624 ± 0.000 | 0.420 ± 0.000 | 1.219 ± 0.000 | 0.350 ± 0.000 | 1.216 ± 0.000 | 0.061 ± 0.000 | 0.084 ± 0.000 |

## New-site + later-months test

### AC (training sites = 2026, test sites = 283)

| Model | Spearman | AUC top 20 % | precision@50 | lift@50 | precision@100 | lift@100 | MAE | RMSE |
|---|---|---|---|---|---|---|---|---|
| monotone | 0.368 | 0.676 | 0.480 | 1.622 | 0.300 | 1.310 | 0.080 | 0.106 |
| unconstrained | 0.366 | 0.664 | 0.440 | 1.532 | 0.290 | 1.286 | 0.080 | 0.106 |
| monotone_weighted | 0.376 | 0.678 | 0.400 | 1.438 | 0.320 | 1.352 | 0.079 | 0.105 |
| random | -0.030 | 0.423 | 0.120 | 0.932 | 0.150 | 0.970 | n/a | n/a |
| supply_gap | 0.213 | 0.609 | 0.300 | 1.374 | 0.300 | 1.252 | n/a | n/a |
| knn | 0.195 | 0.673 | 0.420 | 1.414 | 0.320 | 1.258 | 0.094 | 0.125 |

### DC (training sites = 484, test sites = 323)

| Model | Spearman | AUC top 20 % | precision@50 | lift@50 | precision@100 | lift@100 | MAE | RMSE |
|---|---|---|---|---|---|---|---|---|
| monotone | 0.399 | 0.715 | 0.460 | 1.582 | 0.400 | 1.383 | 0.057 | 0.068 |
| unconstrained | 0.434 | 0.719 | 0.480 | 1.574 | 0.390 | 1.387 | 0.056 | 0.067 |
| monotone_weighted | 0.410 | 0.711 | 0.480 | 1.592 | 0.400 | 1.393 | 0.057 | 0.069 |
| random | 0.105 | 0.546 | 0.240 | 1.142 | 0.230 | 1.100 | n/a | n/a |
| supply_gap | 0.022 | 0.524 | 0.180 | 0.974 | 0.200 | 0.983 | n/a | n/a |
| knn | 0.140 | 0.587 | 0.300 | 1.160 | 0.230 | 1.072 | 0.065 | 0.079 |

## Flags

No flags: the main variant beats the nearest-neighbour baseline on Spearman correlation and area under the curve in every test and class.

## Variant comparison

Cross-validation, AC: main variant 'monotone' versus 'unconstrained': Spearman correlation lower by 0.000, area under the curve lower by 0.005. Cross-validation, AC: main variant 'monotone' versus 'monotone_weighted': Spearman correlation higher by 0.002, area under the curve lower by 0.000. Cross-validation, DC: main variant 'monotone' versus 'unconstrained': Spearman correlation lower by 0.025, area under the curve lower by 0.010. Cross-validation, DC: main variant 'monotone' versus 'monotone_weighted': Spearman correlation lower by 0.010, area under the curve lower by 0.007. New-site test, AC: main variant 'monotone' versus 'unconstrained': Spearman correlation higher by 0.002, area under the curve higher by 0.012. New-site test, AC: main variant 'monotone' versus 'monotone_weighted': Spearman correlation lower by 0.008, area under the curve lower by 0.002. New-site test, DC: main variant 'monotone' versus 'unconstrained': Spearman correlation lower by 0.035, area under the curve lower by 0.004. New-site test, DC: main variant 'monotone' versus 'monotone_weighted': Spearman correlation lower by 0.011, area under the curve higher by 0.004.
