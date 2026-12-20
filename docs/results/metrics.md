# Model evaluation

Compares the random forest variants with three baselines (random scores, supply gap, mean of the 5 nearest training sites of the same class), separately for alternating current (AC) and direct current (DC) sites. Model directory: `data\processed\model`. Top share = 20% of observed occupancy; precision and lift at k use the k highest-scored sites; MAE and RMSE only for models that predict magnitudes.

## Spatial block cross-validation

Mean ± standard deviation over 5 repeat(s); each repeat pools all out-of-fold predictions.

### AC (n = 3483)

| Model | Spearman | AUC top 20 % | precision@50 | lift@50 | precision@100 | lift@100 | MAE | RMSE |
|---|---|---|---|---|---|---|---|---|
| monotone_weighted | 0.472 ± 0.003 | 0.754 ± 0.003 | 0.904 ± 0.026 | 3.054 ± 0.088 | 0.876 ± 0.011 | 2.787 ± 0.016 | 0.076 ± 0.000 | 0.107 ± 0.000 |
| unconstrained_weighted | 0.474 ± 0.004 | 0.757 ± 0.002 | 0.904 ± 0.017 | 3.058 ± 0.095 | 0.868 ± 0.015 | 2.785 ± 0.028 | 0.076 ± 0.000 | 0.107 ± 0.000 |
| monotone | 0.471 ± 0.004 | 0.752 ± 0.003 | 0.912 ± 0.027 | 3.079 ± 0.093 | 0.876 ± 0.009 | 2.787 ± 0.022 | 0.076 ± 0.000 | 0.107 ± 0.000 |
| random | 0.007 ± 0.019 | 0.506 ± 0.008 | 0.192 ± 0.050 | 0.927 ± 0.110 | 0.200 ± 0.029 | 1.009 ± 0.070 | n/a | n/a |
| supply_gap | 0.173 ± 0.000 | 0.558 ± 0.000 | 0.240 ± 0.000 | 1.155 ± 0.000 | 0.230 ± 0.000 | 1.156 ± 0.000 | n/a | n/a |
| knn | 0.291 ± 0.005 | 0.681 ± 0.003 | 0.772 ± 0.018 | 2.598 ± 0.072 | 0.708 ± 0.013 | 2.407 ± 0.047 | 0.087 ± 0.000 | 0.120 ± 0.000 |

### DC (n = 1100)

| Model | Spearman | AUC top 20 % | precision@50 | lift@50 | precision@100 | lift@100 | MAE | RMSE |
|---|---|---|---|---|---|---|---|---|
| monotone_weighted | 0.449 ± 0.006 | 0.740 ± 0.004 | 0.680 ± 0.028 | 1.797 ± 0.051 | 0.578 ± 0.026 | 1.693 ± 0.032 | 0.053 ± 0.000 | 0.072 ± 0.000 |
| unconstrained_weighted | 0.476 ± 0.009 | 0.755 ± 0.005 | 0.672 ± 0.067 | 1.782 ± 0.109 | 0.604 ± 0.009 | 1.709 ± 0.028 | 0.052 ± 0.000 | 0.072 ± 0.000 |
| monotone | 0.444 ± 0.007 | 0.738 ± 0.007 | 0.664 ± 0.030 | 1.769 ± 0.063 | 0.580 ± 0.025 | 1.684 ± 0.028 | 0.052 ± 0.000 | 0.072 ± 0.000 |
| random | -0.020 ± 0.027 | 0.497 ± 0.022 | 0.244 ± 0.079 | 1.088 ± 0.157 | 0.208 ± 0.064 | 1.030 ± 0.126 | n/a | n/a |
| supply_gap | -0.005 ± 0.000 | 0.490 ± 0.000 | 0.140 ± 0.000 | 0.927 ± 0.000 | 0.170 ± 0.000 | 0.969 ± 0.000 | n/a | n/a |
| knn | 0.156 ± 0.031 | 0.608 ± 0.017 | 0.356 ± 0.036 | 1.225 ± 0.049 | 0.366 ± 0.029 | 1.299 ± 0.045 | 0.062 ± 0.001 | 0.085 ± 0.001 |

## New-site + later-months test

### AC (training sites = 2026, test sites = 283)

| Model | Spearman | AUC top 20 % | precision@50 | lift@50 | precision@100 | lift@100 | MAE | RMSE |
|---|---|---|---|---|---|---|---|---|
| monotone_weighted | 0.376 | 0.678 | 0.400 | 1.438 | 0.320 | 1.352 | 0.079 | 0.105 |
| unconstrained_weighted | 0.381 | 0.675 | 0.400 | 1.436 | 0.320 | 1.325 | 0.078 | 0.105 |
| monotone | 0.368 | 0.676 | 0.480 | 1.622 | 0.300 | 1.310 | 0.080 | 0.106 |
| random | -0.030 | 0.423 | 0.120 | 0.932 | 0.150 | 0.970 | n/a | n/a |
| supply_gap | 0.213 | 0.609 | 0.300 | 1.374 | 0.300 | 1.252 | n/a | n/a |
| knn | 0.195 | 0.673 | 0.420 | 1.414 | 0.320 | 1.258 | 0.094 | 0.125 |

### DC (training sites = 484, test sites = 323)

| Model | Spearman | AUC top 20 % | precision@50 | lift@50 | precision@100 | lift@100 | MAE | RMSE |
|---|---|---|---|---|---|---|---|---|
| monotone_weighted | 0.410 | 0.711 | 0.480 | 1.592 | 0.400 | 1.393 | 0.057 | 0.069 |
| unconstrained_weighted | 0.439 | 0.713 | 0.460 | 1.580 | 0.360 | 1.375 | 0.055 | 0.067 |
| monotone | 0.399 | 0.715 | 0.460 | 1.582 | 0.400 | 1.383 | 0.057 | 0.068 |
| random | 0.105 | 0.546 | 0.240 | 1.142 | 0.230 | 1.100 | n/a | n/a |
| supply_gap | 0.022 | 0.524 | 0.180 | 0.974 | 0.200 | 0.983 | n/a | n/a |
| knn | 0.140 | 0.587 | 0.300 | 1.160 | 0.230 | 1.072 | 0.065 | 0.079 |

## Flags

No flags: the main variant beats the nearest-neighbour baseline on Spearman correlation and area under the curve in every test and class.

## Variant comparison

Cross-validation, AC: main variant 'monotone_weighted' versus 'unconstrained_weighted': Spearman correlation lower by 0.002, area under the curve lower by 0.004. Cross-validation, AC: main variant 'monotone_weighted' versus 'monotone': Spearman correlation higher by 0.001, area under the curve higher by 0.002. Cross-validation, DC: main variant 'monotone_weighted' versus 'unconstrained_weighted': Spearman correlation lower by 0.028, area under the curve lower by 0.015. Cross-validation, DC: main variant 'monotone_weighted' versus 'monotone': Spearman correlation higher by 0.004, area under the curve higher by 0.002. New-site test, AC: main variant 'monotone_weighted' versus 'unconstrained_weighted': Spearman correlation lower by 0.005, area under the curve higher by 0.003. New-site test, AC: main variant 'monotone_weighted' versus 'monotone': Spearman correlation higher by 0.008, area under the curve higher by 0.002. New-site test, DC: main variant 'monotone_weighted' versus 'unconstrained_weighted': Spearman correlation lower by 0.029, area under the curve lower by 0.001. New-site test, DC: main variant 'monotone_weighted' versus 'monotone': Spearman correlation higher by 0.011, area under the curve lower by 0.004.
