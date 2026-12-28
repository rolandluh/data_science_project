// Turns a sentence such as "top 5 fast chargers 5 km around Stuttgart, 2 million" into settings of the page, in German
// and English and with typing mistakes. No language model: key words, numbers and the names of towns and Landkreise.
// The answer has the same fields as the language model trained in ai/train_assistant.ipynb, so the model can replace it:
// { action: "search" | "other", place, radius_km, kreise: [], charger: "ac" | "dc" | "both", budget_eur, budget_ac_eur,
//   budget_dc_eur, count }, and here also second_place: another town, to compare with. Fields that were not mentioned are missing.

// Spelling without special letters: "Tübingen", "Tuebingen" and "Tubingen" are the same (as in app.js)
export const fold = (text) => text.trim().toLowerCase().replace(/ß/g, "ss").replace(/ä|ae/g, "a").replace(/ö|oe/g, "o").replace(/ü|ue/g, "u");

// Number of typing mistakes between two words (missing, extra, wrong or swapped letters)
export function mistakes(a, b) {
  const d = Array.from({ length: a.length + 1 }, (_, i) => [i]);
  for (let j = 1; j <= b.length; j++) d[0][j] = j;
  for (let i = 1; i <= a.length; i++) {
    for (let j = 1; j <= b.length; j++) {
      const same = a[i - 1] === b[j - 1] ? 0 : 1;
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + same);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
    }
  }
  return d[a.length][b.length];
}
const allowed = (word) => (word.length >= 9 ? 2 : word.length >= 5 ? 1 : 0);

const NUMBER_WORDS = {};
["zwei drei vier fünf sechs sieben acht neun zehn", "two three four five six seven eight nine ten"]
  .forEach((words) => words.split(" ").forEach((word, i) => { NUMBER_WORDS[word] = String(i + 2); }));

// Words that are corrected when they are misspelled
const KEY_WORDS = ("radius umkreis budget million millionen tausend thousand kilometer kilometre euros normal langsam schnell schnelllader schnellladen " +
  "normallader charger chargers charging station stations stationen standort standorte ladesäule ladesäulen landkreis stadtkreis beide around within").split(" ");
// Ordinary words that look like a misspelled town
const NOT_A_TOWN = new Set(("bitte besten beste gerne gute guten zeige zeigen suche suchen finde finden stellen stelle orte plätze ladeplätze profit " +
  "gewinn please places place sites spots locations location chargers charger slower faster small large great there where which should would " +
  "could about price money investment first second third erste ersten zweite last letzte save speichern remove cheaper cheapest billiger double doppelt " +
  "half again better other another andere anderen compare vergleiche busiest usage hours payback together zusammen insgesamt money details standard default start mitte nähe karte bauen build building ausgeben spend maximal minimal").split(" ").map(fold));

const ABOUT_SITES = /standort|lade|laden|site|charg|spot|location|platz|plätze|stelle|orte|place|\btop\b|\bbest|umkreis|radius|\bkm\b|budget/;
const EXPLAIN = /unterschied|difference|bedeute|\bmeans?\b|funktionier|\bhow (?:do|does|is|are|can)\b|\bwie (?:wird|werden|viel|kommt|geht)\b|steuer|\btax|\bwarum\b|\bwhy\b|\bwho\b|\bwer\b|account|konto|\bhow long\b|\balready\b|\bbereits\b|\bpoem\b|gedicht|\bjoke\b|\bwitz/;
const AMOUNT = /(\d[\d.,]*)\s?(mio|million|m\b|k\b|tausend|thousand)?/g;

const WHOLE_STATE = /\b(?:whole|entire|all(?: of)?(?: the)?|ganz(?:e[nmrs]?)?)\s+(?:of\s+)?(?:baden[\s-]*w|bw\b|state\b|land\b)|\beverywhere\b|überall|landesweit/;
const TOWN_FACTS = /\b(?:bigger|larger|smaller|older|nicer|prettier|größer|grösser|kleiner|älter|schöner)\b.*\b(?:than|als)\b/; // about the towns, not about sites
const LIVING = /^(?:is|how|who|when|which|what|wie|wer|wann|was|welche\p{L}*|ist)\s(?!about|ist mit)/u; // "Which hotel in Ulm is good?"

// Words of a text the way town names are compared: "Lahr/Schwarzwald" -> "lahr schwarzwald"
const wordsOf = (text) => text.split(/[^\p{L}\p{N}.-]+/u).map((word) => fold(word.replace(/^[.-]+|[.-]+$/g, ""))).filter(Boolean);
const decimal = (text) => Number(text.replace(",", "."));
function amount(match) {
  const number = match[1].replace(/[.,]+$/, "");
  const unit = match[2] || "";
  if (unit.startsWith("m")) return decimal(number) * 1e6;
  return Number(number.replace(/[.,]/g, "")) * (unit ? 1000 : 1);
}

