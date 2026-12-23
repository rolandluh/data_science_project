// Interactive guide: walks the user through the page one step at a time, like the tutorial of a game.
// Each step highlights one part of the page and waits until the user has made a choice there (or lets the guide choose).
// The guide only clicks and types into the normal inputs, so it never has its own copy of the page's logic.
import { byId, escapeHtml, setChecked } from "./util.js";
import { toast } from "./status.js";

// Example values for "Choose for me" (budgets come from defaults.json)
const EXAMPLE = { town: "Tübingen", radiusKm: 15, kreis: "tübingen", charger: "both", layer: "layer-usage" };
const ADVANCE_MS = 700; // pause after a one-click choice, so the user sees it before the next step
const PICK_ADVANCE_MS = 1300; // a clicked site first flies the map there and then opens its popup (app.js selectPick)
const GAP = 14; // px between the highlighted part and the card
const PAD = 6; // px around the highlighted part
const NARROW = 900; // px; below this inputs and results are drawers (app.css)

const one = (selector) => document.querySelector(selector);

function typeInto(id, value, eventName) {
  const input = byId(id);
  input.value = value;
  input.dispatchEvent(new Event(eventName, { bubbles: true }));
}

function buildSteps(app) {
  const { state, map } = app;
  const isDone = (label) => app.missingInputs().find((step) => step.label === label).done;
  const hasPicks = () => Boolean(one("#picks .pick"));
  const layerOn = () => Boolean(one(".layer-card .switch input:checked"));

  // target: selectors, the first visible one is highlighted; also: a second part that stays bright
  // advance: a click on this goes to the next step by itself; auto: what "Choose for me" does
  // results: the step needs complete inputs; optional: Next works without a choice
  return [
    {
      title: "Welcome! Let's find a charging site",
      text: "This guide takes you through the page one step at a time. At each step you make a choice, and the page reacts. Nothing can break, and you can change every choice later.",
      next: "Start",
    },
    {
      panel: "sidebar", target: ['[data-tour="strategy"]'], info: "strategy",
      title: "Choose the strategy",
      text: "Click <b>Usage</b>: it looks for the most profitable sites for your budget. Coverage and Mix are planned for later.",
      done: () => true, advance: 'input[name="strategy"]',
    },
    {
      panel: "sidebar", target: ['[data-tour="area"]'], info: "area",
      title: "How do you want to set the area?",
      text: "Choose any you like. <b>Radius</b> is a circle around a town. <b>Landkreise</b> are whole districts.",
      done: () => Boolean(state.areaMode), advance: 'input[name="area-mode"]',
      auto: () => setChecked(one('input[name="area-mode"][value="radius"]'), true),
    },
    {
      panel: "sidebar", target: ['[data-tour="area"]'], also: "#map",
      title: () => (state.areaMode === "kreis" ? "Choose your districts" : "Choose your place"),
      text: () => {
        if (state.areaMode === "kreis") return "Tick one or more districts in the list, or click them on the map. Any district works.";
        if (!state.center) return "Type any town and press Enter, or click anywhere on the map.";
        return isDone("Area") ? "The dashed circle is your search area. Try another town or radius if you like."
          : "Good, that is your centre. Now enter a <b>radius</b> in km, for example 15.";
      },
      done: () => isDone("Area"),
      auto: () => {
        if (state.areaMode === "kreis") {
          const box = one(`#kreis-list li[data-name^="${EXAMPLE.kreis}"] input`) || one("#kreis-list input");
          setChecked(box, true);
          return;
        }
        if (!state.center) typeInto("place", EXAMPLE.town, "change");
        if (!(state.radiusKm > 0)) typeInto("radius", EXAMPLE.radiusKm, "input");
      },
    },
    {
      panel: "sidebar", target: ['[data-tour="charger"]'], info: "charger_type",
      title: "Choose the charger type",
      text: "<b>AC</b> is slower charging (11 kW) for longer stays. <b>DC</b> is fast charging (150 kW), for example near motorways. <b>Both</b> plans the two side by side.",
      done: () => isDone("Charger type"), advance: 'input[name="charger"]',
      auto: () => setChecked(one(`input[name="charger"][value="${EXAMPLE.charger}"]`), true),
    },
    {
      panel: "sidebar", target: ['[data-tour="budget"]'], info: "budget",
      title: "Set your budget",
      text: () => `How much do you want to invest? Enter an amount for ${app.activeTypes().join(" and ") || "your charger type"}. The page never spends more than this.`,
      done: () => isDone("Budget"),
      auto: () => app.activeTypes().filter((type) => !(state.budget[type] > 0))
        .forEach((type) => typeInto(`budget-${type}`, app.budgets[type], "input")),
    },
    {
      panel: "results", target: ["#summary-block"], info: "budget_summary", results: true,
      title: "Your result is ready",
      text: "The page has already calculated your plan. Here you see how many sites fit your budget, what they cost and the profit expected over their lifetime.",
      done: () => true,
    },
    {
      panel: "results", target: ["#picks .pick", "#picks-block"], info: "picks", results: true,
      title: "Open a recommended site",
      text: () => (hasPicks() ? "Number 1 gives the most profit per euro. Click it, or any other site in the list."
        : "There is no site to open with these inputs. Go back and try a larger area, a higher budget or another charger type, or switch between AC and DC here."),
      done: () => state.active !== null || !hasPicks(),
      advance: "#picks .pick-main, .near-item", delay: PICK_ADVANCE_MS,
      auto: () => hasPicks() && one("#picks .pick-main").click(),
    },
    {
      panel: "map", target: [".pick-popup .leaflet-popup-content-wrapper", ".pick.is-active", ".near-item.is-active"],
      info: "lifetime_profit", results: true, when: () => state.active !== null,
      title: "Look at the site",
      text: "This shows how many charging points to build and why, the investment, the profit and when it pays back. Street View shows the real place.",
      done: () => true,
    },
    {
      panel: "map", target: [".layer-card"], info: "layer_usage", also: "#map", optional: true,
      enter: () => {
        map.closePopup();
        app.fitArea(); // back from the single site to the whole area, where the layers are readable
      },
      title: "Explore the map",
      text: "Switch on any layer. <b>Expected usage</b> colours the map by how busy a station would be. <b>Existing stations</b> shows what is already there.",
      done: layerOn,
      auto: () => setChecked(byId(EXAMPLE.layer), true),
    },
    {
      panel: "sidebar", target: [".advanced"],
      title: "Fine-tune if you want",
      text: "Under <b>Advanced</b> you can change demand growth, spacing and the maximum number of points. The default values are fine for a first plan.",
      done: () => true,
    },
    {
      title: "You did it!",
      text: "Now change any input and watch the plan update. Click a small <b>i</b> to read what something means. The <b>Guide</b> button at the top starts this again.",
      next: "Finish",
    },
  ];
}

