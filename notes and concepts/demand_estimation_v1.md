# Demand estimation v1: decision record

What the first version of the demand model will be, where we are still unsure, and what hasn't been decided yet. It summarizes the discussion in `Analysis Q&A.md` (rounds 1–6) and the decision rounds that followed (22–23 Nov 2026). The Q&A file has the full reasoning and the numbers behind each choice.

Status: **design, no code yet.** Nothing here is final until it moves into `docs/analysis_plan.md`.

The optimizer (AC/DC rule, sizing, economics, selection, scenarios) is in `optimizer_v1.md`.

**Legend**
- ✅ **Decided:** agreed in the discussion.
- ❓ **Uncertain:** a leaning or default exists, but it needs a check or a veto.
- ⬜ **Unaddressed:** not discussed yet.

Each decision has a short *why* and, where relevant, *limits*.

---

## At a glance

| Area | v1 choice | Status |
|---|---|---|
| Question | Expected usage of a new charging site, given today's supply | ✅ |
| Training unit | Charging site: stations merged within 50 m (~4,500 sites) | ✅ |
| Target | Mean occupancy per point (site average), raw share; shown to users as hours per point per day | ✅ |
| Algorithm | RandomForest regressor on raw occupancy (feeds optimizer) | ✅ |
| AC vs DC | One pooled model with power class as a feature | ✅ |
| Features | Demographics, income, EV share, destinations (POIs), site type, roads (distances), competition, operator (6 groups), station age, power class | ✅ groups / ❓ exact list |
| Bias handling | Operator as control; no reweighting; "Low confidence" warning | ✅ |
| Validation | 2 km spatial block CV + baselines; combined new-site + later-months test; metrics per AC and DC | ✅ |
| Hand-off to optimizer | Precomputed predictions (occupancy at 2 points) for candidates and cells | ✅ |
| Optimizer, AC/DC rule, sizing, economics | See `optimizer_v1.md` | — |

---

## 1. Problem framing

✅ **Estimand: expected usage of a new site if built the way stations are built today**, not latent "true" demand.
- *Why:* our data can answer this conditional question within its range. It is also the question a CPO asks.
- *Limits:* no causal claims about supply effects, and weak predictions in remote, unserved areas.

✅ **Data-driven model (Weekx approach), not a simulation like StandortTOOL.**
- *Why:* it is empirical and can be validated on held-out stations. Simulation needs behaviour assumptions that can't be validated.
- *Limits:* only demand where stations exist is observed. No StandortTOOL comparison in v1 (cut for time).

✅ **StandortTOOL's two demand types (en-route vs opportunity) are implicit in estimation and explicit in optimization.**
- *Why:* we have no trip simulation, so features plus AC/DC type capture both patterns. The optimizer handles them through separate AC and DC budgets and a larger spacing distance for DC (`optimizer_v1.md` §1).

✅ **Primary user is a CPO (usage maximization). Municipalities are secondary.**
- *Why:* this is the presentation framing. Profit becomes usage, which becomes demand, because there's no revenue data.
- *Limits:* "profit" is really usage. Accessibility needs a separate optimizer mode (later).

✅ **The CPO sets separate AC and DC budgets (€)** (`optimizer_v1.md` §1). For the demand model this means AC and DC are never ranked against each other, so occupancy needn't be comparable between classes (§3).

---

## 2. Data and sample

✅ **Usage source: MobiData BW feed, time-weighted daily occupancy** (`auslastung_taeglich_bw.parquet`).
- *Why:* it is the only usage data available, and the time weighting handles the switch to change-only deltas on 14 Aug 2026.
- *Limits:* the feed covers part of the stations (47% of register rows have a feed station within 50 m), favouring large networks and DC. The data window is 28 Jan – 4 Oct 2026.

✅ **Stations kept: coordinates known, ≥ 14 valid days (≥ 18 h of live status per day).**
- *Why:* fewer days give an unreliable average.
- *Result:* 5,069 stations (3,909 AC, 1,160 DC).

