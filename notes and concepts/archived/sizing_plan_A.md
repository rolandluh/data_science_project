# Sizing plan A in depth: the marginal-pair rule

Written for a methodologically demanding investor. Companion to `sizing_options.md` (option A, with the lifetime extension B where it matters). Status: **proposal, not decided.** Section numbers (§) refer to `demand_estimation_v1.md` / `v2.md`.

---

## 1. The claim, stated so it can be attacked

> For a candidate site, we recommend the number of charge points (in pairs) that maximizes expected annual profit: a pair is added only if the charging sessions it would otherwise lose (drivers arriving when every point is busy) earn more per year than the pair costs per year. The site is recommended only if that best size is profitable.

What the claim is **not**:
- not a forecast of true latent demand everywhere (our data observes demand only where stations exist);
- not a causal statement that building points creates demand (demand is treated as given by location);
- not a guarantee of profit: revenue rests on assumed prices, delivered power and costs, which the operator overwrites with its own.

The rule's value to an investor is that **every recommended point carries an explicit euro justification that can be checked and challenged line by line**, instead of a percentile chosen by us.

---

## 2. The economic reasoning

### 2.1 What capacity buys

A charge point earns only while a car uses it. With demand fixed by location, a site with more points earns more only through sessions that a smaller site would have turned away. So the value of capacity is the value of **rescued demand**:

$$
\text{value of the next pair} = \big(\text{sessions served with } n+2 \text{ points} - \text{sessions served with } n \text{ points}\big) \times \text{margin per session}
$$

The cost side is simple: the pair's hardware and installation, annualized over its life, plus its running costs. The site's fixed cost (grid connection, civil works) is paid once whatever the size, so it decides **whether** to build, not **how large**.

### 2.2 Why stopping at the first unprofitable pair is optimal

Rescued demand per extra pair falls as the site grows: the first extra pair catches the overflow of the busiest hours, the next only the overflow of rarer peaks. In the Erlang loss model (§3.4) the carried traffic is concave in the number of servers (a known result from teletraffic theory, not verified by us here). Concave revenue minus linear cost has a single maximum, so "add pairs while the next pair pays" finds the profit-maximizing size, and no larger size can be better. This is Moe's principle from telephone network planning (Virtamo, lecture notes, https://www.netlab.tkk.fi/opetus/s383141/kalvot/E_netdimen.pdf).

### 2.3 Why this beats a utilization target

A utilization target fixes an outcome (how busy a point is) and treats it as the goal. Profit depends on utilization **and** on margin and cost per point, which differ by an order of magnitude between AC and DC (§5 of `sizing_options.md`: an extra AC point needs about 7.3 rescued hours a day to pay, a DC point about 1.7). A single target can't be right for both. The marginal rule derives the right utilization from the economics instead of assuming it.

---

## 3. The model chain

Five linked steps. Only step 1 is learned from data; steps 2–5 are standard formulas.

```
features of candidate ──► (1) random forest ──► predicted occupancy at 2 points (served)
                                                        │
                    (3) hourly profile per class ──► (2) back out offered demand
                                                        │
                                       (4) Erlang loss: served hours for n = 2, 4, 6 …
                                                        │
                                    (5) economics: annual profit(n) ──► best n, build or not
```

### 3.1 Step 1: demand model (unchanged from v1/v2)

Random forest regressor, pooled AC and DC, trained on mean occupancy per point at ~4,500 existing sites, validated with 2 km spatial block cross-validation, a new-site test and baselines (§8). For a candidate it predicts **occupancy at the reference size of 2 points**: the share of time a typical point at such a site, built like today's sites, would be in use.

Key property for sizing: this is **served** demand. Drivers turned away at full sites never appear in the data, so it is censored from above.

### 3.2 Step 2: from served to offered demand (inversion)

Let $D$ be offered demand in point-hours per day (what would be used with unlimited points), spread over the day by a profile $w_h$ with $h = 0, \dots, 23$ and $\sum_h w_h = 1$. Offered load in hour $h$, in Erlangs (average number of cars wanting to charge at once):

$$
A_h = D \cdot w_h
$$

Served point-hours per day at n points:

$$
S_n(D) = \sum_{h=0}^{23} A_h \,\big(1 - B(n, A_h)\big)
$$

with $B$ the Erlang loss probability (§3.4). Given the prediction $p$ at 2 points, we solve for $D$:

