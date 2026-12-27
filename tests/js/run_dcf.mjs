// Runs the valuation of app/js/dcf.js on a JSON case and prints the result as JSON (used by tests/test_dcf.py).
// Usage: node tests/js/run_dcf.mjs case.json      case.json: { site: { points, served: [..], cost }, finance: { changed values } }
import { readFileSync } from "node:fs";
import { FINANCE, valuation } from "../../app/js/dcf.js";

const { site, finance } = JSON.parse(readFileSync(process.argv[2], "utf8"));
process.stdout.write(JSON.stringify(valuation(site, { ...FINANCE, ...finance })));
