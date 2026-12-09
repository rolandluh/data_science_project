// v2 sizing, profit check and greedy optimizer (decision record v2 §5, §9). Pure functions, no DOM:
// the page (app.js) and the consistency test (tests/js/run_optimizer.mjs, compared with src/optimize.py) use the same code.
// Any change here must be made in src/optimize.py too; python -m pytest tests/test_optimize.py checks both agree.

export const REFERENCE_POINTS = 2; // a prediction is occupancy at 2 points (§5 step 1)
export const M_PER_DEG_LAT = 110540;
export const mPerDegLon = (lat) => 111320 * Math.cos((lat * Math.PI) / 180);
// Bucket scale for the spacing check: metres per degree of longitude at 50° N (north edge of BW), so a bucket is never
// narrower than the spacing anywhere in BW and checking the 3 x 3 neighbouring buckets finds every close pick.
const LON_SCALE = mPerDegLon(50);

export function distanceM(lat1, lon1, lat2, lon2) {
  const dy = (lat1 - lat2) * M_PER_DEG_LAT;
  const dx = (lon1 - lon2) * mPerDegLon((lat1 + lat2) / 2);
  return Math.hypot(dx, dy);
}

// Share of the investment paid per year (annuity); rate 0 gives straight-line 1 / years
export function annuityFactor(rate, years) {
  return rate === 0 ? 1 / years : rate / (1 - (1 + rate) ** -years);
}

// Economics of one site with n points. occ2 = predicted occupancy per point at 2 points; c = cost settings of the
// build type: { site_eur, grid_eur_per_kw, grid_free_kw, kw_per_point, point_eur, running_eur, lifetime, rate,
// delivered_kw, price, energy, quota }; u = target utilization of the class.
export function economics(occ2, n, c, u) {
  const demand = occ2 * REFERENCE_POINTS * 24; // point-hours per day
  const served = Math.min(demand, n * 24 * u); // H(n)
  const kwhPerDay = served * c.delivered_kw;
  const sales = kwhPerDay * (c.price + c.quota) * 365;
  const energyCost = kwhPerDay * c.energy * 365;
  const margin = sales - energyCost; // annual revenue in v2 §9 (m x H x 365)
  const investment = c.site_eur + c.grid_eur_per_kw * Math.max(0, n * c.kw_per_point - c.grid_free_kw) + c.point_eur * n;
  const running = c.running_eur * n;
  const annualCost = investment * annuityFactor(c.rate, c.lifetime) + running;
  const profit = margin - annualCost;
  const cashflow = margin - running;
  return {
    n, demand, served, hoursPerPoint: served / n, kwhPerDay, sales, energyCost, margin, investment, running, annualCost,
    profit, payback: cashflow > 0 ? investment / cashflow : null,
  };
}

// Points by the target-utilization rule, capped, then the profit check: drop the last pair while it does not add profit.
// An override (user's own point count) skips the rule and the check.
export function sizeSite(occ2, c, u, maxPoints, override = null) {
  if (override) return { ...economics(occ2, override, c, u), rule: null, capped: false, dropped: 0, override: true };
  const demand = occ2 * REFERENCE_POINTS * 24;
  const rule = Math.max(2, 2 * Math.ceil(demand / (2 * 24 * u)));
  const capped = rule > maxPoints;
  let n = Math.max(2, Math.min(rule, maxPoints));
  let best = economics(occ2, n, c, u);
  let dropped = 0;
  while (n > 2) {
    const smaller = economics(occ2, n - 2, c, u);
    if (best.profit > smaller.profit) break;
    n -= 2;
    best = smaller;
    dropped++;
  }
  return { ...best, rule, capped, dropped, override: false };
}

// Greedy optimizer for one class (v2 §9). cands: [{ id, lat, lon, occ }] already filtered to the class and area.
// s: { cost, u, maxPoints, spacing, budget, overrides (Map id -> points, optional) }.
// Rank by annual profit / investment (ties: lower id first); skip a candidate within the spacing of an earlier pick;
// skip one whose investment no longer fits; candidates with profit <= 0 are never picked.
export function optimize(cands, s) {
  const overrides = s.overrides || new Map();
  const result = { budget: s.budget, used: 0, picks: [], inArea: cands.length, profitable: 0, skippedSpacing: 0, skippedBudget: 0 };
  const scored = [];
  for (const cand of cands) {
    const site = sizeSite(cand.occ, s.cost, s.u, s.maxPoints, overrides.get(cand.id) || null);
    if (site.profit > 0) scored.push({ cand, site, ratio: site.profit / site.investment });
  }
  result.profitable = scored.length;
  if (!(s.budget > 0) || !scored.length) return result;
  scored.sort((a, b) => b.ratio - a.ratio || a.cand.id - b.cand.id);
  const cheapest = Math.min(...scored.map((x) => x.site.investment));
  const cellM = Math.max(s.spacing, 1);
  const grid = new Map();
  const key = (gx, gy) => `${gx},${gy}`;
  let remaining = s.budget;
  for (const { cand, site, ratio } of scored) {
    if (remaining < cheapest) break;
    const gx = Math.floor((cand.lon * LON_SCALE) / cellM);
    const gy = Math.floor((cand.lat * M_PER_DEG_LAT) / cellM);
    let tooClose = false;
    if (s.spacing > 0) {
      for (let dx = -1; dx <= 1 && !tooClose; dx++) {
        for (let dy = -1; dy <= 1 && !tooClose; dy++) {
          const bucket = grid.get(key(gx + dx, gy + dy));
          if (bucket) tooClose = bucket.some((p) => distanceM(cand.lat, cand.lon, p.lat, p.lon) < s.spacing);
        }
      }
    }
    if (tooClose) {
      result.skippedSpacing++;
      continue;
    }
    if (site.investment > remaining) {
      result.skippedBudget++;
      continue;
    }
    remaining -= site.investment;
    result.picks.push({ ...site, id: cand.id, lat: cand.lat, lon: cand.lon, occ: cand.occ, ratio });
    const k = key(gx, gy);
    if (!grid.has(k)) grid.set(k, []);
    grid.get(k).push(cand);
  }
  result.used = s.budget - remaining;
  return result;
}
