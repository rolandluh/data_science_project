# Sizing: options after the second round of criticism

Brainstorm, 9 Dec 2026. **Nothing here is decided.** It answers the criticism that the sizing rule is arbitrary and detached from how a charge point operator (CPO) decides, proposes replacement rules, and ranks them. Section numbers (§) refer to `demand_estimation_v1.md` / `demand_estimation_v2.md`.

---

## 1. Why v1 and v2 don't survive an investor

Both rules answer "how many points?" with a percentile of today's stations (v1: how often a site may be full; v2: how busy a point may be). An investor or CPO would object as follows:

1. **The benchmark is a loss-making market.** "Be as busy as today's 75th / 90th percentile" copies a market in which most points don't cover their costs (Hecht et al., cited in v2 §9; German average utilization 6–7%, see §2). Copying the market is not a business target.
2. **The percentile itself is the decision, and nobody can defend it.** "Why the 90th and not the 80th?" has no answer in euros. Labels such as Comfortable / Standard / Lean describe a service level, not money.
3. **v2 contradicts itself.** Its default target (AC 30.8%) is below its own AC break-even (33%), so the rule sizes sites to a level at which they lose money.
4. **Extra points never earn anything in v2.** Demand is fixed, and capacity binds only at the arbitrary target, so the rule can't show what a third point is worth. Drivers who find a site full and leave aren't modelled.
5. **Sizing is separated from where the money goes.** The third point at site A competes with a new site B for the same euro. Neither rule sees that.
6. **It is static.** Hardware lasts 8–10 years and demand roughly doubles by 2030 (§9 scenario factors), but the size is set for today's demand. Real operators build ahead of demand and treat the grid connection as the binding constraint.

---

## 2. What operators actually decide on (research, 9 Dec 2026)

| Finding | What it means for sizing | Source |
|---|---|---|
| The operator key performance indicators are utilization, energy per station per year, uptime, and contribution margin / profit per charge point. Many assets are far below break-even. | Size must be judged in money per point and per site, not in a service level. | BCG (2025), *Winning the EV Charging Race*, https://media-publications.bcg.com/Winning-the-EV-Charging-Race.pdf |
| BCG advises adding capacity at high-potential existing sites rather than expanding indiscriminately. | Upgrading a site and opening a new one compete for the same budget. | same |
| German average utilization is 6–7%; an industry expert calls 30% "very good", which about 1% of high-power columns reached in 2024. | Today's percentiles are not a goal. | ecomento, https://ecomento.de/?p=117899 |
| Fastned upgraded stations by adding chargers "in anticipation of increasing demand" (average 4.0 chargers per station at the end of 2021). Its like-for-like utilization would have been 18.4% instead of 14.4% in Q4 2023 without the added capacity. | Fast-charging operators knowingly accept lower utilization today in exchange for capacity for growth. | Fastned 2021 results and Q4 2023 update, https://fastnedcharging.com/hq/en/fastned-revenue-up-154-in-fourth-quarter-2021/ , https://www.fastnedcharging.com/hq/en/fastned-sold-a-record-amount-of-renewable-energy-and-opened-its-first-station-in-denmark-in-the-fourth-quarter-of-2023/ |
| Future-proofing (cable ducts, distribution board, grid connection size) is best practice: cheap to specify at first installation, expensive to fix later. Future-proofing raises initial cost by about 12–20% (Pacific Gas and Electric, via EPRI). | Separate the size of the connection (built once, for tomorrow) from the number of active points (added in steps). | EPRI, *Future Proofing Charging Sites*, https://restservice.epri.com/publicdownload/000000003002022362/0/Product ; Blink (2026), https://blinkcharging.com/en-gb/blog/future-proof-workplace-ev-charging |
| The grid connection is the bottleneck: Ionity bridged a site in Wertheim with a battery because a stronger connection would have taken up to three years. | Power (kW) per site is a real constraint and a cost step, not only the number of points. | Dr. Web, https://www.drweb.de/ladepunkte-300-kw-deutschland-bundesnetzagentur/ |
| EU regulation for fast-charging sites on the core trans-European road network: since end of 2025 at least 400 kW per site with one point ≥ 150 kW; by end of 2027 at least 600 kW and two points ≥ 150 kW. | A legal minimum size for motorway direct-current (DC) sites. | Nationale Leitstelle Ladeinfrastruktur, https://nationale-leitstelle.de/en/bestand-ausbau/afir/ |
| Deutschlandnetz: 9,000 high-power points at more than 1,000 sites, i.e. about 9 per site. | The federal programme sizes DC sites as hubs, far above 2 points. | Federal Ministry of Transport, https://www.bmv.de/SharedDocs/DE/Artikel/K/deutschlandnetz.html |
| The research literature sizes charging stations with an Erlang loss model: arriving cars that find every point busy are lost; the number of ports is chosen to maximize annualized profit or to keep the chance of waiting below a threshold. | The established, citable method for the question "how many points?". | Oak Ridge National Laboratory paper, https://impact.ornl.gov/en/publications/optimal-sizing-of-an-electric-vehicle-charging-station-with-integ/ ; Idaho National Laboratory / OSTI, https://www.osti.gov/servlets/purl/1507289 |
| "Moe's principle" from telephone network planning: add capacity step by step where the gain-to-cost ratio is highest. | A decades-old economic sizing rule that maps one-to-one onto charge points (trunks = points, calls = charging sessions). | Virtamo, Teletraffic Theory lecture notes (Aalto University), https://www.netlab.tkk.fi/opetus/s383141/kalvot/E_netdimen.pdf |

