"""All tunable values of the demand model, sizing, profit check and optimizer, in one place.

Every value names its source: a section of the decision records (`notes and concepts/demand_estimation_v1.md`,
`demand_estimation_v2.md`, cited as v1 §x / v2 §x) or the cost table (`notes and concepts/charging_cost_table.md`,
recalculated 14 Dec 2026; it replaces the v2 §9 table).
Change values here only; the pipeline writes the ones the app needs into `data/processed/app/defaults.json`,
so the frontend never keeps its own copy.

Status tags in comments: decided = agreed in the decision record; assumed = our choice; RECHECK = must be checked again.

HOW TO APPLY A CHANGE (each block below has a "RERUN:" line)
- Steps skip outputs that already exist, so a changed value only takes effect after --rebuild deletes the outputs
  of the first step that reads it; that step and every later step are then computed again:
      python src/run_pipeline.py --rebuild --from <step>        (asks before deleting; add --yes to skip the question)
- Steps in order: extract -> prepare -> analyze -> evaluate -> validate -> robustness -> predict -> optimize -> app_data.
  No parameter here needs `extract` again.
- Then reload the page (http://localhost:8000/app/); the server does not need a restart.
- Cost and price values can also be changed in the page itself (Budget -> Detailed), without any rerun: the values
  here are only the defaults the page starts with.
"""
import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
# Do not change: every script and the page (app/app.js) expect these folders.
PROCESSED = Path("data/processed")
RAW = Path("data/raw")
MODEL_DIR = PROCESSED / "model"  # site table, features, model, predictions (Parquet / joblib)
APP_DATA_DIR = PROCESSED / "app"  # browser-sized JSON read by app/ (same format as the former mock-up files)
RESULTS_DIR = Path("docs/results")  # generated reports (metrics, diagnostics, sensitivity)
METRIC_CRS = "EPSG:25832"  # metres, used for every distance
VG250_ZIP = RAW / "vg250.zip"

# ---------------------------------------------------------------------------
# Sample and site table (v1 §2)
# ---------------------------------------------------------------------------
# RERUN: python src/run_pipeline.py --rebuild --from prepare     (~17 min, retrains the model)
MIN_VALID_DAYS = 14  # a station (and a site part) needs at least this many valid days (v1 §2, decided)
DC_KW = 50  # max power >= 50 kW = DC (v1 §2, decided)

# ---------------------------------------------------------------------------
# Hourly profile and virtual sites (optimizer_v1 §4; src/extract_profile.py, one pass over the history data)
# ---------------------------------------------------------------------------
# RERUN: delete both outputs, then python src/extract_profile.py (~25 min, needs data/processed/historie_parquet/),
#        then python src/run_pipeline.py --rebuild --from evaluate   (backtest, calibration, sizing and the page all use them)
PROFILE_OUT = PROCESSED / "auslastung_stundenprofil_bw.json"  # hourly profile per class, weekday and weekend
VIRTUAL_SITES_OUT = PROCESSED / "virtuelle_standorte_bw.parquet"  # large sites: served hours capped at k points
DAY_WEIGHTS = {"weekday": 5 / 7, "weekend": 2 / 7}  # Monday-Friday / Saturday-Sunday; public holidays count as weekdays
CALIBRATION_MIN_POINTS = 6  # a site is "large" for the Erlang calibration with a median of >= 6 live points (decided 10 Dec 2026)
CALIBRATION_K = (2, 4, 6)  # virtual station sizes compared with the Erlang curves
BACKTEST_DRAWS = 100  # random pick orders in the backtest of the pick rule (src/evaluate.py, optimizer_v1 §8); RERUN: --only evaluate
SITE_RADIUS_M = 50  # stations within 50 m form one site, single linkage (v1 §2, decided)
REGISTER_MATCH_M = 50  # register rows within 50 m of a site give its opening date (v1 §2, decided)
OWN_SITE_M = 50  # register points within 50 m count as the site's own points and are left out of competition (v1 §4)

