// Runs js/combination.js and the merge of js/savedSites.js on a JSON case and prints the result (tests/test_combination.py).
// Usage: node tests/js/run_combination.mjs case.json      case.json: { sites: [{ points, served, cost, type, lat, lon }], finance, spacing, lists }
import { readFileSync } from "node:fs";
import { SCENARIOS, combine, overlaps, scaled } from "../../app/js/combination.js";
import { FINANCE, valuation } from "../../app/js/dcf.js";
import { distanceM } from "../../app/js/optimizer.js";
import { mergeSites } from "../../app/js/savedSites.js";

const { sites, finance, spacing, lists } = JSON.parse(readFileSync(process.argv[2], "utf8"));
const single = sites.map((site) => valuation(site, { ...FINANCE, ...finance }));
process.stdout.write(JSON.stringify({
  single, together: combine(single), overlaps: overlaps(sites, spacing, distanceM).map(({ a, b }) => [sites.indexOf(a), sites.indexOf(b)]),
  merged: mergeSites(...lists), expected: SCENARIOS.Expected,
  careful: sites.map((site) => scaled(site, { ...FINANCE, ...finance }, SCENARIOS.Careful)), factors: SCENARIOS.Careful,
}));