---

## 3. What a defensible rule must do

1. Be stated in euros, with no free parameter other than numbers the operator knows (costs, prices, discount rate).
2. Show what one more point is worth, which needs a model of drivers turned away when the site is full.
3. Cover the asset's lifetime, not only today's demand.
4. Let an upgrade and a new site compete for the same budget.
5. Answer "why this many points?" in one sentence a manager repeats upstairs.
6. Be checkable with our data.

---

## 4. Options

### A. Marginal-pair rule ("a pair of points must pay for itself")

**Rule:** add points in pairs as long as the charging the next pair rescues is worth more per year than the pair costs per year. The rescued charging comes from an Erlang loss model (cars arriving at a full site leave).

**Pitch to a CPO:** "The fourth point is recommended because it serves 900 more hours a year that would otherwise be turned away, worth €14,000, at an annual cost of €9,500."

**How it works:**
1. The random forest predicts occupancy at 2 points (as now). That is *served* demand, censored by the 2 points.
2. Back out the *offered* demand (including turned-away drivers) with the Erlang loss formula and a typical hourly profile per class (AC / DC). This also partly fixes the censoring limit M7a.
3. For n = 2, 4, 6, …: served hours = the Erlang loss formula applied to each hour of the profile, summed over the day.
4. Annual profit(n) = served hours × 365 × margin per point-hour − annualized cost of the site and n points (v2 §9 formulas, unchanged).
5. Pick the n with the highest profit; recommend the site only if that profit is > 0.

- *Inputs:* the v2 cost table; one hourly demand profile per class (new, from the 10–20 min history).
- *Strengths:* no percentile; every point is justified in euros; a standard, citable method; the loss formula doesn't depend on the distribution of session lengths, only on the mean (a textbook property of the Erlang loss system, unverified here), which matters because AC sessions vary a lot.
- *Weaknesses:* assumes random (Poisson) arrivals and that drivers who find the site full leave instead of waiting (direct-current drivers may wait, so it slightly oversizes direct current); the profile is per class, not per site.
- *Effort:* about 1.5 days (loss formula about 10 lines; profile extraction about half a day where the weekly parquet files are; this machine has no `historie_parquet`).

### B. Lifetime version: "Equip for today, connect for tomorrow"

**Rule:** run A over the asset's life with the demand path from the existing 2030 / 2035 scenario factors per Kreis (§9). Output: the size to build now, the year in which the next pair starts to pay (expansion year), and the grid connection sized for the year-5 size.

**Pitch:** "Build 2 points now, lay ducts and connection for 6; the next pair pays from 2029."