export function initTour(app) {
  const steps = buildSteps(app);
  const lastChoice = steps.length - 2; // first and last card are not counted as steps
  let index = -1; // -1 = guide closed
  let frame = 0;
  let timer = 0;
  let shown = ""; // what the card shows now, so it is only rewritten when something changed
  let scrolled = false; // highlighted part already scrolled into view in this step
  let byKeyboard = false; // arrow keys also "click" radio buttons; only a pointer click moves on by itself

  const shade = document.createElement("div");
  shade.className = "tour-shade";
  const ring = document.createElement("div");
  ring.className = "tour-ring";
  const card = document.createElement("section");
  card.className = "tour-card";
  card.tabIndex = -1;
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-modal", "false");
  card.setAttribute("aria-labelledby", "tour-title");
  card.innerHTML = `
    <div class="tour-head">
      <p id="tour-count" class="eyebrow"></p>
      <button class="icon-btn" type="button" data-tour-do="close" aria-label="Close the guide" title="Close the guide">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>
      </button>
    </div>
    <div id="tour-bar" class="bar" aria-hidden="true"><span></span></div>
    <h2 id="tour-title"></h2>
    <p id="tour-text" class="tour-text" aria-live="polite"></p>
    <p id="tour-state" class="tour-state" aria-live="polite"></p>
    <div class="tour-actions">
      <button class="btn-ghost" type="button" data-tour-do="back">Back</button>
      <button class="btn-ghost" type="button" data-tour-do="auto">Choose for me</button>
      <button class="tour-next" type="button" data-tour-do="next"></button>
    </div>`;
  [shade, ring, card].forEach((el) => { el.hidden = true; });
  document.body.append(shade, ring, card);
  const button = (name) => card.querySelector(`[data-tour-do="${name}"]`);

  const value = (field) => (typeof field === "function" ? field() : field);
  const isDone = (step) => !step.done || step.done();
  const inputsDone = () => app.missingInputs().every((step) => step.done);

  // Part of an element that is really on screen (inside the window and its scrolling panel), or null
  function visibleRect(el, pad = PAD) {
    if (!el || getComputedStyle(el).visibility === "hidden") return null;
    const box = el.getBoundingClientRect();
    const panel = el.closest(".sidebar-scroll, .results-scroll");
    const clip = panel ? panel.getBoundingClientRect() : { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
    const left = Math.max(box.left - pad, clip.left, 0);
    const top = Math.max(box.top - pad, clip.top, 0);
    const right = Math.min(box.right + pad, clip.right, innerWidth);
    const bottom = Math.min(box.bottom + pad, clip.bottom, innerHeight);
    return right - left > 4 && bottom - top > 4 ? { left, top, right, bottom } : null;
  }

  // First target that is laid out; null while a drawer or panel is still hidden
  function findTarget(step) {
    for (const selector of step.target || []) {
      const el = one(selector);
      if (el && el.getClientRects().length && getComputedStyle(el).visibility !== "hidden") return el;
    }
    return null;
  }

  function placeCard(rect) {
    const { offsetWidth: w, offsetHeight: h } = card;
    const clampX = (x) => Math.min(Math.max(8, x), innerWidth - w - 8);
    const clampY = (y) => Math.min(Math.max(8, y), innerHeight - h - 8);
    let spot;
    if (!rect) spot = [(innerWidth - w) / 2, steps[index].target ? innerHeight - h - 24 : (innerHeight - h) / 2];
    else if (rect.right + GAP + w + 8 <= innerWidth) spot = [rect.right + GAP, clampY(rect.top)];
    else if (rect.left - GAP - w >= 8) spot = [rect.left - GAP - w, clampY(rect.top)];
    else if (rect.bottom + GAP + h + 8 <= innerHeight) spot = [clampX(rect.left), rect.bottom + GAP];
    else if (rect.top - GAP - h >= 8) spot = [clampX(rect.left), rect.top - GAP - h];
    else spot = [clampX((innerWidth - w) / 2), innerHeight - h - 8];
    card.style.transform = `translate(${Math.round(clampX(spot[0]))}px, ${Math.round(clampY(spot[1]))}px)`;
  }

  // Runs every frame while the guide is open: panels slide, lists grow and the map moves, and the highlight follows
  function draw() {
    const step = steps[index];
    const el = findTarget(step);
    if (el && !scrolled) {
      scrolled = true;
      if (el.closest(".sidebar-scroll, .results-scroll")) el.scrollIntoView({ block: innerWidth <= NARROW ? "start" : "nearest" });
    }
    const rect = visibleRect(el);
    const mapCovered = step.panel === "sidebar" && innerWidth <= NARROW; // the open drawer lies on top of the map
    const also = step.also && !mapCovered ? visibleRect(one(step.also), 0) : null;
    const inside = rect && also && rect.left >= also.left - PAD && rect.top >= also.top - PAD && rect.right <= also.right + PAD && rect.bottom <= also.bottom + PAD;
    // The full window with the bright parts cut out (drawn in the opposite direction). A hole inside another one is left
    // out, because overlapping cut-outs would be filled again.
    const holes = [inside ? null : rect, also].filter(Boolean);
    const path = `M0 0H${innerWidth}V${innerHeight}H0Z${holes.map((r) => `M${r.left} ${r.top}V${r.bottom}H${r.right}V${r.top}Z`).join("")}`;
    shade.style.clipPath = `path("${path}")`;
    ring.hidden = !rect;
    if (rect) {
      ring.style.transform = `translate(${rect.left}px, ${rect.top}px)`;
      ring.style.width = `${rect.right - rect.left}px`;
      ring.style.height = `${rect.bottom - rect.top}px`;
    }
    placeCard(rect);
  }

  function renderCard() {
    const step = steps[index];
    const done = isDone(step);
    const text = value(step.text);
    const key = `${index}|${done}|${text}`;
    if (key === shown) return;
    shown = key;
    const counted = index > 0 && index <= lastChoice;
    byId("tour-count").textContent = counted ? `Step ${index} of ${lastChoice}` : "Guide";
    byId("tour-bar").firstElementChild.style.width = `${(Math.min(index, lastChoice) / lastChoice) * 100}%`;
    byId("tour-title").textContent = value(step.title);
    const more = step.info ? ` <button class="info" type="button" data-info="${escapeHtml(step.info)}" aria-label="More about this step">i</button>` : "";
    byId("tour-text").innerHTML = text + more; // fixed texts from this file
    const needsChoice = Boolean(step.auto);
    byId("tour-state").hidden = !needsChoice;
    byId("tour-state").classList.toggle("is-done", done);
    byId("tour-state").textContent = done ? "✓ Done. Change it if you like, or go on." : step.optional ? "Your turn (optional)" : "Your turn";
    button("back").hidden = index === 0;
    button("auto").hidden = !needsChoice || done;
    button("next").textContent = step.next || "Next";
    button("next").disabled = !done && !step.optional;
  }

  function tick() {
    if (index < 0) return;
    // An input was cleared after the result was reached: return to the step that is now missing
    if (steps[index].results && !inputsDone()) {
      show(steps.findIndex((step) => step.done && !step.done()));
      return;
    }
    renderCard();
    draw();
    frame = requestAnimationFrame(tick);
  }

  function show(i) {
    cancelAnimationFrame(frame);
    clearTimeout(timer);
    index = i;
    shown = "";
    scrolled = false;
    const step = steps[i];
    // On narrow screens inputs and results are drawers: open the one this step needs
    app.setSidebar(step.panel === "sidebar");
    app.setResults(step.panel === "results");
    if (step.enter) step.enter();
    [shade, card].forEach((el) => { el.hidden = false; });
    tick();
    card.focus({ preventScroll: true });
  }

  function move(direction) {
    let i = index + direction;
    while (steps[i] && steps[i].when && !steps[i].when()) i += direction;
    if (steps[i]) show(i);
    else close();
  }

  function close() {
    cancelAnimationFrame(frame);
    clearTimeout(timer);
    index = -1;
    [shade, ring, card].forEach((el) => { el.hidden = true; });
    byId("tour-start").focus({ preventScroll: true });
  }

  function advanceSoon(step) {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (steps[index] === step && isDone(step)) move(1);
    }, step.delay || ADVANCE_MS);
  }

  card.addEventListener("click", (event) => {
    const action = event.target.closest("[data-tour-do]");
    if (!action) return;
    const step = steps[index];
    if (action.dataset.tourDo === "close") close();
    else if (action.dataset.tourDo === "back") move(-1);
    else if (action.dataset.tourDo === "next") move(1);
    else {
      step.auto();
      if (!isDone(step)) toast("The guide could not choose here. Please choose yourself.", "info");
      else if (step.advance) advanceSoon(step);
    }
  });
  document.addEventListener("click", (event) => {
    // The points field and info buttons inside a site row do not open the site
    const step = steps[index];
    if (step && step.advance && !byKeyboard && !card.contains(event.target) && event.target.closest(step.advance) &&
      !event.target.closest("[data-points], [data-info]")) advanceSoon(step);
  }, true); // capture: a click on a site redraws the list, so afterwards the clicked row is no longer in the page
  document.addEventListener("pointerdown", () => { byKeyboard = false; }, true);
  document.addEventListener("keydown", (event) => {
    byKeyboard = true;
    // Escape closes an open info text first (app.js), then the guide
    if (event.key === "Escape" && index >= 0 && byId("popover").hidden) {
      event.stopPropagation();
      close();
    }
  }, true);

  // The guide never opens by itself, only from the Guide button
  byId("tour-start").addEventListener("click", () => show(0));
  byId("tour-start").hidden = false;
}
