# Demand estimation v2: decision record

What changes from v1 (`demand_estimation_v1.md`) after the supervisor's feedback on the interim presentation (25 Nov 2026): the sizing rule (slide 13) was too confusing and not economic. The tool should maximize a CPO's profit: build where demand is high and there are few or no chargers, and aim for busy points rather than spare capacity.

A section marked "stays as in v1" is unchanged; v1 holds its full text. In a changed section, only the changed or new items are listed; everything else in that section stays as in v1.

Status: **design, no code yet.** Nothing here is final until it moves into `docs/analysis_plan.md`.

**Legend:** as in v1 (✅ decided, ❓ uncertain, ⬜ unaddressed).

---

## At a glance

As in v1, except:

| Area | v1 | v2 | Status |
|---|---|---|---|
| Objective | Usage maximization (point-hours) | Profit maximization: revenue from predicted usage minus annualized costs | ✅ |
| Sizing | Saturation rule (share of full days vs today's stations) | Target-utilization rule: fewest points (in pairs) that carry the predicted demand at today's 90th-percentile occupancy of the class (AC 30.8%, DC 20.7%); last pair and site kept only if profitable | ✅ rule / ❓ default |
| Competition features | Unconstrained | May only lower a prediction (monotone constraint) | ❓ |
| Hand-off to optimizer | Point-hours per day; saturation for sizing and as a map layer | Point-hours per day turned into profit per site; saturation as a map layer only | ✅ |
| Ranking within each budget | Predicted point-hours | Annual profit ÷ investment; unprofitable sites never picked | ✅ |
| Energy and returns | Not shown | Shown per site as labelled estimates | ✅ |

---

## 1. Problem framing

Stays as in v1, except:

✅ **Primary user is a CPO; the objective is profit, not usage** (changed 8 Dec 2026 after supervisor feedback; v1: usage maximization, "profit becomes usage").
- Profit per site = annual revenue (predicted usage × delivered power × margin per kWh) − annualized investment and running costs (§9).
- *Why:* a CPO earns from busy points. Picking by usage alone ignores what a site costs, and v1's sizing set a service level (spare capacity), not an economic target.
- *Limits:* there is still no revenue data. The model predicts usage; revenue and costs come from assumed values (cost table, §9). Municipalities (secondary user) still need the accessibility mode (later).

---

## 2. Data and sample

Stays as in v1.

---

## 3. Target variable

Stays as in v1, except:

✅ **Peak occupancy no longer enters sizing** (v1: "its information enters through sizing (§5) and the 'overused stations' map layer"). Sizing uses mean occupancy only (§5); peak and saturation information appear only in the "overused stations" map layer (§9).

✅ **The energy conversion now feeds revenue.** Energy stays out of the target. The documented conversion (point-hours × assumed delivered kW per class) is the basis of the revenue estimate (§9).

---

## 4. Features

Stays as in v1, except:

❓ **Competition features may only lower a prediction** (monotone constraint, `monotonic_cst` in `RandomForestRegressor`). New in v2.
- *Why:* the profit plan should favour spots with high demand and few chargers. In today's data, nearby supply goes with *higher* occupancy, because operators built where demand was. Station-level Spearman between occupancy and register charge points within 1 km (own site excluded) is +0.17 for both AC and DC. AC median occupancy: 7.8% with no other points within 1 km vs 13.6% in the top fifth (median 128 points); DC: 7.3% vs 11.3%. An unconstrained RF would likely learn "more chargers nearby, more usage" and push picks toward existing clusters, the opposite of the goal.
- *What decides it:* the competition check in §8.
- *Limits:* the busy-area signal must then come from the other features, so rank metrics may drop; report the difference. Supply stays endogenous, so the constrained effect is still not causal.

---

## 5. Models and sizing

Stays as in v1 (RandomForest regressor, pooled AC/DC model, raw target, point count not a feature), except the sizing rule and one correction.

✅ **Sizing: target-utilization rule** (changed 8 Dec 2026 after supervisor feedback; replaces v1's saturation rule).
1. The prediction for a candidate is read as occupancy at the reference size of 2 points (as in v1).
2. Site demand D = occupancy × 2 × 24 point-hours per day (as in v1).
3. Points n = 2 × ceil(D ÷ (2 × 24 × u_target)): the fewest points, in steps of 2 as in v1, that carry D at the target utilization.
4. **Target utilization u_target** = the 90th percentile of today's mean occupancy per point of the same class: AC 30.8% (7.4 h per point per day), DC 20.7% (5.0 h). It is a user setting: Comfortable / Standard / Lean = 75th / 90th / 95th percentile, i.e. AC 19.7 / 30.8 / 39.5%, DC 14.9 / 20.7 / 25.3%. Standard is the default. (Station level, stations with ≥ 14 valid days; recompute on the site table.)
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
- *Dropped from v1:* the full-day definition, the lookup table, the full-day targets (AC ≈ 31%, DC ≈ 5% of days) and the 90% vs 100% sensitivity check. The queueing (Erlang) model stays postponed (§12).
- *Effort:* about half a day, no new dependency.

✅ **Correction: scikit-learn version.** v1 says local is 1.5.1; the installed version is 1.9.0, and `requirements.txt` doesn't pin it. Pin `scikit-learn==1.9.0`: the §4 monotone constraint together with NaN features was tested on it.

---

## 6. AC/DC recommendation (v1 rule)

Stays as in v1.

---

## 7. Bias, censoring, endogeneity

Stays as in v1, except:

✅ **Peak-related censoring is no longer handled through sizing** (v1: "Peak-related censoring is handled through sizing (§5)"). v2 sizing uses mean occupancy only, so busy sites come out slightly undersized (§5 limits). Censoring of the mean target stays documented; no Tobit model.

---

## 8. Validation

Stays as in v1, plus two checks:

❓ **Competition check (§4):** partial dependence of the competition features on the first model; constrained vs unconstrained model in the same block CV (metrics per AC and DC); distance of the optimizer's picks to the nearest existing station. Default, veto welcome.

❓ **Economic sensitivity:** rerun the optimizer with low and high values of the most uncertain cost-table entries (delivered AC power, price per kWh, cost per point) and with the three target settings (§5). Report the top-k overlap of the picks, how many sites flip to unprofitable, and the mean site size. Default, veto welcome.

---

## 9. Hand-off to the optimizer

Stays as in v1 (precomputed predictions in point-hours per day, 500 m cells as a map layer only, separate AC and DC € budgets, spacing rule, future scenarios), except:

✅ **Profit per candidate** (new in v2). Computed when the optimizer runs, because the cost and price values are user settings; predictions stay precomputed.
- Served point-hours per day: H(n) = min(D, n × 24 × u_target) (§5).
- Margin per point-hour: m = delivered kW × (price − energy cost per kWh). Delivered kW = average charging power while a car is plugged in, per class.
- Annual revenue = m × H(n) × 365.
- Investment I = per-site cost + per-point cost × n.
- Annual cost = I × r ÷ (1 − (1 + r)^−L) + annual running costs (r = discount rate, L = lifetime; r = 0 gives I ÷ L).
- Annual profit = annual revenue − annual cost.
- *Why:* it turns predicted usage into the quantity a CPO decides on, with every assumption in one table.
- *Limits:* rests on assumed values, not observed revenue. Most sensitive: delivered AC power, because AC cars stay plugged in after they are full, so plugged-in hours overstate the energy sold.

✅ **Optimizer objective (per power class): maximize the total annual profit of the picked candidates**, subject to (1) their investment staying within the class's € budget and (2) no two picks of the same class lying closer than the class's minimum spacing distance (changed 8 Dec 2026; v1: maximize total predicted point-hours).
- *Greedy rule:* rank candidates by annual profit ÷ investment; go down the list, skip spots too close to an earlier pick, stop when the budget is used. Candidates with profit ≤ 0 are never picked.
- *Why:* profit per euro is the standard greedy rule for a budget (knapsack) problem, and it removes v1's limit that one expensive large site could use budget that two cheaper sites would use better.
- *Limits:* greedy is still an approximation, and the spacing rule is still a hard cutoff (decay rule stays high priority, §12).

✅ **Saturation is a map layer only** ("overused stations"); it is no longer used for sizing (v1: used for sizing and as a map layer). Still not an optimizer input.

✅ **Energy and returns are shown per site** (reverses the 23 Nov 2026 decision "not shown in v1"): energy per day, investment, annual revenue, annual profit and payback in years, each labelled as an estimate from the cost table.
- *Why:* the profit objective is built on them; hiding them would make the ranking unexplainable.
- *Limits:* as for profit per candidate above.

✅ **One optimizer mode first: profit maximization** (v1: usage maximization). Accessibility and hybrid (λ slider) modes stay later.

### Cost and revenue assumptions

> **Placeholder: cost table to be added.** Values, units and source per AC and DC, each marked sourced or assumed. It must cover every value used above: per-site cost, per-point cost, annual running costs, lifetime, discount rate, delivered kW while plugged in, price per kWh, energy cost per kWh.

---

## 10. Still uncertain ❓

The v1 rows stay. New rows:

| Item | Current leaning / default | What decides it |
|---|---|---|
| Competition features monotone (§4) | Yes: they may only lower a prediction | Competition check (§8) |
| Target utilization default (§5) | Standard = 90th percentile of today's occupancy per class | Economic sensitivity (§8); team and supervisor view |
| Cost and revenue values (§9) | Placeholder | Cost table with sources |
| Annualization (§9) | Annuity with a discount rate (r = 0 allowed) | Cost table; supervisor view |

---

## 11. Not yet addressed ⬜

Stays as in v1.

---

## 12. Postponed

Stays as in v1, plus:

- **One shared € budget for AC and DC.** Profit puts both classes on one scale, but the AC vs DC choice would then hinge on the assumed margins and costs rather than on the model.

---

## 13. Cut from v1 (time)

Stays as in v1.
