// Erlang marginal-pair sizing over the lifetime and the greedy optimizer (optimizer_v1 §4-§6). Pure functions, no DOM:
// the page (app.js) and the consistency test (tests/js/run_optimizer.mjs, compared with src/optimize.py) use the same code.
// Any change here must be made in src/optimize.py too; python -m pytest tests/test_optimize.py checks both agree.
//
// A candidate carries its offered demand D (point-hours per average day today, backed out by the pipeline from the
// predicted occupancy at 2 points) and its Kreis. Served point-hours per day at n points follow the Erlang loss model
// over 48 hour slots (24 weekday, 24 weekend; profile from src/extract_profile.py); demand grows by g_t per year.
// Lifetime profit NPV(n) = sum_t (365 m S_n(D g_t) - n O_p) / (1 + r)^t - I(n); the size is the n in {2, 4, .., cap}
// with the highest NPV. Served curves do not depend on costs, so the page caches them per candidate (s.cache).

export const REFERENCE_POINTS = 2; // a prediction is occupancy at 2 points
export const BASE_YEAR = 2026; // year of the prediction; t = 1 is the first year of operation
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

export const lifetimeYears = (c) => Math.max(1, Math.round(c.lifetime));
export const marginPerHour = (c) => c.delivered_kw * (c.price + c.quota - c.energy); // € per served point-hour
export const investment = (n, c) => c.site_eur + c.grid_eur_per_kw * Math.max(0, n * c.kw_per_point - c.grid_free_kw) + c.point_eur * n;

export function discount(c) {
  return Float64Array.from({ length: lifetimeYears(c) }, (_, t) => (1 + c.rate) ** -(t + 1));
}

// Sizes the rule may choose: pairs up to the cap (the cap itself when it is below 2)
export function sizes(maxPoints) {
  if (maxPoints < 2) return [Math.max(1, Math.trunc(maxPoints))];
  const out = [];
  for (let n = 2; n <= maxPoints; n += 2) out.push(n);
  return out;
}

// 48 hour slots of a class from sizing.json: profile values w and day weights
export function hourSlots(sizing, type) {
  const p = sizing.profiles[type];
  return {
    w: Float64Array.from([...p.weekday, ...p.weekend]),
    weight: Float64Array.from({ length: 48 }, (_, j) => (j < 24 ? sizing.day_weights.weekday : sizing.day_weights.weekend)),
  };
}

// Demand factor g_t for t = 1..years. growth: { on, rate, factors: { kreis: { "2030": f, "2035": f } } | null }.
// With factors for the candidate's Kreis: linear between BASE_YEAR (1.0) and the scenario years, held after the last.
export function growthPath(years, growth, kreis) {
  const g = new Float64Array(years);
  const factors = growth.on && growth.factors ? growth.factors[kreis] : null;
  let xs = null;
  let fs = null;
  if (factors) {
    xs = [BASE_YEAR, ...Object.keys(factors).map(Number).sort((a, b) => a - b)];
    fs = [1, ...xs.slice(1).map((y) => factors[String(y)])];
  }
  for (let t = 1; t <= years; t++) {
    if (!growth.on) g[t - 1] = 1;
    else if (!xs) g[t - 1] = (1 + growth.rate) ** t;
    else {
      const year = BASE_YEAR + t;
      let j = 1;
      while (j < xs.length - 1 && xs[j] < year) j++;
      g[t - 1] = year >= xs[xs.length - 1] ? fs[fs.length - 1]
        : fs[j - 1] + ((fs[j] - fs[j - 1]) * (year - xs[j - 1])) / (xs[j] - xs[j - 1]);
    }
  }
  return g;
}

// Served point-hours per average day: Float64Array, index t * (nTop + 1) + n (year t, n points)
export function servedCurves(D, g, slots, nTop) {
  const K = nTop + 1;
  const S = new Float64Array(g.length * K);
  for (let t = 0; t < g.length; t++) {
    for (let j = 0; j < 48; j++) {
      const A = D * g[t] * slots.w[j];
      let B = 1;
      for (let k = 1; k <= nTop; k++) {
        B = (A * B) / (k + A * B);
        S[t * K + k] += slots.weight[j] * (A * (1 - B));
      }
    }
  }
  return S;
}

// Served point-hours per day in every year for a fixed number of points (valuation window). path: demand factor per year of
// the page's scenario. It is tilted so that demand grows by `rate` per year on average; the scenario's own average rate
// therefore gives exactly the scenario.
export function servedPerYear(demand, points, path, rate, slots) {
  const years = path.length;
  const tilt = (1 + rate) / path[years - 1] ** (1 / years);
  const curves = servedCurves(demand, path.map((factor, t) => factor * tilt ** (t + 1)), slots, points);
  return Array.from({ length: years }, (_, t) => curves[t * (points + 1) + points]);
}

