// The logic of the chat, without the page: collects the settings over several messages, asks for what is missing and
// says when the optimizer can run. The optimizer needs an area, a charger type and a budget for every chosen type.
import { mistakes } from "./understand.js";

const TYPES = ["AC", "DC"];
const MAX_RADIUS_KM = 100; // as the radius field of the page
const eur = (value) => `€${Math.round(value).toLocaleString("en-GB")}`;
const STANDARD = /standard|default|egal|you decide|du entscheid|entscheide du|don'?t know|do not know|wei(?:ß|ss) nicht|keine ahnung|no idea|any budget/i;
// "yes", also with typing mistakes and polite words: "yes pelase", "yess do it", "ja bite". Any other word makes it a new message
const YES_WORDS = "yes yeah yep yup ja jep ok okay sure gerne correct genau".split(" ");
const POLITE = "please pls plz bitte thanks thank you danke do that this it use take mach das nimm sure ok okay yes ja of course gerne the one".split(" ");
const near = (word, list) => list.some((known) => word === known || (known.length >= 3 && word[0] === known[0] && mistakes(word, known) <= (known.length >= 5 ? 2 : 1)));
function isYes(text) {
  const words = text.toLowerCase().match(/[\p{L}\p{N}]+/gu) || [];
  return words.length > 0 && words.length <= 6 && near(words[0], YES_WORDS) && words.slice(1).every((word) => near(word, POLITE));
}
// "standart budged": the word may be misspelled as well
const wantsStandard = (text) => STANDARD.test(text) || (text.toLowerCase().match(/\p{L}{6,}/gu) || []).some((word) => mistakes(word, "standard") <= 2);
// Wishes after a search that the chat cannot fulfil; without this it would silently show the same result again
const CHANGE = /double|doppel|\bhalf\b|halbier|\bmore\b|\bless\b|\bmehr\b|weniger|cheaper|billiger|\bsave\b|speicher|remove|entfern|compare|vergleich/i;
const DOUBLE = /double|twice|doppel/i;
const HALVE = /\bhalf\b|halve|hälfte|halbe|halbier/i;
const SMALLER = /smaller|less|decreas|reduc|lower|shrink|closer|nearer|kleiner|weniger|verringer|reduzier|näher/i;
const RADII = [1, 2, 5, 10, 20, 50, 100]; // offered in km
// Up to three radii that are larger (or smaller) than the current one
export const otherRadii = (radius, smaller = false) => (smaller ? RADII.filter((km) => km < radius).slice(-3) : RADII.filter((km) => km > radius).slice(0, 3)).map((km) => `${km} km`);
const COMPARE = /compar|vergleich|\bvs\b|versus|better than|besser als/i;
const ALSO = /\btoo\b|\balso\b|\badd\b|\bauch\b|zusätzlich|\bdazu\b/i;
const HALF = /half|hälfte|haelfte|equal|gleich/i;

export const typesOf = (charger) => (!charger ? [] : charger === "both" ? TYPES : [charger.toUpperCase()]);