# ---------------------------------------------------------------------------
# Features (v1 §4)
# ---------------------------------------------------------------------------
# RERUN: python src/run_pipeline.py --rebuild --from prepare     (~17 min, retrains the model)
RESIDENTS_M = 1000  # residents, income, home-charging share: 1 km disc (decided)
DESTINATIONS_M = 500  # OSM destinations: 500 m disc (decided)
POI_CATEGORIES = ["supermarket", "retail", "office", "industrial", "hospital", "university"]  # base destination features
ROAD_LENGTH_M = 1000  # major-road length within 1 km (decided)
MAX_DISTANCE_M = 20_000  # distances are capped here (beyond it "far" carries no more information; assumed)
LINE_SAMPLE_M = 25  # lines are sampled every 25 m for distances and lengths (error at most ~12 m; assumed)
COMPETITION_RADII_M = [500, 1000, 5000]  # next door / local / wider market (decided)
SUBSTATION_COUNT_M = 5000  # substations counted within 5 km (grid feature, requested 9 Dec 2026)
HV_LINE_MIN_KV = 110  # "high-voltage line" = power line with max voltage >= 110 kV
# Optional feature groups (added 21 Dec 2026, v1 §4 "to download / re-extract"). Each is used by the model only when
# listed in EXTRA_FEATURE_GROUPS; src/check_new_features.py compares the model with and without each group
# (docs/results/new_features_check.md). Local roads were tested and dropped (no gain, redundant with residents).
# Census: ownership rate left out (rank correlation 0.91 with house_share_1km, decided 21 Dec 2026)
CENSUS_COLUMNS = ["age_mean", "share_65plus", "share_under18", "household_size", "living_space_pp", "rent_sqm"]
EXTRA_POI_CATEGORIES = ["rail_station", "park_ride", "leisure", "tourism", "fuel", "food"]  # in poi_osm_bw, 500 m counts
DISTANCE_POI_CATEGORIES = ["food", "leisure", "tourism", "office", "retail", "supermarket", "industrial", "rail_station"]
# First two switched on 21 Dec 2026 (new_features_check.md), distances 23 Dec 2026 (model_comparison.md)
EXTRA_FEATURE_GROUPS = ["census", "destinations_extra", "destination_distances"]
CANDIDATE_AGE_DAYS = 365  # candidates are scored at a fixed mature age of 1 year (v1 §4, decided)
CELL_PARKING_DEFAULT = "surface"  # site attributes for 500 m cells (explicit defaults, v1 §9)
CELL_FEE_DEFAULT = "no"

# Operator groups (v1 §4, decided): EnBW own group, rest by data rule on feed stations
# RERUN: python src/run_pipeline.py --rebuild --from prepare     (~17 min)
OPERATOR_MIN_STATIONS = 20  # operators with fewer feed stations fall into "other"
OPERATOR_FAST_DC_SHARE = 0.5  # DC share >= 0.5 -> fast-charging network
OPERATOR_CITY_SPREAD_KM = 15  # RMS distance to the operator's centroid < 15 km -> city operator
OPERATOR_REGIONAL_SPREAD_KM = 50  # < 50 km -> regional, else statewide
OPERATOR_GROUPS = ["enbw", "fast_network", "city", "regional", "statewide", "other"]

