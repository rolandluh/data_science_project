# Erlang calibration

Generated 2026-12-23 16:25 UTC by `python src/validate.py` (optimizer_v1 §4). 806 large existing sites (median of at least 6 live points, at least 14 valid days; `virtuelle_standorte_bw.parquet` from `src/extract_profile.py`).

For each site, the measured share of its served point-hours that a virtual k-point station would have served (at most k points busy at any moment) is compared with the Erlang loss model run with the class's hourly profile and the site's served hours as arriving demand. Relative error = Erlang / measured − 1.

**How to read it:** the virtual curve counts a driver who would have been turned away once a point frees up, so it overstates what a real k-point station serves: by a few percent at light demand and up to about a fifth at heavy demand (optimizer_v1 §4). Erlang somewhat below the measured curve is therefore expected. Erlang clearly *above* it would mean the profile is too flat and sizes too small. Report only: any change to the profile is a team decision.

## AC

| k points | Sites | Measured share served (median) | Erlang share served (median) | Relative error (median) | Relative error (mean) | Within ±10 % |
|---|---|---|---|---|---|---|
| 2 | 471 | 80.3% | 79.8% | -0.3% | +3.3% | 55% |
| 4 | 471 | 97.5% | 98.1% | -0.0% | +3.9% | 76% |
| 6 | 471 | 100.0% | 99.9% | -0.0% | +3.1% | 89% |

## DC

| k points | Sites | Measured share served (median) | Erlang share served (median) | Relative error (median) | Relative error (mean) | Within ±10 % |
|---|---|---|---|---|---|---|
| 2 | 333 | 83.9% | 78.3% | -4.2% | -5.6% | 70% |
| 4 | 333 | 98.5% | 97.5% | -0.3% | -1.8% | 92% |
| 6 | 333 | 100.0% | 99.9% | -0.0% | -0.5% | 98% |
