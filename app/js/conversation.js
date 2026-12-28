// The logic of the chat, without the page: collects the settings over several messages, asks for what is missing and
// says when the optimizer can run. The optimizer needs an area, a charger type and a budget for every chosen type.
const TYPES = ["AC", "DC"];
const MAX_RADIUS_KM = 100; // as the radius field of the page
const eur = (value) => `€${Math.round(value).toLocaleString("en-GB")}`;
const STANDARD = /standard|default|egal|you decide|du entscheid|entscheide du|don'?t know|do not know|wei(?:ß|ss) nicht|keine ahnung|no idea|any budget/i;
const YES = /^(?:yes|yeah|yep|ja|ok|okay|sure|gerne)(?:[ ,]+(?:please|bitte|do that|mach das))?[\s!.]*$/i;
// Wishes after a search that the chat cannot fulfil; without this it would silently show the same result again
const CHANGE = /double|doppel|\bhalf\b|halbier|\bmore\b|\bless\b|\bmehr\b|weniger|cheaper|billiger|\bsave\b|speicher|remove|entfern|compare|vergleich/i;
const DOUBLE = /double|twice|doppel/i;
const HALVE = /\bhalf\b|halve|hälfte|halbe|halbier/i;
const COMPARE = /compar|vergleich|\bvs\b|versus|better than|besser als/i;
const ALSO = /\btoo\b|\balso\b|\badd\b|\bauch\b|zusätzlich|\bdazu\b/i;
const HALF = /half|hälfte|haelfte|equal|gleich/i;

export const typesOf = (charger) => (!charger ? [] : charger === "both" ? TYPES : [charger.toUpperCase()]);

// understand(text, asked) -> settings (js/understand.js, later the language model)
// standard: { AC, DC } standard budgets in € (defaults.json)
// simple(text) -> fixed answer to a greeting or a simple question, or null (js/answers.js)
// aboutResult(text, settings) -> answer to a question about the current result, or null (js/results.js)
export function createConversation(understand, standard, simple = () => null, aboutResult = () => null) {
  let wanted, asked;
  const reset = () => {
    wanted = { place: null, radius: null, kreise: [], charger: null, budget: { AC: null, DC: null }, count: null, compare: null };
    asked = "";
  };
  reset();
  let total = null; // one budget for AC and DC together, until it is split
  let towns = null; // towns with the same name, until the user has chosen one
  const notes = [];

  const ask = (what, text, options = []) => {
    asked = what;
    return { type: "ask", asked: what, text: [...notes.splice(0), text].join(" "), options };
  };

  function next() {
    const types = typesOf(wanted.charger);
    if (towns) return ask("place", "There are several towns with this name. Which one do you mean?", towns.slice(0, 8));
    if (!wanted.kreise.length && !wanted.place) return ask("place", "Around which town, or in which Landkreis?");
    if (!wanted.kreise.length && !wanted.radius) return ask("radius", `How far around ${wanted.place}${wanted.compare ? ` and ${wanted.compare}` : ""}?`, ["5 km", "10 km", "20 km"]);
    if (!types.length) return ask("charger", "Which charger type? AC is normal charging, DC is fast charging.", ["AC", "DC", "Both"]);
    if (total) {
      if (types.length === 1) {
        wanted.budget[types[0]] = total;
        total = null;
      } else {
        return ask("split", `How should I split ${eur(total)} between AC and DC? You can also write both amounts.`, ["Half each", "Use the standard budgets"]);
      }
    }
    const open = types.filter((type) => !(wanted.budget[type] > 0));
    if (open.length) {
      return ask("budget", `What is your ${open.join(" and ")} budget? If you are not sure, I can use the standard budget: ${open.map((t) => `${eur(standard[t])} for ${t}`).join(" and ")}.`,
        [open.length > 1 ? "Use the standard budgets" : "Use the standard budget"]);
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
    if (asked === "budget" && YES.test(text.trim())) { // "yes" to the offered standard budget
      useStandard();
      return next();
    }
    const about = current && !asked && aboutResult(text, understand(text));
    if (about) return { type: "result", ...about };
    const reply = simple(text);
    if (reply && !asked) return { type: "answer", text: reply };
    if (reply) { // answer first, then ask again for the missing setting
      notes.push(reply);
      return next();
    }
    if (current && !asked) wanted = { ...structuredClone(current), count: null, compare: null };
    if ((asked === "budget" || asked === "split") && STANDARD.test(text)) {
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
    if (nothing && current && !asked && CHANGE.test(text)) {
      return { type: "answer", text: "I did not understand what to change. Write the new value, for example “now 20 km”, “budget 2 million” or “and AC too”. To save a site, write “save the first one”." };
    }
    if (heard.action === "other" && !asked) return { type: "other" };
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

  return { say, reset: () => { reset(); total = towns = null; notes.length = 0; } };
}