# ---------------------------------------------------------------------------
# Model and validation (v1 §5, §8; v2 §4, §5)
# ---------------------------------------------------------------------------
# RERUN: python src/run_pipeline.py --rebuild --from analyze     (~16 min)
#        except NEW_SITE_CUT -> --from prepare (the site table stores the sums before / after the cut),
#        and the evaluation block further down.
SEED = 2026
BLOCK_M = 2000  # spatial block size for cross-validation (v1 §8, decided)
N_FOLDS = 5  # outer folds (decided)
N_REPEATS = 5  # repeated block partitions (decided)
INNER_FOLDS = 3  # inner tuning folds, also 2 km blocks (assumed; keeps one training run under ~30 min)
N_TREES = 300  # trees per forest; more trees never hurt, only cost time, so the number is fixed (assumed)
TUNE_CONFIGS = 12  # settings tried per learner and training part: the whole grid, or a random draw from it (more brought no gain)
MODEL_GRIDS = {  # settings per learner: rf = random forest, extra = extra trees, hist = histogram gradient boosting (comparison only)
    "rf": {"max_features": [0.33, 0.6], "min_samples_leaf": [2, 5, 10, 20]},
    "extra": {"max_features": [0.33, 0.6, 1.0], "min_samples_leaf": [2, 5, 10, 20]},
    "hist": {"learning_rate": [0.03, 0.06], "max_iter": [150, 300], "max_leaf_nodes": [8, 16], "min_samples_leaf": [20, 50],
             "l2_regularization": [1, 10], "max_features": [0.3, 0.6]},
}
MODEL_JOBS = max(1, (os.cpu_count() or 2) - 2)  # folds trained at the same time
MONOTONE_COMPETITION = True  # NO EFFECT, documentation only: the constraint is set per variant in VARIANTS (v2 §4, decided 9 Dec 2026)
# Model variants (src/demand_model.py): the mean of the listed parts. The first feeds the app (chosen in
# docs/results/model_comparison.md); the second differs only by the missing competition constraint (competition check,
# reuses the tuned settings of the first); the third is the model used until 23 Dec 2026, kept for comparison.
# All are fitted with sample weights sqrt(valid days), decided 9 Dec 2026.
_EXTRA_TREES = [{"learner": "extra", "per_class": True, "target": "sqrt"}]  # one model per class, square-root scale
VARIANTS = {
    "extra_trees": {"parts": _EXTRA_TREES, "monotone": True},
    "extra_trees_unconstrained": {"parts": _EXTRA_TREES, "monotone": False},
    "random_forest": {"parts": [{"learner": "rf"}], "monotone": True},
}
MAIN_VARIANT = "extra_trees"
# Usage that is not public demand, left out of the training sites. RERUN: python src/run_pipeline.py --rebuild --from prepare
EXCLUDED_OPERATORS = ["deer GmbH"]  # mixed with car sharing: shared cars stay plugged in between trips (deer-mobility.de, 23 Dec 2026)
# Since the change-only feed (14 Aug 2026) an idle station writes no rows and its status ends after 72 hours, so quiet days
# went missing (30 % after two idle days, 1 % before). Such gaps are counted as idle days; a gap must start idle and end with
# the station back in the feed. Effect: mean usage of normal chargers -6 %, ranking almost unchanged.
DELTA_FIRST_DAY = "2026-08-15"  # first full day of the change-only feed
IDLE_GAP_DAYS = 14  # longest gap filled (assumed)
IDLE_GAP_MIN_FEED = 0.8  # days with fewer valid stations than this share of the usual number are outages, never filled (assumed)
STUCK_DAYS = 3  # this many days in a row charging without any new session = status stuck, days not used (assumed)
# Moved from 1 Jul to 5 Oct 2026 with the data up to 20 Dec 2026. The model comparison leaves its test sites out, but earlier
# choices did not (docs/results/model_comparison.md): the test is new in time, not a first look at these sites.
NEW_SITE_CUT = "2026-10-05"  # combined new-site + later-months test (v1 §8)
NEW_SITE_TRAIN_OPENED_BEFORE = "2025-01-01"
NEW_SITE_TEST_OPENED_FROM = "2025-01-01"
# Evaluation (src/evaluate.py). RERUN: python src/run_pipeline.py --only evaluate   (~1 min; reports only, the page is unchanged)
TOP_SHARE = 0.20  # "top" sites for the AUC metric (v1 §8, decided)
TOP_K = [50, 100]  # lift and precision at k per class (assumed)
BOOTSTRAP_DRAWS = 1000  # resamples for the 95 % ranges of the new-site test (src/evaluate.py); RERUN: --only evaluate
KNN_K = 5  # kNN baseline (v1 §8, decided)
HOME_CHARGING_RATE = 0.9  # NO EFFECT here: the supply-gap baseline uses nachfrage_luecke_500m_bw.json, whose rate is set in src/extract.py (v1 §8)

RESULTS_PLOTS = RESULTS_DIR  # NO EFFECT: not read by any script (plots go to RESULTS_DIR)

