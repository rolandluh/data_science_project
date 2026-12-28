// Answers of the chat to questions about the current result, such as "why is the first one so good?" or "how much do they
// cost together?". Every number comes from the optimizer of the page; this file only finds the right one and writes the
// sentence. Pure functions, no language model.
import { num } from "./util.js";

const euro = (value) => `${value < 0 ? "−" : ""}€${num(Math.abs(Math.round(value)))}`;
const LISTED = 10;
const and = (parts) => (parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}`);
const sum = (sites, key) => sites.reduce((total, site) => total + site[key], 0);
const perEuro = (site) => site.npv / site.investment;
const sitesWord = (n) => `${num(n)} site${n === 1 ? "" : "s"}`;
const payback = (site) => (site.payback === null ? "not within the lifetime" : `after about ${num(site.payback, 1)} years`);

// ---------------------------------------------------------------------------
// Which sites are meant: "the first one", "number 3", "the best 3", "the last"
// ---------------------------------------------------------------------------
const NUMBERS = ["one|ein", "two|zwei", "three|drei", "four|vier", "five|fünf", "six|sechs", "seven|sieben", "eight|acht", "nine|neun", "ten|zehn"];
const ORDINALS = ["first|erste\\p{L}?", "second|zweite\\p{L}?", "third|dritte\\p{L}?", "fourth|vierte\\p{L}?", "fifth|fünfte\\p{L}?",
  "sixth|sechste\\p{L}?", "seventh|siebte\\p{L}?", "eighth|achte\\p{L}?", "ninth|neunte\\p{L}?", "tenth|zehnte\\p{L}?"].map((words) => new RegExp(`^(?:${words})$`, "u"));

function ranksIn(text, last) {
  const digits = text.replace(/\p{L}+/gu, (word) => { // "the first two" -> "the first 2"
    const i = NUMBERS.findIndex((words) => words.split("|").includes(word));
    return i > 0 ? String(i + 1) : word;
  });
  const group = digits.match(/\b(?:first|top|best|ersten|besten)\s+(\d{1,2})\b/);
  if (group) return { ranks: Array.from({ length: Math.min(Number(group[1]), last) }, (_, i) => i + 1), group: true };
  const only = /\b(?:if|when|wenn|falls)\b/.test(digits) && digits.match(/\b(?:build|built|take|only|nur|baue\p{L}*|nehme\p{L}*)\s+(?:only |nur |the |die )?(\d{1,2})\b/u); // "what if I only build 2"
  if (only) return { ranks: Array.from({ length: Math.min(Number(only[1]), last) }, (_, i) => i + 1), group: true };
  const pair = digits.match(/(?:^|\s)#?(\d{1,2})\s*(?:and|und|or|oder|with|mit|vs\.?|&)\s*#?(\d{1,2})\b/);
  if (pair) return { ranks: [Number(pair[1]), Number(pair[2])] };
  const ranks = [];
  for (const m of digits.matchAll(/(\p{L}+)|(?:#|\b)(\d{1,2})(?:st|nd|rd|th)?\b/gu)) {
    const ordinal = m[1] ? ORDINALS.findIndex((pattern) => pattern.test(m[1])) + 1 : 0;
    if (ordinal) ranks.push(ordinal);
    else if (/^(?:last|letzte\p{L}?)$/u.test(m[1] || "")) ranks.push(last);
    else if (m[2] && (/#\d/.test(m[0]) || /\d(?:st|nd|rd|th)/.test(m[0]) || /(?:site|number|nummer|no\.?|nr\.?|standort|rank|platz)\s*$/.test(digits.slice(0, m.index)))) ranks.push(Number(m[2]));
  }
  return { ranks: [...new Set(ranks)] };
}

// ---------------------------------------------------------------------------
// The sentences
// ---------------------------------------------------------------------------
const name = (type, site) => `${type} site ${site.rank} (${site.where})`;
const listed = (site) => ({ id: site.id, text: `${site.where}: ${euro(site.npv)} profit, ${site.points} point${site.points === 1 ? "" : "s"}` });

function details(type, site) {
  return `${name(type, site)} costs ${euro(site.investment)} and is expected to earn ${euro(site.npv)} more than it costs over ${site.years} years, before tax. ` +
    `It is paid back ${payback(site)}. Expected usage: ${num(site.hours, 1)} hours per point a day with ${site.points} points. ` +
    `Nearby: ${num(site.residents)} residents within 1 km and ${num(site.destinations)} destinations within 500 m.${site.low.length ? ` Careful, low confidence: ${site.low.join("; ")}.` : ""}`;
}

function why(type, site, sites) {
  const others = sites.filter((x) => x !== site);
  const text = [`The ranking goes by profit per euro invested. ${name(type, site)} earns ${euro(site.npv)} for an investment of ${euro(site.investment)}, that is €${num(perEuro(site), 2)} per euro.`];
  if (others.length) {
    const next = site.rank === 1 ? sites[1] : sites[0];
    text.push(`Site ${next.rank} earns €${num(perEuro(next), 2)} per euro.`);
    const mean = sum(sites, "hours") / sites.length;
    text.push(`The model expects ${num(site.hours, 1)} hours of usage per point a day here; the average of the ${num(sites.length)} recommended sites is ${num(mean, 1)}.`);
  } else text.push(`The model expects ${num(site.hours, 1)} hours of usage per point a day.`);
  text.push(`Nearby are ${num(site.residents)} residents (1 km) and ${num(site.destinations)} destinations (500 m); the nearest existing station of any type is ${num(site.stationKm, 1)} km away.`);
  if (site.low.length) text.push(`Careful, low confidence: ${site.low.join("; ")}.`);
  return text.join(" ");
}

function compareSites(type, a, b) {
  const line = (site) => `${name(type, site)}: profit ${euro(site.npv)}, investment ${euro(site.investment)}, paid back ${payback(site)}, ${num(site.hours, 1)} hours of usage per point a day${site.low.length ? ", low confidence" : ""}.`;
  const better = a.rank < b.rank ? a : b;
  const richer = a.npv >= b.npv ? a : b;
  return `${line(a)} ${line(b)} Site ${better.rank} is ranked higher, because it earns more per euro invested (€${num(perEuro(better), 2)} against €${num(perEuro(better === a ? b : a), 2)}).` +
    `${richer !== better ? ` In total, site ${richer.rank} earns more.` : ""}`;
}

function total(type, sites, part, all) {
  const back = sites.filter((site) => site.payback !== null);
  return `${type}: ${part.group ? `the first ${sitesWord(sites.length)}` : all === 1 ? "the only site" : `all ${sitesWord(sites.length)}`} together cost${all === 1 || sites.length === 1 ? "s" : ""} ${euro(sum(sites, "investment"))} and ${sites.length === 1 ? "is" : "are"} expected to earn ${euro(sum(sites, "npv"))} more than that over the lifetime, before tax.` +
    `${back.length === sites.length && sites.length > 1 ? ` They are paid back after ${num(Math.min(...back.map((s) => s.payback)), 1)} to ${num(Math.max(...back.map((s) => s.payback)), 1)} years.` : ""}`;
}

function whyFew(r) {
  const reasons = [];
  if (r.nearExisting) reasons.push(`${num(r.nearExisting)} candidates are too close to an existing station`);
  const loss = r.inArea - r.profitable;
  if (loss > 0) reasons.push(`${num(loss)} would not be profitable`);
  if (r.skippedSpacing) reasons.push(`${num(r.skippedSpacing)} profitable ones are too close to a better site`);
  const unreached = r.profitable - r.sites.length - r.skippedSpacing - r.skippedBudget; // the optimizer stops when no site fits any more
  const left = r.budget - r.used;
  const limited = unreached > 0 || r.skippedBudget > 0;
  return `${r.type}: ${sitesWord(r.sites.length)} recommended ${r.area}. ${reasons.length ? `Left out: ${and(reasons)}.` : "There are no more candidates."} ` +
    (limited ? `The budget is the limit: ${euro(left)} is left, and a profitable site costs at least ${euro(r.cheapest)}. With a larger budget, ${num(unreached + r.skippedBudget)} more profitable candidates could be checked.`
      : `The budget is not the limit, ${euro(left)} is left. A larger area could add sites.`);
}

const BESTS = [
  [/cheap|billig|günstig|least expensive|lowest (?:cost|investment)/, "investment", -1, (s) => `costs ${euro(s.investment)}`, "All sites cost the same"],
  [/most expensive|teuerst/, "investment", 1, (s) => `costs ${euro(s.investment)}`, "All sites cost the same"],
  [/(?:fast|quick|soon|schnell|früh)\p{L}* .*(?:pa(?:y|id)|back|zurück|amorti)|(?:pa(?:y|id)|back|zurück|amorti)\p{L}* .*(?:fast|quick|soon|first|schnell|früh)/u, "payback", -1, (s) => `is paid back ${payback(s)}`, "All sites are paid back equally fast"],
  [/(?:most|meisten|highest|höchste\p{L}*) .*(?:people|residents|inhabitants|leute|einwohner|menschen|population)/u, "residents", 1, (s) => `has the most residents nearby, ${num(s.residents)} within 1 km`, "All sites have the same number of residents nearby"],
  [/busiest|most (?:used|usage|hours|busy)|am meisten (?:genutzt|ausgelastet)|höchste\p{L}* auslastung/u, "hours", 1, (s) => `has the highest expected usage, ${num(s.hours, 1)} hours per point a day`, "All sites are used equally"],
  [/(?:most|highest|biggest|largest|meisten?|höchste\p{L}*) .*(?:profit|money|gewinn|geld)|(?:earn|verdien|make|bring)\p{L}* .*(?:most|meisten)|most profitable/u, "npv", 1, (s) => `has the highest expected profit, ${euro(s.npv)}`, "All sites earn the same"],
];

function extreme(type, sites, [, key, direction, sentence, same]) {
  const known = sites.filter((site) => site[key] !== null);
  if (!known.length) return `${type}: no site is paid back within its lifetime.`;
  const best = known.reduce((a, b) => ((b[key] - a[key]) * direction > 0 ? b : a));
  const equal = known.filter((site) => Math.abs(site[key] - best[key]) < 1e-9);
  if (equal.length === sites.length && sites.length > 1) return `${type}: ${same}${key === "investment" ? `, ${euro(best.investment)} each` : ""}.`;
  return `${name(type, best)} ${sentence(best)}.${equal.length > 1 ? ` ${sitesWord(equal.length - 1)} more ${equal.length === 2 ? "is" : "are"} equal.` : ""}`;
}

// ---------------------------------------------------------------------------
// question, what the reader found in it (js/understand.js) and the result:
// [{ type, area, budget, used, inArea, profitable, cheapest, skippedSpacing, skippedBudget, nearExisting, sites: [{ id, rank, where, npv,
//    investment, points, payback, years, hours, residents, destinations, stationKm, kwh, low: [] }] }]
// Returns { text, sites?, show?: id, save?: [ids] }, or null if it is not a question about the result
// ---------------------------------------------------------------------------
export function answerResults(question, heard, result) {
  if (!result?.length || heard.place || heard.radius_km || heard.kreise || heard.budget_eur || heard.budget_ac_eur) return null;
  const text = question.trim().toLowerCase().replace(/[’`´]/g, "'").replace(/\s+/g, " ").replace(/[\s!?.]+$/, "");
  if (/\btax|steuer/.test(text)) return null; // js/answers.js
  const named = ["AC", "DC"].filter((type) => new RegExp(`\\b${type}\\b`, "i").test(text));
  if (named.some((type) => !result.some((r) => r.type === type))) return null; // a new charger type is a new search
  const parts = result.filter((r) => !named.length || named.includes(r.type));
  const full = parts.filter((r) => r.sites.length);
  const everySite = (write) => ({ text: full.map(write).join(" ") });
  const has = (pattern) => pattern.test(text);

  if (has(/(?:why|warum|wieso|weshalb).*(?:only|nur|not more|nicht mehr|few|wenig|\bno\b|kein|none)/)) return { text: parts.map(whyFew).join(" ") };
  const missingTown = question.trim().match(/^(?:why|warum|wieso|weshalb) (?:not|nicht) (?:in |near |around |bei )?(\p{Lu}[\p{L} .-]{1,40})[\s?!.]*$/u);
  if (missingTown) return { text: `I can only explain the sites in the ranking. Write “what about ${missingTown[1].trim()}” to see the best sites there.` };
  if (!full.length) return null;
  if (has(/^(?:what (?:is|does)|what's|was (?:ist|bedeutet|heißt)|explain|erklär)\b/) && !ranksIn(text, 99).ranks.length && !has(/together|total|insgesamt|zusammen|average|durchschnitt|\bmy\b|\bmein|\bthe (?:best|cheapest|busiest)/)) return null;

  const last = Math.max(...full.map((r) => r.sites.length));
  const part = ranksIn(text, last);
  const oneRank = part.ranks.length === 1 && !part.group;
  // One site is meant, but there are two rankings
  const choose = (then) => (full.length === 1 ? then(full[0])
    : { text: `There are two rankings. Do you mean AC or DC? Write for example “${question.trim().replace(/[\s?!.]+$/, "")}, DC”.` });
  const missing = (r) => part.ranks.find((rank) => rank < 1 || rank > r.sites.length);
  const noSite = (r) => ({ text: `There ${r.sites.length === 1 ? "is only 1" : `are only ${num(r.sites.length)}`} recommended ${r.type} site${r.sites.length === 1 ? "" : "s"}.` });
  const single = (write) => choose((r) => (missing(r) !== undefined ? noSite(r) : write(r, r.sites[(part.ranks[0] || 1) - 1])));

  if (has(/\b(?:save|bookmark|speicher\p{L}*|merk\p{L}*)\b/u)) {
    if (has(/^(?:how|wie|where|wo)\b/)) return { text: "Click on a site and then on “Save”, or on the bookmark in the ranking. You can also write “save the first one” or “save the top 3”. “My sites” shows them all together." };
    if (!part.ranks.length && !has(/\ball\b|\balle\b|\bthem\b|\bthese\b|\bdiese\b/)) return { text: "Which one should I save? Write for example “save the first one”, “save the top 3” or “save all”." };
    if (part.ranks.length) return choose((r) => (missing(r) !== undefined ? noSite(r) : { save: part.ranks.map((rank) => r.sites[rank - 1].id) }));
    return { save: full.flatMap((r) => r.sites.map((site) => site.id)) };
  }
  if (has(/\b(?:remove|delete|drop|skip|exclude|without|entfern\p{L}*|lösch\p{L}*|ohne)\b/u) && part.ranks.length) {
    return { text: "I cannot take a single site out of the ranking. Save the sites you like instead: in “My sites” you tick which ones you want to build, and the totals follow." };
  }
  const versus = has(/compar|vergleich|differen|unterschied|better|besser|versus|\bvs\b/);
  if (part.ranks.length === 2 && (!part.group || versus)) return choose((r) => (missing(r) !== undefined ? noSite(r) : { text: compareSites(r.type, r.sites[part.ranks[0] - 1], r.sites[part.ranks[1] - 1]) }));
  if (oneRank && has(/^(?:(?:please|bitte|can you|could you) )?(?:show|open|zeig\p{L}*|öffne|where is|wo ist|go to)\b/u)) return single((r, site) => ({ text: `This is ${name(r.type, site)}.`, show: site.id }));
  if (has(/^(?:show |list |give |zeig\p{L}* |gib )?(?:me |mir |us )?(?:all|alle|more|mehr|weitere|the rest|noch mehr|the others?)(?: (?:sites|of them|standorte|please|bitte|results|ergebnisse|ac|dc))*$/u)) {
    return { text: full.map((r) => (r.sites.length > LISTED ? `${r.type}: the first ${LISTED} of ${num(r.sites.length)}. The complete ranking is under Results.` : `${r.type}: ${r.sites.length === 1 ? "there is only 1 site" : `these are all ${num(r.sites.length)} sites`}.`)).join(" "),
      sites: full.flatMap((r) => r.sites.slice(0, LISTED).map((site) => ({ ...listed(site), text: `${full.length > 1 ? `${r.type}: ` : ""}${listed(site).text}` }))) };
  }
  if (has(/(?:how|wie) (?:sure|certain|reliable|safe|sicher|zuverlässig)|\brisk|risiko|confiden|\btrust\b/) && oneRank) {
    return single((r, site) => ({ text: site.low.length ? `${name(r.type, site)} has low confidence: ${site.low.join("; ")}. Check this place more carefully.`
      : `${name(r.type, site)} has no warning: it is not far from stations with usage data and has no unusual values. It is still an estimate, not a promise.` }));
  }
  if (has(/(?:which|what|welche\p{L}*).*(?:low confidence|uncertain|unsicher|risky)/u)) {
    return { text: full.map((r) => { const low = r.sites.filter((site) => site.low.length); return low.length ? `${r.type}: ${sitesWord(low.length)} of ${num(r.sites.length)} with low confidence, number ${and(low.slice(0, LISTED).map((s) => String(s.rank)))}${low.length > LISTED ? " and more" : ""}.` : `${r.type}: no recommended site has low confidence.`; }).join(" ") };
  }

  const isQuestion = has(/^(?:which|what|who|when|wann|where|wo|welche|was|how|wie|the|der|die|das|and|und|is|are)\b/u) || /\?\s*$/.test(question);
  const newSearch = has(/\b(?:spots|places|locations|areas|chargers|stellen|plätze|orte|\p{L}*säulen|ladestationen|irgendwo|somewhere)\b/u);
  const best = !oneRank && !heard.count && !newSearch && isQuestion && BESTS.find(([pattern]) => pattern.test(text));
  if (best) return { text: full.map((r) => extreme(r.type, r.sites, best)).join(" ") };
  if (has(/^(?:why|warum|wieso|weshalb)\b/) && (oneRank || has(/\bbest|\bgood\b|\bgut\b|\bthis\b|\bthat\b|\bit\b/))) return single((r, site) => ({ text: why(r.type, site, r.sites) }));
  if (!oneRank && !part.group && !newSearch && has(/worth|\blohn(?:t|en)\b|good idea|gute idee|should i (?:build|invest|do)|soll(?:te)? ich (?:das|bauen|investieren)/)) {
    if (has(/\bmost\b|meisten|\bbest/)) return everySite((r) => why(r.type, r.sites[0], r.sites));
    return { text: `By these estimates yes, because only sites with an expected profit are recommended. ${full.map((r) => total(r.type, r.sites, {}, r.sites.length)).join(" ")} The numbers depend on the predicted usage: try lower usage under “Show valuation” before you decide.` };
  }
  if (has(/(?:only|nur|just).*(?:profitable|profitabel|rentab|lohnend)/)) return { text: "All recommended sites are profitable by our estimate; the others are left out." };
  if (has(/average|durchschnitt|on avg|im mittel/)) return everySite((r) => `${r.type}: on average a site costs ${euro(sum(r.sites, "investment") / r.sites.length)}, earns ${euro(sum(r.sites, "npv") / r.sites.length)} more than that over the lifetime and is used ${num(sum(r.sites, "hours") / r.sites.length, 1)} hours per point a day.`);
  if (has(/electricity|\bpower\b|energy|strom|energie|\bkwh\b/) && isQuestion && !oneRank) return everySite((r) => `${r.type}: ${r.sites.length === 1 ? "the site sells" : `the ${num(r.sites.length)} sites together sell`} about ${num(sum(r.sites, "kwh"))} kWh a day in the first year.`);
  if (!heard.count && has(/^(?:which|what|welche\p{L}*|was)\b.*\bbest/u) && !has(/\bsites\b|standorte|places|locations/)) return { text: full.map((r) => why(r.type, r.sites[0], r.sites)).join(" ") };

  const money = has(/cost|kost|pay|zahl|invest|earn|verdien|profit|gewinn|expensive|teuer|\bmake\b|\bmoney\b|\bgeld\b/);
  if (oneRank && text.split(" ").length <= 12) return single((r, site) => ({ text: details(r.type, site) }));
  const togetherWords = has(/together|total|insgesamt|zusammen|altogether|overall|\ball\b|\balle\b|\bthey\b|\bthem\b|\bthese\b|\bsie\b|\bi\b|\bmy\b|\bmein\p{L}*\b|\bich\b|\bwe\b|\bwir\b/u);
  const back = has(/pa(?:y|id) ?back|money back|geld zurück|amorti/);
  if (back && isQuestion && !heard.count) return { text: full.map((r) => total(r.type, r.sites, {}, r.sites.length)).join(" ") };
  const some = part.group && has(/\b(?:if|when|wenn|falls)\b/); // "what if I only build 2"
  if ((money || some) && (part.group || (togetherWords && isQuestion))) {
    return { text: full.map((r) => total(r.type, part.group ? r.sites.slice(0, part.ranks.length) : r.sites, part, r.sites.length)).join(" ") };
  }
  return null;
}

/** Two areas with the same charger type and budget: a and b are { name, result }. Returns { text, winner: 0 | 1 | null } */
export function compareAreas(a, b) {
  const lines = [a, b].map(({ name: town, result }) => `${town}: ${result.map((r) => (r.sites.length
    ? `${result.length > 1 ? `${r.type} ` : ""}${sitesWord(r.sites.length)} for ${euro(r.used)}, expected lifetime profit ${euro(sum(r.sites, "npv"))}, best site ${euro(r.sites[0].npv)}`
    : `no profitable ${r.type} site fits`)).join("; ")}.`);
  const profit = [a, b].map(({ result }) => result.reduce((all, r) => all + sum(r.sites, "npv"), 0));
  const winner = profit[0] === profit[1] ? null : profit[0] > profit[1] ? 0 : 1;
  const end = winner === null ? "Both earn the same." : `With this budget, ${[a, b][winner].name} earns more: ${euro(Math.abs(profit[0] - profit[1]))} before tax.`;
  return { text: `${lines.join(" ")} ${end}`, winner };
}