- *Strengths:* matches how operators really build (future-proofing, staged expansion); uses the scenario work already done; gives the investor a payback timeline instead of a snapshot.
- *Weaknesses:* reverses the v1 decision "scenarios are display only, not an input"; leans on scenario factors that are a scenario, not a forecast; a passive-infrastructure surcharge (EPRI: 12–20%) is one more cost-table entry.
- *Effort:* about half a day on top of A.

### C. Joint capital allocation: sizing moves into the optimizer

**Rule:** each candidate offers a menu (2, 4, 6, … points). The greedy optimizer spends each next euro on the step with the highest extra profit per extra euro: open a new site, or add a pair at a site already picked. This is Moe's principle across the whole portfolio, and the multiple-choice version of v2's knapsack ranking.

**Pitch:** "Your €2 million go where each euro earns most, whether that is a new site or an extra pair at a busy one."

- *Strengths:* fixes point 5 of §1; the most "investor" framing of all; no separate sizing step.
- *Weaknesses:* needs A for the profit of each step; a greedy on increments needs care (profit per size must be concave, which the loss model gives); more optimizer tests.
- *Effort:* about 1 day on top of A.

### D. Standard formats instead of free point counts

**Rule:** choose among a few build formats that match how sites are really built and how grid costs step: AC: 1 or 2 double columns (2 / 4 points); DC: S = 2 × 150 kW (low voltage, if available), M = 4 points / ≥ 600 kW (meets the 2027 EU minimum on motorways), L = 8 points with a medium-voltage transformer. Pick the format with the highest profit (evaluated as in A).

- *Strengths:* realistic, step-shaped costs (the v2 note on cheaper connections for small DC sites becomes explicit); the regulatory minimum is built in for motorway sites; easy to show in the app.
- *Weaknesses:* format costs need sourcing (the weakest part of the cost table already); it is a cost structure, not a rule by itself, so it needs A.
- *Effort:* about half a day plus cost research.

### E. Investment-committee filter (hurdle rate or payback)

**Rule:** keep only sites and sizes whose internal rate of return clears the operator's hurdle rate, or whose payback is shorter than X years. A user setting, default off or = discount rate.

- *Strengths:* exactly how capital approval works; one familiar number.
- *Weaknesses:* a filter, not a sizing rule; equals v2's "profit > 0" when the hurdle equals the discount rate.
- *Effort:* about 2 hours.

### F. Service guarantee (optional constraint)

**Rule:** at least the size at which the chance of arriving at a full site in the peak hour is ≤ x% (Erlang loss formula). Default off; an operator who sells reliability as a brand promise can switch it on.

- *Strengths:* standard in the queueing literature; replaces v1's "full day" with a proper probability.
- *Weaknesses:* x% is again a chosen level, so it must stay a user setting, not the core rule.
- *Effort:* free once A exists.

### G. Minimal fix of v2 (replace the percentile with the break-even utilization)

**Rule:** v2's formula with u_target = break-even utilization from the cost table.

- *Why not:* still treats capacity as a hard cap at a chosen utilization, still can't value an extra point, and break-even is the floor for building at all, not a target for size. Listed only to show it was considered.

---

## 5. Illustration with the v2 cost table

Scratch calculation, 9 Dec 2026 (not in the repo). v2 defaults; annuity at 4% over 8 years. **Assumption, not from our data:** a stylized day in which 8 peak hours carry half of the daily demand (the real profile per class replaces it in A). "Growth × 2" stands in for the 2030 scenario factor. Offered demand is backed out from the predicted occupancy at 2 points as in A, step 2.

|  | AC | DC |
|---|---|---|
| Margin per point-hour (delivered kW × (price − energy cost)) | €0.42 | €15.72 |
| Rescued hours per day the **marginal point** must serve to pay for itself | 7.3 h | 1.7 h |
| Hours per day needed to pay for the **site's fixed cost** | 1.5 h | 2.6 h |

Profit-maximizing size (rule A):

| Predicted occupancy at 2 points | AC today | AC growth × 2 | DC today | DC growth × 2 |
|---|---|---|---|---|
| 10% | 2 (loss) | 2 (loss) | 2 (loss) | 2 |
| 15% | 2 (loss) | 2 (loss) | 2 | 2 |
| 20% | 2 (loss) | 2 | 2 | 4 |
| 30% | 2 (loss) | 2 | 2 | 4 |
| 40% | 2 | 4 | 4 | 6 |