# Diagnostics (src/validate.py)
# RERUN for the low-confidence rule (DISTANCE_BINS_M, MIN_BIN_SITES, RELIABLE_*):
#        python src/run_pipeline.py --rebuild --from validate    (~3 min; sets the low-confidence distance of the page)
# RERUN for PD_FEATURES, PD_SAMPLE, COMPARE_FEATURES: python src/run_pipeline.py --only validate   (report only)
DISTANCE_BINS_M = [0, 250, 500, 1000, 2000, 3000, 5000, 10000, 1e9]  # error vs distance to the nearest training site
MIN_BIN_SITES = 30  # a distance bin needs at least this many sites per repeat to count as well populated (assumed)
RELIABLE_MAE_FACTOR = 1.25  # a bin is reliable while its error is at most 1.25 x the error below 1 km (assumed)
RELIABLE_SPEARMAN_FACTOR = 0.75  # ... and its rank correlation at least 0.75 x the one below 1 km (decided 9 Dec 2026; added
# 9 Dec 2026: the error hardly grows with distance while the ranking degrades, 0.55 below 250 m -> 0.31 at 5-10 km;
# with 0.5 every populated bin passed. Judgement: the ranking may lose at most a quarter of its quality)
PD_FEATURES = ["points_500m", "points_1km", "points_5km", "kw_1km", "dist_station_m", "dist_dc_station_m"]
PD_SAMPLE = 1000  # sites used for partial dependence curves
COMPARE_FEATURES = ["residents_1km", "income_1km", "ev_share_5km", "house_share_1km", "poi_supermarket_500m",
                    "poi_retail_500m", "poi_office_500m", "dist_major_road_m", "dist_motorway_m", "points_1km",
                    "dist_station_m", "dist_substation_m"]  # feed vs register comparison

# Robustness checks (src/robustness.py), all assumed. Report only, the page is unchanged.
# RERUN: python src/run_pipeline.py --only robustness    (BLOCK_SIZES_M and ROBUSTNESS_REPEATS also need --rebuild)
MORAN_BANDS_M = [0, 1000, 2000, 5000, 10000, 20000]  # distance bands for Moran's I of the residuals
MORAN_PERMUTATIONS = 999
KREIS_MIN_SITES = 15  # a Kreis needs this many sites of a class for its mean residual
KREIS_BIAS_Z = 3  # listed if the mean residual is more than 3 standard errors from 0 (strict: many Kreise are tested)
BLOCK_SIZES_M = [1000, 2000, 5000, 10000]  # must contain BLOCK_M
ROBUSTNESS_REPEATS = 3  # the spread over the repeats is small (about 0.005 in Spearman)

# Low-confidence flag (v1 §7): far from every training site, or key features outside the training range
# RERUN: python src/run_pipeline.py --rebuild --from predict     (~1 min)
LOW_CONFIDENCE_DEFAULT_M = 2000  # fallback only: used when data/processed/model/validation.json (src/validate.py) is missing
FEATURE_RANGE_Q = (0.01, 0.99)  # training range used for the out-of-range check
# Key features for the out-of-range check (assumed: demand drivers and supply, not every count)
RANGE_FEATURES = ["residents_1km", "income_1km", "ev_share_5km", "points_1km", "dist_station_m", "dist_major_road_m"]