✅ **Unit of analysis: site = stations within a 50 m radius (single linkage). About 4,500 sites.**
- *Why:* a site is what a driver sees as one option. Moving between 30 and 70 m changes the count by only 4%. 50 m is already used for matching in the app. A radius rather than a rectangle, because it joins point stations; rectangles would depend on an arbitrary orientation.
- *Limits:* chaining is rare, with at most 7 over-wide sites.

✅ **Duplicate coordinates are merged into one site.**
- *Why:* 1,568 station pairs share exact coordinates, because some feeds list each charge point separately (e.g. 90 at one car park in Konstanz). Without merging they would inflate the sample and leak between train and test.

✅ **Mixed sites (64 with AC and DC) are split into an AC part and a DC part.** The two parts share a location and therefore a CV fold.
- *Why:* AC and DC usage are different products.

✅ **AC/DC threshold: max power ≥ 50 kW = DC.**
- *Why:* this is the standard split and the one used in the sensitivity check.
- *Limits:* it lumps 50 kW and HPC together. Finer classes are postponed (§12).

✅ **Opening date of a site = earliest register `Inbetriebnahmedatum` within 50 m.**
- *Why:* extensions of an existing site are not new sites (14% of matched stations have rows from several years).
- *Limits:* 12% of dates fall on the 1st of a month (rounded), and batch registrations exist (e.g. Bosch, 372 rows on two dates). Recent months are incomplete because of reporting lag. Dates are taken as they are.

✅ **Row = site, aggregated over all valid days, not station-days.**
- *Why:* features are static, and daily rows would multiply the sample without independent information.

---

## 3. Target variable

✅ **Target: mean occupancy per point** = Σ charging point-hours ÷ Σ capacity point-hours over the site's valid days.
- *Why:* best measured and well defined. Mild censoring (5.4% of AC days have mean > 50%), consistent with the home-charging calibration.
- *Interpretation:* the expected share of time an average charging point at the site is in use, averaged over the valid days of the data window (so at 2026 fleet levels). Example: 0.15 means each point is busy about 3.6 h per day. Site usage = occupancy × points × 24 h.
- *Limits:* it mixes dwell time with throughput (overnight AC looks busy), and it isn't comparable between AC and DC. It is close to Weekx's weakest metric (duration), so expect modest performance.

✅ **Train on the share (0–1); show users hours per point per day** (share × 24, e.g. 0.15 → 3.6 h).
- *Why:* multiplying the target by a constant changes nothing for RF (same splits, scaled leaf values), so the share keeps code and metrics simple. Hours per day is easier to grasp for non-technical users.

