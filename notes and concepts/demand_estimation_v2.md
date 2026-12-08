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

Researched 8 Dec 2026. Default first, range in brackets. All money values net of VAT. **Sourced** = taken from the source; **derived** = computed from sourced values; **assumed** = our choice. Sources are listed below the table.

| Parameter | AC | DC | Unit | Source | Status |
|---|---|---|---|---|---|
| Per-site cost (grid connection, civil works) | 1,500 (1,000–2,000) | 100,000 (100,000–200,000) | € per site | AC: Agora [1]: €1,000 grid connection for a 2-point 11 kW site; Deloitte [2]: about €2,000. DC: Agora [1]: €100,000 for a 10 × 50 kW site, €200,000 for 10 × 150 kW (building cost contribution, connection line, MV/LV transformer); medium-voltage connection incl. contribution €150,000–200,000 [3] | AC assumed (between sources); DC sourced for hubs, ❓ for 2-point sites (likely cheaper, see notes) |
| Per-point cost (hardware and installation) | 5,750 (4,000–5,750) | 60,000 (30,000–150,000) | € per point | AC: Stadtwerke Baden-Baden guide [4]: 2 × 22 kW column hardware from €8,000 plus installation from €3,500, i.e. at least €5,750 per point; Agora [1]: €4,000 per 11 kW point. DC: Agora [1]: €30,000 (50 kW), €60,000 (150 kW), €150,000 (350 kW) per point incl. power unit and installation | sourced (AC: lower bound, undated; DC: 2030 projection in 2021 prices) |
| Annual running costs | 250 | 600 | € per point per year | NPM (2020), cited in Agora [1] (≤ 22 kW / 50–350 kW). Hecht et al. [5] use €76–136, which they call optimistic | sourced |
| Lifetime | 8 (8–10) | 8 (8–10) | years | Hecht et al. [5], Table 1 | sourced; 10 assumed |
| Discount rate (real) | 4% (4–8%) | 4% (4–8%) | per year | Hecht et al. [5], Table 1 ("quite optimistic") | sourced; 8% assumed |
| Delivered power while a car is plugged in | 3 (2.9–5.4) | 40 (15–46) | kW | Hecht et al. [5], German data 2019–21: median AC event at 11 kW transfers 11.75 kWh in 4 h (2.9 kW); at 22 kW fewer than half of events reach 10.7 kWh in 2 h (≤ 5.4 kW); above 200 kW median 46 kWh after 1 h; realized energy 30–60% of rated power (50 kW × 30% = 15 kW) | AC sourced; DC assumed within the sourced range |
| Price per kWh (ad hoc) | 43.9 (gross 52.3) | 59.2 (gross 70.5; HPC 62.9, gross 74.8) | ct/kWh | ACE / Hocsy, ad-hoc kWh tariffs, July 2026 [6]; mobiflip, Nov 2026, typical without contract: AC 54, DC 74 ct gross [7]; Lichtblick 2026 average incl. contracts: AC 52, DC 61 ct gross [8]. Net = gross ÷ 1.19 | sourced (via search results; the ACE page shows current values only in a map); upper bound for the CPO's revenue, see notes |
| Energy cost per kWh (procurement, grid fees, levies, electricity tax) | 30 (20–36) | 19.9 (19.9–30) | ct/kWh | DC: BDEW [9]: 17.9 ct/kWh in 2026 for small and mid-sized industry (160,000–20 million kWh per year, medium-voltage supply, with the *reduced* electricity tax), plus 2.0 ct because a CPO pays the standard tax (2.05 instead of 0.05 ct/kWh [10]). AC: small-business tariffs about 29–36 ct/kWh [11] (method unclear); Hecht et al. [5]: about 20 ct/kWh (BNetzA monitoring report 2021) | DC derived; AC assumed ❓ |
| Subsidies | 0 | 0 | € | Earlier federal programme (up to 60%, at most €3,000 per AC point) is described as finished [12] | assumed none; check current BW programmes |
| Greenhouse-gas quota (THG-Quote) revenue | not included | not included | € per kWh | Hecht et al. [5] also leave it out | ⬜ not researched |

**Notes**
- **Small DC sites:** Agora's DC values assume 10-point hubs (0.5–3.5 MW). Our sizing gives mostly 2-point sites, whose connection is likely cheaper: other grid operators charge a building cost contribution of about €130–190 per kW in 2026 [13], and Stuttgart Netze charges none for the first 30 kW in low voltage [13]. Netze BW's 2026 rate was not found (its contribution rose by €87 per kW [13]).
- **Price is an upper bound:** the ad-hoc price is the most a CPO gets per kWh. Sessions paid with a mobility-provider contract earn the CPO a negotiated roaming fee instead (amount not found; verify).
- **Projection vs today:** Agora's values are an expected 2030 build-out in 2021 prices, so today's hardware is probably more expensive.

