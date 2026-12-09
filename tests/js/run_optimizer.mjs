// Runs app/js/optimizer.js on a JSON case and prints the result as JSON (used by tests/test_optimize.py).
// Usage: node tests/js/run_optimizer.mjs case.json
import { readFileSync } from "node:fs";
import { optimize, sizeSite, annuityFactor } from "../../app/js/optimizer.js";

const input = JSON.parse(readFileSync(process.argv[2], "utf8"));
const s = { ...input.settings, overrides: new Map(Object.entries(input.settings.overrides || {}).map(([k, v]) => [Number(k), v])) };
const sized = input.sizing.map(([occ, max]) => sizeSite(occ, s.cost, s.u, max));
process.stdout.write(JSON.stringify({ result: optimize(input.cands, s), sized, annuity: annuityFactor(0.04, 8) }));