// Curves are first computed up to FIRST_TOP points and extended only when needed. Exact, not an approximation: served
// point-hours are concave in the number of points (Erlang) and costs are linear or convex in it, so lifetime profit and
// year-5 profit are concave in n. A scan over 2, 4, 6, .. can stop at the first size that is not better, and gives the
// same first maximum as the full scan in src/optimize.py. Most sites stop at 2, so this saves about two thirds of the work.
const FIRST_TOP = 4;

// Curves of one candidate, from s.cache (Map id -> entry) when growth, lifetime and cap did not change.
// entry: { key, fullTop (Python's n_top), nTop (points computed so far), g, curves (index t * (nTop + 1) + n) }
export function curvesFor(cand, s) {
  const override = s.overrides ? s.overrides.get(cand.id) || 0 : 0;
  const fullTop = Math.max(s.maxPoints, override) + 2;
  const years = lifetimeYears(s.cost);
  const g = growthPath(years, s.growth, cand.kreis);
  const key = `${fullTop}|${g.join(",")}`;
  const hit = s.cache ? s.cache.get(cand.id) : null;
  if (hit && hit.key === key) return hit;
  const nTop = Math.min(fullTop, Math.max(FIRST_TOP, override + 2));
  const entry = { key, fullTop, nTop, g, demand: cand.demand, slots: s.slots, curves: servedCurves(cand.demand, g, s.slots, nTop) };
  if (s.cache) s.cache.set(cand.id, entry);
  return entry;
}

// Make sure the curves of an entry reach `top` points (recomputes up to the full top; rare)
function ensureTop(e, top) {
  if (top <= e.nTop || e.nTop >= e.fullTop) return;
  e.nTop = e.fullTop;
  e.curves = servedCurves(e.demand, e.g, e.slots, e.nTop);
}

// Discount factors and margin of a cost setting, computed once per settings object
const econCache = new WeakMap();
function econ(c) {
  let x = econCache.get(c);
  if (!x) {
    const disc = discount(c);
    x = { disc, sumDisc: disc.reduce((a, b) => a + b, 0), m: marginPerHour(c) };
    econCache.set(c, x);
  }
  return x;
}

// Lifetime profit at n points as in the size choice (same operation order as optimize.npv_table)
function npvAt(e, n, c) {
  ensureTop(e, n);
  const { disc, sumDisc, m } = econ(c);
  const K = e.nTop + 1;
  let v = 0;
  for (let t = 0; t < disc.length; t++) v += e.curves[t * K + n] * disc[t];
  return 365 * m * v - n * c.running_eur * sumDisc - investment(n, c);
}

// Size to build now: highest NPV over sizes(cap) (first maximum = smaller n on ties), or the user's override.
// The scan stops at the first size that is not better (NPV is concave in n, see FIRST_TOP).
export function bestSize(e, cand, s) {
  const c = s.cost;
  const override = s.overrides ? s.overrides.get(cand.id) || 0 : 0;
  let n = override;
  let npv = override ? npvAt(e, override, c) : -Infinity;
  if (!override) {
    for (const k of sizes(s.maxPoints)) {
      const v = npvAt(e, k, c);
      if (v > npv) { npv = v; n = k; } else break;
    }
  }
  return { n, npv, investment: investment(n, c), override: Boolean(override) };
}