**What it shows:**
- **AC sizing barely matters.** An extra AC point needs more than 7 rescued hours a day to pay, so AC is a "build a double column or not" decision. The real AC question is profitability (delivered kW and energy cost, as v2 §9 already warns).
- **DC is where sizing matters, and it is driven by growth.** Once the DC site and connection exist, an extra point is cheap relative to the site (1.7 h vs 2.6 h a day), so good DC sites grow to 4–6 points under the 2030 demand. This matches practice (Fastned about 4 per station, Deutschlandnetz about 9 per site), which v1 and v2 could not reproduce.
- **Consequence for the product:** the size answer comes with a euro figure per pair and an expansion year, not a percentile.

---

## 6. Judgement

Scores: ++ strong, + good, o neutral, − weak.

| Option | Speaks money | No arbitrary parameter | Covers lifetime | Budget-aware | Explainable | Checkable with our data | Effort (days) |
|---|---|---|---|---|---|---|---|
| A Marginal pair | ++ | ++ | − | o | ++ | + | 1.5 |
| B Lifetime (A + growth) | ++ | + | ++ | o | + | o | +0.5 |
| C Joint allocation (A + optimizer) | ++ | ++ | as A/B | ++ | + | o | +1 |
| D Standard formats | + | + | o | o | ++ | − | +0.5 + research |
| E Hurdle filter | ++ | + | o | o | ++ | o | 0.25 |
| F Service guarantee | − | − | o | o | + | + | 0 after A |
| G Fixed v2 | o | o | − | − | + | o | 0.5 |
| v2 (today) | o | − | − | − | o | o | 0.5 |

**Most promising: A + B as the core rule, C if time allows.**
- A is the piece that removes the criticism: every point is justified in euros, with a standard method (Erlang loss, Moe's principle) and the cost table v2 already has. Nothing in it is a judgement percentile.
- B turns it into the investor's language (build now / expand when / connect for what) and finally makes the scenario factors useful. It is cheap once A exists.
- C is the strongest in principle (an upgrade competes with a new site), but it touches the optimizer and its tests; do it after A + B work.
- E and F come almost free as user settings. D is worth it only for DC once better format costs are found.
- G and today's v2 rule should be dropped.

**One sentence for the supervisor:** "A site gets another pair of points only if the charging sessions that pair rescues from being turned away pay for it over its lifetime, at the operator's own costs and prices."

---

## 7. Validation of the new rule

1. **Turn-away curve check:** with the class profile, does the Erlang loss model reproduce the observed share of fully occupied hours at today's sites, by point count? (`peak_hour_occupancy` is in the daily file.) If it misses badly, adjust the profile (for example a peakier one) before trusting the sizes.
2. **Revealed operator decisions:** 14% of matched stations have register rows from several years, i.e. sites that operators extended. Their predicted value of an extra pair should be higher than at sites that were not extended. Report the comparison.
3. **Economic sensitivity:** as in v2 §8 (delivered kW, price, per-point and per-site cost, demand growth), reporting mean size, share of DC sites above 2 points, and how many sites flip to unprofitable.

---

## 8. Open questions

| Question | Why it matters |
|---|---|
| Do drivers who find a site full leave (loss model) or wait? | Waiting means fewer lost sessions, so A slightly oversizes, mostly for DC. A waiting model exists but is more work. |
| Does a turned-away driver cost more than the lost session (lost customer)? | Optional penalty in euros per turned-away session; default 0. |
| Do scenarios become an input (reverses a v1 decision)? | Needed for B. |
| DC per-site cost for 2-point sites | It now decides the size directly: with €100,000 per site, the site cost dominates and big sites win. The v2 note already says small DC connections are probably cheaper. |
| Hourly profile per class: which weeks, weekdays and weekends together? | The profile's peakiness decides how much an extra pair rescues. |
| Which changes go into v2 (§3, §5, §9, §12: Erlang moves from postponed to core) | Only after the team agrees. |
