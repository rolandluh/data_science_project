// The chat window: shows the conversation of js/conversation.js, lets the page fill in the settings and shows the best
// sites. Everything runs in the browser, nothing is sent anywhere.
import { byId } from "./util.js";
import { createReader } from "./understand.js";
import { createConversation } from "./conversation.js";
import { findExplanation, simpleAnswer } from "./answers.js";
import { answerResults, compareAreas } from "./results.js";

const SHOWN = 3; // sites listed when the question names no number
const LISTED_MAX = 10; // the rest is in the ranking
const EXAMPLES = ["Top 5 fast chargers, 5 km around Stuttgart, 2 million", "Beste AC-Standorte im Landkreis Tübingen", "What does lifetime profit mean?"];
const AFTER = ["Why is the first one so good?", "How much do they cost together?", "Save the first one"]; // suggestions after a search
const RESTART = /^(?:please |bitte )?(?:start (?:again|over|new)|restart|reset|new search|neu(?:e suche| starten| anfangen)|von vorne)(?: please| bitte)?[\s.!]*$/i;
const HELP = "I find good sites for charging stations. Tell me a town or Landkreis, a radius, AC or DC, and your budget. If something is missing, I ask.";

// page: { places, kreise, standard, explain(), facts() -> { kw: { AC, DC } }, current(), apply(settings) -> [{ type, text, sites: [{ id, text }] }], show(id),
//   result() -> the current result for js/results.js, preview(settings) -> the same for other settings, save(ids) -> number of new ones }
export function initChat(page) {
  const panel = byId("chat");
  const log = byId("chat-log");
  const input = byId("chat-input");
  const open = byId("chat-open");
  // The one place to change when the language model answers instead of the key words: it must return the same fields
  const understand = createReader(page.places, page.kreise);
  const conversation = createConversation(understand, page.standard, (text) => simpleAnswer(text, page.explain(), page.facts()),
    (text, heard) => answerResults(text, heard, page.result()));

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
    if (parts.length === 1 && parts[0].sites.length) buttons(item, AFTER, send);
  }

  function send(text) {
    if (RESTART.test(text)) {
      restart();
      return;
    }
    log.querySelectorAll(".chat-options").forEach((row) => row.remove()); // old suggestions no longer fit
    bubble("user", text);
    const answer = conversation.say(text, page.current());
    if (answer.type === "search") showResult(answer);
    else if (answer.type === "compare") showComparison(answer);
    else if (answer.type === "result") showAbout(answer);
    else if (answer.type === "ask") buttons(bubble("bot", answer.text), answer.options, send);
    else if (answer.type === "answer") bubble("bot", answer.text);
    else {
      const entry = findExplanation(text, page.explain());
      if (entry) bubble("bot", `${entry.title}: ${entry.text || entry.items.join(" ")}`);
      else buttons(bubble("bot", page.current() ? "I cannot answer that. You can ask about the sites I found, or change the search, for example “now 20 km”." : `I cannot answer that. ${HELP}`), page.current() ? AFTER : EXAMPLES, send);
    }
    toEnd();
  }

  function restart() {
    conversation.reset();
    log.replaceChildren();
    buttons(bubble("bot", HELP), EXAMPLES, send);
  }
  function toggle(visible) {
    panel.hidden = !visible;
    open.hidden = visible;
    open.setAttribute("aria-expanded", String(visible));
    (visible ? input : open).focus({ preventScroll: true });
  }

  byId("chat-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.value = "";
    send(text);
  });
  open.addEventListener("click", () => toggle(true));
  byId("chat-close").addEventListener("click", () => toggle(false));
  byId("chat-new").addEventListener("click", () => {
    restart();
    input.focus();
  });
  panel.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    event.stopPropagation(); // Escape also closes an open site on the map (app.js)
    toggle(false);
  });
  restart();
  open.hidden = false;
}
