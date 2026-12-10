// Runs app/js/optimizer.js on a JSON case and prints the result as JSON (used by tests/test_optimize.py).
// Usage: node tests/js/run_optimizer.mjs case.json
// case.json: { cands: [{ id, lat, lon, demand, sat, kreis }], settings: { cost, slots: { w: [48], weight: [48] }, growth,
// maxPoints, spacing, budget, overrides: { id: points } } }
import { readFileSync } from "node:fs";
import { optimize } from "../../app/js/optimizer.js";

const input = JSON.parse(readFileSync(process.argv[2], "utf8"));
const settings = input.settings;
const s = {
  ...settings,
  slots: { w: Float64Array.from(settings.slots.w), weight: Float64Array.from(settings.slots.weight) },
  overrides: new Map(Object.entries(settings.overrides || {}).map(([k, v]) => [Number(k), v])),
  cache: new Map(),
};
const first = optimize(input.cands, s);
const again = optimize(input.cands, s); // second run uses the cache and must give the same result
if (JSON.stringify(first) !== JSON.stringify(again)) throw new Error("cached run differs from the first run");
process.stdout.write(JSON.stringify({ result: first }));
