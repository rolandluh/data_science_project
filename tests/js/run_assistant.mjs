// Checks an answer of the language model as the page does (used by tests/test_assistant.py). Reads { places, kreise, cases: [[text, answer]] }
import { readFileSync } from "node:fs";
import { checked, combine, unclear, understood } from "../../app/js/assistant.js";
import { createReader } from "../../app/js/understand.js";

const { places, kreise, cases } = JSON.parse(readFileSync(process.argv[2], "utf8"));
const read = createReader(places, kreise);
process.stdout.write(JSON.stringify(cases.map(([text, answer]) => ({ unclear: unclear(text, [read(text).place || []].flat()), out: combine(read(text), checked(answer, text, read)), shown: understood(read(text), combine(read(text), checked(answer, text, read))) }))));
