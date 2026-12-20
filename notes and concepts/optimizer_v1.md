# Optimizer v1: decision record

Turns the demand model's predictions into recommended sites: which candidates, AC or DC, how many points, and the economics behind each pick. It collects the optimizer parts of `demand_estimation_v1.md` and `demand_estimation_v2.md` (decisions up to 8 Dec 2026), the sizing decision of 9 Dec 2026 (reasoning: `sizing_options.md`, `archived/sizing_plan_A.md`) and the ideas from `optimization_ideas.md`.

Status: **design, no code yet.** Nothing here is final until it moves into `docs/analysis_plan.md`.

Implementation (branch `test/v1-v2-implementation-test`, 10 Dec 2026): the AC/DC rule (§3), profit (§5), greedy selection with spacing (§6) and the outputs (§7) are built (`src/optimize.py`, `app/js/optimizer.js`), plus a minimum distance to existing stations. Sizing uses the marginal-pair rule of §4 in its lifetime version (since 10 Dec 2026): Erlang loss model with hourly weekday / weekend profiles per class (`src/extract_profile.py`), inversion from the predicted occupancy at 2 points (capped at 95 %, flagged), net present value over the lifetime with demand growth (Kreis factors if available, else a flat 5 % per year, switchable in the page), the size in {2, 4, …, cap} with the highest lifetime profit. Erlang calibration: `docs/results/erlang_calibration.md`; backtest of the picks: `docs/results/backtest.md`. The cost values in use are the 9 Dec 2026 table in `demand_estimation_v2.md` §9, which replaces the table in §5 here.

§ = a section of this record. "Demand §" = a section of `demand_estimation_v1.md`, with the changes in v2.

**Legend**
- ✅ **Decided:** agreed in the discussion.
- ❓ **Uncertain:** a leaning or default exists, but it needs a check or a veto.
- ⬜ **Unaddressed:** not discussed yet.

---

## At a glance

| Area | v1 choice | Status |
|---|---|---|
| Objective | Profit: annual revenue from predicted usage minus annualized costs | ✅ |
| Budgets | Separate AC and DC € budgets, set by the user; AC and DC never ranked against each other | ✅ |
| Input from the demand model | Predicted occupancy per point at the reference size of 2 points, precomputed per candidate | ✅ |
| AC/DC per candidate | Context rule: motorway, primary road, supermarket → DC; rest → AC | ✅ |
| Sizing | Marginal-pair rule: Erlang loss model + economics; a pair is added only if the sessions it rescues pay for it | ✅ rule / ❓ calibration |
| Censoring | Corrected in sizing: offered demand backed out from the predicted served occupancy | ✅ |
| Selection | Greedy by annual profit ÷ investment within each budget; profit ≤ 0 never picked; hard spacing between picks | ✅ |
| Outputs per site | Points, energy, investment, revenue, profit, payback; demand today / 2030 / 2035 | ✅ |
| Validation | Backtest, sensitivity, where picks land, Erlang calibration, unit tests | ❓ |
| Modes | Profit only; accessibility and hybrid later | ✅ |

---

## 1. Framing

✅ **Primary user is a CPO; the objective is profit, not usage** (changed 8 Dec 2026 after supervisor feedback; before: usage maximization, "profit becomes usage").
- Profit per site = annual revenue (predicted usage × delivered power × margin per kWh) − annualized investment and running costs (§5).
- *Why:* a CPO earns from busy points. Picking by usage alone ignores what a site costs.
- *Limits:* there is no revenue data. The model predicts usage; revenue and costs come from assumed values (§5). Municipalities (secondary user) need the accessibility mode (§11).

✅ **The CPO sets a budget (€) for AC and one for DC; the tool picks where, and how many sites fit.**
- *Why:* the AC/DC mix is a business strategy decision (capital, grid connections, target customers), and CPOs tend to specialise: the operator groups separate fast-charging networks from city and regional AC operators (demand §4). We have no data to make that choice for them. Occupancy is also not comparable between AC and DC (demand §3), so a single ranking would favour AC.
- *Limits:* the tool doesn't say whether AC or DC pays off better. One shared budget is postponed (§11).

✅ **StandortTOOL's two demand types (en-route vs opportunity) are explicit here:** separate AC and DC budgets and a larger spacing distance for DC (§6). In estimation they are implicit (demand §1).

