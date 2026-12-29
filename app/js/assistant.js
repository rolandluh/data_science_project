// The trained language model as a helper of the chat (src/assistant.py). The rules of js/understand.js read every message
// first; the model is asked only if words are left that they do not know. Its answer is checked: a town must exist and a
// number must be in the message. Without the model, or if it is slow or busy, the rules answer alone.
import { fold, mistakes } from "./understand.js";

const URL_ASSISTANT = "/api/assistant";
const TIMEOUT_MS = 9000;

// Words that change nothing in the settings. Any other unknown word makes a message "unclear"
const PLAIN = new Set(("a an the and or in at of to for from on with within around near by is are be can could would should will you u me my i we us it this that " +
  "please pls top best good give show find search want need like build get some new only just now also too then what about km kilometers kilometer euro euros eur budget radius " +
  "charger chargers charging station stations site sites place places ac dc fast slow normal both million millions thousand k m mio " +
  "der die das ein eine einen und oder im um bei mit fur von zu zum zur ist sind kann ich du wir mir uns bitte beste besten gute zeig zeige finde suche will mochte brauche " +
  "neue nur jetzt auch noch kilometer umkreis standort standorte ladesaule ladesaulen ladestation ladestationen schnell schnelllader schnellladen langsam normallader " +
  "beide millionen tausend landkreis stadtkreis kreis").split(" ").map(fold));

/** Are there words the rules did not use? names: the towns and Landkreise they found */
export function unclear(text, names = []) {
  const known = names.flatMap((name) => fold(name).split(/[^\p{L}]+/u)).filter(Boolean);
  const words = fold(text).split(/[^\p{L}]+/u).filter((word) => word.length > 1);
  return words.some((word) => !PLAIN.has(word) && !known.some((name) => mistakes(word, name) <= (name.length >= 9 ? 2 : name.length >= 5 ? 1 : 0)));
}

const NUMBERS = { ein: 1, eine: 1, one: 1, two: 2, zwei: 2, three: 3, drei: 3, four: 4, vier: 4, five: 5, fünf: 5, six: 6, sechs: 6, seven: 7, sieben: 7,
  eight: 8, acht: 8, nine: 9, neun: 9, ten: 10, zehn: 10, eleven: 11, elf: 11, twelve: 12, zwölf: 12, dozen: 12, dutzend: 12, fifteen: 15, fünfzehn: 15,
  twenty: 20, zwanzig: 20, thirty: 30, "dreißig": 30, fifty: 50, "fünfzig": 50, hundred: 100, hundert: 100, half: 0.5, halbe: 0.5, quarter: 0.25, viertel: 0.25, anderthalb: 1.5 };

// All numbers of a message, written with digits or as words; "11 kW" is a power and not a budget
function numbersIn(text) {
  const lower = text.toLowerCase().replace(/\d+\s*kw(?:h)?\b/g, " ");
  const found = [];
  for (const [digits] of lower.matchAll(/\d[\d.,]*/g)) {
    const number = digits.replace(/[.,]+$/, "");
    found.push(Number(number.replace(",", ".")), Number(number.replace(/[.,]/g, "")));
  }
  let last = 0;
  (lower.match(/\p{L}+/gu) || []).forEach((word) => {
    const key = Object.keys(NUMBERS).find((name) => word === name || (word.startsWith(name) && word.length - name.length <= 2));
    if (!key) return;
    found.push(NUMBERS[key]);
    if (NUMBERS[key] === 0.5 && last) found.push(last + 0.5); // "two and a half"
    last = NUMBERS[key];
  });
  return found.filter(Number.isFinite);
}

/** The answer of the model with the real names; everything that is not in the message is dropped */
export function checked(answer, text, read) {
  if (answer?.action !== "search") return { action: "other" };
  const out = { action: "search" };
  const numbers = numbersIn(text);
  const names = Array.isArray(answer.kreise) ? answer.kreise.map(String) : [];
  const kreise = names.flatMap((name) => read(/kreis|district/i.test(name) ? name : `Landkreis ${name}`, "place").kreise || []);
  if (kreise.length) out.kreise = [...new Set(kreise)];
  else if (typeof answer.place === "string") {
    const { place, kreise: region } = read(answer.place, "place");
    if (region) out.kreise = region;
    else if (place) out.place = place;
  }
  ["radius_km", "count"].forEach((key) => { if (answer[key] > 0 && numbers.includes(answer[key])) out[key] = answer[key]; });
  ["budget_eur", "budget_ac_eur", "budget_dc_eur"].forEach((key) => {
    const possible = numbers.some((number) => [1, 1e3, 1e6].some((unit) => Math.abs(number * unit - answer[key]) < 1));
    if (answer[key] >= 1000 && possible) out[key] = answer[key];
  });
  if (["ac", "dc"].includes(answer.charger)) out.charger = answer.charger; // the rules know every word for "both"; the model often guesses it
  return out;
}

/** Rules and model together: what the rules found stays, the model fills the gaps. asked: the page waits for this answer */
export function combine(rules, model, asked = "") {
  const area = (settings) => settings.place || settings.kreise;
  if (model.action === "other") {
    const sure = rules.kreise || rules.radius_km || rules.budget_eur || rules.budget_ac_eur || (rules.place && rules.charger);
    return asked || sure ? rules : { action: "other" };
  }
  if (rules.action === "other" && !area(model)) return rules;
  const { place, kreise, budget_eur, budget_ac_eur, budget_dc_eur, ...rest } = model;
  const out = { ...rest, ...rules, action: "search" };
  if (!area(rules)) Object.assign(out, kreise ? { kreise } : place ? { place } : {});
  if (!rules.budget_eur && !rules.budget_ac_eur) Object.entries({ budget_eur, budget_ac_eur, budget_dc_eur }).forEach(([key, value]) => { if (value) out[key] = value; });
  return out;
}

/** Settings that only the model found, as a sentence: the user must be able to see and correct a wrong guess */
export function understood(rules, both) {
  if (both.action !== "search") return "";
  const eur = (value) => `€${value.toLocaleString("en-GB")}`;
  const parts = [];
  const isNew = (key) => both[key] !== undefined && rules[key] === undefined;
  if (isNew("charger")) parts.push(both.charger === "dc" ? "fast charging (DC)" : "normal charging (AC)");
  if (isNew("radius_km")) parts.push(`${both.radius_km} km`);
  if (isNew("budget_eur")) parts.push(`budget ${eur(both.budget_eur)}`);
  if (isNew("budget_ac_eur")) parts.push(`${eur(both.budget_ac_eur)} for AC`);
  if (isNew("budget_dc_eur")) parts.push(`${eur(both.budget_dc_eur)} for DC`);
  if (isNew("count")) parts.push(`${both.count} sites`);
  return parts.length ? `I understood: ${parts.join(", ")}. If this is wrong, just write the right value.` : "";
}

/** Is the model running? */
export async function assistantIsOn() {
  try {
    const reply = await fetch(URL_ASSISTANT, { signal: AbortSignal.timeout(3000) });
    return reply.ok && (await reply.json()).on === true;
  } catch {
    return false;
  }
}

/** The raw answer of the model, or null */
export async function askAssistant(text) {
  try {
    const reply = await fetch(URL_ASSISTANT, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }), signal: AbortSignal.timeout(TIMEOUT_MS) });
    return reply.ok ? await reply.json() : null;
  } catch {
    return null;
  }
}
