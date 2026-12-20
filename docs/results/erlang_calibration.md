# Erlang calibration

Generated 2026-12-10 09:32 UTC by `python src/validate.py` (optimizer_v1 §4). 749 large existing sites (median of at least 6 live points, at least 14 valid days; `virtuelle_standorte_bw.parquet` from `src/extract_profile.py`).

For each site, the measured share of its served point-hours that a virtual k-point station would have served (at most k points busy at any moment) is compared with the Erlang loss model run with the class's hourly profile and the site's served hours as arriving demand. Relative error = Erlang / measured − 1.

**How to read it:** the virtual curve counts a driver who would have been turned away once a point frees up, so it overstates what a real k-point station serves: by a few percent at light demand and up to about a fifth at heavy demand (optimizer_v1 §4). Erlang somewhat below the measured curve is therefore expected. Erlang clearly *above* it would mean the profile is too flat and sizes too small. Report only: any change to the profile is a team decision.

## AC

| k points | Sites | Measured share served (median) | Erlang share served (median) | Relative error (median) | Relative error (mean) | Within ±10 % |
|---|---|---|---|---|---|---|
| 2 | 432 | 82.6% | 81.7% | -0.2% | +3.5% | 51% |
| 4 | 432 | 98.0% | 98.5% | -0.0% | +4.0% | 75% |
| 6 | 432 | 100.0% | 99.9% | -0.0% | +3.3% | 90% |

## DC

| k points | Sites | Measured share served (median) | Erlang share served (median) | Relative error (median) | Relative error (mean) | Within ±10 % |
|---|---|---|---|---|---|---|
| 2 | 313 | 86.0% | 80.8% | -4.6% | -5.9% | 71% |
| 4 | 313 | 98.9% | 98.2% | -0.2% | -1.7% | 94% |
| 6 | 313 | 100.0% | 99.9% | -0.0% | -0.4% | 98% |