// understand(text, asked) -> settings (js/understand.js, later the language model)
// understand.similar(text, everywhere) -> towns or Landkreise that a misspelled name could mean
// standard: { AC, DC } standard budgets in € (defaults.json)
// simple(text) -> fixed answer to a greeting or a simple question, or null (js/answers.js)
// minimum() -> { AC, DC } cost of the smallest site in €, from the current cost table: a smaller budget is refused with the reason
// aboutResult(text, settings) -> answer to a question about the current result, or null (js/results.js)
export function createConversation(understand, standard, simple = () => null, aboutResult = () => null, minimum = () => ({ AC: 0, DC: 0 })) {
  let wanted, asked;
  const reset = () => {
    wanted = { place: null, radius: null, kreise: [], charger: null, budget: { AC: null, DC: null }, count: null, compare: null };
    asked = "";
  };
  reset();
  let total = null; // one budget for AC and DC together, until it is split
  let towns = null; // towns with the same name, until the user has chosen one
  let suggested = []; // towns or Landkreise offered with "Do you mean ...?"
  const notes = [];

  const ask = (what, text, options = []) => {
    asked = what;
    return { type: "ask", asked: what, text: [...notes.splice(0), text].join(" "), options };
  };

  function next() {
    const types = typesOf(wanted.charger);
    if (towns) return ask("place", "There are several towns with this name. Which one do you mean?", towns.slice(0, 8));
    if (!wanted.kreise.length && !wanted.place) {
      if (suggested.length) return ask("place", suggested.length === 1 ? `Do you mean ${suggested[0]}?` : "Which one do you mean?", suggested);
      return ask("place", "Around which town, or in which Landkreis?");
    }
    if (!wanted.kreise.length && !wanted.radius) return ask("radius", `How far around ${wanted.place}${wanted.compare ? ` and ${wanted.compare}` : ""}?`, ["5 km", "10 km", "20 km"]);
    if (!types.length) return ask("charger", "Which charger type? AC is normal charging, DC is fast charging.", ["AC", "DC", "Both"]);
    const least = minimum();
    const tooSmall = (value, type) => notes.push(`${eur(value)} is not enough: the smallest ${type} site costs ${eur(least[type])}.`);
    if (total) {
      const cheapest = types.reduce((a, b) => (least[b] < least[a] ? b : a));
      if (total < least[cheapest]) {
        tooSmall(total, cheapest);
        total = null;
      }
    }
    if (total) {
      if (types.length === 1) {
        wanted.budget[types[0]] = total;
        total = null;
      } else {
        return ask("split", `How should I split ${eur(total)} between AC and DC? You can also write both amounts.`, ["Half each", "Use the standard budgets"]);
      }
    }
    types.filter((type) => wanted.budget[type] > 0 && wanted.budget[type] < least[type]).forEach((type) => {
      tooSmall(wanted.budget[type], type);
      wanted.budget[type] = null;
    });
    const open = types.filter((type) => !(wanted.budget[type] > 0));
    if (open.length) {
      const enough = types.length > 1 && open.length === 1 && types.find((type) => type !== open[0]);
      return ask("budget", `What is your ${open.join(" and ")} budget? If you are not sure, I can use the standard budget: ${open.map((t) => `${eur(standard[t])} for ${t}`).join(" and ")}.`,
        [open.length > 1 ? "Use the standard budgets" : "Use the standard budget", ...(enough ? [`Only ${enough}`] : [])]);
    }
    asked = "";
    const { compare, ...settings } = structuredClone(wanted);
    wanted.compare = null;
    return { type: compare ? "compare" : "search", text: notes.splice(0).join(" "), settings, ...(compare && { other: compare }) };
  }

  function useStandard() {
    total = null;
    const open = typesOf(wanted.charger).filter((type) => !(wanted.budget[type] > 0));
    open.forEach((type) => { wanted.budget[type] = standard[type]; });
    notes.push(`I used the standard budget (${open.map((t) => `${t} ${eur(standard[t])}`).join(", ")}).`);
  }

  // current: the settings of the page now, after a finished search (the user may have changed them by hand)
  function say(text, current = null) {
    const offered = suggested;
    suggested = [];
    if (asked === "place" && offered.length && isYes(text)) { // "yes" to "Do you mean ...?"
      if (offered.length > 1) {
        suggested = offered;
        return next();
      }
      text = offered[0];
    }
    if (asked === "budget" && isYes(text)) { // "yes" to the offered standard budget
      useStandard();
      return next();
    }
    // Text copied from the page ("explain AC site #1 ... €11,000 ...") is about that site; its numbers are not new settings
    const copied = /€/.test(text) && text.match(/\b(?:(ac|dc)[\s-]+)?(?:site|standort)\s*#\s*(\d{1,2})\b/i);
    const question = copied ? `explain ${copied[1] ? `${copied[1]} ` : ""}site ${copied[2]}` : text;
    const about = current && !asked && aboutResult(question, copied ? { action: "other" } : understand(text));
    if (about) return { type: "result", ...about };
    if (copied && current && !asked) return { type: "answer", text: "This site is not in the current result. Search again, then ask about it, for example “explain site 1”." };
    const reply = simple(text);
    if (reply && !asked) return { type: "answer", text: reply };
    if (reply) { // answer first, then ask again for the missing setting
      notes.push(reply);
      return next();
    }
    if (current && !asked) wanted = { ...structuredClone(current), count: null, compare: null };
    if ((asked === "budget" || asked === "split") && wantsStandard(text)) {
      useStandard();
      return next();
    }
    if (asked === "split" && HALF.test(text)) {
      wanted.budget = { AC: total / 2, DC: total / 2 };
      total = null;
      return next();
    }
    const heard = understand(text, asked);
    const nothing = Object.keys(heard).length === 1; // only "action"
    const times = nothing && current && !asked && /budget/i.test(text) && (DOUBLE.test(text) ? 2 : HALVE.test(text) ? 0.5 : 0);
    if (times) {
      typesOf(wanted.charger).forEach((type) => { wanted.budget[type] = Math.round(wanted.budget[type] * times); });
      notes.push(`Budget: ${typesOf(wanted.charger).map((type) => `${eur(wanted.budget[type])} for ${type}`).join(" and ")}.`);
      return next();
    }
    // "increase the radius", "a bigger area", "more budget": the wish is clear, only the new value is missing
    const wishes = nothing && current && !asked ? (text.toLowerCase().match(/\p{L}{4,}/gu) || []) : [];
    if (wishes.some((word) => near(word, ["radius", "umkreis", "area", "gebiet", "distance", "entfernung", "further", "farther", "closer", "wider", "weiter", "näher"])) && wanted.place) {
      const options = otherRadii(wanted.radius, SMALLER.test(text));
      const factor = DOUBLE.test(text) ? 2 : HALVE.test(text) ? 0.5 : 0;
      if (factor) {
        wanted.radius = Math.min(wanted.radius * factor, MAX_RADIUS_KM);
        return next();
      }
      return ask("radius", `The radius is ${wanted.radius} km now. What should it be?`, options);
    }
    if (wishes.some((word) => near(word, ["budget", "money", "geld"]))) {
      typesOf(wanted.charger).forEach((type) => {
        notes.push(`The ${type} budget is ${eur(wanted.budget[type])} now.`);
        wanted.budget[type] = null;
      });
      return next();
    }
    if (nothing && current && !asked && CHANGE.test(text)) {
      return { type: "answer", text: "I did not understand what to change. Write the new value, for example “now 20 km”, “budget 2 million” or “and AC too”. To save a site, write “save the first one”." };
    }
    if (!heard.place && !heard.kreise && (asked === "place" || !asked) && !wanted.place && !wanted.kreise.length) suggested = understand.similar?.(text, asked === "place") || [];
    if (nothing && current && !asked) { // a new area after a finished search: "can u find ostbal"
      suggested = understand.similar?.(text) || [];
      if (suggested.length) {
        wanted.place = null;
        wanted.kreise = [];
      } else if (heard.action === "search") { // never show the same result again without a word
        return { type: "answer", text: "I did not find a new setting in your message, so the result stays the same. Write for example “now 20 km”, “budget 2 million”, “DC” or another town." };
      }
    }
    if (heard.action === "other" && !asked && !suggested.length) return { type: "other" };
    if (asked && nothing) {
      if (asked === "place") notes.push("I do not know this town or Landkreis in Baden-Württemberg.");
      else notes.push("Sorry, I did not understand that.");
      return next();
    }

    if (heard.kreise) {
      wanted.kreise = heard.kreise;
      wanted.place = wanted.radius = towns = null;
    } else if (heard.place) {
      const before = current && !asked && !current.kreise.length ? current.place : null;
      wanted.kreise = [];
      towns = Array.isArray(heard.place) ? heard.place : null;
      wanted.place = towns ? null : heard.place;
      wanted.compare = heard.second_place || null;
      if (!towns && !wanted.compare && before && before !== wanted.place && COMPARE.test(text)) { // "compare with Ulm"
        wanted.compare = wanted.place;
        wanted.place = before;
      }
    }
    if (heard.radius_km && !wanted.kreise.length) {
      if (heard.radius_km > MAX_RADIUS_KM) notes.push(`The largest radius is ${MAX_RADIUS_KM} km, so I used that.`);
      wanted.radius = Math.min(heard.radius_km, MAX_RADIUS_KM);
    }
    if (heard.count) wanted.count = heard.count;
    if (heard.budget_ac_eur && heard.budget_dc_eur) {
      wanted.budget = { AC: heard.budget_ac_eur, DC: heard.budget_dc_eur };
      wanted.charger = "both";
      total = null;
    } else if (asked === "split" && total > heard.budget_eur && ["ac", "dc"].includes(heard.charger)) { // "500k for AC": the rest is for DC
      const type = heard.charger.toUpperCase();
      wanted.budget = { AC: total - heard.budget_eur, DC: total - heard.budget_eur, [type]: heard.budget_eur };
      total = null;
      heard.charger = "both";
    } else if (heard.budget_eur) {
      const open = typesOf(wanted.charger).filter((type) => !(wanted.budget[type] > 0));
      if (asked === "budget" && open.length === 1) wanted.budget[open[0]] = heard.budget_eur;
      else total = heard.budget_eur;
    }
    // "500k for AC" while both budgets are asked: the word is about the budget, the charger type stays "both"
    const onlyBudget = asked === "budget" && heard.budget_eur && wanted.charger === "both" && heard.charger && heard.charger !== "both";
    if (onlyBudget) {
      wanted.budget[heard.charger.toUpperCase()] = heard.budget_eur;
      total = null;
    } else if (heard.charger) {
      const added = wanted.charger && heard.charger !== wanted.charger && ALSO.test(text); // "and AC too"
      wanted.charger = added ? "both" : heard.charger;
    }
    return next();
  }

  // Would another reader help with this message? Not for "yes", small talk, questions about the result or an answer that is understood
  function open(text, current = null) {
    if (isYes(text) || asked === "split" || (asked && wantsStandard(text)) || simple(text)) return false;
    if (asked) return Object.keys(understand(text, asked)).length === 1;
    return !(current && (/€/.test(text) || aboutResult(text, understand(text))));
  }

  return { say, open, asked: () => asked, reset: () => { reset(); total = towns = null; suggested = []; notes.length = 0; } };
}
