# Demand estimation v2: decision record

What changes from v1 (`demand_estimation_v1.md`) after the supervisor's feedback on the interim presentation (25 Nov 2026): the sizing rule (slide 13) was too confusing and not economic. The tool should maximize a CPO's profit: build where demand is high and there are few or no chargers, and aim for busy points rather than spare capacity.

The optimizer concept (profit objective, sizing with the Erlang correction, economics, selection, scenarios) is collected in `optimizer_v1.md`. §5 (sizing), §8 (economic sensitivity) and §9 (profit, cost table, minimum distance to existing stations) here record what the code implements. Where the two differ: the cost table and the existing-station rule here are newer (9 Dec 2026) than `optimizer_v1.md` §5–6; the Erlang marginal-pair sizing in `optimizer_v1.md` §4 is newer than the target-utilization rule here (§5) and replaced it in the code on 10 Dec 2026 (lifetime version with demand growth).

A section marked "stays as in v1" is unchanged; v1 holds its full text. In a changed section, only the changed or new items are listed; everything else in that section stays as in v1.

Status: **built; model chosen, tested once and final since 23 Dec 2026** (entries dated 23 Dec 2026). Results: `docs/results/metrics.md` (final test), `docs/results/model_comparison.md` (choice of the model).

**Legend:** as in v1 (✅ decided, ❓ uncertain, ⬜ unaddressed).

---

## At a glance

As in v1, except:

| Area | v1 | v2 | Status |
|---|---|---|---|
| Objective | Usage maximization (point-hours) | Profit maximization: revenue from predicted usage minus annualized costs | ✅ |
| Sizing | Saturation rule (share of full days vs today's stations) | Target-utilization rule: fewest points (in pairs) that carry the predicted demand at today's 90th-percentile occupancy of the class (AC 30.8%, DC 20.7%); last pair and site kept only if profitable | ✅ |
| Competition features | Unconstrained | May only lower a prediction (monotone constraint) | ✅ |
| Hand-off to optimizer | Point-hours per day; saturation for sizing and as a map layer | Point-hours per day turned into profit per site; saturation as a map layer only | ✅ |
| Ranking within each budget | Predicted point-hours | Annual profit ÷ investment; unprofitable sites never picked | ✅ |
| Energy and returns | Not shown | Shown per site as labelled estimates | ✅ |
| Sample weights | Leaning yes (√valid days) | √valid days in the main model | ✅ |
| Optimizer concept | In v1 | Collected in `optimizer_v1.md`; sizing there replaced by the Erlang marginal-pair rule (decided 9 Dec 2026, implemented 10 Dec 2026) | ✅ |
| Model (23 Dec 2026) | One RandomForest for AC and DC, raw target | Extra trees, separate models for AC and DC, square root of occupancy | ✅ |
| Usage data (23 Dec 2026) | Until Oct 2026, no seasonal correction | Until 20 Dec 2026; corrected for season, missing idle days and stuck stations | ✅ |
| New-site test (23 Dec 2026) | Cut on 1 Jul 2026 | Cut on 5 Oct 2026, run once, with 95 % ranges | ✅ |
| Existing stations in the optimizer | Only through the competition features | Also a minimum distance to existing stations of the same class (AC 250 m, DC 1,000 m) | ✅ |

---

## 1. Problem framing

Stays as in v1, except:

✅ **Primary user is a CPO; the objective is profit, not usage** (changed 8 Dec 2026 after supervisor feedback; v1: usage maximization, "profit becomes usage"). Details: `optimizer_v1.md` §1. For the demand model this changes the competition features (§4) and nothing else: it still predicts usage, which the optimizer turns into profit.

---

## 2. Data and sample

Stays as in v1, except:

✅ **Usage data until 20 Dec 2026** (23 Dec 2026): 5,298 site parts (4,027 AC, 1,271 DC); before: 4,583. deer GmbH is left out, because its data mix public charging with car sharing (`params.EXCLUDED_OPERATORS`).

---

## 3. Target variable

Stays as in v1, except:

✅ **Peak occupancy is still not modelled.** Sizing uses the predicted mean through the Erlang model with an hourly profile (`optimizer_v1.md` §4, in the code since 10 Dec 2026; the target-utilization rule of §5 is retired); saturation is only the "overused stations" map layer (`optimizer_v1.md` §2).

✅ **Usage corrected before averaging** (23 Dec 2026, `src/prepare.py`):
- *Season:* each day is divided by the usage level of that day, estimated by comparing every station with itself. *Why:* stations were observed in different months, so their means are not directly comparable. *Effect:* the usage level fits a later period better (earlier usage as a share of Oct–Dec usage: AC 0.80 → 0.88, DC 0.73 → 0.76). The ranking does not improve: the order of the sites is almost the same (rank correlation 0.997 AC, 0.990 DC), and so is the model's score. Kept for a fair usage level, not for accuracy.
- *Idle days:* since 14 Aug 2026 the feed only reports changes, so quiet days went missing. Gaps of up to 14 days that start idle count as idle. *Effect:* mean usage AC −6.4 %, DC −3.9 %, ranking almost unchanged.
- *Stuck stations:* three or more days in a row charging without a new session are left out.

✅ **The energy conversion feeds revenue** (`optimizer_v1.md` §5). Energy stays out of the target.

---

## 4. Features

Stays as in v1, except:

✅ **Competition features may only lower a prediction** (monotone constraint, `monotonic_cst` in `RandomForestRegressor`). New in v2; decided 9 Dec 2026. The comparison with the unconstrained model is still run and reported (§8).
- *Why:* the profit plan should favour spots with high demand and few chargers. In today's data, nearby supply goes with *higher* occupancy, because operators built where demand was. Station-level Spearman between occupancy and register charge points within 1 km (own site excluded) is +0.17 for both AC and DC. AC median occupancy: 7.8% with no other points within 1 km vs 13.6% in the top fifth (median 128 points); DC: 7.3% vs 11.3%. An unconstrained RF would likely learn "more chargers nearby, more usage" and push picks toward existing clusters, the opposite of the goal.
- *What decides it:* the competition check in §8.
- *Limits:* the busy-area signal must then come from the other features, so rank metrics may drop; report the difference. Supply stays endogenous, so the constrained effect is still not causal.

✅ **Feature groups added** (23 Dec 2026): census (average age, shares under 18 and 65+, household size, living space, rent), six more kinds of destinations, and the distance to eight kinds of destinations. 58 features in total. The distances improve the ranking of DC sites (+0.023 as a new site, better in 5 of 5 repeats) and make almost no difference for AC (+0.001).

---

## 5. Models and sizing

Stays as in v1 (point count not a feature), except the model, the sizing rule and one correction.

✅ **Model: extra trees, separate for AC and DC, trained on the square root of occupancy** (23 Dec 2026; replaces the pooled RandomForest on raw occupancy). Settings are tuned by block cross-validation; the final model uses all sites.
- *Why extra trees:* about 45 variants were compared, among them gradient boosting (XGBoost, LightGBM, CatBoost), a superlearner and a pre-trained neural network. Rule: the simplest model wins unless a combination is clearly better at ranking new sites in both classes. None was (extra trees with CatBoost: +0.002 AC, +0.003 DC).
- *Why separate models:* AC and DC usage follows different patterns. Check with fixed settings: ranking of new DC sites +0.031 against one shared model, AC unchanged (+0.002).
- *Why the square root:* a few very busy sites would otherwise dominate the training. Same check: overall ranking +0.012 AC, +0.008 DC; as a new site +0.004 and +0.006; the error is about the same. A small gain. Predictions are squared back and scaled to the observed mean.
- *Limits:* the combinations have a slightly lower error and rank DC sites of the same operator better. The other variants were screened on the data before the idle-day correction. Very busy sites are still predicted too low.

✅ **Sizing: target-utilization rule** (changed 8 Dec 2026 after supervisor feedback; replaces v1's saturation rule). **Superseded by the Erlang marginal-pair rule in `optimizer_v1.md` §4 (decided 9 Dec 2026, in the code since 10 Dec 2026); kept here as the record of the earlier rule. The Comfortable / Standard / Lean levels are removed from the code and the page.**
1. The prediction for a candidate is read as occupancy at the reference size of 2 points (as in v1).
2. Site demand D = occupancy × 2 × 24 point-hours per day (as in v1).
3. Points n = 2 × ceil(D ÷ (2 × 24 × u_target)): the fewest points, in steps of 2 as in v1, that carry D at the target utilization.
4. **Target utilization u_target** = the 90th percentile of today's mean occupancy per point of the same class: AC 30.8% (7.4 h per point per day), DC 20.7% (5.0 h). It is a user setting: Comfortable / Standard / Lean = 75th / 90th / 95th percentile, i.e. AC 19.7 / 30.8 / 39.5%, DC 14.9 / 20.7 / 25.3%. Standard is the default (decided 9 Dec 2026). (Station level, stations with ≥ 14 valid days; recompute on the site table.)
5. Cap at a maximum (as in v1, e.g. 8 AC / 12 DC). The user can override the result.
6. Profit check (needs the cost table, §9): drop the last pair if the hours it adds don't pay for its cost; recommend the site only if its annual profit is > 0.
- *Example:* an AC site with 10 h per day: 2 × ceil(10 ÷ 14.8) = 2 points, each busy 5 h per day (20.8%). v1's rule gave 4 points. At 20 h per day: 4 points.
- *Why:* with demand fixed, points beyond what the demand needs add cost but no revenue, so the profit-maximal size is the smallest that carries the demand at a high but achievable utilization. Today's 90th percentile shows that this utilization is reached in practice. Easy to explain: "Standard is 2 points; bigger only where 2 points would be busier than today's top 10% of stations." No full-day definition, no lookup table, and the size itself needs no cost data.
- *Consequence:* more than 2 points only where the predicted occupancy at 2 points exceeds u_target: at most about 10% of sites even with perfect predictions, fewer in practice because RF predictions are pulled toward the mean. (v1's rule averaged 2.54 AC / 2.94 DC points on today's stations.)
- *Planning assumption:* a point serves at most u_target × 24 h per day; demand above that is treated as lost (drivers find the site full). It is a planning target, not a physical limit (5.4% of AC station-days are above 50%).
- *Limits:*
  - Demand is assumed not to grow with more points (M7a in `demand_limitations_v1.md` still applies).
  - A site sized to the target turns away some drivers at peaks; the lost sessions aren't observed.
  - "Occupancy at 2 points" is an approximation: AC per-point occupancy falls from 11.9% at 2 points to 7.1% at more than 8 points; DC rises from 9.0% to 10.1% (station-level medians).
  - RF predictions pulled toward the mean undersize the busiest sites.
  - The percentile is judgement; all three settings go into the economic sensitivity check (§8).
- *Dropped from v1:* the full-day definition, the lookup table, the full-day targets (AC ≈ 31%, DC ≈ 5% of days) and the 90% vs 100% sensitivity check. The queueing (Erlang) model was postponed here; `optimizer_v1.md` §4 adopts it (9 Dec 2026).
- *Effort:* about half a day, no new dependency.

✅ **Sample weights √(valid days) in the main model** (decided 9 Dec 2026; v1 §10 "leaning yes"). Main variant at the time `monotone_weighted` (since 23 Dec 2026 `extra_trees`, same weights); the comparison variants differ from it in one setting each (`unconstrained_weighted`: no monotone constraint; `monotone`: no weights), so each comparison isolates one choice (§8).
- *Why:* a site's mean occupancy is measured more reliably the more valid days it has (14 days vs 250 days). The square root lets long-observed sites count more without letting them dominate.
- *Limits:* the weights change Spearman and area under curve by about 0.01 or less (largest: new-site test, DC Spearman +0.011), so the choice matters little for the ranking. Metrics stay unweighted (each site counts once); the inner tuning fits with weights and scores without.

✅ **Correction: scikit-learn version.** v1 says local is 1.5.1; the installed version is 1.9.0, and `requirements.txt` doesn't pin it. Pin `scikit-learn==1.9.0`: the §4 monotone constraint together with NaN features was tested on it.

---

## 6. AC/DC recommendation

Moved to `optimizer_v1.md` §3.

---

## 7. Bias, censoring, endogeneity

Stays as in v1, except:

✅ **Low-confidence distance: error and ranking must both hold** (decided 9 Dec 2026; refines v1 §7). A distance bin counts as reliable while its mean absolute error is at most 1.25 × and its Spearman rank correlation at least 0.75 × the values below 1 km; the default distance is the largest such well-populated bin (`src/validate.py`, `params.RELIABLE_*`).
- *Why:* the error alone barely grows with distance (it gave 10 km), while the ranking, which the optimizer relies on, degrades from 0.55 below 250 m to 0.31 at 5–10 km. With the rank condition the default is 3 km.
- *Since the retraining (23 Dec 2026) the same rule gives 10 km:* the ranking of the new model stays at 0.45 at 5–10 km, 83 % of its value below 1 km. Flagged candidates: 10.0 % (before 15.9 %), almost all because a key feature lies outside the training range; 0.1 % because of the distance. With the operator unknown, as in the app, the ranking keeps 82 % at 5–10 km.
- *Limits:* both factors are judgement. The 5–10 km bin holds only about 140 sites; for AC alone with the operator unknown it keeps 73 %, just under the limit. Beyond 10 km there are no data to judge.

✅ **Peak-related censoring is no longer handled through sizing in the code** (v1: "Peak-related censoring is handled through sizing (§5)"). The implemented sizing uses mean occupancy only, so busy sites come out slightly undersized (§5 limits). The Erlang sizing adds drivers turned away at full sites back through its inversion (`optimizer_v1.md` §4; implemented 10 Dec 2026). Censoring of the mean target stays documented; no Tobit model.

---

## 8. Validation

✅ **New-site test: cut on 5 Oct 2026, run once on 23 Dec 2026** (v1: 1 Jul 2026). Train: 3,182 site parts opened before 2025, usage before the cut. Test: 696 site parts opened from 2025 (353 AC, 343 DC), usage after the cut. Rank correlation with 95 % range:

| | AC | DC |
|---|---|---|
| Model, operator known | 0.455 (0.352 to 0.539) | 0.566 (0.485 to 0.638) |
| Model as in the app, operator unknown | 0.425 (0.323 to 0.512) | 0.266 (0.160 to 0.368) |
| Model used before (random forest), operator known | 0.433 (0.323 to 0.520) | 0.422 (0.318 to 0.514) |
| Nearest neighbours | 0.205 (0.087 to 0.311) | 0.146 (0.031 to 0.254) |

- *Reading:* clearly better than nearest neighbours in both classes and than the earlier model for DC; for AC the lead over the earlier model is within the uncertainty.
- *Limits:* some of these sites had been scored in earlier tests, so the test is new in time, not a first look. The model is not changed after this test.

Otherwise stays as in v1, plus two checks (the full optimizer validation plan: `optimizer_v1.md` §8):

✅ **Competition check (§4):** partial dependence of the competition features on the first model; constrained vs unconstrained model in the same block CV (metrics per AC and DC); distance of the optimizer's picks to the nearest existing station. Decided 9 Dec 2026.

✅ **Economic sensitivity:** rerun the optimizer with low and high values of the most uncertain cost-table entries (delivered AC power, greenhouse-gas quota, energy cost, price per kWh, cost per point, DC demand charge) and with the three target settings (§5). Report the top-k overlap of the picks, how many sites flip to unprofitable, and the mean site size. Decided 9 Dec 2026.

---

## 9. Hand-off to the optimizer

The concept is in `optimizer_v1.md` (§1–2, §5–7). This section records what the code implements; its cost table (9 Dec 2026) replaces the 8 Dec table in `optimizer_v1.md` §5.

Stays as in v1 (precomputed predictions in point-hours per day, 500 m cells as a map layer only, separate AC and DC € budgets, spacing rule, future scenarios), except:

✅ **Profit per candidate** (new in v2). Computed when the optimizer runs, because the cost and price values are user settings; predictions stay precomputed.
- Served point-hours per day: H(n) = min(D, n × 24 × u_target) (§5).
- Margin per point-hour: m = delivered kW × (price + greenhouse-gas quota revenue − energy cost per kWh). Delivered kW = average charging power while a car is plugged in, per class. The quota term is 0 until decided (cost table).
- Annual revenue = m × H(n) × 365.
- Investment I = fixed per-site cost + grid contribution per kW × max(0, n × kW per point − free kW) + per-point cost × n, with the values of the candidate's build type (cost table). Changed 8 Dec 2026 (was: per-site cost + per-point cost × n): the grid operator charges the connection per kW, so its cost grows with the size of the site.
- Build type: every AC candidate is built as AC 11 kW and every DC candidate as DC 150 kW; the model predicts their usage with that power class. DC 50 kW and DC 350 kW are later user options.
- Annual cost = I × r ÷ (1 − (1 + r)^−L) + annual running costs (r = discount rate, L = lifetime; r = 0 gives I ÷ L).
- Annual profit = annual revenue − annual cost.
- *Why:* it turns predicted usage into the quantity a CPO decides on, with every assumption in one table.
- *Limits:* rests on assumed values, not observed revenue. Most sensitive: delivered AC power, because AC cars stay plugged in after they are full, so plugged-in hours overstate the energy sold.

✅ **Optimizer objective (per power class): maximize the total annual profit of the picked candidates**, subject to (1) their investment staying within the class's € budget and (2) no two picks of the same class lying closer than the class's minimum spacing distance (changed 8 Dec 2026; v1: maximize total predicted point-hours).
- *Greedy rule:* rank candidates by annual profit ÷ investment; go down the list, skip spots too close to an earlier pick, stop when the budget is used. Candidates with profit ≤ 0 are never picked.
- *Why:* profit per euro is the standard greedy rule for a budget (knapsack) problem, and it removes v1's limit that one expensive large site could use budget that two cheaper sites would use better.
- *Limits:* greedy is still an approximation, and the spacing rule is still a hard cutoff (decay rule stays high priority, §12).

✅ **Minimum distance to existing stations of the same class** (rule and values decided 9 Dec 2026). Candidates closer than AC 250 m / DC 1,000 m to an existing register station of their class (AC < 50 kW, DC ≥ 50 kW) are not eligible; they are removed before the optimizer runs. The user can change both values (0 = off). `params.EXISTING_SPACING_M`.
- *Why:* without it most picks sit next to existing stations (AC median 178 m, 98% within 500 m), because residents drive the prediction and the monotone competition features lower it only a little. A new site there would mostly share the existing station's customers. AC 250 m ≈ a 3-minute walk; DC 1,000 m ≈ 1–2 minutes' drive.
- *Limits:* a hard cutoff, the values are judgement, and the register misses stations just outside Baden-Württemberg. Expanding an existing site is out of scope (a candidate on a parking lot that already has a station of its class is excluded). The economic sensitivity check (§8) reports the rule switched off and set to the spacing between picks (500 / 3,000 m).

✅ **Saturation is a map layer only** ("overused stations"); it is no longer used for sizing (v1: used for sizing and as a map layer). Still not an optimizer input.

✅ **Energy and returns are shown per site** (reverses the 23 Nov 2026 decision "not shown in v1"): energy per day, investment, annual revenue, annual profit and payback in years, each labelled as an estimate from the cost table.
- *Why:* the profit objective is built on them; hiding them would make the ranking unexplainable.
- *Limits:* as for profit per candidate above.

✅ **One optimizer mode first: profit maximization** (v1: usage maximization). Accessibility and hybrid (λ slider) modes stay later.

### Cost and revenue assumptions

> **Replaced on 20 Dec 2026** by `charging_cost_table.md` (recalculated 14 Dec 2026); how it maps to `src/params.py` is in `optimizer_v1.md` §5. The table below and the 9 Dec decisions on AC energy 23 ct, DC energy 27 ct and the DC demand charge are kept for the record only.

Researched 8 Dec 2026, rechecked the same day with 2026 price sheets and prices. Default first, range in brackets. All money values net of VAT. **Sourced** = taken from the source; **derived** = computed from sourced values; **assumed** = our choice. Sources are listed below the table.

**Build types (investment).** One row per type the optimizer may build. Investment of a 2-point site with the defaults: **AC 11 kW €11,100**, **DC 150 kW €173,301**.

| Build type | Power per point | Grid connection level | Grid contribution (BKZ) | Fixed per-site cost (€) | Per-point cost, hardware and installation (€) | Source | Status |
|---|---|---|---|---|---|---|---|
| **AC 11 kW** (AC default) | 11 kW | low-voltage network | €30 per kW above 30 kW [2]; 2 points: €0, 8 points: €1,740 | 1,500 (1,000–2,000) | 4,800 (3,200–6,400) | Site: Netze BW connection works €600 plus €20 per metre on the property [1]; Agora [4]: €1,000 for a 2-point 11 kW site; Deloitte [5]: about €2,000. Point: jump.ac [3], Oct 2026 shop prices and an installer budget guide: €3,200–6,400 per AC point (2 × 22 kW column €5,300–7,450, installation €1,100–3,200 per point); Agora [4]: €4,000 | site derived; point sourced (midpoint) |
| **DC 150 kW** (DC default) | 150 kW | at a grid transformer (transformer to low voltage) | €167.67 per kW from the first kW [2]; 2 points: €50,301 | 3,000 | 60,000 (50,000–105,000) | Site: connection works as for AC with about 100 m of cable [1]; civil works are in the installation per point. Point: Agora [4] €60,000 per 150 kW point; 2026 check [3]: hardware €30,000–40,000 per 150 kW charger plus installation €21,000–64,000 per DC point | site derived (assumes a grid transformer nearby; the case without one is ignored, decided 9 Dec 2026); point sourced |
| DC 50 kW (later option) | 50 kW | low-voltage network ❓ | €30 per kW above 30 kW [2]; 2 points: €2,100 | 3,000 | 30,000 | Agora [4] €30,000 per 50 kW point; hardware alone €14,600–30,000 [3] | ❓ whether Netze BW supplies 100 kW from the low-voltage network |
| DC 350 kW (later option) | 350 kW | medium voltage with own transformer | €172.74 per kW [2]; 2 points: €120,918 | not sourced (own transformer) | 150,000 | Agora [4] €150,000 per 350 kW point | ❓ transformer cost missing |

**Operating and revenue values** (DC column = DC 150 kW):

| Parameter | AC | DC | Unit | Source | Status |
|---|---|---|---|---|---|
| Annual running costs | 250 | 3,078 | € per point per year | NPM (2020), cited in Agora [4] (≤ 22 kW / 50–350 kW): AC 250, DC 600. DC adds the demand charge (decided 9 Dec 2026): Netze BW 2026, registering load metering, fewer than 2,500 full-load hours, at the transformer level: €16.52 per kW per year [16] × 150 kW = €2,478. Hecht et al. [6] use €76–136, which they call optimistic. Software alone about €120 per point per year [3] | AC sourced; DC derived |
| Lifetime | 8 (8–10) | 8 (8–10) | years | Hecht et al. [6], Table 1; meters must be recalibrated every 8 years [3] | sourced; 10 assumed |
| Discount rate (real) | 4% (4–8%) | 4% (4–8%) | per year | Hecht et al. [6], Table 1 ("quite optimistic"); annuity with this rate (decided 9 Dec 2026) | sourced; 8% assumed |
| Delivered power while a car is plugged in | 3 (2.9–5.4) | 40 (15–46) | kW | Hecht et al. [6], German data 2019–21: median AC event at 11 kW transfers 11.75 kWh in 4 h (2.9 kW); at 22 kW fewer than half of events reach 10.7 kWh in 2 h (≤ 5.4 kW); above 200 kW median 46 kWh after 1 h; realized energy 30–60% of rated power (50 kW × 30% = 15 kW) | AC sourced; DC assumed within the sourced range |
| Price per kWh (ad hoc) | 43.9 (gross 52.3) | 59.2 (gross 70.5; HPC 62.9, gross 74.8) | ct/kWh | ACE / Hocsy, ad-hoc kWh tariffs, July 2026 [7]; mobiflip, Nov 2026, typical without contract: AC 54, DC 74 ct gross [8]; Lichtblick 2026 average incl. contracts: AC 52, DC 61 ct gross [9]. Net = gross ÷ 1.19 | sourced (via search results); upper bound for the CPO's revenue, see notes |
| Energy cost per kWh (procurement, grid fees, levies, electricity tax) | 23.0 (20–30) | 27.0 (19.9–27.0) | ct/kWh | Bundesnetzagentur monitoring report 2026 [10]: commercial customers 26.99 ct/kWh on 1 Apr 2026 (50 MWh per year, low voltage); a 2-point site sells about 15–100 MWh per year, closer to this class than to industry. DC low end: BDEW [11] 17.9 ct/kWh for industry (160,000–20 million kWh per year, medium voltage, *reduced* electricity tax) plus 2.0 ct because a CPO pays the standard tax [12]. AC 23 ct set by the team (decided 9 Dec 2026; first 20 ct), below the sourced 26.99 ct | decided (9 Dec 2026); AC is a team setting below the sourced value |
| Subsidies | 0 | 0 | € | Charge@BW [13]: 40%, at most €2,500 per public point; applications only until 31 Dec 2026, so none for sites built from 2027 | sourced (none from 2027) |
| Greenhouse-gas quota (THG-Quote) revenue | 0 (0–9.0) | 0 (0–9.0) | ct/kWh sold | emobility.energy [14]: fixed offer of 9.0 ct/kWh for 2027 for public points; from 2026 only electricity measured in line with calibration law counts [15]. Hecht et al. [6] leave it out | not included (decided 9 Dec 2026); 9.0 only in the sensitivity check |

**Notes**
- **Grid contribution:** Netze BW 2026 [2] charges per kW of connected power: €30 in the low-voltage network above 30 kW, €167.67 at the transformer to low voltage, €172.74 in medium voltage. DC 150 kW assumes a grid transformer near the site; where there is none, the site needs its own medium-voltage connection and transformer (cost not sourced; Agora's €100,000 per-site value for a 10-point hub [4] includes one). Two points sharing one power unit would lower the contribution per point; not used.
- **Demand charge in running costs** (decided 9 Dec 2026): with registering load metering and fewer than 2,500 full-load hours, Netze BW charges €16.52 per kW per year at the transformer level [16], €2,478 per 150 kW DC point per year, added to the DC running costs. AC points (11 kW, no load metering) have no demand charge.
- **Price is an upper bound:** the ad-hoc price is the most a CPO gets per kWh. Sessions paid with a mobility-provider contract earn the CPO a negotiated roaming fee instead (amount not found). A court ruling in Oct 2026 shows the gap: EWE Go charged 79 ct ad hoc and 52 ct to its own contract customers (gross) [17].
- **Projection vs today:** Agora's values are an expected 2030 build-out in 2021 prices; the 2026 component prices [3] put the DC default in the lower half of today's range.

**Check with the defaults** (derived, 2-point site, decided values of 9 Dec 2026): break-even occupancy per point is
- **AC: 20% (4.7 h per day)** at 23 ct energy cost, just below today's AC 75th percentile (19.8%); with 20 ct it would be 17% (4.1 h), with the sourced 27 ct 24% (5.8 h).
- **DC: 14% (3.4 h per day)**, just below today's DC 75th percentile (14.9%); the demand charge raises it from 12%.
- *Consequence:* both classes pass the profit check only at sites predicted to be busier than today's typical station. The AC result hinges on the energy cost (23 ct, sourced 27 ct) and the delivered power (5.4 kW: 9.5%), so both lead the economic sensitivity check (§8). This matches Hecht et al. [6]: most charging points in Germany don't cover their costs, slow AC points least of all.

**Sources**
1. Netze BW connection works (€600 plus €20 per metre), as quoted in [3]; Netze BW's own connection price sheet was not opened.
2. Netze BW: *Preisübersicht Baukostenzuschuss Strom*, valid from 1 Jan 2026. https://assets.cdn.netze-bw.de/xytfb1vrn7of/3WkwLb2wCAE2YcQuG0YU4m/cff72cf6af73c9b225d0268390f45ebf/preisuebersicht-baukostenzuschuss-bkz-strom.pdf
3. jump.ac: *Was kostet Ladeinfrastruktur für Unternehmen? (2026)*, prices retrieved 31 Oct 2026 (seller of charging software; shop prices, Virta and an installer budget guide). https://jump.ac/de/blog/ladeinfrastruktur-unternehmen-kosten
4. Agora Verkehrswende (2022): *Abschätzung der Kosten je Leistungsklasse der Ladepunkte beim erwarteten Ausbaustand 2030*, Tabelle 1, Stand 02/2022, values in 2021 prices (Consentec/Neon; NPM 2020). https://agora-verkehrswende.de/fileadmin/Projekte/2022/Ladeinfrastruktur/Tab_1/74_Ladeinfrastruktur_Tab-1.pdf
5. Deloitte: *Ladeinfrastruktur als Geschäftsmodell* (undated; read via search result only). https://www.deloitte.com/content/dam/Deloitte/de/Documents/energy-resources/Deloitte-Ladeinfrastruktur-als-Geschaeftsmodell.pdf
6. Hecht, C., Figgener, J., Sauer, D. U. (2022): Analysis of electric vehicle charging station usage and profitability in Germany based on empirical data. *iScience* 25(12), 105634. https://doi.org/10.1016/j.isci.2022.105634 (read from the arXiv version, https://arxiv.org/abs/2206.09582)
7. ACE: *Ladepreise* (data by Hocsy.eu). https://www.ace.de/elektromobilitaet/laden-wallbox/ladepreise/
8. mobiflip: *Neuer Ladepreis-Index deckt große Unterschiede beim Schnellladen auf* (Nov 2026). https://www.mobiflip.de/?p=494156
9. Lichtblick Ladesäulencheck 2026, via elektroauto-news.net. https://www.elektroauto-news.net/news/ladesaeulencheck-2026-ladestrom-preise-lichtblick
10. Bundesnetzagentur: press release *Monitoringbericht 2026* (25 Nov 2026). https://www.bundesnetzagentur.de/SharedDocs/Pressemitteilungen/DE/2026/20261125_Monitoringbericht.html (that the commercial price excludes VAT is taken from the report's usual definition; verify in the report)
11. BDEW: *Strompreisanalyse Oktober 2026*. https://www.bdew.de/media/documents/BDEW_Strompreisanalyse_102026_1.pdf
12. Vattenfall: *Industriestrompreis 2026*. https://www.vattenfall.de/geschaeftskunden/ves/magazin/energie/industriestrompreis
13. L-Bank: *Ladeinfrastruktur für Elektrofahrzeuge (Charge@BW)*. https://www.l-bank.de/produkte/finanzhilfen/ladeinfrastruktur-fur-elektrofahrzeuge-charge-at-bw.html (status read via search results; the sources disagree on whether the programme paused in 2026)
14. emobility.energy: *THG-Prämie Ladepunkte: Vergütung pro kWh im Überblick* (18 Nov 2026; quota trader). https://www.emobility.energy/thg/thg-praemie-ladepunkte-verguetung-pro-kwh-im-ueberblick
15. Geld für eAuto: *Neue Regeln für die THG-Quote an öffentlichen Ladepunkten ab 2026* (quota trader). https://geld-fuer-eauto.de/thg-quote-ladepunkte-2026
16. Netze BW: *Endgültige Netzentgelte 2026 Strom*, Preisblatt 1, Stand 12 Dec 2025. https://assets.ctfassets.net/xytfb1vrn7of/7eQvxehZzn3ECbR9rALmyD/ecc795b9dcd666ce1f53d9d04362a321/netzentgelte-strom-netze-bw-gmbh-2026.pdf
17. electrive: *Landmark ruling: EWE Go must offer DCS same prices as end customers* (7 Oct 2026). https://www.electrive.com/2026/10/07/landmark-ruling-ewe-go-must-offer-dcs-same-prices-as-end-customers/

---

## 10. Still uncertain ❓

The v1 rows stay. New rows:

| Item | Current leaning / default | What decides it |
|---|---|---|
| Cost and revenue values (§9) | Table rechecked 8 Dec 2026; decided 9 Dec 2026: annuity at 4%, no greenhouse-gas quota, DC energy 27 ct, DC demand charge in running costs, no case for DC sites without a nearby grid transformer. Weakest: delivered power, CPO revenue for contract sessions; DC 50 kW and 350 kW build types incomplete (connection level, transformer cost) | CPO roaming fees; economic sensitivity (§8) |

Decided on 9 Dec 2026 and moved out of this table: monotone competition features (§4), target utilization default Standard = 90th percentile (§5), annualization by annuity with r = 4% (§9), AC energy cost 23 ct (§9), sample weights √valid days (§5), low-confidence rank condition (§7), minimum distance to existing stations AC 250 m / DC 1,000 m (§9).

---

## 11. Not yet addressed ⬜

Stays as in v1.

---

## 12. Postponed

Stays as in v1. Optimizer items: `optimizer_v1.md` §11. Done since then: separate AC and DC models, comparison with other learners and a superlearner, target transformation, daily normalization, bootstrap ranges, scoring the test at the fixed candidate age.

New ideas (23 Dec 2026):
- **Operator type as an input in the app:** the user picks it, and the prediction uses it instead of the average over all types. Tackles the largest weakness: the operator is the most important input, but unknown for a new site.
- **Range instead of one number per site** in the app, from the errors of similar sites in the cross-validation.
- **Check the recommendations later:** compare new stations that open in 2027 with what the model predicted for their location.

---

## 13. Cut from v1 (time)

Stays as in v1.
