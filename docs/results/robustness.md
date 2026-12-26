# Robustness checks of the demand model

Generated 2026-12-26 14:42 UTC by `python src/robustness.py`. Block cross-validation only; the new-site test is not used. The spacing between picks is in `economic_sensitivity.md`.

## 1. Error pattern on the map (Moran's I)

Residual = observed minus predicted occupancy (out-of-fold, mean over the repeats). Moran's I is about 0 without a pattern and positive when nearby sites have similar values; every site counts the same. The observed column shows the pattern in the data itself, the residual column what the model leaves over. p-values from 999 random permutations. A model tested on held-out blocks cannot know about local effects inside a block, so some pattern below 2000 m is expected.

| Class | Distance (m) | Sites with a neighbour | Pairs | Observed | Residual | p (residual) |
|---|---|---|---|---|---|---|
| AC | 0-1000 | 3,166 | 9,513 | 0.270 | 0.047 | 0.004 |
| AC | 1000-2000 | 3,024 | 15,854 | 0.213 | 0.046 | 0.002 |
| AC | 2000-5000 | 3,832 | 62,827 | 0.141 | 0.028 | 0.004 |
| AC | 5000-10000 | 4,025 | 142,251 | 0.077 | 0.010 | 0.033 |
| AC | 10000-20000 | 4,027 | 324,197 | 0.058 | 0.012 | 0.001 |
| DC | 0-1000 | 825 | 1,001 | 0.282 | 0.300 | 0.001 |
| DC | 1000-2000 | 755 | 1,148 | 0.060 | 0.039 | 0.247 |
| DC | 2000-5000 | 1,076 | 3,862 | 0.063 | 0.034 | 0.123 |
| DC | 5000-10000 | 1,217 | 8,776 | 0.021 | 0.005 | 0.686 |
| DC | 10000-20000 | 1,270 | 25,351 | 0.029 | 0.016 | 0.062 |

### Mean residual per Kreis (at least 15 sites)

In hours per point per day; positive = the model predicts too little there. z = mean divided by its standard error; listed if above 3 in size. Sites in a Kreis are not independent, so z is somewhat too large.

**AC:** 5 of 43 Kreise.

| Kreis | Sites | Mean residual (h) | z |
|---|---|---|---|
| Calw (Landkreis) | 24 | -0.87 | -3.9 |
| Schwäbisch Hall (Landkreis) | 67 | -0.73 | -3.9 |
| Mannheim (Stadtkreis) | 111 | +0.92 | +3.3 |
| Konstanz (Landkreis) | 139 | +1.13 | +3.5 |
| Breisgau-Hochschwarzwald (Landkreis) | 137 | +0.98 | +3.5 |

**DC:** 2 of 36 Kreise.

| Kreis | Sites | Mean residual (h) | z |
|---|---|---|---|
| Tübingen (Landkreis) | 20 | -0.79 | -4.6 |
| Freudenstadt (Landkreis) | 22 | -0.61 | -3.0 |

## 2. Block size

Same model settings in every row (those of the final model, not tuned again), 3 repeats of 5 folds; ± = spread over the repeats. The project uses 2000 m. `no blocks` mixes neighbouring sites between training and test, so it is too optimistic for new places. kNN = nearest-neighbour baseline on the same folds.

**AC**

| Blocks | Spearman | Area under the curve, top 20 % | Mean absolute error (h) | Spearman kNN |
|---|---|---|---|---|
| no blocks | 0.533 ± 0.003 | 0.780 ± 0.004 | 1.68 | 0.317 ± 0.007 |
| 1000 m | 0.530 ± 0.005 | 0.778 ± 0.002 | 1.70 | 0.309 ± 0.006 |
| 2000 m | 0.523 ± 0.004 | 0.773 ± 0.003 | 1.72 | 0.285 ± 0.008 |
| 5000 m | 0.507 ± 0.005 | 0.763 ± 0.003 | 1.77 | 0.229 ± 0.011 |
| 10000 m | 0.498 ± 0.004 | 0.758 ± 0.003 | 1.79 | 0.198 ± 0.010 |

**DC**

| Blocks | Spearman | Area under the curve, top 20 % | Mean absolute error (h) | Spearman kNN |
|---|---|---|---|---|
| no blocks | 0.583 ± 0.011 | 0.797 ± 0.005 | 1.10 | 0.190 ± 0.011 |
| 1000 m | 0.574 ± 0.003 | 0.790 ± 0.005 | 1.12 | 0.130 ± 0.009 |
| 2000 m | 0.567 ± 0.007 | 0.788 ± 0.004 | 1.12 | 0.172 ± 0.007 |
| 5000 m | 0.540 ± 0.021 | 0.760 ± 0.020 | 1.15 | 0.116 ± 0.014 |
| 10000 m | 0.537 ± 0.014 | 0.759 ± 0.011 | 1.16 | 0.114 ± 0.014 |

## 3. Feed coverage of the register

Share of the 18,863 register stations with a feed station within 50 m: in the feed at any time, and in the training data (at least 14 valid days, without the excluded operators). Positions are the last ones the feed reported. The match ignores power class and operator, so a neighbouring station can count as a match.

| Power class | Register stations | In the feed | In the training data |
|---|---|---|---|
| AC | 15,104 | 58% | 48% |
| DC | 3,759 | 73% | 67% |

| Residents within 1000 m | Register stations | In the feed | In the training data |
|---|---|---|---|
| 1 fewest (bottom third) | 6,288 | 60% | 50% |
| 2 middle third | 6,287 | 61% | 50% |
| 3 most (top third) | 6,288 | 62% | 56% |

The eight lowest and five highest of 44 Kreise by share in the training data; all are in `coverage_kreise.csv`.

| Kreis | Register stations | In the feed | In the training data |
|---|---|---|---|
| Calw (Landkreis) | 264 | 72% | 12% |
| Ulm (Stadtkreis) | 344 | 62% | 21% |
| Bodenseekreis (Landkreis) | 354 | 35% | 26% |
| Freudenstadt (Landkreis) | 201 | 39% | 26% |
| Emmendingen (Landkreis) | 262 | 34% | 30% |
| Zollernalbkreis (Landkreis) | 143 | 49% | 31% |
| Freiburg im Breisgau (Stadtkreis) | 476 | 33% | 32% |
| Schwäbisch Hall (Landkreis) | 314 | 47% | 34% |
| Baden-Baden (Stadtkreis) | 107 | 69% | 67% |
| Heilbronn (Stadtkreis) | 404 | 76% | 70% |
| Alb-Donau-Kreis (Landkreis) | 605 | 80% | 72% |
| Pforzheim (Stadtkreis) | 184 | 75% | 72% |
| Konstanz (Landkreis) | 417 | 83% | 79% |

## 4. Parking features

| Class | Training sites | Parking spot within 50 m | Parking kind known | Median distance (m) |
|---|---|---|---|---|
| AC | 4,027 | 62% | 55% | 34 |
| DC | 1,271 | 65% | 59% | 34 |

The candidates are parking spots themselves, so all of them match. The model with and without the parking and fee features, on the same 2000 m folds:

| Class | Parking features | Spearman | Area under the curve, top 20 % | Mean absolute error (h) |
|---|---|---|---|---|
| AC | with | 0.523 ± 0.004 | 0.773 ± 0.003 | 1.724 |
| AC | without | 0.525 ± 0.001 | 0.773 ± 0.002 | 1.724 |
| DC | with | 0.567 ± 0.007 | 0.788 ± 0.004 | 1.117 |
| DC | without | 0.567 ± 0.007 | 0.789 ± 0.003 | 1.116 |
