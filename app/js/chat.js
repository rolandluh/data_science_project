// The chat window: shows the conversation of js/conversation.js, lets the page fill in the settings and shows the best
// sites. The rules run in the browser; only if the language model is switched on, unclear messages go to our server. The last messages are kept in this browser until the
// user deletes them or logs out (js/account.js).
import { byId, storage } from "./util.js";
import { createReader } from "./understand.js";
import { createConversation, otherRadii } from "./conversation.js";
import { findExplanation, simpleAnswer } from "./answers.js";
import { askAssistant, assistantIsOn, checked, combine, unclear, understood } from "./assistant.js";
import { answerResults, compareAreas } from "./results.js";

const SHOWN = 3; // sites listed when the question names no number
const LISTED_MAX = 10; // the rest is in the ranking
const EXAMPLES = ["Top 5 fast chargers, 5 km around Stuttgart, 2 million", "Beste AC-Standorte im Landkreis Tübingen", "What does lifetime profit mean?"];
const AFTER = ["Why is the first one so good?", "How much do they cost together?", "Save the first one"]; // suggestions after a search
const HISTORY = "chat"; // key in the browser storage
const HISTORY_MAX = 60; // messages
const RESTART = /^(?:please |bitte )?(?:start (?:again|over|new)|restart|reset|new search|neu(?:e suche| starten| anfangen)|von vorne)(?: please| bitte)?[\s.!]*$/i;
const HELP = "I find good sites for charging stations. Tell me a town or Landkreis, a radius, AC or DC, and your budget. If something is missing, I ask.";

