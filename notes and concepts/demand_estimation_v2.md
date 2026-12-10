# Demand estimation v2: decision record

What changes from v1 (`demand_estimation_v1.md`) after the supervisor's feedback on the interim presentation (25 Nov 2026): the sizing rule (slide 13) was too confusing and not economic. The tool should maximize a CPO's profit: build where demand is high and there are few or no chargers, and aim for busy points rather than spare capacity.

This record covers the demand model only. The optimizer (profit objective, sizing with the Erlang correction, economics and cost table, selection, scenarios) is in `optimizer_v1.md`.

A section marked "stays as in v1" is unchanged; v1 holds its full text. In a changed section, only the changed or new items are listed; everything else in that section stays as in v1.

Status: **design, no code yet.** Nothing here is final until it moves into `docs/analysis_plan.md`.

**Legend:** as in v1 (✅ decided, ❓ uncertain, ⬜ unaddressed).

---

## At a glance

As in v1, except:

| Area | v1 | v2 | Status |
|---|---|---|---|
| Competition features | Unconstrained | May only lower a prediction (monotone constraint) | ❓ |
| Optimizer, sizing, economics | In v1 and v2 | Moved to `optimizer_v1.md` | ✅ |

---

## 1. Problem framing

Stays as in v1, except:

✅ **Primary user is a CPO; the objective is profit, not usage** (changed 8 Dec 2026 after supervisor feedback; v1: usage maximization, "profit becomes usage"). Details: `optimizer_v1.md` §1. For the demand model this changes the competition features (§4) and nothing else: it still predicts usage, which the optimizer turns into profit.

---

## 2. Data and sample

Stays as in v1.

---

## 3. Target variable

Stays as in v1, except:

✅ **Peak occupancy is still not modelled.** Sizing uses the predicted mean and an hourly profile (Erlang model, `optimizer_v1.md` §4); saturation is only the "overused stations" map layer (`optimizer_v1.md` §2).

✅ **The energy conversion feeds revenue** (`optimizer_v1.md` §5). Energy stays out of the target.

---

## 4. Features

Stays as in v1, except:

❓ **Competition features may only lower a prediction** (monotone constraint, `monotonic_cst` in `RandomForestRegressor`). New in v2.
- *Why:* the profit plan should favour spots with high demand and few chargers. In today's data, nearby supply goes with *higher* occupancy, because operators built where demand was. Station-level Spearman between occupancy and register charge points within 1 km (own site excluded) is +0.17 for both AC and DC. AC median occupancy: 7.8% with no other points within 1 km vs 13.6% in the top fifth (median 128 points); DC: 7.3% vs 11.3%. An unconstrained RF would likely learn "more chargers nearby, more usage" and push picks toward existing clusters, the opposite of the goal.
- *What decides it:* the competition check in §8.
- *Limits:* the busy-area signal must then come from the other features, so rank metrics may drop; report the difference. Supply stays endogenous, so the constrained effect is still not causal.

---

## 5. Models

Stays as in v1 (RandomForest regressor, pooled AC/DC model, raw target, point count not a feature), except one correction. Sizing: `optimizer_v1.md` §4.

✅ **Correction: scikit-learn version.** v1 says local is 1.5.1; the installed version is 1.9.0, and `requirements.txt` doesn't pin it. Pin `scikit-learn==1.9.0`: the §4 monotone constraint together with NaN features was tested on it.

---

## 6. AC/DC recommendation

Moved to `optimizer_v1.md` §3.

---

## 7. Bias, censoring, endogeneity

Stays as in v1, except:

✅ **Drivers turned away at full sites are added back in sizing** (Erlang inversion, `optimizer_v1.md` §4). Censoring of the mean target stays documented; no Tobit model.

---

## 8. Validation

Stays as in v1, plus one check (optimizer validation and economic sensitivity: `optimizer_v1.md` §8):

❓ **Competition check (§4):** partial dependence of the competition features on the first model; constrained vs unconstrained model in the same block CV (metrics per AC and DC); distance of the optimizer's picks to the nearest existing station. Default, veto welcome.

---

## 9. Hand-off to the optimizer

Stays as in v1 (§9: predicted occupancy at 2 points, precomputed for candidates and cells). Everything downstream is in `optimizer_v1.md`.

---

## 10. Still uncertain ❓

The v1 rows stay. New rows:

| Item | Current leaning / default | What decides it |
|---|---|---|
| Competition features monotone (§4) | Yes: they may only lower a prediction | Competition check (§8) |

---

## 11. Not yet addressed ⬜

Stays as in v1.

---

## 12. Postponed

Stays as in v1. Optimizer items: `optimizer_v1.md` §11.

---

## 13. Cut from v1 (time)

Stays as in v1.