$$
S_2(D) = p \cdot 2 \cdot 24
$$

$S_2$ rises monotonically in $D$, so the solution is unique (one-dimensional root search).

Why this matters to an investor: it corrects the censoring that made v1/v2 undersize busy sites (limitation M7a). A 2-point site observed at 40% is not "demand of 19 h a day"; it hides drivers who left, and the inversion estimates them.

Catch: S_2 approaches its ceiling as demand grows, so near the ceiling a small error in p means a large error in D. We cap D (for example at the offered demand that would give 95% of the ceiling) and flag such sites.

### 3.3 Step 3: hourly demand profile

One average profile per class (AC, DC), possibly split into weekday and weekend, computed from the 10–20 minute status history (weekly parquet files) at existing sites: the share of a day's occupied point-hours falling in each hour.

It is needed because blocking happens at peaks. The same daily demand spread evenly almost never fills 2 points; concentrated into a few hours it does. The profile's peakiness is therefore the single most influential modelling input for size (§6).

### 3.4 Step 4: Erlang loss model

Each hour is treated as a stationary loss system: cars arrive at random (Poisson), stay for a random time, and leave immediately if all n points are busy. The probability that an arriving car finds the site full is the Erlang B formula, computed by the stable recursion

$$
B(0, A) = 1, \qquad B(k, A) = \frac{A \, B(k-1, A)}{k + A \, B(k-1, A)}, \quad k = 1, \dots, n
$$

Served load:

$$
\text{served load} = A \,\big(1 - B(n, A)\big)
$$