**Check with the defaults** (derived, 2-point site): break-even occupancy per point is
- **AC: 33% (8.0 h per day)**, above today's AC 90th percentile (30.8%). With 5.4 kW delivered instead of 3 kW it falls to 18% (4.4 h).
- **DC: 12% (2.9 h per day)**, between today's DC median (9.5%) and 75th percentile (14.9%).
- *Consequence:* with these defaults almost no AC candidate passes the profit check (§5 step 6), so the AC budget would stay mostly unspent. Delivered AC power and the AC energy cost decide this, so they come first in the economic sensitivity check (§8). This matches Hecht et al. [5]: most charging points in Germany don't cover their costs, slow AC points least of all.

**Sources**
1. Agora Verkehrswende (2022): *Abschätzung der Kosten je Leistungsklasse der Ladepunkte beim erwarteten Ausbaustand 2030*, Tabelle 1, Stand 02/2022, values in 2021 prices (Consentec/Neon; NPM 2020). https://agora-verkehrswende.de/fileadmin/Projekte/2022/Ladeinfrastruktur/Tab_1/74_Ladeinfrastruktur_Tab-1.pdf
2. Deloitte: *Ladeinfrastruktur als Geschäftsmodell* (undated; read via search result only). https://www.deloitte.com/content/dam/Deloitte/de/Documents/energy-resources/Deloitte-Ladeinfrastruktur-als-Geschaeftsmodell.pdf
3. elektroauto-news.net: *Wie Batteriespeicher Schnellladen wirtschaftlicher machen* (from a battery-storage vendor; read via search result only). https://www.elektroauto-news.net/news/batteriespeicher-schnellladen-wirtschaftlicher
4. Stadtwerke Baden-Baden: *Leitfaden zum Aufbau von Ladeinfrastruktur* (undated; read via search result only, the PDF now returns 404). https://www.stadtwerke-baden-baden.de/media/docs/mobilitaet-freizeit/elektromobilitaet/E-Mobilitaetskonzept/BU_Leitfaden-zum-Aufbau-von-Ladeinfrastruktur.pdf
5. Hecht, C., Figgener, J., Sauer, D. U. (2022): Analysis of electric vehicle charging station usage and profitability in Germany based on empirical data. *iScience* 25(12), 105634. https://doi.org/10.1016/j.isci.2022.105634 (read from the arXiv version, https://arxiv.org/abs/2206.09582)
6. ACE: *Ladepreise* (data by Hocsy.eu). https://www.ace.de/elektromobilitaet/laden-wallbox/ladepreise/
7. mobiflip: *Neuer Ladepreis-Index deckt große Unterschiede beim Schnellladen auf* (Nov 2026). https://www.mobiflip.de/?p=494156
8. Lichtblick Ladesäulencheck 2026, via elektroauto-news.net. https://www.elektroauto-news.net/news/ladesaeulencheck-2026-ladestrom-preise-lichtblick
9. BDEW: *Strompreisanalyse Oktober 2026*. https://www.bdew.de/media/documents/BDEW_Strompreisanalyse_102026_1.pdf
10. Vattenfall: *Industriestrompreis 2026*. https://www.vattenfall.de/geschaeftskunden/ves/magazin/energie/industriestrompreis
11. strom.preisvergleich.de: *Industrie- und Gewerbestrom 2026*. https://strom.preisvergleich.de/news/41407/industrie-gewerbestrom-2026/
12. Wissenschaftliche Dienste des Bundestages: WD 5-0015-0013, AC-Ladepunkte. https://www.bundestag.de/resource/blob/1225210/WD-5-0015-0013_ac-ladepunkte.pdf
13. dvlp.energy: *Baukostenzuschüsse 2026: Veränderungen im Überblick*, and the 2026 price sheets of Stadtwerke Bietigheim-Bissingen, EWF and Stadtwerke Elbtal (read via search results only). https://www.dvlp.energy/en/blog/baukostenzuschusse-2026-veranderungen-im-uberblick

---

## 10. Still uncertain ❓

The v1 rows stay. New rows:

| Item | Current leaning / default | What decides it |
|---|---|---|
| Competition features monotone (§4) | Yes: they may only lower a prediction | Competition check (§8) |
| Target utilization default (§5) | Standard = 90th percentile of today's occupancy per class | Economic sensitivity (§8); team and supervisor view |
| Cost and revenue values (§9) | Table filled 8 Dec 2026; weakest: AC energy cost, DC per-site cost for 2-point sites, delivered power | Better sources (Netze BW price sheet, CPO roaming fees); economic sensitivity (§8) |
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