✅ **Area of examination:** only candidates inside the chosen area (radius or Landkreis, `user_input.md`) can be picked. Features, competition and spacing still use all of BW, so stations just outside the border count.

✅ **One optimizer mode first: profit maximization.** Accessibility and hybrid (λ slider) later (§11). Objective weights are a parameter.

---

## 2. Input from the demand model

✅ **Demand input = predicted mean occupancy per point at the reference size of 2 points** (median size of sites opened 2025–26, AC and DC, after the 50 m merge). It is *served* demand: drivers who found a site full are not in the training data (demand §7). Point-hours per day at 2 points = occupancy × 2 × 24. Operator is marginalized and candidates are scored at a mature age (demand §4).

✅ **Predictions are precomputed in the pipeline** for all public parking candidates (~117k) and 500 m cells (~49k) (demand §9). Costs, prices and sizes are applied when the optimizer runs, because they are user settings.

✅ **500 m cells are a map layer only**, labelled as expected usage of a typical station there, not as demand. Not an optimizer input.

✅ **Saturation (share of days with a fully occupied hour) is a map layer only** ("overused stations"); not an input and not used for sizing.
- *Why:* it exists only for feed stations, which favour big networks, so as "unmet demand" it would pull picks toward big-network areas; areas of small operators would look unsaturated only because we can't see them. There is no clean conversion from "full on X% of days" to point-hours.
- *Limits:* congestion at existing stations doesn't raise a nearby candidate's score directly; the competition features cover nearby supply only.

✅ **The "Low confidence" flag (demand §7) is shown on picks.** Filtering flagged candidates by default is a future idea (§11).

---

## 3. AC/DC per candidate (v1 rule)

✅ **A candidate at a motorway (services, rest area, junction), on a primary road, or at a supermarket / discounter → DC. Everything else → AC. No exact kW in v1.** The rule also sets the candidate's power-class feature (demand §4).
- *Why:* transparent, easy to explain, and it follows StandortTOOL's en-route vs opportunity split.
- *Tie-breakers (supermarkets):* a low apartment share nearby **and** an existing DC within X km → AC instead.
- *Risk:* primary roads run through towns, so many urban sites may become DC. If that happens, restrict the rule to primary roads outside built-up areas, which needs the built-up area extract.
- *Limits:* it's a rule, not learned and not validated. The DC budget can only pick motorway, primary-road and supermarket spots, so DC hubs elsewhere (e.g. in town centres) are never found. With a DC-only input the rule decides the whole result. Tie-breaker thresholds open (§10).

✅ **Scoring every candidate as both AC and DC is postponed (§11); v1 keeps the rule.** With separate budgets no common AC/DC scale is needed, but the rule is simpler.

---

## 4. Sizing: marginal-pair rule

✅ **A site gets another pair of points only if the charging sessions that pair rescues from being turned away pay for it, at the operator's costs and prices** (decided 9 Dec 2026). Replaces v1's saturation rule and v2's target-utilization rule: both were percentiles of today's stations, which no investor can defend in euros, and v2's AC target lay below its own AC break-even (`sizing_options.md` §1).

**Steps**
1. **Served demand at 2 points** from the demand model (§2): $p$ = predicted occupancy, served point-hours $= p \cdot 2 \cdot 24$.
2. **Hourly profile per class** $w_h$ ($h = 0, \dots, 23$, $\sum_h w_h = 1$): share of a day's occupied point-hours in each hour, measured from the 10–20 min status history (weekly parquet). Offered load in hour $h$, in Erlangs: $A_h = D \cdot w_h$, with $D$ the offered demand in point-hours per day.
3. **Erlang loss model** (arrivals finding all $n$ points busy leave). Share turned away:

$$
B(0, A) = 1, \qquad B(k, A) = \frac{A \, B(k-1, A)}{k + A \, B(k-1, A)}, \quad k = 1, \dots, n
$$

Served point-hours per day at $n$ points:

$$
S_n(D) = \sum_{h=0}^{23} A_h \,\big(1 - B(n, A_h)\big)
$$

4. **Inversion:** solve $S_2(D) = p \cdot 2 \cdot 24$ for $D$ (one-dimensional root search; unique because $S_2$ rises with $D$). Cap $D$ near the ceiling of $S_2$ (e.g. where $S_2$ reaches 95% of its maximum) and flag such sites.
5. **Best size** with the economics of §5:

$$
n^* = \underset{n \in \{2, 4, \dots, n_{\max}\}}{\arg\max} \; \big(R(n) - C(n)\big)
$$

Equivalent pair-by-pair condition (shown to the user): add the pair if

$$
365 \cdot m \,\big(S_{n+2}(D) - S_n(D)\big) \;\ge\; 2\,\big(I_p \, a + O_p\big)
$$

The site's fixed cost doesn't enter the pair condition; it decides only whether the best size is profitable ($R(n^*) - C(n^*) > 0$).
6. **Cap** at $n_{\max}$ (parameter, e.g. 8 AC / 12 DC); the user can override the size per site.

- *Why:* with demand given by location, an extra pair earns only through sessions a smaller site would turn away. Rescued demand per pair falls with size (carried traffic is concave in the number of points in the Erlang loss model; textbook result, unverified by us) while each pair costs the same, so stopping at the first unprofitable pair is optimal (Moe's principle from telephone network planning: Virtamo, https://www.netlab.tkk.fi/opetus/s383141/kalvot/E_netdimen.pdf). Erlang loss sizing of charging stations is established (https://impact.ornl.gov/en/publications/optimal-sizing-of-an-electric-vehicle-charging-station-with-integ/ ; https://www.osti.gov/servlets/purl/1507289). No percentile or utilization target; the only parameters are the cost table and the measured profile.
- *Censoring:* the inversion (step 4) adds back drivers turned away at 2 points, so busy sites are no longer undersized (was M7a). It is model-based, not observed; drivers who never come because no station exists stay out of reach.
- *Only the mean session length matters*, not the spread of session lengths (insensitivity of the Erlang loss model; textbook result, unverified by us). AC sessions from 20 min to overnight need no extra modelling.
- *Consequence (illustration with the §5 defaults, stylized profile):* an extra AC point needs about 7.3 rescued hours per day to pay, an extra DC point about 1.7; DC site fixed cost needs about 2.6 h. AC is mostly a "one double column or not" decision; sizing matters for DC, and mainly with demand growth (`sizing_options.md` §5).
- *Effort:* about 1.5 days (formula ~10 lines, no new dependency; profile extraction ~0.5 day on the machine with `historie_parquet`).

**Assumptions and the direction they push the size**

| Assumption | Realistic? | Size is… |
|---|---|---|
| More points don't attract new customers | Partly; big visible hubs probably do | too small |
| Random (Poisson) arrivals within each hour | Bunching (motorway waves, events) breaks it | too small |
| Every day looks like the average day | No: Fridays, holidays, summer | too small |
| Random forest pulls busy sites toward the mean | Yes (demand §5) | too small |
| A driver who finds the site full leaves | AC mostly; DC drivers often wait | too large (DC) |
| Lost driver costs only the lost session | Ignores lost loyalty | too small |
| Occupied time is paid at an average delivered kW | AC cars stay plugged in after full | revenue too high (AC) |
| One profile per class fits every site | No: car park vs motorway | either way |
| Every point works; points don't share power | Faulty points and shared DC cabinets reduce capacity | too large |
| Points added in pairs (double column / dual dispenser) | Matches standard hardware | — |

Net: most biases point to undersizing; present sizes as conservative.

- *Limits:* the inversion is ill-conditioned near saturation (cap and flag, step 4); it inherits every error of the profile; RF predictions are least precise exactly where an extra pair pays; occupancy "at 2 points" is approximate (demand §5, A2 in `archived/sizing_plan_A.md`); prices and costs are assumptions (§5); demand over the lifetime is a scenario (Kreis factors, §7), not a forecast.

✅ **Lifetime version** (option B in `sizing_options.md`; adopted 10 Dec 2026, Kreis factors as $g_t$ since 20 Dec 2026, lifetime $L$ = 10 years since 20 Dec 2026): evaluate over the asset life with the demand path $D_t = D \cdot g_t$ ($g_t$ = Kreis scenario factor, §7; flat 5 % per year only when the scenario workbook is missing):

$$
\text{lifetime profit}(n) = \sum_{t=1}^{L} \frac{365 \cdot m \cdot S_n(D_t) - n \, O_p}{(1+r)^t} - (I_s + n \, I_p)
$$

Outputs: size to build now, first year in which the next pair pays (expansion year), grid connection sized for the year-5 size.
- *Why:* operators build ahead of demand (future-proofing; Fastned adds chargers in anticipation of demand). About half a day on top.
- *Against:* reverses the 23 Nov decision that scenarios are display only (§7; reversed 20 Dec 2026); the factors are scenarios, not forecasts; a passive-infrastructure surcharge (EPRI: +12–20%) becomes one more cost entry.

❓ **Calibration of the Erlang step.** Default (veto welcome):
- The planned check "predicted vs observed share of days with a fully occupied hour" is weak: a full hour isn't blocking (a one-point station is full whenever one car charges for a whole hour).
- Preferred: compare Erlang size curves with measured *virtual k-point* curves (count at most k busy points at each moment, k = 2, 4, 6) at large existing sites. If Erlang is too flat, use a peakier profile or separate normal-day and busy-day profiles. Shares the history pass with the profile extraction (~half a day more).
- Caution: capping at k counts turned-away cars once a point frees up, so virtual curves overstate a real k-point station (simulation: a few percent at light demand, up to about a fifth at heavy demand). Part of any gap is this bias. If the demand side adopts the virtual 2-point target, the same bias makes the inversion double-count overflow; it then needs a correction (replay or simulated calibration curve).

❓ **Uncertainty range:** repeat steps 4–5 with the prediction at its block cross-validation error quantiles; show a size range, and mark the size robust if both ends agree. About half a day.

---

## 5. Economics

✅ **Profit per candidate**, computed when the optimizer runs (cost and price values are user settings; predictions stay precomputed).

Margin per occupied point-hour, with $P$ the delivered power (kW), $c_p$ the price and $c_e$ the energy cost per kWh:

$$
m = P \,(c_p - c_e)
$$

Annual revenue at $n$ points ($S_n$ from §4):

$$
R(n) = 365 \cdot m \cdot S_n(D)
$$

Annual cost, with $I_s$ the per-site cost, $I_p$ the per-point cost, $O_p$ the running cost per point and year, $r$ the discount rate and $L$ the lifetime ($r = 0$ gives $I / L$):

$$
C(n) = (I_s + n \, I_p)\, a + n \, O_p, \qquad a = \frac{r}{1 - (1 + r)^{-L}}
$$

- *Energy:* point-hours × delivered kW per class. Energy is not a model target (demand §3); this documented conversion is the basis of revenue.
- *Why:* turns predicted usage into the quantity a CPO decides on, with every assumption in one table.
- *Limits:* assumed values, not observed revenue. Most sensitive: delivered AC power, because AC cars stay plugged in after they are full, so plugged-in hours overstate the energy sold.

✅ **Energy and returns are shown per site** (reverses the 23 Nov 2026 decision "not shown"): energy per day, investment, annual revenue, annual profit and payback in years, each labelled as an estimate from the cost table.
- *Why:* the profit objective is built on them; hiding them would make the ranking unexplainable.

### Cost and revenue assumptions

Recalculated and checked against the sources on 14 Dec 2026. The full table (values, ranges, sources, evidence numbers, own assumptions, calculations) is in `charging_cost_table.md`; it replaces the table from 8 Dec 2026. Default first, range in brackets, money net of VAT.

| Parameter | AC (11 kW, 2-point site) | DC (150 kW) | Unit |
|---|---|---|---|
| Per-site cost (grid connection, civil works) | 3,000 (1,000–5,000) | 2-point site: 35,000 (8,500–70,000); 10-point hub: 200,000 (100,000–200,000) | € per site |
| Per-point cost (hardware and installation) | 4,000 (1,500–6,500) | 60,000 (30,000–150,000) | € per point |
| Annual running costs (without electricity) | 250 (76–400) | 600 (118–2,000) | € per point per year |
| Lifetime | 10 (8–10) | 10 (8–10) | years |
| Discount rate (real) | 4% (4–8%) | 4% (4–8%) | per year |
| Delivered power while a car is plugged in | 3 (2.9–5.4) | 40 (15–46) | kW |
| Price per kWh (ad hoc, net) | 45.4 (43.7–45.4) | 62.2 (51.3–62.2) | ct/kWh |
| Energy cost per kWh (without VAT) | 27 (20–31) | 19.9 (19.9–27) | ct/kWh |
| Subsidies | 0 | 0 | € |
| Greenhouse-gas quota (THG-Quote) revenue | not included | not included | € per kWh |

**Applied in `src/params.py` (decided 20 Dec 2026):** the table replaces the v2 §9 values of 9 Dec 2026, including the AC 23 ct team setting (now 27 ct) and DC 27 ct (now 19.9 ct). The DC demand charge (€2,478 per point per year) is dropped, as in the table; it stays as a high value in the sensitivity check. Site cost keeps the formula fixed + grid contribution per kW above a free amount: AC €3,000 plus €30 per kW above 30 kW (Netze BW, v2 §9; a 2-point site pays nothing extra); DC €35,000 plus €137.50 per kW above 300 kW, which reproduces both table values (2-point site €35,000, 10-point hub €200,000) and is linear in between. Pipeline check without growth: break-even AC 22.1%, DC 8.2%, matching the table.

**Main changes from 8 Dec 2026:** AC energy cost 30 → 27 ct/kWh (Bundesnetzagentur commercial price instead of old-contract tariffs); charging price from mobiflip instead of ACE; DC per-site cost split into 2-point site and 10-point hub; AC per-point cost 5,750 → 4,000 (Baden-Baden source no longer available); AC per-site cost 1,500 → 3,000; lifetime 10 years and discount rate 8% marked as own assumptions.

**Check with the new defaults** (derived): break-even occupancy per point is
- **AC, 2-point site: 22% (5.3 h per day)** at 3 kW; 12% (2.9 h) at 5.4 kW. Old defaults: 33% (8.0 h).
- **DC: 8% (2.0 h per day)** for both a 2-point site and a 10-point hub. Old defaults: 12% (2.9 h).
- *Consequence:* AC still needs high occupancy, so many AC candidates will fail the profit check (§4). Delivered AC power and the AC energy cost decide this, so they come first in the economic sensitivity check (§8). This matches Hecht et al.: most charging points in Germany don't cover their costs, slow AC points least of all.
- ❓ The occupancy percentiles quoted earlier (AC 90th percentile 30.8%, DC median 9.5%, 75th percentile 14.9%) were not found in the text of Hecht et al.; check them in its Figure 9 before using them.

---

## 6. Selection

✅ **Objective (per power class): maximize the total annual profit of the picked candidates**, subject to (1) their investment staying within the class's € budget and (2) no two picks of the same class lying closer than the class's minimum spacing distance (changed 8 Dec 2026; before: maximize total predicted point-hours).

✅ **Greedy rule:** each candidate enters with its best size (§4). Rank by annual profit ÷ investment; go down the list, skip spots too close to an earlier pick of the same class, stop when the budget is used. Candidates with profit ≤ 0 are never picked.
- *Why:* profit per euro is the standard greedy rule for a budget (knapsack) problem, and it removes the limit that one expensive large site could use budget that two cheaper sites would use better.
- *Limits:* greedy approximates the objective, no optimality guarantee (exact check: §11). The size is fixed per site before selection, so an extra pair at a busy pick never competes with a new site for the same euro (joint allocation: §11).

✅ **Spacing rule between picks:** a candidate is skipped if it lies within a minimum distance of an earlier pick of the same power class. One distance parameter per class (larger for DC), tested at a few values.
- *Why:* candidate scores are independent, so without it three spots 100 m apart could all be picked and double-count the same demand. Nearby *existing* stations are already handled by the competition features (demand §4), which give the marginal value of one new site; the spacing rule keeps the optimizer from double-counting demand shared between its own picks.
- *Limits:* a hard cutoff is crude, and the distances are judgement (§10). A distance-decay rule is the planned replacement (§11).

---

## 7. Outputs and future scenarios

✅ **Per recommended site:** AC/DC, points (with the pair-by-pair justification), energy per day, investment, annual revenue and profit, payback, low-confidence flag, demand today / 2030 / 2035.

✅ **Future scenarios: the 2030 and 2035 Kreis factors are a model input** (decided 20 Dec 2026 with the lifetime version, §4; 23 Nov – 20 Dec 2026: shown per site only; before: a year switch that re-ran sizing, costs and the optimizer). Sizing, lifetime profit and ranking grow each candidate's demand by its Kreis factor, linear from 1.0 in 2026 to the 2030 and 2035 factors and held after 2035 (lifetime 2027–2036). The page shows demand in the first year, 2030, 2035 and the last year. Factor per Kreis = demand ratio ÷ supply ratio (updated 16 Dec 2026; before: supply ratio of BW as a whole):
  - **Demand ratio** = (installed power 2026 + additional demand Y) ÷ (installed power 2026 + additional demand 2026), from the StandortTOOL dashboard, Referenzszenario, local and long-distance traffic, in kW. The dashboard shows only the demand *on top of* today's installed power, so demand = installed + additional is an assumption. Eight Kreise already lack power in 2026 (e.g. Rhein-Neckar-Kreis 13,500 kW, Esslingen 9,000 kW), hence the 2026 term in the denominator.
  - **Supply ratio** = points in Y ÷ points in 2026, each Kreis growing linearly by its **own** 2023–25 average of points added per year (dashboard point counts; BW total ~5,860 per year).
  - Offered point-hours of the site × factor in each year; the Erlang loss model (§4) limits the served hours to what the points can serve (replaces the mock-up's cap at the 99th percentile of observed occupancy).
  - Values (`data/processed/future_demand_now_bw.xlsx`, built by `src/build_future_factors.py` from `data/raw/standorttool_kreise_bw_raw.csv`): BW 0.85 (2030) and 1.09 (2035); Kreise median 0.86 / 1.12, range 0.53–1.47 / 0.49–2.21. Below 1 in 30 of 44 Kreise in 2030 and in 18 in 2035: demand per point first falls, because points are added faster than demand grows.
  - Code: `optimize.kreis_factors()` reads sheet `kreise`, columns `factor_2030` / `factor_2035` (own Kreis supply trend, `params.KREIS_SUPPLY_TREND = "kreis"`, decided 20 Dec 2026) or `factor_state_supply_Y` (`"state"`). Without the workbook a warning is printed and demand grows by the flat `params.GROWTH_PER_YEAR`. Break-even occupancy in the sensitivity report uses the median Kreis factor per year. The backtest (§8) keeps the flat rate, because the new-site test sites carry no Kreis.
  - Data collection: the dashboard has no download and blocks scripted access; values were read from the chart descriptions of each Kreis page (region ids 196–239 = the 44 Kreise in official code order, BW = 9) on 16 Dec 2026. Kreis sums of points and installed power match the BW page exactly.
- *Why:* our model can't forecast; NOW's demand rests on sales forecasts and a per-Kreis ramp-up we can't build. Supply additions have been roughly flat since 2022 while percentage growth fell (60% → 18%), so a linear trend fits better than compounding (2035: ×2.6 instead of ×4.4). Own Kreis trend because demand is per Kreis too; a BW-wide trend gives fast- and slow-building Kreise the same supply growth (e.g. Alb-Donau-Kreis ~23% per year vs Sigmaringen ~10%).
- *Sensitivity:* factor with the BW-wide supply trend (in the workbook, `factor_state_supply_Y`); NOW study (2024) scenario spread of installed public power in 2030, 15.7–22.6 GW around 18.9 GW (about ±20%, Table 05, p. 45). Cross-check: NOW's Germany-wide energy per point and day grows 2030 → 2035 by +7% (customer parking), +13% (street), +22% (urban hub), +9% (highway hub) (Table 11, p. 53).
- *Limits:* a scenario, not a forecast; the factor is the same for all sites in a Kreis; usage behaviour is assumed to stay as in 2026. Where additional demand is 0 (in 2030: Stadtkreis Heilbronn, Hohenlohekreis, Main-Tauber-Kreis, Alb-Donau-Kreis, Ravensburg) surplus power is not shown, so the factor is a lower bound. The BW page nets surplus against shortage across the state (Kreis sum 2030: 549,897 kW vs 509,000 kW on the BW page), so only Kreis values are used. Demand is power to install (kW), supply is points; the rising share of high-power points makes the points-based supply ratio overstate the factor a little. Small Kreise have noisy trends (Emmendingen added ~440 normal points in 2024 alone). 2026 points are the stock in December 2026. 2035 is labelled long-term.
- ✅ *Replaces the flat 5% per year* (decided 20 Dec 2026; 5% gave about ×1.2 in 2030 and ×1.45 in 2035, against median 0.86 / 1.12 here). The 5% stays as the fallback without the workbook and as a sensitivity row (§8). Effect, whole BW, placeholder budgets, lifetime 10 years, Kreis factors vs 5%: AC 1,856 vs 7,751 profitable candidates, break-even 19.6% vs 15.2%, 45 vs 44 picks, 33% of the picks the same; DC 5,063 vs 5,520 profitable, break-even 7.0% vs 5.3%, 12 picks each, 42% the same (`docs/results/economic_sensitivity.md`). Growth off gives about the same break-even as the Kreis factors (AC 19.2%, DC 6.9%), because the median factor stays below 1 until about 2033 and rises above it only afterwards.

---

## 8. Validation

❓ Default, veto welcome. Parameters are fixed before any test, not tuned on it.

- **Backtest:** apply the pick rule (k picks with spacing) to the new-site test sites (demand §8); compare their observed usage with random, supply-gap and kNN picks. Check picks against sites built since.
- **Where picks land:** distance to the nearest existing station, share within 500 m of one, share flagged low-confidence, read off the demand model's error-vs-distance plot. The optimizer seeks gaps, so its picks probably lie further out than the median candidate (511 m), where the model is weaker (H5). About 1 h.
- **Economic sensitivity:** rerun with low and high values of the most uncertain cost-table entries (delivered AC power, price per kWh, cost per point, DC per-site cost), costs ±30%, and 3 spacing distances. Report top-k overlap of the picks, change in total profit, mean site size, share of DC sites above 2 points, and how many sites flip to unprofitable.
- **Sizing checks:** Erlang calibration (§4); uncertainty range (§4); revealed operator decisions: sites that operators later extended (14% of matched stations have register rows from several years) should show a higher predicted value of an extra pair than sites never extended; baseline "always 2 points" on profit of the portfolio.
- **Unit tests:** budget never exceeded, spacing respected, AC and DC kept apart, empty area handled, inversion returns served = predicted.
- *Effort:* backtest, sensitivity and where-picks-land about 1 day; sizing checks about 1 day.

---

## 9. Known limits

- **Greedy and hard spacing are simple.** No optimality guarantee; the spacing distance is judgement.
- **Profit rests on assumed values.** With the default costs almost no AC candidate is profitable (break-even AC occupancy 22% with the 14 Dec 2026 defaults), so the AC budget may stay mostly unspent; delivered AC power and AC energy cost decide this (§5).
- **Picks may be the least reliable predictions** (H5 in `demand_limitations_v1.md`).
- **No cannibalization:** a new site's effect on the CPO's own nearby stations isn't modelled (M2).
- **Sizing biases** as in the §4 table; mostly toward too few points.
- **Congestion at existing stations** doesn't raise nearby candidates (§2).

---

## 10. Still uncertain ❓

| Item | Current leaning / default | What decides it |
|---|---|---|
| Spacing distances | One per class, larger for DC (values open) | Sensitivity in §8 |
| Tie-breaker thresholds for supermarkets (§3) | X km to the nearest DC, apartment share | Look at the distributions, set as parameters |
| Primary-road rule restriction (§3) | Unrestricted first | Share of urban sites that become DC |
| Cost and revenue values (§5) | Table recalculated 14 Dec 2026 (`charging_cost_table.md`); weakest: DC per-site cost for 2-point sites, delivered power, own assumptions | Better sources (Netze BW price sheet, CPO roaming fees); sensitivity (§8) |
| Annualization (§5) | Annuity with a discount rate (r = 0 allowed) | Supervisor view |
| Hourly profile (§4) | One per class; weekday / weekend split open | Calibration (§4) |
| Drivers at a full site leave or wait | Leave (Erlang loss) | Calibration; DC slightly oversized if they wait |
| Lost-customer penalty | 0 € per turned-away session | Team view |
| Calibration method (§4) | Virtual k-point curves at large sites | Virtual-station pilot (demand side) |
| Reference size for DC | 2 points (as AC) | Pilot: share of DC sites near the ceiling at 2 points; 4 points if many |
| Where the optimizer runs | Browser or `serve.py` | Decide before app work starts |

---

## 11. Postponed / future ideas

Ranked for our scope (start only once the demand model works).

**Next, if time allows**
- **Low-confidence filter** (~1 h): leave out candidates with the "Low confidence" flag by default; toggle in the app. Counters the optimizer's curse: the top of many noisy predictions is mostly overestimates, which gather in gaps far from stations (H5; Smith & Winkler 2006, unverified). Remote areas then never recommended by default; needs the flag built first.
- **Accessibility mode + strategy comparison** (~1.5 days): demand on 500 m cells (residents or public EV demand) counts once if a charger, existing or new, lies within radius R (e.g. 1 km AC, ~5 km DC). Greedy adds the site that covers the most new demand per €. Hybrid: λ mixes profit and coverage. One table compares strategies (random, profit, accessibility, hybrid) on profit, point-hours, coverage % and low-confidence share. The brief names accessibility and asks to compare deployment strategies; standard maximal-coverage model (Dong et al. 2019, cited in `literature/Predicting_EV_charging_demand.md`). Reopens "cells are not an optimizer input" (§2); R is judgement.
- **Decay rule instead of hard spacing** (~0.5 day): after each pick, nearby candidates of the same class lose part of their score by distance ring, using StandortTOOL's factors (AC 80 / 20 / 0%, DC 50 / 30 / 20% for ≤ 60 s / 60–120 s / 120–300 s drive time; Methodikbericht §3.3.2, Table 8), straight-line rings standing in for drive time; the list is re-sorted. Rated high priority in the demand record, lower in the ideas list: softer than a hard cutoff, but the factors describe how a charger's capacity spreads (StandortTOOL subtracts supply from demand), not how much a neighbour's usage drops; the seconds-to-metres conversion is our assumption; more parameters; hard spacing already prevents clusters.
- **Joint capital allocation** (~1 day on top of §4): each candidate offers a menu of sizes; the greedy spends each next euro on the step with the highest extra profit per extra euro (open a site or add a pair at a picked one). Moe's principle across the portfolio; needs concave profit per size, which the loss model gives; more optimizer tests.
- **Site-specific profile and day-to-day spread** (~1 day each): predict the profile shape per site (e.g. 6 four-hour blocks, weekday / weekend) and the ratio of a busy to a normal day; run Erlang on a normal and a busy day. Fixes the largest undersizing biases. Adopt only if the calibration improves.
- **Investment filter and service guarantee** (~2 h, after §4): user settings, default off. Keep only sites whose return clears the operator's hurdle rate or payback limit; or require at least the size at which the chance of finding the site full in the peak hour stays below x%.

**Later**
- **Score every candidate as both AC and DC** (one extra prediction column); each budget picks from its own column, a spot can't be picked twice, and the context rule (§3) becomes a default or filter. DC predictions at residential spots will often get the low-confidence flag.
- **One shared € budget for AC and DC.** Profit puts both classes on one scale, but the AC vs DC choice would then hinge on the assumed margins and costs rather than on the model.
- **Standard build formats** (~0.5 day + cost research): AC 1 or 2 double columns; DC S = 2 × 150 kW, M = 4 points / ≥ 600 kW (EU minimum on core motorways by end of 2027), L = 8 points with a medium-voltage transformer. Step-shaped grid costs; needs format costs.
- **Exact solver check** (~0.5–1 day): same problem with `scipy.optimize.milp` (HiGHS, installed) on 1–2 Kreise; report the greedy gap. Prediction noise matters more than the solver gap; too slow for all of BW.
- **Re-score neighbours with the model** (~1 day): after each pick, update nearby candidates' competition features and predict again. Only valid if the partial dependence shows nearby supply lowers usage (competition check, demand v2 §8).
- **Waiting model for DC** (Erlang with waiting and impatience) instead of the loss model.
- **Replay simulation** (~1 week): rebuild sessions from the status history and replay them at more points; more realistic than Erlang, but only at existing sites and still blind to turned-away drivers.
- **Scenarios:** supply trend per Kreis (pulled toward the BW trend) and known future supply (Deutschlandnetz sites in planning or construction).
- **Executive summary generator export.**

**Dropped:** best of two pick orders (score vs score per €) and payback as a ranking metric; both superseded by the profit ÷ investment ranking (§6) and the payback output (§7).