# ---------------------------------------------------------------------------
# Sizing: Erlang marginal-pair rule over the lifetime (optimizer_v1 §4, decided 9-10 Dec 2026; replaces v2 §5)
# ---------------------------------------------------------------------------
# RERUN: python src/run_pipeline.py --rebuild --from optimize    (~2 min; the page's defaults and the sensitivity report)
REFERENCE_POINTS = 2  # NO EFFECT: fixed to 2 in app/js/optimizer.js and src/optimize.py (a prediction is occupancy at 2 points, decided)
# A predicted occupancy at 2 points at or above this share is capped there and flagged "near the ceiling": the inversion
# from served to offered demand is ill-conditioned close to full (optimizer_v1 §4, step 4)
SATURATION_SHARE = 0.95
# Demand growth per point over the lifetime (lifetime version, decided 10 Dec 2026). Default: Kreis scenario factors
# for 2030 / 2035 from FUTURE_FACTORS_XLSX (optimizer_v1 §7, used as model input since 20 Dec 2026), interpolated
# linearly from 1.0 in 2026 and held after 2035. Without the workbook: flat GROWTH_PER_YEAR (warning). 5 % per year:
# average occupancy of public points in Germany about 12 % in 2025 and about 13 % in Dec 2026 (BDEW, cited by EnBW).
# A scenario, not a forecast.
GROWTH_ON = True  # the page's "Demand growth" switch starts on (decided 10 Dec 2026)
GROWTH_PER_YEAR = 0.05  # fallback without the workbook, and the page's rate input (decided 10 Dec 2026)
# Supply trend in the Kreis factor (decided 20 Dec 2026): "kreis" = each Kreis grows by its own 2023-25 average of
# points added per year (factor_Y); "state" = Baden-Württemberg average for every Kreis (factor_state_supply_Y)
KREIS_SUPPLY_TREND = "kreis"
SENSITIVITY_GROWTH = [0.05, 0.10]  # flat growth rates in the sensitivity report (growth off and the other supply trend always reported)
MAX_POINTS = {"AC": 8, "DC": 12}  # cap (decided)

# ---------------------------------------------------------------------------
# Build types and costs (cost table `notes and concepts/charging_cost_table.md`, 14 Dec 2026; applied 20 Dec 2026,
# replaces the v2 §9 values of 9 Dec 2026). Money net of VAT.
# Investment = fixed per site + grid contribution per kW x max(0, n x kW per point - free kW) + per point x n
# Per-site cost (grid connection and civil works), decided 20 Dec 2026:
# - AC: €3,000 for a 2-point site (table); larger sites add the Netze BW contribution of €30 per kW above 30 kW
#   (v2 §9 source; a 2-point 11 kW site stays below 30 kW, so it pays nothing extra).
# - DC: €35,000 for a 2-point site (300 kW) and €200,000 for a 10-point hub (1,500 kW), both from the table;
#   in between linear in the connected power: (200,000 - 35,000) / (1,500 - 300) kW = €137.50 per kW above 300 kW.
# RERUN: python src/run_pipeline.py --rebuild --from optimize    (< 1 min; the page's defaults and the sensitivity report)
#        then python src/run_pipeline.py --only evaluate         (the backtest report uses the same costs)
BUILD_TYPES = {
    "AC": {"label": "AC 11 kW", "kw_per_point": 11, "site_eur": 3_000, "grid_eur_per_kw": 30.0, "grid_free_kw": 30,
           "point_eur": 4_000},
    "DC": {"label": "DC 150 kW", "kw_per_point": 150, "site_eur": 35_000, "grid_eur_per_kw": 137.5, "grid_free_kw": 300,
           "point_eur": 60_000},
}
# Running costs without electricity (table). No DC demand charge (decided 20 Dec 2026, follows the table; it was
# €16.52 per kW per year x 150 kW = €2,478 per DC point until then); it stays in the sensitivity check below.
RUNNING_EUR_PER_POINT_YEAR = {"AC": 250, "DC": 600}
LIFETIME_YEARS = {"AC": 10, "DC": 10}  # decided 20 Dec 2026 (cost table range 8-10; was 8 since 9 Dec 2026)
DISCOUNT_RATE = 0.04  # annuity (decided 9 Dec 2026)
DELIVERED_KW = {"AC": 3.0, "DC": 40.0}  # average power while a car is plugged in
PRICE_EUR_PER_KWH = {"AC": 0.454, "DC": 0.622}  # ad-hoc price, net of VAT: mobiflip Nov 2026, 54 / 74 ct gross (upper bound of CPO revenue)
# Energy cost (table, decided 20 Dec 2026; replaces AC 23 ct team setting and DC 27 ct of 9 Dec 2026):
# AC 27 ct Bundesnetzagentur commercial price; DC 19.9 ct = BDEW industry 17.9 ct + 2.0 ct standard electricity tax
ENERGY_EUR_PER_KWH = {"AC": 0.27, "DC": 0.199}
QUOTA_EUR_PER_KWH = {"AC": 0.0, "DC": 0.0}  # greenhouse-gas quota not included (decided); 0.09 in sensitivity
# No subsidy term: federal programmes for public AC points are closed, Charge@BW takes applications only until
# 31 Dec 2026 (cost table, v2 cost table)