Properties that make it suitable here:
- **Only mean demand enters, not the session length distribution** (the insensitivity property of the Erlang loss system; textbook result, unverified by us). AC sessions range from 20 minutes to all night; we don't need to model that spread.
- It is the method used in the charging-station literature for sizing (Oak Ridge National Laboratory, https://impact.ornl.gov/en/publications/optimal-sizing-of-an-electric-vehicle-charging-station-with-integ/ ; Idaho National Laboratory, https://www.osti.gov/servlets/purl/1507289).
- About ten lines of code, no new dependency.

### 3.5 Step 5: economics (v2 §9, unchanged formulas)

Margin per occupied point-hour, with $P$ the delivered power (kW), $c_p$ the price and $c_e$ the energy cost per kWh:

$$
m = P \,(c_p - c_e)
$$

Annual revenue:

$$
R(n) = 365 \cdot m \cdot S_n(D)
$$

Annual cost, with $I_s$ the per-site cost, $I_p$ the per-point cost, $O_p$ the running cost per point and year, $r$ the discount rate and $L$ the lifetime in years:

$$
C(n) = (I_s + n \, I_p)\, a + n \, O_p, \qquad a = \frac{r}{1 - (1 + r)^{-L}}
$$

Best size, with $n_{\max}$ the cap (8 AC / 12 DC); recommend the site only if $R(n^*) - C(n^*) > 0$:

$$
n^* = \underset{n \in \{2, 4, \dots, n_{\max}\}}{\arg\max} \; \big(R(n) - C(n)\big)
$$

Marginal condition, the sentence shown to the user:
Add the pair if

$$
365 \cdot m \,\big(S_{n+2}(D) - S_n(D)\big) \;\ge\; 2\,\big(I_p \, a + O_p\big)
$$

Lifetime extension (option B): replace the single year by the demand path $D_t = D \cdot g_t$ ($g_t$ = Kreis scenario factor for year $t$, §9) and sum discounted profits over the life:

$$
\text{lifetime profit}(n) = \sum_{t=1}^{L} \frac{365 \cdot m \cdot S_n(D_t) - n \, O_p}{(1+r)^t} - (I_s + n \, I_p)
$$

Additionally additionally report the first year in which the next pair passes the marginal condition (expansion year).

---

## 4. Assumptions, and which way each one pushes the size

| # | Assumption | Where | Realistic? | If wrong, size is… |
|---|---|---|---|---|
| A1 | Demand at a location is given; more points don't attract new customers (beyond rescued ones) | whole rule | Partly. Bigger, visible hubs probably attract drivers (reliability reputation). | **too small** |
| A2 | Occupancy predicted at 2 points describes the site at 2 points | step 1 | Approximate. AC occupancy per point falls from 11.9% at 2 points to 7.1% at > 8; DC rises from 9.0% to 10.1% (v2 §5). | unclear, small |
| A3 | Cars arrive at random, independently (Poisson), within each hour | step 4 | Reasonable for many independent drivers; violated by bunching (motorway waves, fleets, events). | **too small** (bunching raises blocking) |
| A4 | Every day looks like the average day | steps 3–4 | No: Fridays, holidays, summer peaks. Blocking is driven by the busy days, and averaging hides them. | **too small** |
| A5 | A driver who finds the site full leaves and the session is lost | step 4 | AC: mostly yes. DC: many wait a few minutes. | **too large** (mostly DC) |
| A6 | A lost driver costs only the lost session | step 5 | Ignores lost loyalty; optional penalty parameter. | too small if loyalty matters |
| A7 | Occupied time is paid time at an average delivered power | step 5 | No: AC cars stay plugged in after full ("idle occupancy"); blocking counts it, revenue shouldn't. | revenue too high (AC) |
| A8 | Price, energy cost and capital costs constant over the life | step 5 | No; scenario only. | either way |
| A9 | One class-wide profile fits every site | step 3 | No: a commuter car park and a motorway service area peak differently. | either way, site-specific |
| A10 | The site's own points don't affect nearby competitors' demand and vice versa beyond the competition features | steps 1, 5 | Supply is endogenous (§4, §7); no causal model of stealing. | either way |
| A11 | Points are added in pairs (double column / dual dispenser) | step 5 | Matches standard hardware. | — |

Net reading: the most important biases (A1, A3, A4, RF shrinkage in §5) all point to **undersizing**; only A5 points to oversizing, and only for DC. An investor should read our sizes as **conservative**, especially at the busiest sites. A4 can be largely fixed (§7).

---

## 5. Limitations of the models

**Demand model (random forest)**
- Predicts the average, and tree ensembles pull extreme values toward the mean. The busiest candidates are predicted too low, so exactly the sites where an extra pair pays are undersized.
- Trained only where operators already built: selection bias toward places operators expected demand; weak far from existing stations (the "Low confidence" flag, §7).
- Rank quality is modest (quick check: Spearman ≈ 0.34 for AC and DC with rough features, v1 §3). Sizing needs magnitudes, which is harder than ranking. Error ranges must be propagated (§7).
- No prices, so a cheap competitor nearby is invisible except through the operator-group feature.

**Inversion (step 2)**
- Ill-conditioned near saturation: high predicted occupancy at 2 points → large, uncertain offered demand → large, uncertain recommended size. Hence the cap and flag.
- Inherits every error of the profile: a too-flat profile implies little hidden demand, a too-peaky one implies a lot.

**Erlang loss model (step 4)**
- Stationary within the hour, Poisson arrivals, no waiting, no reneging, no faulty points. Out-of-service points (a real problem; Fastned reports queues partly caused by broken chargers) reduce effective capacity, so real blocking is higher.
- Does not model power sharing: on DC sites several points often share one power cabinet, so a fourth point may add a plug but not full power. Then the gain is smaller than modelled. This is a capacity-in-kW question the model ignores.

**Economics (step 5)**
- Margins come from assumed values (v2 cost table): ad-hoc price is an upper bound (roaming sessions earn less); delivered AC power is the least certain input and alone decides whether AC is profitable.
- DC per-site cost (€100,000, sourced for 10-point hubs) is probably too high for 2-point sites; it decides whether small DC sites appear at all.
- Annual and lifetime figures ignore ramp-up (new sites take months to fill) unless the station-age scoring (§4, mature age 1 year) is taken as the steady state from year 1.

**Lifetime extension (B)**
- The growth factors are scenarios (StandortTOOL reference scenario ÷ supply trend), not forecasts, identical for all sites in a Kreis, and assume today's charging behaviour.

---

## 6. Limitations of the data

| Data | Limitation | Effect on sizing |
|---|---|---|
| Usage feed (MobiData BW) | Covers about a third to a half of public stations (47% of register rows have a feed station within 50 m), over-representing large networks and DC. | Demand and profiles describe big-network sites; small operators' sites may behave differently. |
| Usage window | 28 Jan – 4 Oct 2026; most stations enter in April–June. No full winter, no full year. | Annual totals extrapolate a partial year; seasonal peaks (summer travel) and winter (higher consumption, slower charging) are under- or not represented. |
| Polling and format change | 10 → 20 min polling and change-only records from 14 Aug 2026. | Short sessions (DC, under 20 min) are less precisely timed after August; hourly profiles from the two periods may differ slightly. |
| "Occupied" status | Means a car is plugged in, not that energy flows. | Correct for blocking; overstates revenue for AC (idle occupancy). |
| No session-level energy or prices | No kWh, no tariffs, no revenue. | All revenue is assumption-based; cannot be validated against real income. |
| Censoring | Only served demand is observed; turned-away drivers are invisible. | The reason for the inversion step; its correction is model-based, not observed. |
| Point counts are operators' choices | Sizes in the data reflect operators' expectations (endogenous). | We can't learn "effect of adding points" from data; that is why size comes from the queueing model, not the random forest. |
| Register (Bundesnetzagentur) | Misses some older and very low-power points, has reporting lag, rounded and batch-registered opening dates. | Competition features and site ages slightly wrong; the "sites that were extended" validation (§7) is noisy. |
| Feature resolution | EV share only at 5 km, income as full-time wage, no traffic volumes. | Weaker demand predictions, especially for DC through-traffic sites. |
| Cost data | Literature values (partly 2030 projections in 2021 prices, partly undated guides), not quotes. | Sizes and profitability move with them; the operator must substitute its own. |
| Hourly profile | Must be computed from the weekly history files (~44 GB), not present on every team machine. | A practical risk for the timeline, not a methodological one. |

---

## 7. What makes it trustworthy anyway: checks and fixes

1. **Calibrate the blocking model on observed data.** The daily file has the busiest hour's occupancy per station. For existing sites, run steps 2–4 with their own observed occupancy and point count and compare the predicted share of days with a fully occupied hour against the observed share, by size and class. If the average-day model underpredicts (A4), switch to day-type profiles (weekday / weekend / peak season) or to a distribution of daily demand (evaluate step 4 per day, average the results). Fixes the largest undersizing bias.
2. **Propagate uncertainty.** Repeat steps 2–5 with the prediction at its block cross-validation error quantiles (for example 25th and 75th percentile of errors for similar sites). Report a size range; if both ends give the same size, show it as robust.
3. **Revealed operator decisions.** Sites that operators later extended (14% of matched stations have register rows from several years) should show a higher predicted value of an extra pair than sites never extended. A rough but independent check, because the model never saw those decisions.
4. **Economic sensitivity.** Vary delivered power, price, per-point and per-site cost, discount rate, profile peakiness and the waiting assumption; report mean size, share of DC sites above 2 points, and how many sites change from profitable to unprofitable.
5. **Baseline.** Compare against "always 2 points" and against v2's rule: profit of the recommended portfolio under the same assumptions. If plan A doesn't change sizes or profit materially, say so; that is itself a result (likely for AC).

---

## 8. Questions an investor will ask, with honest answers

- **"Your demand model is moderate; why trust the sizes?"** The sizes are most sensitive at high demand, where the model is least precise. That's why we report a range (§7.2) and flag inverted high-demand sites. The rule never needs more than "is the overflow above or below the break-even hours", a coarser question than exact demand.
- **"Isn't this a lot of formula on weak data?"** Steps 2–5 add no free parameters beyond costs and the profile, both visible and overridable. The profile is measured, not assumed, and calibrated against observed full hours (§7.1).
- **"You assume no waiting at DC."** Yes; this oversizes DC slightly. A waiting variant (Erlang C with impatience) is a known extension, postponed.
- **"Bigger hubs attract more drivers."** Plausible and not modelled (A1); our sizes are then conservative.
- **"Why should I believe the revenue?"** You shouldn't believe ours; enter yours. The model's contribution is the served-hours curve S_n, which is independent of prices.

---

## 9. Bottom line

The defensible core is the **served-hours curve S_n for each candidate**: an estimate, from observed occupancy and a standard queueing model, of how many hours of charging a site would serve at each size. Everything an investor cares about (revenue, profit, payback, expansion year) follows from it with their own numbers. Its main weaknesses are the demand model's precision at busy sites and the average-day profile, both of which bias toward smaller sites and both of which are checked (§7). The rule should be presented as conservative sizing with explicit euro reasoning, not as an exact answer.

Effort: about 1.5 days for steps 2–5 and the profile; about 1 day more for checks 1, 2 and 5.
