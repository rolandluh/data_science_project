# User input

What the user (a CPO) sets in the app, with defaults. Sections (§) refer to `optimizer_v1.md`; "demand §" to `demand_estimation_v1.md`.

Status: ✅ decided · ❓ proposed, not decided yet.

The app opens with the main inputs (area, charger type, budget) empty and shows no results until they are set; Advanced settings and cost components start at their defaults (23 Nov 2026, concept mock-up). Running costs and value assumptions are back since energy and returns are shown again (8 Dec 2026, §5).

## Main inputs

| # | Input | Options / default | What it changes | Status |
|---|---|---|---|---|
| 1 | **Area of examination** | **Radius** (map click or address + km) **or Landkreis** (dropdown, one or more) | Only candidates inside the area can be picked. Features, competition and spacing still use all of BW, so stations just outside the border count. | ✅ |
| 2 | **Charger type** | AC only · DC only · both; no default (the app opens with the main inputs empty) | Shows only the budget fields needed; the other budget is 0. DC only picks motorway, primary-road and supermarket spots in v1 (§3). | ❓ |
| 3 | **Budget** (€, one per class) | **Simple:** total € for AC and for DC; default cost values are used. **Detailed:** the user also edits the cost components (below). | How many sites fit (§6). | ✅ |
| ~~4~~ | ~~**Scenario year**~~ | Not an input any more (23 Nov 2026). Each recommended site shows its demand today, 2030 and 2035 instead (§9). | Display only | ✅ |

## Detailed budget: cost components

Per class (AC / DC). Defaults come from the cost table (§5), each marked as sourced, derived or assumed. The user can overwrite any value; "reset to default" restores them.

| Component | Unit | Used for |
|---|---|---|
| Hardware and installation per point (AC 11 / 22 kW; DC 50 / 150 kW / HPC) | € per point | Site cost = per-point cost × points from sizing |
| Grid connection | € per site | Site cost |
| Civil works (ground, signs, parking marking) | € per site | Site cost |
| Subsidies | € or % per site | Deducted from site cost |
| Running costs | € per point per year | Annual cost (§5) |
| Delivered power while plugged in | kW | Energy and revenue (§5) |
| Price per kWh (net) | ct/kWh | Revenue (§5) |
| Energy cost per kWh | ct/kWh | Margin (§5) |
| Lifetime | years | Years of the lifetime profit (net present value, §4-§5) |
| Discount rate | % per year | Discounting of the lifetime profit (§5) |

## Advanced settings (collapsed, defaults are fine)

| Input | Default | What it changes | Status |
|---|---|---|---|
| Demand growth | on; 5 % per year (Kreis StandortTOOL factors instead when `data/raw/standorttool_kreise.csv` exists, then the rate is hidden) | Demand in each year of the lifetime, so the size and the lifetime profit (§4 lifetime version) | ✅ (10 Dec 2026) |
| Max points per site | 8 AC / 12 DC | Caps sizing (§4) | ✅ |
| Points per site, per pick | from sizing | User override for a single site | ✅ |
| Minimum spacing between picks | one value per class, larger for DC (still to set) | Spacing rule (§9) | ✅ rule / ❓ values |
| Hide low-confidence candidates | off | Removes candidates with the "Low confidence" flag (demand §7; §11) | ❓ |
| Minimum usage per site | none; hours per point per day at the recommended size, one value per class | Skips candidates below it, even if budget is left (on top of the profit check, §6) | ✅ (23 Nov 2026) |
| Low-confidence distance | 2 km to the nearest station with usage data (until the error-vs-distance plot sets it, §7) | Which candidates get the "Low confidence" flag | ✅ (23 Nov 2026) |

## Future inputs (not in v1)

| Input | Default | What it would change |
|---|---|---|
| Own operator group | none (feed operator mix, §4) | Predictions as if this operator group built the site |

## Not user input in v1

- **Optimizer mode:** profit maximization only. Accessibility and hybrid (λ slider) come later (§11).
- **Sizing target:** none; points follow from the marginal-pair rule and the cost values (§4). The "Occupancy level" setting (Comfortable / Standard / Lean) was removed with the old sizing rule (9 Dec 2026).
- **AC/DC per site:** set by the context rule (§3), not by the user.
- **Model settings** (features, buffers, CV) are fixed in the pipeline.
