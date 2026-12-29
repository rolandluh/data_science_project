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
const AMOUNT = /(\d[\d.,]*)\s?(mio|million|m(?!\p{L})|k(?!\p{L})|tausend|thousand)?/gu;

const WHOLE_STATE = /\b(?:whole|entire|all(?: of)?(?: the)?|ganz(?:e[nmrs]?)?)\s+(?:of\s+)?(?:baden[\s-]*w|bw\b|state\b|land\b)|\beverywhere\b|überall|landesweit/;
const TOWN_FACTS = /\b(?:bigger|larger|smaller|older|nicer|prettier|größer|grösser|kleiner|älter|schöner)\b.*\b(?:than|als)\b/; // about the towns, not about sites
const LIVING = /^(?:is|how|who|when|which|what|wie|wer|wann|was|welche\p{L}*|ist)\s(?!about|ist mit)/u; // "Which hotel in Ulm is good?"

// Words of a text the way town names are compared: "Lahr/Schwarzwald" -> "lahr schwarzwald"
const wordsOf = (text) => text.split(/[^\p{L}\p{N}.-]+/u).map((word) => fold(word.replace(/^[.-]+|[.-]+$/g, ""))).filter(Boolean);
const unhyphen = (text) => text.replace(/-/g, " ");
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
    // "Baden-Baden" is also written "Baden Baden" and "BadenBaden"
    new Set([key, unhyphen(key), key.replace(/-/g, "")]).forEach((written) => {
      if (!byName.has(written)) byName.set(written, new Set());
      byName.get(written).add(label);
    });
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
  const twoWordNames = townNames.filter((name) => /^\S{4,} \S{4,}$/.test(name));

  // Landkreise that are not named after a town: "Ostalbkreis", "Rems-Murr-Kreis", "Breisgau-Hochschwarzwald". They are also
  // recognised without "Kreis" and hyphens. Names are compared without spaces; short is null for "Enz", which is too short
  const joined = (text) => wordsOf(unhyphen(text)).join("");
  const regions = kreise.map((k, i) => ({ i, name: k.name, full: joined(k.name), short: joined(k.name.replace(/-?kreis$/i, "")) }))
    .filter((k) => !byName.has(fold(k.name)) && (k.full !== k.short || k.name.includes("-")))
    .map((k) => ({ ...k, short: k.short.length >= 5 ? k.short : null }));
  // One to four words in a row, without the spaces between them
  function runs(text) {
    const words = wordsOf(unhyphen(text));
    return words.flatMap((_, i) => [1, 2, 3, 4].filter((n) => i + n <= words.length).map((n) => words.slice(i, i + n).join("")));
  }
  function findRegions(text) {
    const written = runs(text);
    const exact = regions.filter((k) => written.includes(k.full) || (k.short && written.includes(k.short)));
    if (exact.length) return exact.map((k) => k.i);
    let best = null; // "ostalbkries": only the complete name is corrected without asking
    regions.forEach((k) => written.forEach((run) => {
      if (Math.abs(run.length - k.full.length) > 2) return;
      const wrong = mistakes(run, k.full);
      if (wrong <= allowed(k.full) && (!best || wrong < best.wrong)) best = { wrong, i: k.i };
    }));
    return best ? [best.i] : [];
  }

  // Labels of the towns a piece of text can mean (several for "Weil"), empty if there is none
  function findTowns(text) {
    const words = wordsOf(text);
    const separate = wordsOf(unhyphen(text)); // "Bad-Krozingen" for "Bad Krozingen"
    for (const list of [words, separate]) {
      for (let n = Math.min(longest, list.length); n > 0; n--) {
        for (let i = 0; i + n <= list.length; i++) {
          const found = byName.get(list.slice(i, i + n).join(" "));
          if (found) return [...found];
        }
      }
    }
    let best = null; // no exact name: the one with the fewest typing mistakes
    const compare = (written, names) => names.forEach((name) => {
      if (name[0] !== written[0] || Math.abs(name.length - written.length) > 2) return;
      const wrong = mistakes(written, name);
      if (wrong <= allowed(written) && (!best || wrong < best.wrong)) best = { wrong, name };
    });
    words.forEach((word) => {
      if (word.length < 5 || NOT_A_TOWN.has(word) || KEY_WORDS.some((key) => mistakes(word, fold(key)) <= allowed(word))) return;
      compare(word, townNames);
    });
    // Names of two words, such as "badan baden"; both words must be long, so that "in Ulm" is never compared
    // "karlsrue": here "ue" is a missing letter, not another spelling of "ü"
    text.split(/[^\p{L}-]+/u).map((word) => word.toLowerCase().replace(/ü/g, "u")).filter((word) => /ae|oe|ue/.test(word)).forEach((word) => {
      if (word.length >= 7 && !NOT_A_TOWN.has(fold(word))) compare(word, townNames);
    });
    separate.slice(1).forEach((word, i) => {
      if (word.length >= 4 && separate[i].length >= 4) compare(`${separate[i]} ${word}`, twoWordNames);
    });
    return best ? [...byName.get(best.name)] : [];
  }

  // Up to three towns or Landkreise that a badly misspelled name could mean. Never used without asking the user ("Do you mean ...?").
  // everywhere: compare all words (the message answers "which town?"), otherwise only a short message or the words after "in", "around", ...
  function similar(text, everywhere = false) {
    const all = wordsOf(unhyphen(text.toLowerCase())).filter((word) => /^\p{L}+$/u.test(word));
    const after = all.findLastIndex((word) => /^(?:in|around|near|at|um|bei|nahe|from|von|find|finde|search|suche)$/.test(word));
    const words = everywhere || all.length <= 2 ? all : after < 0 ? [] : all.slice(after + 1, after + 3);
    const usable = (word) => word.length >= 4 && !NOT_A_TOWN.has(word) && !/^(?:want|need|like|have|with|this|that|town|city|stadt|eine?[nr]?|will|mochte|near|around)$/.test(word)
      && !KEY_WORDS.some((key) => mistakes(word, fold(key)) <= allowed(word));
    const once = (word) => word.replace(/(\p{L})\1+/gu, "$1"); // "badeeen" -> "baden"
    const single = words.filter(usable);
    const pairs = words.slice(1).map((word, i) => [words[i], word]).filter((pair) => pair.every(usable)).map((pair) => pair.join(" "));
    const limit = (word) => (word.length >= 9 ? 3 : word.length >= 7 ? 2 : 1);
    const scores = new Map();
    const score = (label, points) => scores.set(label, Math.min(points, scores.get(label) ?? Infinity));
    places.forEach((label) => {
      const name = unhyphen(wordsOf(label.replace(/ \(.*\)$/, "")).join(" "));
      const close = (written, target) => {
        const wrong = Math.abs(written.length - target.length) > 4 ? 9 : mistakes(once(written), once(target));
        return wrong <= limit(target) ? wrong : null;
      };
      pairs.forEach((pair) => { const wrong = close(pair, name); if (wrong !== null) score(label, wrong); });
      single.forEach((word) => {
        const whole = close(word, name);
        if (whole !== null) score(label, whole + 0.2);
        const part = name.split(" ").length > 1 && name.split(" ")[0].length >= 5 ? close(word, name.split(" ")[0]) : null; // "abden" -> "Baden-Baden"
        if (part !== null) score(label, part + 0.5);
        if (word.length >= 5 && name.startsWith(once(word))) score(label, 0.6); // "baden" -> "Badenweiler"
      });
    });
    regions.forEach((k) => runs(text).forEach((run) => { // "ostbal" -> "Ostalbkreis"
      if (!k.short || run.length < 5 || run[0] !== k.short[0]) return;
      const wrong = Math.min(mistakes(once(run), once(k.short)), mistakes(once(run), once(k.full)));
      if (wrong <= (k.short.length >= 6 ? 2 : 1)) score(k.name, wrong);
    }));
    return [...scores].sort((a, b) => a[1] - b[1] || a[0].localeCompare(b[0])).slice(0, 3).map(([label]) => label);
  }

  // A second town as in "Tübingen und Reutlingen": the page can search around only one, so the chat compares them
  function secondTown(text, first) {
    for (const m of text.matchAll(/(?:\bund|\band|\boder|\bor|\bvs\.?|\bthan|\bals|\bwith|\bmit|,|&|\+)\s*(?:in |around |um )?([\p{L}-]{3,})(?=((?: [\p{L}-]+){0,2}))/gu)) {
      const words = wordsOf(m[1] + m[2]); // up to three words: "Weil am Rhein"
      for (let n = words.length; n > 0; n--) {
        const found = byName.get(words.slice(0, n).join(" "));
        if (found && !found.has(first)) return [...found][0];
        if (found) { // the longer name was read first: "Ulm and Weil am Rhein"; the other town stands before the "and"
          const before = wordsOf(text.slice(0, m.index)).slice(-3);
          const other = before.map((_, i) => byName.get(before.slice(i).join(" "))).find(Boolean);
          if (other && !other.has(first)) return [...other][0];
          break;
        }
      }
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
    const named = /(?<!\p{L})(stadtkreis|landkreis|kreis|district of|districts of|lk)(?:e|en)?\s+([\p{L}-]+)(?:\s*(?:,|und|and)\s+(?!im\b|in\b|district|(?:stadt|land)?kreis)([\p{L}-]+))?/gu;
    for (const m of text.matchAll(named)) {
      const type = m[1] === "stadtkreis" ? "Stadtkreis" : "Landkreis";
      keep(m[2], type);
      if (/kreise|districts/.test(m[0])) keep(m[3], type);
    }
    // "Ortenaukreis", "Rems-Murr-Kreis"
    for (const m of text.matchAll(/[\p{L}-]{3,}kreis(?!\p{L})/gu)) if (!/^(?:land|stadt|um)kreis$/.test(m[0])) keep(m[0]);
    findRegions(text).forEach((i) => found.add(i));
    return [...found];
  }

  // asked: what the page asked for just before ("place", "radius", "charger", "budget"), so that "5" alone is understood
  function read(question, asked = "") {
    let text = question.toLowerCase().replace(/\p{L}+/gu, (word) => {
      if (NUMBER_WORDS[word]) return NUMBER_WORDS[word];
      if (word.length < 5 || KEY_WORDS.includes(word) || byName.has(fold(word))) return word;
      return KEY_WORDS.find((key) => key[0] === word[0] && mistakes(word, key) <= allowed(word)) || word;
    });
    // The name of the state is not a town; "Badenweiler" and "Baden-Baden with" are not the state
    text = text.replace(/(?<!baden[\s-]*)\bbaden[\s-]*w(?:ü|u|r|e?r?t)\p{L}*/gu, " ").replace(/\bhal(?:f a|be) million\p{L}*/gu, "500000");
    const out = { action: "search" };
    let rest = text;

    const chosen = places.includes(question.trim()); // a complete label such as "Name (Ortenaukreis)" is the town
    const kreisIds = chosen ? [] : findKreise(text);
    if (kreisIds.length) out.kreise = kreisIds;
    else {
      const towns = findTowns(text);
      if (towns.length) out.place = towns.length === 1 ? towns[0] : towns;
      const second = towns.length === 1 && secondTown(text, towns[0]);
      if (second) out.second_place = second;
      if (!towns.length && WHOLE_STATE.test(question.toLowerCase())) out.kreise = kreise.map((_, i) => i);
    }

    const radius = text.match(/(\d+(?:[.,]\d+)?)\s?(?:km\b|kilomet)/) || text.match(/(?:radius|umkreis)\s(?:von\s|of\s|is\s|to\s|auf\s|=\s)?(\d+(?:[.,]\d+)?)(?![\d.,]*\s?(?:mio|mill|k\b|€|euro))/)
      || (asked === "radius" && text.match(/(\d+(?:[.,]\d+)?)/));
    if (radius && decimal(radius[1]) > 0) {
      out.radius_km = decimal(radius[1]);
      rest = rest.replace(radius[0], " ");
    }

    const askedMoney = asked === "budget" || asked === "split";
    // Budgets, each with the charger type written next to it
    const budgets = [...rest.matchAll(AMOUNT)].map((m) => ({ value: amount(m), unit: m[2], start: m.index, end: m.index + m[0].length, text: m[0] }))
      .filter((b) => b.value >= (askedMoney || b.unit ? 1000 : 10000));
    // "400k for the fast ones": the same as DC; the length stays the same for the positions below
    const typed = rest.replace(/(?<!\p{L})(?:fast|rapid|quick|schnell\p{L}*|slow|normal\p{L}*|langsam\p{L}*)(?!\p{L})/gu, (word) => (/^(?:slow|normal|langsam)/.test(word) ? "ac" : "dc").padEnd(word.length));
    budgets.forEach((b, i) => {
      const after = typed.slice(b.end, budgets[i + 1]?.start).match(/^[^\d,.;]{0,14}?\b(?:for|für|in|on)?\s*\b(ac|dc)\b/);
      const before = typed.slice(budgets[i - 1]?.end || 0, b.start).match(/\b(ac|dc)\b[^\d,;]{0,14}$/);
      b.before = before?.[1];
      b.type = after?.[1] || b.before;
    });
    // "AC for 200k and DC for 3 million": every type stands before its amount
    if (budgets.length === 2 && budgets[0].before && budgets[1].before && budgets[0].before !== budgets[1].before) budgets.forEach((b) => { b.type = b.before; });
    if (budgets.length >= 2) {
      const first = budgets[0].type || (budgets[1].type === "ac" ? "dc" : "ac");
      out[`budget_${first}_eur`] = budgets[0].value;
      out[`budget_${first === "ac" ? "dc" : "ac"}_eur`] = budgets[1].value;
    } else if (budgets.length) out.budget_eur = budgets[0].value;
    budgets.forEach((b) => { rest = rest.replace(b.text, " "); });

    // The number that is neither radius nor budget; "10 years" or "4 points" is not a number of sites
    rest = rest.replace(/\d+\s*(?:years?|jahre?n?|months?|monate?n?|hours?|stunden?|minutes?|minuten?|points?|ladepunkte?n?|%|percent|prozent|kw)(?!\p{L})/gu, " ");
    const count = !askedMoney && (rest.match(/(?<![\d.,])(\d{1,2})(?![\d.,]*\d)/) || rest.match(/\b(?:nur|only|genau|exactly|for) (?:one|einen?)\b|\bone (?:site|fast|slow|charger)/));
    if (count) out.count = Number(count[1] || 1);
    if (out.count === 0) delete out.count;

    if (asked === "charger") { // short answers with a typing mistake: "bnoth", "fsat"
      text = text.replace(/\b([ad])[ .]c\b/g, "$1c").replace(/\p{L}{3,}/gu, (word) => ["both", "beide", "fast", "slow", "normal", "schnell", "langsam"].find((key) => mistakes(word, key) <= 1) || word);
    }
    const ac = /\bac\b|\bnormal|langsam|\bslow/.test(text);
    const dc = /\bdc\b|schnell|\bfast\b|\brapid|\bquick (?:charg|power)|\bhigh[\s-]power|\bhpc\b/.test(text);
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
  read.similar = similar;
  return read;
}