// places: labels as on the page, "Aach" or "Name (Kreis)"; kreise: [{ name, type: "Landkreis" | "Stadtkreis" }]
export function createReader(places, kreise) {
  const byName = new Map(); // written name -> labels of the towns it can mean
  const add = (name, label) => {
    const key = wordsOf(name).join(" ");
    if (!byName.has(key)) byName.set(key, new Set());
    byName.get(key).add(label);
  };
  places.forEach((label) => {
    add(label, label);
    add(label.replace(/ \(.*\)$/, ""), label);
  });
  // Short forms such as "Freiburg" for "Freiburg im Breisgau", unless a town has exactly that name
  const full = new Set(byName.keys());
  places.forEach((label) => {
    const name = label.replace(/ \(.*\)$/, "");
    [name.split(/\/| (?:am|an|im|in|bei|ob|unter|vor|auf|der|a\.)(?: |$)/)[0], name.split("-")[0]].forEach((short) => {
      if (short.length >= 4 && short !== "Baden" && !full.has(wordsOf(short).join(" "))) add(short, label);
    });
  });
  const longest = Math.max(...[...byName.keys()].map((name) => name.split(" ").length));
  const townNames = [...byName.keys()].filter((name) => name.length >= 5);

  // Labels of the towns a piece of text can mean (several for "Weil"), empty if there is none
  function findTowns(text) {
    const words = wordsOf(text);
    for (let n = Math.min(longest, words.length); n > 0; n--) {
      for (let i = 0; i + n <= words.length; i++) {
        const found = byName.get(words.slice(i, i + n).join(" "));
        if (found) return [...found];
      }
    }
    let best = null; // no exact name: the one with the fewest typing mistakes
    words.forEach((word) => {
      if (word.length < 5 || NOT_A_TOWN.has(word) || KEY_WORDS.some((key) => mistakes(word, fold(key)) <= allowed(word))) return;
      townNames.forEach((name) => {
        if (name[0] !== word[0] || Math.abs(name.length - word.length) > 2) return;
        const wrong = mistakes(word, name);
        if (wrong <= allowed(word) && (!best || wrong < best.wrong)) best = { wrong, name };
      });
    });
    return best ? [...byName.get(best.name)] : [];
  }

  // A second town as in "Tübingen und Reutlingen": the page can search around only one, so the chat compares them
  function secondTown(text, first) {
    for (const m of text.matchAll(/(?:\bund|\band|\boder|\bor|\bvs\.?|\bthan|\bals|\bwith|\bmit|,|&|\+)\s*(?:in |around |um )?([\p{L}-]{3,})/gu)) {
      const found = byName.get(wordsOf(m[1]).join(" "));
      if (found && !found.has(first)) return [...found][0];
    }
    return null;
  }

  // Index of the Kreis; "Kreis Karlsruhe" means the Landkreis unless the text says Stadtkreis
  function findKreis(name, type) {
    const query = fold(name);
    const order = kreise.map((k, i) => ({ i, name: fold(k.name), first: k.type === (type || "Landkreis") ? 0 : 1 })).sort((a, b) => a.first - b.first);
    const hit = order.find((k) => k.name === query || k.name.startsWith(`${query} `) || k.name.startsWith(`${query}-`))
      || order.find((k) => query.length >= 5 && mistakes(query, k.name) <= allowed(query));
    return hit ? hit.i : null;
  }

  function findKreise(text) {
    const found = new Set();
    const keep = (name, type) => {
      const i = name && findKreis(name, type);
      if (i !== null && i !== undefined && i !== "") found.add(i);
      return i;
    };
    // "Landkreis A", "Landkreise A und B", "district of A"
    const named = /(stadtkreis|landkreis|kreis|district of|districts of|lk)(?:e|en)?\s+([\p{L}-]+)(?:\s*(?:,|und|and)\s+(?!im\b|in\b|district|(?:stadt|land)?kreis)([\p{L}-]+))?/gu;
    for (const m of text.matchAll(named)) {
      const type = m[1] === "stadtkreis" ? "Stadtkreis" : "Landkreis";
      keep(m[2], type);
      if (/kreise|districts/.test(m[0])) keep(m[3], type);
    }
    // "Ortenaukreis", "Rems-Murr-Kreis"
    for (const m of text.matchAll(/[\p{L}-]{3,}kreis(?!\p{L})/gu)) if (!/^(?:land|stadt|um)kreis$/.test(m[0])) keep(m[0]);
    return [...found];
  }

  // asked: what the page asked for just before ("place", "radius", "charger", "budget"), so that "5" alone is understood
  function read(question, asked = "") {
    let text = question.toLowerCase().replace(/\p{L}+/gu, (word) => {
      if (NUMBER_WORDS[word]) return NUMBER_WORDS[word];
      if (word.length < 5 || KEY_WORDS.includes(word) || byName.has(fold(word))) return word;
      return KEY_WORDS.find((key) => key[0] === word[0] && mistakes(word, key) <= allowed(word)) || word;
    });
    text = text.replace(/\bbaden[\s-]*w\p{L}+/gu, " ").replace(/\bhal(?:f a|be) million\p{L}*/gu, "500000");
    const out = { action: "search" };
    let rest = text;

    const kreisIds = findKreise(text);
    if (kreisIds.length) out.kreise = kreisIds;
    else {
      const towns = findTowns(text);
      if (towns.length) out.place = towns.length === 1 ? towns[0] : towns;
      const second = towns.length === 1 && secondTown(text, towns[0]);
      if (second) out.second_place = second;
      if (!towns.length && WHOLE_STATE.test(question.toLowerCase())) out.kreise = kreise.map((_, i) => i);
    }

    const radius = text.match(/(\d+(?:[.,]\d+)?)\s?(?:km\b|kilomet)/) || text.match(/(?:radius|umkreis)\s(?:von\s|of\s|is\s|=\s)?(\d+(?:[.,]\d+)?)(?![\d.,]*\s?(?:mio|mill|k\b|€|euro))/)
      || (asked === "radius" && text.match(/(\d+(?:[.,]\d+)?)/));
    if (radius && decimal(radius[1]) > 0) {
      out.radius_km = decimal(radius[1]);
      rest = rest.replace(radius[0], " ");
    }

    // Budgets, each with the charger type written next to it
    const budgets = [...rest.matchAll(AMOUNT)].map((m) => ({ value: amount(m), start: m.index, end: m.index + m[0].length, text: m[0] }))
      .filter((b) => b.value >= (asked === "budget" ? 1000 : 10000));
    budgets.forEach((b, i) => {
      const after = rest.slice(b.end, budgets[i + 1]?.start).match(/^[^\d,.;]{0,14}?\b(?:for|für|in|on)?\s*\b(ac|dc)\b/);
      const before = rest.slice(budgets[i - 1]?.end || 0, b.start).match(/\b(ac|dc)\b[^\d,;]{0,14}$/);
      b.type = after?.[1] || before?.[1];
    });
    if (budgets.length >= 2) {
      const first = budgets[0].type || (budgets[1].type === "ac" ? "dc" : "ac");
      out[`budget_${first}_eur`] = budgets[0].value;
      out[`budget_${first === "ac" ? "dc" : "ac"}_eur`] = budgets[1].value;
    } else if (budgets.length) out.budget_eur = budgets[0].value;
    budgets.forEach((b) => { rest = rest.replace(b.text, " "); });

    // The number that is neither radius nor budget; "10 years" or "4 points" is not a number of sites
    rest = rest.replace(/\d+\s*(?:years?|jahre?n?|months?|monate?n?|hours?|stunden?|minutes?|minuten?|points?|ladepunkte?n?|%|percent|prozent|kw)(?!\p{L})/gu, " ");
    const count = asked !== "budget" && (rest.match(/(?<![\d.,])(\d{1,2})(?![\d.,]*\d)/) || rest.match(/\b(?:nur|only|genau|exactly|for) (?:one|einen?)\b|\bone (?:site|fast|slow|charger)/));
    if (count) out.count = Number(count[1] || 1);
    if (out.count === 0) delete out.count;

    const ac = /\bac\b|\bnormal|langsam|\bslow/.test(text);
    const dc = /\bdc\b|schnell|\bfast\b|\brapid/.test(text);
    if (/\bbeide|\bboth\b/.test(text) || (ac && dc)) out.charger = "both";
    else if (ac || dc) out.charger = ac ? "ac" : "dc";

    const found = Object.keys(out).filter((key) => key !== "action");
    const details = found.filter((key) => key !== "charger" && key !== "place");
    if (!asked && !details.length && EXPLAIN.test(text)) return { action: "other" };
    if (!asked && out.second_place && TOWN_FACTS.test(question.toLowerCase())) return { action: "other" };
    if (!asked && found.length === 1 && out.place && !out.second_place && LIVING.test(text) && !ABOUT_SITES.test(text)) return { action: "other" };
    if (!found.length && !ABOUT_SITES.test(text)) return { action: "other" };
    return out;
  }
  return read;
}