# Economic sensitivity (v2 §8): low / high value per uncertain parameter, everything else at default
# Ranges from the cost table (14 Dec 2026), except quota (v2 §9) and the demand charge (former default).
# RERUN: python src/run_pipeline.py --only optimize    (report only, the page is unchanged)
SENSITIVITY = {
    "delivered_kw_AC": (2.9, 5.4),
    "delivered_kw_DC": (15.0, 46.0),
    "energy_AC": (0.20, 0.31),
    "energy_DC": (0.199, 0.27),
    "price_AC": (0.437, 0.454),
    "price_DC": (0.513, 0.622),
    "point_eur_AC": (1_500, 6_500),
    "point_eur_DC": (30_000, 150_000),
    "quota": (0.0, 0.09),
    "dc_demand_charge": (0, round(16.52 * 150)),
}

# ---------------------------------------------------------------------------
# Optimizer (v1 §9, v2 §9)
# ---------------------------------------------------------------------------
# RERUN: python src/run_pipeline.py --rebuild --from optimize    (< 1 min)
SPACING_M = {"AC": 500, "DC": 3000}  # minimum distance between picks of the same class (decided)
SENSITIVITY_SPACING_M = [{"AC": 0, "DC": 0}, {"AC": 250, "DC": 1500}, {"AC": 1000, "DC": 6000}]  # off, half, double (report only)
# Minimum distance of a pick to the nearest EXISTING register station of the same class (requested 9 Dec 2026; values
# decided 9 Dec 2026). Without it most picks sit next to existing stations (AC median 178 m), because residents drive the
# prediction and the competition features lower it only a little. AC 250 m ~ a 3-minute walk: an AC station that
# close serves the same streets. DC 1000 m ~ 1-2 minutes' drive. Candidates closer than this are not eligible.
# 0 switches the rule off. The page lets the user change both values.
EXISTING_SPACING_M = {"AC": 250, "DC": 1000}
BUDGET_PLACEHOLDER_EUR = {"AC": 500_000, "DC": 2_000_000}  # shown as input placeholders only

# AC/DC context rule and candidate filter (v1 §6, §9)
# RERUN: python src/run_pipeline.py --rebuild --from prepare     (~17 min; candidates are built in prepare)
DC_MOTORWAY_M = 300
DC_PRIMARY_M = 25
DC_SUPERMARKET_M = 100
EXCLUDED_ACCESS = {"private", "no", "permit"}  # candidates: public parking only (v1 §9)

# ---------------------------------------------------------------------------
# Scenarios (optimizer_v1 §7): Kreis factors 2030 / 2035, built by src/build_future_factors.py from the StandortTOOL
# dashboard values (data/raw/standorttool_kreise_bw_raw.csv, read by hand on 16 Dec 2026)
# ---------------------------------------------------------------------------
# RERUN: python src/build_future_factors.py    (needs the raw CSV; < 1 min)
#        then python src/run_pipeline.py --rebuild --from optimize    (sizing, picks and the page use the factors)
FUTURE_FACTORS_XLSX = PROCESSED / "future_demand_now_bw.xlsx"
SCENARIO_YEARS = [2030, 2035]
SUPPLY_TREND_YEARS = [2023, 2024, 2025]  # points added in these years -> linear supply growth per year


def annuity_factor(rate=DISCOUNT_RATE, years=LIFETIME_YEARS["AC"]):  # helper for notebooks; the pipeline uses src/optimize.py
    """Share of the investment paid per year (annuity); rate 0 gives straight-line 1 / years."""
    return 1 / years if rate == 0 else rate / (1 - (1 + rate) ** -years)