// page: { places, kreise, standard, explain(), facts() -> { kw: { AC, DC } }, current(), apply(settings) -> [{ type, text, sites: [{ id, text }] }], show(id),
//   minimum() -> { AC, DC } cost of the smallest site, result() -> the current result for js/results.js, preview(settings) -> the same for other settings, save(ids) -> number of new ones }
export function initChat(page) {
  const panel = byId("chat");
  const log = byId("chat-log");
  const input = byId("chat-input");
  const open = byId("chat-open");
  const rules = createReader(page.places, page.kreise);
  let helped = null; // { text, answer }: what the language model made of the current message
  const understand = (text, asked = "") => (helped?.text === text ? combine(rules(text, asked), checked(helped.answer, text, rules), asked) : rules(text, asked));
  // No "Do you mean ...?" if the model says the message is about something else
  understand.similar = (text, everywhere) => (helped?.text === text && helped.answer.action === "other" && !everywhere ? [] : rules.similar(text, everywhere));
  let fresh = false; // after "New search" the settings of the last search no longer count
  const current = () => (fresh ? null : page.current());
  let modelOn = false;
  let waiting = false;
  assistantIsOn().then((on) => { modelOn = on; });
  const conversation = createConversation(understand, page.standard, (text) => simpleAnswer(text, page.explain(), page.facts()),
    (text, heard) => answerResults(text, heard, page.result()), page.minimum);

  function bubble(who, text) {
    const item = document.createElement("div");
    item.className = `chat-bubble ${who}`;
    if (text) item.append(Object.assign(document.createElement("p"), { textContent: text }));
    log.append(item);
    return item;
  }
  function buttons(item, labels, onClick) {
    const row = document.createElement("div");
    row.className = "chat-options";
    labels.forEach((label) => {
      const button = Object.assign(document.createElement("button"), { type: "button", className: "btn-ghost small", textContent: label });
      button.addEventListener("click", () => onClick(label));
      row.append(button);
    });
    item.append(row);
  }
  // Only the texts are kept: after a data update a site can have another number, so old sites cannot be opened
  function keep() {
    const messages = [...log.querySelectorAll(".chat-bubble:not(.greeting)")].slice(-HISTORY_MAX).map((item) => ({
      who: item.classList.contains("user") ? "user" : "bot",
      parts: [...item.querySelectorAll("p, li")].map((part) => ({ site: part.tagName === "LI", text: part.textContent })),
    }));
    storage.set(HISTORY, JSON.stringify(messages));
    showDelete();
  }
  function showDelete() {
    if (log.querySelector(".chat-history")) return;
    const row = Object.assign(document.createElement("div"), { className: "chat-history hint", textContent: "Kept in this browser only. " });
    const button = Object.assign(document.createElement("button"), { type: "button", className: "btn-ghost small", textContent: "Delete history" });
    button.addEventListener("click", () => {
      storage.remove(HISTORY);
      log.replaceChildren();
      restart();
      input.focus();
    });
    row.append(button);
    log.prepend(row);
  }
  function showEarlier() {
    let messages = [];
    try {
      messages = JSON.parse(storage.get(HISTORY, "[]"));
      if (!Array.isArray(messages) || !messages.every((m) => Array.isArray(m?.parts))) messages = [];
    } catch {
      /* unreadable: start without history */
    }
    messages.forEach(({ who, parts }) => {
      const item = bubble(who === "user" ? "user" : "bot", "");
      let list = null;
      parts.forEach(({ site, text }) => {
        if (site && !list) item.append(list = document.createElement("ol"));
        if (!site) list = null;
        (site ? list : item).append(Object.assign(document.createElement(site ? "li" : "p"), { textContent: text }));
      });
    });
    if (messages.length) showDelete();
  }
  const toEnd = () => { log.scrollTop = log.scrollHeight; };

  function siteList(item, sites) {
    const list = document.createElement("ol");
    sites.forEach((site) => {
      const button = Object.assign(document.createElement("button"), { type: "button", className: "chat-site", textContent: site.text });
      button.addEventListener("click", () => page.show(site.id, () => toggle(false)));
      const row = document.createElement("li");
      row.append(button);
      list.append(row);
    });
    item.append(list);
  }

  // Both towns with the same settings; the better one is then shown on the page
  function showComparison(answer) {
    const { settings, other, text } = answer;
    const towns = [settings.place, other];
    const [a, b] = towns.map((place) => ({ name: place, result: page.preview({ ...settings, place }) }));
    const { text: comparison, winner } = compareAreas(a, b);
    if (text) bubble("bot", text);
    bubble("bot", comparison);
    showResult({ settings: { ...settings, place: towns[winner ?? 0] }, text: `${towns[winner ?? 0]} is now on the map:` });
  }

  function showAbout(answer) {
    if (answer.save) {
      const added = page.save(answer.save);
      const already = answer.save.length - added;
      bubble("bot", [added && `Saved ${added} site${added === 1 ? "" : "s"}.`, already && `Already saved: ${already}.`, "Open “My sites” to see them together."].filter(Boolean).join(" "));
      return;
    }
    const item = bubble("bot", answer.text);
    if (answer.sites) siteList(item, answer.sites);
    if (answer.show !== undefined) page.show(answer.show, () => toggle(false));
  }

  function showResult(answer) {
    const item = bubble("bot", answer.text);
    const parts = page.apply(answer.settings);
    fresh = false;
    parts.forEach((part) => {
      item.append(Object.assign(document.createElement("p"), { textContent: part.text }));
      if (!part.sites.length) return;
      const wanted = answer.settings.count || SHOWN;
      siteList(item, part.sites.slice(0, Math.min(wanted, LISTED_MAX)));
      if (wanted > part.sites.length && answer.settings.count) {
        item.append(Object.assign(document.createElement("p"), { className: "hint", textContent: `Only ${part.sites.length} instead of ${wanted}: the others are not profitable, too close to a better or an existing station, or do not fit the budget.` }));
      } else if (part.sites.length > Math.min(wanted, LISTED_MAX)) {
        item.append(Object.assign(document.createElement("p"), { className: "hint", textContent: "The complete ranking is under Results." }));
      }
    });
    const { place, radius } = answer.settings;
    if (place && parts.every((part) => !part.sites.length)) buttons(item, otherRadii(radius), send); // nothing found: one click to a larger area
    if (parts.length === 1 && parts[0].sites.length) buttons(item, AFTER, send);
  }

  // Asks the language model only if the rules leave words over
  async function askModel(text) {
    if (!modelOn || !conversation.open(text, current())) return;
    const { place, kreise = [] } = rules(text, conversation.asked());
    if (!unclear(text, [place || [], kreise.map((i) => page.kreise[i].name)].flat(2))) return;
    const dots = bubble("bot", "…");
    dots.classList.add("greeting"); // not part of the history
    toEnd();
    const answer = await askAssistant(text);
    dots.remove();
    if (answer) helped = { text, answer };
  }

  async function send(text) {
    if (waiting) return;
    if (RESTART.test(text)) {
      fresh = true;
      restart();
      return;
    }
    log.querySelectorAll(".chat-options").forEach((row) => row.remove()); // old suggestions no longer fit
    bubble("user", text);
    waiting = true;
    helped = null;
    await askModel(text);
    waiting = false;
    const asked = conversation.asked();
    const guessed = helped ? understood(rules(text, asked), understand(text, asked)) : "";
    if (guessed) bubble("bot", guessed);
    const answer = conversation.say(text, current());
    if (answer.type === "search") showResult(answer);
    else if (answer.type === "compare") showComparison(answer);
    else if (answer.type === "result") showAbout(answer);
    else if (answer.type === "ask") buttons(bubble("bot", answer.text), answer.options, send);
    else if (answer.type === "answer") bubble("bot", answer.text);
    else {
      const entry = findExplanation(text, page.explain());
      if (entry) bubble("bot", `${entry.title}: ${entry.text || entry.items.join(" ")}`);
      else buttons(bubble("bot", current() ? "I cannot answer that. You can ask about the sites I found, or change the search, for example “now 20 km”." : `I cannot answer that. ${HELP}`), current() ? AFTER : EXAMPLES, send);
    }
    keep();
    toEnd();
  }

  // Earlier messages stay above the new search
  function restart() {
    conversation.reset();
    log.querySelectorAll(".chat-options, .greeting, .chat-divider").forEach((row) => row.remove());
    if (log.querySelector(".chat-bubble")) log.append(Object.assign(document.createElement("p"), { className: "chat-divider hint", textContent: "New search" }));
    const greeting = bubble("bot", HELP);
    greeting.classList.add("greeting");
    buttons(greeting, EXAMPLES, send);
    toEnd();
  }
  function toggle(visible) {
    panel.hidden = !visible;
    open.hidden = visible;
    open.setAttribute("aria-expanded", String(visible));
    (visible ? input : open).focus({ preventScroll: true });
    if (visible) toEnd();
  }

  byId("chat-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text || waiting) return;
    input.value = "";
    send(text);
  });
  open.addEventListener("click", () => toggle(true));
  byId("chat-close").addEventListener("click", () => toggle(false));
  byId("chat-new").addEventListener("click", () => {
    fresh = true;
    restart();
    input.focus();
  });
  panel.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    event.stopPropagation(); // Escape also closes an open site on the map (app.js)
    toggle(false);
  });
  showEarlier();
  restart();
  open.hidden = false;
}
