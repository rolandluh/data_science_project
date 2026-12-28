// Fixed answers of the chat to greetings and simple questions, in German and English. No language model: a question that
// fits no pattern gets no answer here. Longer explanations come from the info texts of the page (explain.json).
// No numbers of our data in these texts: they would be wrong after the next data update. They come in through `facts`.
import { fold } from "./understand.js";

const HELP = "Tell me a town or Landkreis, a radius, AC or DC, and your budget. If something is missing, I ask.";

// Small talk: the pattern must fit the whole message, so "hi, top 5 DC in Ulm" is still a search
const TALK = [
  [/(?:h+[aeu]?[iy]+|hey+|hell?o+|hall?o+|moin|servus|gr(?:ü|ue)(?:ß|ss) (?:gott|dich)|good (?:morning|afternoon|evening)|guten (?:morgen|tag|abend))(?: (?:there|you|zusammen|bot|du))?/,
    `Hello! I find good sites for charging stations. ${HELP}`],
  [/(?:(?:hi|hey|hello|hallo) )?(?:how are (?:you|u)(?: doing| today)?|how r u|wie geht(?:s|'s| es)(?: dir| ihnen)?)/, "I am a simple program, so I am always fine. Which town should we look at?"],
  [/(?:ok(?:ay)? )?(?:thanks?(?: you| u)?|thx|danke(?:schön| schön)?|vielen dank)(?: (?:a lot|so much|very much|sehr|dir))?/, "You are welcome! You can go on, for example with “now 20 km” or “and AC too”."],
  [/ok(?:ay)?|super|great|nice|cool|good|gut|perfe[ck]t|toll/, "Good! You can change the search, for example with “now 20 km”, or start a new one."],
  [/(?:good ?)?bye(?: bye)?|see (?:you|u)|tschüss?|tschuess|ciao|auf wiedersehen/, "Goodbye! Your settings stay on the page until you close or reload it."],
  [/(?:help|hilfe)(?: me| please| bitte)?|what can (?:you|u) do|what do (?:you|u) do|was kannst du(?: alles)?|how does (?:this|the) (?:chat|page|app|website)? ?work|wie funktioniert (?:das|der chat|die seite)/,
    `I fill in the inputs of this page and show you the most profitable sites for charging stations. ${HELP} You can also ask what a term means, for example “what is lifetime profit?”`],
  [/(?:who|what) are (?:you|u)|wer bist du|was bist du|are (?:you|u) (?:an? )?(?:ai|robot|bot|human|real)|bist du (?:ein(?:e)? )?(?:ki|mensch|roboter|bot|echt)/,
    "I am a simple program that looks for key words, not a person and not a language model. The numbers come from the calculation of this page."],
  [/who (?:made|built|created) (?:this|you)(?: page| app| website)?|wer hat (?:das|dich|diese seite) (?:gemacht|gebaut|erstellt)/, "Marko, Arun and Roland made this page for a university project (DS500)."],
];

// Questions about the topic: found anywhere in a question. A text, a function of the facts or the key of an info text
const TOPICS = [
  [/(?:difference|unterschied).*\bac\b.*\bdc\b|(?:difference|unterschied).*\bdc\b.*\bac\b|^(?:what(?:'?s| is| are| does)|was (?:ist|sind|heißt|bedeutet)|explain|erkläre?) (?:an? )?(?:ac|dc)(?: (?:and|und|or|oder) (?:ac|dc))?(?: mean| charg\p{L}*| laden)?$/u,
    ({ kw }) => `AC is normal, slow charging${kw ? ` (${kw.AC} kW per point on this page)` : ""} and suits places where cars stand for a long time. DC is fast charging${kw ? ` (${kw.DC} kW per point)` : ""} and suits busy roads and supermarkets. The two cost and earn differently, so each has its own budget and ranking.`],
  [/\btax(?:es)?\b|steuer/, "The profits in the results are before tax, and amounts are without value-added tax. “Show valuation” at a site also shows the value after tax."],
  [/(?:where|woher|which|welche).*(?:\bdata\b|daten)/, "The candidates are public parking sites from OpenStreetMap and MobiData BW. The existing stations come from the register of the Bundesnetzagentur, and the usage from the MobiData BW feed."],
  [/how (?:sure|accurate|reliable|good)|can i trust|wie (?:sicher|genau|zuverlässig)|(?:stimmt|stimmen) (?:das|die)/, "The numbers are estimates, not a promise. Usage data exist for only a part of the stations, and the costs are estimates too. Look at “Limits” above the results before you decide."],
  [/what if|was wäre wenn|was passiert wenn|(?:price|preis|energy cost|strompreis).*(?:go up|goes up|rise|higher|steig|höher)|inflation/, "Open a site and click “Show valuation”. The sliders under “What if…” change the usage, the price, the energy cost and the tax, and the profit follows at once. “My sites” has the same sliders for all saved sites together."],
  [/excel|download|herunterladen|export|\bcsv\b/, "Use the buttons “Excel” or “CSV” above the ranking for all recommended sites. “Excel” at a site gives its complete calculation, and “My sites” has one file for all your saved sites."],
  [/(?:how|wie).*(?:rank|calculat|choos|chose|pick|optimi[sz]er|berechn|ausgewählt|ausgesucht|funktioniert)/, "optimizer"],
  [/(?:what is|what'?s|was ist) (?:the |das |ein(?:e|en)? )?(?:model|modell)|(?:how|wie).*(?:predict|vorherges)/, "model"],
];

const QUESTION = /\?|^(?:what|why|how|explain|was|warum|wieso|wie|erklär|erklaer|meaning|bedeutung)/;
const FILLER = new Set(("what does do is are the a an of mean means meaning how was ist sind bedeutet bedeuten heisst der die das ein eine " +
  "explain erklare me please bitte about and und for für this diese calculated work works").split(" ").map(fold));
const mainWords = (text) => [...new Set(fold(text).split(/[^\p{L}\p{N}]+/u).filter((word) => word.length > 1 && !FILLER.has(word)))];

// Finds the info text whose title fits the question best; null unless more than half of the title's words are in it
export function findExplanation(question, explain) {
  const words = new Set(mainWords(question));
  let best = null;
  Object.values(explain).filter((entry) => entry.title).forEach((entry) => {
    const title = mainWords(entry.title);
    const hits = title.filter((word) => words.has(word) || words.has(`${word}s`) || words.has(word.replace(/s$/, ""))).length;
    const score = hits / title.length;
    if (hits && score > 0.5 && (!best || score > best.score || (score === best.score && hits > best.hits))) best = { score, hits, entry };
  });
  return best?.entry || null;
}

const infoText = (entry) => `${entry.title}: ${entry.text || entry.items.join(" ")}`;

// The answer to small talk or to a simple question, or null. A message with a number is always a search or an answer to a question
export function simpleAnswer(message, explain, facts = {}) {
  const text = message.trim().toLowerCase().replace(/[’`´]/g, "'").replace(/[\s,]+/g, " ").replace(/[\s!?.:)(;-]+$/, "");
  if (/\d/.test(text)) return null;
  const talk = TALK.find(([pattern]) => new RegExp(`^(?:${pattern.source})$`, "u").test(text));
  if (talk) return talk[1];
  if (!QUESTION.test(message.trim().toLowerCase()) && !/excel|\bcsv\b|download/.test(text)) return null;
  const topic = TOPICS.find(([pattern]) => pattern.test(text))?.[1];
  if (typeof topic === "function") return topic(facts);
  if (topic) return explain[topic] ? infoText(explain[topic]) : topic;
  // "What is ...?" about a term of the page, but not "what are the best sites in Ulm?"
  if (!/^(?:what(?:'?s| is| are| does)|was (?:ist|sind|bedeutet|heißt|heisst)|explain|erklär|erklaer|how is|wie wird)/.test(text) || /\bbest|\btop\b| (?:in|near|around|um|bei|im) /.test(text)) return null;
  const entry = findExplanation(text, explain);
  return entry ? infoText(entry) : null;
}