// All outputs of one candidate at n points (same as optimize.site_detail)
export function siteDetail(e, cand, c, maxPoints, n, override) {
  const L = lifetimeYears(c);
  ensureTop(e, n + 2); // pairs, expansion year and the cap check look one pair ahead
  const K = e.nTop + 1;
  const { disc, sumDisc, m } = econ(c);
  const a = annuityFactor(c.rate, L);
  const S = (t, k) => e.curves[t * (e.nTop + 1) + k]; // reads the layout live: the grid-size scan may extend the curves
  const inv = investment(n, c);
  const cash = Array.from({ length: L }, (_, t) => 365 * m * S(t, n) - n * c.running_eur);
  const npv = cash.reduce((sum, x, t) => sum + x * disc[t], 0) - inv;
  const served = S(0, n);
  const demand = cand.demand * e.g[0];
  const kwhPerDay = served * c.delivered_kw;
  let payback = null;
  let cum = 0;
  for (let t = 0; t < L; t++) {
    const before = cum;
    cum += cash[t];
    if (cum >= inv) {
      if (cash[t] > 0) payback = t + (inv - before) / cash[t];
      break;
    }
  }
  let expansionYear = null;
  if (n + 2 <= maxPoints && n + 2 < K) {
    const need = (investment(n + 2, c) - inv) * a + 2 * c.running_eur;
    for (let t = 0; t < L; t++) {
      if (365 * m * (S(t, n + 2) - S(t, n)) >= need) { expansionYear = t + 1; break; }
    }
  }
  const ns = sizes(maxPoints);
  let capped = false;
  if (!override && n === ns[ns.length - 1] && n + 2 < K) {
    const next = Array.from({ length: L }, (_, t) => 365 * m * S(t, n + 2) - (n + 2) * c.running_eur)
      .reduce((sum, x, t) => sum + x * disc[t], 0) - investment(n + 2, c);
    capped = next > npv;
  }
  const gridYear = Math.min(4, L - 1); // year 5, or the last year of a shorter lifetime
  let gridPoints = ns[0];
  let bestAnnual = -Infinity;
  for (const k of ns) { // concave in k: stop at the first size that is not better (same first maximum as the full scan)
    if (k > e.nTop) ensureTop(e, k);
    const annual = 365 * m * S(gridYear, k) - k * c.running_eur - investment(k, c) * a;
    if (annual > bestAnnual) { bestAnnual = annual; gridPoints = k; } else break;
  }
  const pairs = [];
  const top = Math.min(e.nTop, Math.max(n, Math.min(n + 2, maxPoints)));
  for (let k = 2; k <= top; k += 2) {
    let value = 0;
    for (let t = 0; t < L; t++) value += 365 * m * (S(t, k) - S(t, k - 2)) * disc[t];
    const cost = investment(k, c) - (k > 2 ? investment(k - 2, c) : 0) + 2 * c.running_eur * sumDisc;
    pairs.push({ k, rescued1: S(0, k) - S(0, k - 2), rescuedL: S(L - 1, k) - S(L - 1, k - 2), value, cost, pays: value >= cost });
  }
  return {
    n, npv, profit: npv * a, investment: inv, ratio: inv > 0 ? npv / inv : 0,
    demand, served, hoursPerPoint: served / n, turnAway: demand > 0 ? 1 - served / demand : 0,
    kwhPerDay, sales: kwhPerDay * (c.price + c.quota) * 365, energyCost: kwhPerDay * c.energy * 365,
    margin: 365 * m * served, running: n * c.running_eur, annualCost: inv * a + n * c.running_eur,
    capped, payback, expansionYear, gridPoints, pairs, sat: Boolean(cand.sat), override: Boolean(override), years: L,
  };
}

// One candidate sized and priced (for popups of candidates that are not picks)
export function sizeSite(cand, s) {
  const e = curvesFor(cand, s);
  const { n, override } = bestSize(e, cand, s);
  return siteDetail(e, cand, s.cost, s.maxPoints, n, override);
}

// Greedy optimizer for one class (optimizer_v1 §6). cands: [{ id, lat, lon, demand, sat, kreis }] already filtered to
// the class, the area and the existing-station rule. s: { cost, slots, growth, maxPoints, spacing, budget,
// overrides (Map id -> points, optional), cache (Map, optional) }. Rank by NPV / investment (ties: lower id first);
// skip a candidate within the spacing of an earlier pick; skip one whose investment no longer fits; candidates with
// NPV <= 0 are never picked.
export function optimize(cands, s) {
  const result = { budget: s.budget, used: 0, picks: [], inArea: cands.length, profitable: 0, skippedSpacing: 0, skippedBudget: 0 };
  const scored = [];
  for (const cand of cands) {
    const e = curvesFor(cand, s);
    const best = bestSize(e, cand, s);
    if (best.npv > 0) scored.push({ cand, e, best, ratio: best.npv / best.investment });
  }
  result.profitable = scored.length;
  if (!(s.budget > 0) || !scored.length) return result;
  scored.sort((a, b) => b.ratio - a.ratio || a.cand.id - b.cand.id);
  let cheapest = Infinity;
  for (const x of scored) cheapest = Math.min(cheapest, x.best.investment);
  result.cheapest = cheapest; // for the message when the budget is too small
  const cellM = Math.max(s.spacing, 1);
  const grid = new Map();
  const key = (gx, gy) => `${gx},${gy}`;
  let remaining = s.budget;
  for (const { cand, e, best } of scored) {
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
    if (best.investment > remaining) {
      result.skippedBudget++;
      continue;
    }
    remaining -= best.investment;
    result.picks.push({ ...siteDetail(e, cand, s.cost, s.maxPoints, best.n, best.override), id: cand.id, lat: cand.lat, lon: cand.lon });
    const k = key(gx, gy);
    if (!grid.has(k)) grid.set(k, []);
    grid.get(k).push(cand);
  }
  result.used = s.budget - remaining;
  return result;
}