✅ **Raw scale, no log or logit transform of the target.**
- *Why:* the optimizer needs magnitudes, and back-transformed log or logit predictions are biased low (Jensen's inequality; [arXiv 2208.12264](https://arxiv.org/pdf/2208.12264), [arXiv 2003.07445](https://arxiv.org/pdf/2003.07445)). Quick check (stations, 10 rough features, RF, 2 km block CV, 3 repeats): ranking almost equal (AC Spearman raw 0.340, log1p 0.348, logit 0.366; DC 0.341 / 0.342 / 0.333; lift@20% within noise), but logit underpredicts mean occupancy by ~27% and log1p by ~4%, while raw is unbiased.
- *Limits:* high-occupancy sites dominate the squared-error splits. Re-test log1p and logit with the final features (§12).

✅ **Only the mean is modelled. No separate peak-occupancy model.**
- *Why:* peak occupancy is heavily censored and depends on point count. Censoring is corrected in sizing (Erlang inversion, `optimizer_v1.md` §4); saturation is shown as the "overused stations" map layer (`optimizer_v1.md` §2).

✅ **Energy (kWh) is not a target.** It is a documented conversion after prediction: occupancy × points × assumed kW per class; it feeds revenue (`optimizer_v1.md` §5).
- *Why:* it isn't observed, and as a target the model would mostly learn installed power (spurious accuracy).

✅ **Session starts are not used.**
- *Why:* a lower bound that depends on the polling interval (10 → 20 min on 14 Aug).

✅ **No window normalization in v1 (cut for time).** Site occupancy is the plain mean over its valid days.
- *Limits:* stations enter the feed in different months (most in Apr–Jun), so seasonal and network-wide shifts slightly bias site means. Documented as a limitation; daily normalization postponed (§12).

---

## 4. Features

✅ **Feature groups for v1, with buffers:**

| Group | Content | Buffer / form | Buffer reasoning | Source | Status of data |
|---|---|---|---|---|---|
| Residents and demographics | population, average age, ownership rate, household size, share 65+ / under 18, living space per person, apartment share (home-charging gap) | 1 km | Walk home after overnight charging; 1–1.5 km fitted best | Zensus 2022 | have; census attributes added 21 Dec 2026 without ownership rate (redundant with the home-charging share) |
| Income | median wage at residence | 1 km | Same catchment as residents | BA | have |
| EV share | share of cars with electric drive | 5 km | Source resolution; smaller adds nothing | KBA | have |
| Destinations (POIs) | supermarket, retail, office, industrial, hospital, university, leisure, tourism, rail station, P+R | 500 m | Walking distance charger → destination | OSM | have; leisure, tourism, rail, P+R, fuel, food added 21 Dec 2026 (deduplicated) |
| Site type | parking type, fee, access, P+R | at the site | Property of the site itself | OSM / MobiData parking layer (same for sites and candidates) | partly have |
| Roads | distance to motorway junction / services; distance to nearest major road; major-road length within 1 km | distances, 1 km | Traffic is a line; short detour from the road | OSM | have major roads; local roads tested 21 Dec 2026 and dropped (no gain) |
| Competition | charge points and kW (site's own points excluded), nearest station and nearest DC | 0.5 / 1 / 5 km | Next door / local / wider market | register | have |
| Operator | 6 groups (see below) | categorical | Not spatial | register / feed | have |
| Station age | days since opening at the middle of the observation window | numeric | Not spatial | register | have |
| Power class | AC or DC (≥ 50 kW); for candidates set by the AC/DC rule | categorical | Not spatial | register / feed | have |

- *Why the buffers:*
  - **500 m:** walking distance to a destination.
  - **1 km:** walk home after overnight charging (1–1.5 km fitted best in the home-charging check).
  - **5 km for EV share:** the source resolution, so smaller buffers return the same value.
  - **Roads as distances:** through traffic follows a line, not an area.
- *Limits:*
  - The EV share carries no information below 5 km.
  - No traffic volumes (DTV interpolation cut for time); road class and distances stand in for through traffic.
  - Income is the wage of full-time employees, not household income.
  - **Price, the strongest missing driver, isn't available.**

✅ **No log (or other monotone) transforms of features.**
- *Why:* tree splits depend only on the order of values, and a monotone transform keeps the order, so RF builds the same trees ([R-help explanation](https://stat.ethz.ch/pipermail/r-help/2011-December/297634.html); [Galili 2016](https://arxiv.org/pdf/1611.04561)).
- *Limits:* Galili reports that a quantile transform can slightly improve interpolation between training values. Ignored in v1.

✅ **Power class (AC/DC) is a feature.**
- *Why:* the model is pooled, so power class is how it separates AC from DC usage patterns. Candidates get it from the AC/DC rule (`optimizer_v1.md` §3).

✅ **Competition goes in as features (estimation) *and* is handled in the optimizer (spacing rule, `optimizer_v1.md` §6).**
- *Why:* features give the marginal value of one new station. The optimizer must not double-count demand shared between nearby picks.
- *Limits:* supply is endogenous, so its effects aren't causal and extreme counterfactuals are unreliable.

✅ **Operator is a control feature. When scoring a candidate, predictions are averaged over a reference operator mix (marginalized).** Option: fix it to the user's own operator.
- *Why:* operator carries price, access and reliability. Without it, the model credits those effects to location.
- *Limits:* operator can act as a regional proxy, which spatial CV must reveal.

✅ **Operator groups: 6.** EnBW as its own group; the rest assigned by a data rule, not by name (operators with ≥ 20 feed stations; the rest = other): DC share ≥ 0.5 → fast-charging network; else spread of stations (RMS distance to centroid) < 15 km → city operator; < 50 km → regional; ≥ 50 km → statewide. Reference mix for marginalizing = training share (feed). One-hot encoded.
- *Why:* clustering the 44 larger operators on DC share, spread, cities per station and resident density (target excluded) shows no strong natural groups (silhouette 0.33–0.42); the stable splits are DC networks vs city vs wider AC operators. A rule is reproducible and assigns new operators automatically. EnBW is the one named exception: 17% of feed stations, its own data feed, statewide (414 cities), so it is no city label. Individual city utilities would act as city labels that 2 km block CV cannot detect.
- *Limits:* thresholds (0.5 / 15 / 50 km) are judgement; price differences inside a group fall into the location effect. The feed mix over-represents big networks, so candidates are scored a bit as if a big network built them (register mix: §12).

✅ **Station age is a feature. Candidates are scored at a fixed mature age (e.g. 1 year).**
- *Why:* new stations fill gradually, and age separates ramp-up from location quality.

✅ **Daily-profile features (night share, weekend ratio) are not used as model features.**
- *Why:* they are computed from the site's own occupancy (target leakage) and don't exist for candidates. They are used only for interpretation.

✅ **Feature priority:** Zensus extras → competition → site type and road context → transit / P+R. Commuters and tourism come later.
- *Why:* ordered by value per effort. Commuter and tourism data have no bulk download.

---

## 5. Models

✅ **One RandomForest regressor on raw occupancy (feeds the optimizer). No separate top-20% classifier.**
- *Why:* the optimizer needs magnitudes (additive weights, sizing), which a class probability can't give. Sorting the regressor's predictions already gives a top-20% list, so its top-20% AUC is the link to Weekx without a second model. Weekx's case against continuous models rests mostly on small samples; we have about 10× more stations.

✅ **Algorithm: RandomForest only in v1.** Small grid (`max_features`, `min_samples_leaf`, number of trees); inner tuning folds also 2 km blocks (`groups`); scikit-learn version pinned (NaN handling in RF depends on the version; local is 1.5.1).
- *Why:* likely as accurate as gradient boosting on our noisy target, fewer hyperparameters, works with defaults, easier to explain, matches Weekx.
- *Limits:* HistGradientBoosting comparison postponed (§12).

✅ **No formal learning-to-rank.**
- *Why:* a regressor judged by rank metrics does the same job and also gives magnitudes.

✅ **AC and DC: one pooled model with power class as a feature.** Separate models are postponed (§12).
- *Why:* pooling shares strength across the groups, which matters for the sparse DC sites. Trees learn the type interactions themselves (AC and DC have different drivers: residents |ρ| < 0.08 for DC). One model is less work and makes it easy to score both types (vary the power input).
- *Limits:* DC is sparse (about 1,100 sites, fewer in CV folds), so expect shallow trees and noisy estimates.

✅ **Number of points is not learned; a site's own point count is not a feature.**
- *Why:* operators choose point counts where they expect demand (endogenous), so the count would mostly tell the model what the operator expected. Size is an optimizer output (`optimizer_v1.md` §4).

---

## 6. AC/DC recommendation

Moved to `optimizer_v1.md` §3.

---

## 7. Bias, censoring, endogeneity

✅ **The approach is not invalidated. Claims are restricted to ranking within the data's range.**
- *Why:* we predict a conditional quantity (usage if built like today's stations). Candidates are close to training stations: half within 511 m (all candidates; the picks may lie further out, §12).
- *Limits:* weak in remote areas, no causal reading of supply effects, long-term ranking of sites.

✅ **No inverse-probability weights in the main model.** A weighted run is only a sensitivity check (§12).
- *Why:* the feed's selection runs mainly through operator, which is a feature and is marginalized. The DC over-representation is handled by the power-class feature and per-group metrics. Location differences are small (SMD +0.19 for residents). Weights would cost precision (effective sample 64%).
- *Limits:* differences in unobserved factors such as price remain uncorrected.

✅ **"Low confidence" warning for the user (technically an out-of-range flag).** Shown on a candidate when it is far from every existing station or some of its key features lie outside the training range (1st–99th percentile). User text: *"Few charging stations like this one exist nearby, so this estimate is less reliable."* No prediction intervals.
- *Method:* model error from block CV is plotted against distance to the nearest training site (site count per distance bin reported). The distance threshold is the largest well-populated bin where predictions are still reliable. The user can change the distance under Advanced (23 Nov 2026); the plot sets the default (mock-up: 2 km).
- *Why:* it makes the selection bias visible to the user.

✅ **Censoring is documented for the mean target. No Tobit model.**
- *Why:* censoring is mild for the mean, and tree models don't need a parametric fix. Drivers turned away at full sites are added back in sizing (Erlang inversion, `optimizer_v1.md` §4).

---

## 8. Validation

✅ **Core validation = spatial block CV + baselines. The combined new-site test is the only second test.** Leave-one-Kreis-out is postponed (§12).
- *Why:* the combined test is closest to the real use and needs only a split definition; the Kreis test adds little beyond block CV and the error-vs-distance plot.

✅ **Spatial block CV: 2 km grid squares, 5 folds, random block assignment, nested tuning, 5 repeated partitions.**
- *Why:* block size is matched to how far real prediction sites are from training stations. With 0.5–1 km blocks the test distances match all candidates (median 511 m). Recommended sites lie further out, so we use 2 km. Grids also give balanced folds of 900–1,100 stations.
- *Limits:* the 2 km choice is partly judgement (§10).

✅ **Combined new-site + later-months test, cut on 1 Jul 2026.** Train: sites opened before 2025, with ≥ 14 valid days before the cut (2,677 stations, 525 DC). Test: sites opened 2025–26, with ≥ 14 valid days after the cut (658, 312 DC). Tuning by block CV inside the training part; the test set is scored once.
- *Why:* it tests new places and new time at once, which is closest to the real use.
- *Limits:* the test sites have short histories and are still filling up; the test isn't random (new stations come from larger networks and more of them are HPC); it only tests months, not years; it checks agreement with operators' choices, not true demand.

✅ **Final model:** tuned by block CV and refit on all sites and all days. Only this model feeds the app; the fits inside the two experiments exist only to produce scores.

✅ **Metrics, reported separately for AC and DC** (pooled figure only as a footnote), one compact table per experiment (model × group × metric):
- Spearman rank correlation;
- top-20% AUC of the regressor's predictions, with the cutoff set within each group (top 20% of AC sites, top 20% of DC sites) from the test sites' own observed occupancy, so exactly 20% count as "top" even when the test period or site age lowers usage (new-site test: summer, young sites);
- lift and precision at k: realized occupancy of the model's top-k picks;
- decile plot (predicted vs actual); no further calibration study.
- *Why per group:* AC has higher occupancy than DC at equally good locations (DC is 23% of stations but 11% of the pooled top 20%). A pooled cutoff would partly measure "is AC", and pooled scores would hide a weak DC model.
- *Limits:* DC estimates are noisier (~1,100 sites; ~310 in the new-site test). The 20% follows Weekx (Straka et al. used 25%).

✅ **Baselines** (same folds and metrics as the model):
- **Random.**
- **Supply-gap score** (EV index ÷ charge points, site's own points excluded as for candidates): "demand is where chargers are missing". Its 0.9 rate was calibrated on all stations, test sites included, which slightly favours the baseline.
- **kNN spatial mean:** mean occupancy of the 5 nearest training sites of the same power class (`KNeighborsRegressor`, k = 5): "demand is where nearby stations are already busy".
- *Why both:* they are the two simple rival explanations of demand. If ML doesn't beat them, we report it; not beating kNN means the features add nothing beyond copying the neighbours. kNN is also the only meaningful baseline for DC, where the supply-gap score is close to random (|ρ| < 0.08).
- *Limits:* kNN is only a yardstick at existing stations, not usable for candidates far from any station.

✅ **Diagnostics:** feed vs register comparison, plus error vs distance. Both are automated in `src/validate.py`.

---

## 9. Hand-off to the optimizer

✅ **Output = predicted mean occupancy per point at the reference size of 2 points** (median of sites opened 2025–26, AC and DC, after the 50 m merge), at candidate sites and 500 m cells. It is served demand; everything after it (AC/DC rule, sizing with the Erlang correction, economics, selection, scenarios) is in `optimizer_v1.md`.

✅ **Predictions are precomputed in the pipeline** for all public parking candidates (~117k) and 500 m cells (~49k), saved to `data/processed/`; the app only reads them. One shared feature function for training sites, candidates and cells. Cells get explicit defaults for site attributes; operator is marginalized; road distances via geopandas (EPSG:25832).
- *Why:* one place for the logic and a fast app. File size is small: ~166k rows × a few prediction columns is roughly 10–20 MB (estimate), less than the combined parking layer already served (93 MB). Features go to Parquet, not to the app.

✅ **The 500 m cell predictions are a map layer**, labelled as expected usage of a typical station there, not as demand, and are not an optimizer input.

---

## 10. Still uncertain ❓

| Item | Current leaning / default | What decides it |
|---|---|---|
| Block size final | 2 km | Distance matching on sites and on the optimizer's picks |
| Ramp-up handling | Station age feature; test sites ≥ 60 days old | Sensitivity with / without filter (568 test sites if filtered) |
| Batch-registered / company / dealer sites | Flag, run with and without | Check whether they are public |
| 923 feed stations with no register match | Keep in CV, exclude from the new-site test | How many have early first-seen dates |
| Sample weights by valid days (√days) | ✅ Yes, decided 9 Dec 2026 (v2 §5) | CV comparison |
| Zensus file resolution | 100 m hoped | Inspect after download |
| Discounter tagging in OSM | `shop=supermarket` + brand | Inspect extract |
| Feature list and preprocessing | Frozen v1 list from data on disk (including re-extracts from the local OSM file, §4) plus the Zensus downloads; one disc buffer per group as in §4; no correlation pruning; NaN only for "not published", 0 for "none present"; one shared feature function for sites, candidates and cells; unit test for train / score consistency (default, veto welcome) | Veto, or problems in the consistency test |

---

## 11. Not yet addressed ⬜

- **Residual spatial autocorrelation check** (Moran's I, from the original project outline; kept, cheap).
- **Retraining cadence and automation** (`run_pipeline.py`): when, on which window, how results are versioned.

---

## 12. Postponed (current list; `Analysis Q&A.md` → Future additions is an older version)

- **Model:** separate AC and DC models (vs pooled); HistGradientBoosting comparison against RF; superlerner (inform yourself first)?; log1p and logit target test with the final features; finer power classes (AC / 50–149 kW / HPC); panel model (site × day); register-based operator mix for marginalizing (operator groups of BW stations opened 2025–26 in the register, which matches "built the way stations are built today"; needs a register ↔ feed operator name-mapping table, e.g. "Albwerk Elektro- und Kommunikationstechnik GmbH" vs "Albwerk"; register-only operators fall into "other", the group the model knows worst; report top-k overlap between feed mix and register mix).
- **Target:** daily window normalization: divide each station-day's occupancy by that day's mean over all stations of the same class (AC / DC), then average per site (about 1 h). Removes seasonal and network-wide shifts, so stations seen only in summer or only in spring become comparable; it also evens out holidays, weather and outage days, and makes the later-months test less dependent on the season it falls in.
- **Validation and bias:** paired block-bootstrap confidence intervals for model minus each baseline (resample 2 km blocks, about 2 h); robustness test scoring test sites at the fixed candidate age of 1 year instead of their real age (the main tests use real age; fixed age matches how candidates are scored in the app); leave-one-Kreis-out stress test; weighted (inverse-probability) sensitivity run; Heckman-type correction; external validation data (Weekx-style user requests); cannibalization event study.
- **Interpretation and scaling:** SHAP / feature-importance interpretation; usage archetypes.
- **Features and targets:** saturation as its own target with hourly data; commuter and tourism features.
- **Optimizer, AC/DC, sizing, scenarios:** see `optimizer_v1.md` §11.
- **Outreach**

## 13. Cut from v1 (time)

Removed to fit the 8 weeks to submission; not planned unless time is left: forward test on Nov–Jan; StandortTOOL comparison; traffic-count (DTV) interpolation. Simplified: 5 repeated partitions instead of 50; calibration only as a decile plot.
