// Interactive guide: walks the user through the page one step at a time, like the tutorial of a game.
// Each step highlights one part of the page and waits until the user has made a choice there (or lets the guide choose).
// A moving pointer with a speech bubble shows where to click. The guide only clicks and types into the normal inputs,
// so it never has its own copy of the page's logic.
import { byId, escapeHtml, setChecked } from "./util.js";
import { toast } from "./status.js";

// Example values for "Choose for me" (budgets come from defaults.json)
const EXAMPLE = { town: "Tübingen", radiusKm: 15, kreis: "tübingen", charger: "both", layer: "layer-usage" };
const ADVANCE_MS = 900; // pause after a one-click choice, so the user sees it before the next step
const PICK_ADVANCE_MS = 1300; // a clicked site first flies the map there and then opens its popup (app.js selectPick)
const POINT_MS = 2400; // the pointer stays this long at one choice before it moves to the next one
const GLIDE_MS = 650; // the pointer travels this long (same value as --tour-glide in app.css)
const TYPE_MS = 70; // per letter when the guide types an example
const GAP = 14; // px between the highlighted part and the card
const PAD = 6; // px around the highlighted part
const NARROW = 900; // px; below this inputs and results are drawers (app.css)

const one = (selector) => document.querySelector(selector);
const sleep = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });
const radioInput = (name, value) => `input[name="${name}"][value="${value}"]`;
const radio = (name, value) => `${radioInput(name, value)} + span`; // the visible part of a radio button
const chooseRadio = (name, value) => ({ at: radio(name, value), run: () => setChecked(one(radioInput(name, value)), true) });

function buildSteps(app) {
  const { state, map } = app;
  const isDone = (label) => app.missingInputs().find((step) => step.label === label).done;
  const hasPicks = () => Boolean(one("#picks .pick"));
  const openBudgets = () => app.activeTypes().filter((type) => !(state.budget[type] > 0));
  const layerOn = () => Boolean(one(".layer-card .switch input:checked"));

  // target: selectors, the first visible one is highlighted; also: a second part that stays bright
  // advance: a click on this goes to the next step by itself
  // point: where the pointer goes and what it says, one after the other, until the step is done (then it shows Next)
  // auto: what "Choose for me" does, one action after the other: click (at, run) or type (at, type, event)
  // results: the step needs complete inputs; optional: Next works without a choice
  return [
    {
      title: "Welcome! Let's find a charging site",
      text: "This guide takes you through the page one step at a time. Follow the moving circle: it shows where to click. Nothing can break, and you can change every choice later.",
      next: "Start",
    },
    {
      panel: "sidebar", target: ['[data-tour="strategy"]'], info: "strategy",
      title: "Choose the strategy",
      text: "Click <b>Usage</b>: it looks for the most profitable sites for your budget. Coverage and Mix are planned for later.",
      done: () => true, advance: 'input[name="strategy"]', keepPointing: true,
      point: () => [{ at: radio("strategy", "usage"), say: "Click here" }],
    },
    {
      panel: "sidebar", target: ['[data-tour="area"]'], info: "area",
      title: "How do you want to set the area?",
      text: "Choose any you like. <b>Radius</b> is a circle around a town. <b>Landkreise</b> are whole districts.",
      done: () => Boolean(state.areaMode), advance: 'input[name="area-mode"]',
      point: () => [{ at: radio("area-mode", "radius"), say: "Choose this one…" }, { at: radio("area-mode", "kreis"), say: "…or this one" }],
      auto: () => [chooseRadio("area-mode", "radius")],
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
      point: () => {
        const onMap = { at: "#map", say: "…or click on the map" };
        if (state.areaMode === "kreis") return [{ at: "#kreis-list li:not([hidden]) label", say: "Tick a district here…" }, onMap];
        return state.center ? [{ at: "#radius", say: "Type the radius here" }] : [{ at: "#place", say: "Type a town here…" }, onMap];
      },
      auto: () => {
        if (state.areaMode === "kreis") {
          const example = `#kreis-list li[data-name^="${EXAMPLE.kreis}"]`;
          const row = one(example) ? example : "#kreis-list li";
          return [{ at: `${row} label`, run: () => setChecked(one(`${row} input`), true) }];
        }
        return [
          ...(state.center ? [] : [{ at: "#place", type: EXAMPLE.town, event: "change" }]),
          ...(state.radiusKm > 0 ? [] : [{ at: "#radius", type: EXAMPLE.radiusKm, event: "input" }]),
        ];
      },
    },
    {
      panel: "sidebar", target: ['[data-tour="charger"]'], info: "charger_type",
      title: "Choose the charger type",
      text: "<b>AC</b> is slower charging (11 kW) for longer stays. <b>DC</b> is fast charging (150 kW), for example near motorways. <b>Both</b> plans the two side by side.",
      done: () => isDone("Charger type"), advance: 'input[name="charger"]',
      point: () => [{ at: radio("charger", "ac"), say: "Slow charging?" }, { at: radio("charger", "dc"), say: "Fast charging?" }, { at: radio("charger", "both"), say: "Or both?" }],
      auto: () => [chooseRadio("charger", EXAMPLE.charger)],
    },
    {
      panel: "sidebar", target: ['[data-tour="budget"]'], info: "budget",
      title: "Set your budget",
      text: () => `How much do you want to invest? Enter an amount for ${app.activeTypes().join(" and ") || "your charger type"}. The page never spends more than this.`,
      done: () => isDone("Budget"),
      point: () => openBudgets().slice(0, 1).map((type) => ({ at: `#budget-${type}`, say: `Type your ${type} budget here` })),
      auto: () => openBudgets().map((type) => ({ at: `#budget-${type}`, type: app.budgets[type], event: "input" })),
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
      point: () => [{ at: "#picks .pick-main", say: "Click this site" }],
      auto: () => [{ at: "#picks .pick-main", run: () => one("#picks .pick-main").click() }],
    },
    {
      panel: "map", target: [".pick-popup .leaflet-popup-content-wrapper", ".pick.is-active", ".near-item.is-active"],
      info: "lifetime_profit", results: true, when: () => state.active !== null,
      title: "Look at the site",
      text: "This shows how many charging points to build and why, the investment, the profit and when it pays back. Street View shows the real place. <b>Show valuation</b> tells you if the site pays off and lets you try other prices and costs.",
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
      point: () => [{ at: "#layer-usage + .knob", say: "Switch this on…" }, { at: "#layer-stations + .knob", say: "…or this one" }],
      auto: () => [{ at: `#${EXAMPLE.layer} + .knob`, run: () => setChecked(byId(EXAMPLE.layer), true) }],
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
  let spot = null; // where the pointer is and what it says: { at, say }
  let pointKey = ""; // the choices the pointer visits now; a new list starts at its first entry
  let pointStart = 0;
  let praise = false; // a choice was just made and the next step follows by itself
  let playing = 0; // number of the running "Choose for me", 0 = none
  let plays = 0;
  let byKeyboard = false; // arrow keys also "click" radio buttons; only a pointer click moves on by itself

  const shade = document.createElement("div");
  shade.className = "tour-shade";
  const ring = document.createElement("div");
  ring.className = "tour-ring";
  // Pointer (pulsing circle with an arrow) and speech bubble: decoration only, the card says the same in words
  const pointer = document.createElement("div");
  pointer.className = "tour-pointer";
  pointer.innerHTML = '<i class="tour-circle"></i><i class="tour-circle late"></i><svg viewBox="0 0 24 24"><path d="M3 2.5 20 11l-7.2 2.1L9.4 20Z"/></svg>';
  const bubble = document.createElement("div");
  bubble.className = "tour-say";
  [pointer, bubble].forEach((el) => el.setAttribute("aria-hidden", "true"));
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
  const parts = [shade, ring, card, pointer, bubble];
  parts.forEach((el) => { el.hidden = true; });
  document.body.append(...parts);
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
    let place;
    if (!rect) place = [(innerWidth - w) / 2, steps[index].target ? innerHeight - h - 24 : (innerHeight - h) / 2];
    else if (rect.right + GAP + w + 8 <= innerWidth) place = [rect.right + GAP, clampY(rect.top)];
    else if (rect.left - GAP - w >= 8) place = [rect.left - GAP - w, clampY(rect.top)];
    else if (rect.bottom + GAP + h + 8 <= innerHeight) place = [clampX(rect.left), rect.bottom + GAP];
    else if (rect.top - GAP - h >= 8) place = [clampX(rect.left), rect.top - GAP - h];
    else place = [clampX((innerWidth - w) / 2), innerHeight - h - 8];
    card.style.transform = `translate(${Math.round(clampX(place[0]))}px, ${Math.round(clampY(place[1]))}px)`;
  }

  // What the pointer shows now: one choice after the other, then the offer to choose, or Next when the step is done
  function currentSpot(step) {
    if (spot && (playing || praise)) return spot;
    if (isDone(step) && !step.keepPointing) return { at: '[data-tour-do="next"]', say: step.next ? `${step.next} here` : "Go on here" };
    const spots = step.point();
    if (step.auto) spots.push({ at: '[data-tour-do="auto"]', say: "Or should I choose for you?" });
    const key = `${index}|${spots.map((s) => s.at).join("|")}`;
    if (key !== pointKey) {
      pointKey = key;
      pointStart = performance.now();
    }
    // While the user is typing in one of the fields, the pointer waits there
    const typing = spots.find((s) => document.activeElement && document.activeElement.matches(s.at));
    return typing || spots[Math.floor((performance.now() - pointStart) / POINT_MS) % spots.length];
  }

  function drawPointer(step, ringRect) {
    spot = currentSpot(step);
    const el = one(spot.at);
    const box = visibleRect(el, 0);
    pointer.hidden = !box;
    bubble.hidden = !box;
    if (!box) return;
    const width = box.right - box.left;
    const height = box.bottom - box.top;
    // Lower right corner of a button or field, so its text stays readable; on the map right of the middle, beside the card
    const isMap = spot.at === "#map";
    const x = isMap ? box.left + width * 0.75 : box.right - Math.min(16, width / 4);
    const y = isMap ? box.top + height * 0.5 : box.bottom - Math.min(8, height / 4);
    pointer.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;

    // Bubble below the pointer and inside the highlighted part; above it if it would cover the card
    if (bubble.textContent !== spot.say) bubble.textContent = spot.say;
    const w = bubble.offsetWidth;
    const h = bubble.offsetHeight;
    const own = card.getBoundingClientRect();
    const inRing = ringRect && x >= ringRect.left && x <= ringRect.right && y >= ringRect.top && y <= ringRect.bottom;
    const left = Math.max(8, Math.min(x - 16, (inRing && !isMap ? ringRect.right : innerWidth - 8) - w));
    const below = y + 30;
    const above = (isMap ? y : box.top) - h - 10;
    const hitsCard = !card.contains(el) && left < own.right && left + w > own.left && below < own.bottom && below + h > own.top;
    const top = (hitsCard || below + h > innerHeight - 8) && above >= 8 ? above : below;
    bubble.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px)`;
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
    drawPointer(step, rect);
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

  function setPlaying(id) {
    playing = id;
    card.classList.toggle("is-playing", id > 0);
    button("auto").disabled = id > 0;
    if (!id) pointer.classList.remove("is-pressing");
  }

  function stopActions() {
    cancelAnimationFrame(frame);
    clearTimeout(timer);
    setPlaying(0);
    praise = false;
    pointKey = "";
  }

  function show(i) {
    stopActions();
    index = i;
    shown = "";
    scrolled = false;
    const step = steps[i];
    // On narrow screens inputs and results are drawers: open the one this step needs
    app.setSidebar(step.panel === "sidebar");
    app.setResults(step.panel === "results");
    app.setLayers(Boolean(step.target && step.target.includes(".layer-card"))); // hidden on phones until opened (mobile.css)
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
    stopActions();
    index = -1;
    parts.forEach((el) => { el.hidden = true; });
    byId("tour-start").focus({ preventScroll: true });
  }

  function advanceSoon(step) {
    clearTimeout(timer);
    spot = { at: spot.at, say: "Good choice!" };
    praise = true;
    timer = setTimeout(() => {
      praise = false;
      if (steps[index] === step && isDone(step)) move(1);
    }, step.delay || ADVANCE_MS);
  }

  // "Choose for me": the pointer travels to each input and clicks or types there, so the user sees how it is done.
  // It stops when the step changes or the user clicks somewhere on the page.
  async function play(step) {
    const id = ++plays;
    setPlaying(id);
    for (const action of step.auto()) {
      const el = one(action.at);
      if (!el) break;
      if (el.closest(".sidebar-scroll, .results-scroll")) el.scrollIntoView({ block: "nearest" });
      spot = { at: action.at, say: "I choose this" };
      await sleep(GLIDE_MS + 150);
      if (playing !== id) return;
      pointer.classList.add("is-pressing");
      if (action.type === undefined) action.run();
      else {
        const text = String(action.type);
        for (let n = 1; n <= text.length; n++) {
          el.value = text.slice(0, n); // the page only reacts to the event after the last letter
          await sleep(TYPE_MS);
          if (playing !== id) {
            if (el.value === text.slice(0, n)) el.value = ""; // no half-typed example stays behind
            return;
          }
        }
        el.dispatchEvent(new Event(action.event, { bubbles: true }));
      }
      await sleep(350);
      if (playing !== id) return;
      pointer.classList.remove("is-pressing");
    }
    setPlaying(0);
    if (!isDone(step)) toast("The guide could not choose here. Please choose yourself.", "info");
    else if (step.advance) advanceSoon(step);
  }

  card.addEventListener("click", (event) => {
    const action = event.target.closest("[data-tour-do]");
    if (!action) return;
    if (action.dataset.tourDo === "close") close();
    else if (action.dataset.tourDo === "back") move(-1);
    else if (action.dataset.tourDo === "next") move(1);
    else play(steps[index]);
  });
  document.addEventListener("click", (event) => {
    // The points field and info buttons inside a site row do not open the site; clicks made by play() move on there
    const step = steps[index];
    if (!step || !step.advance || byKeyboard || playing || card.contains(event.target)) return;
    const choice = event.target.closest(step.advance);
    if (!choice || event.target.closest("[data-points], [data-info]")) return;
    // Praise the choice where it was made (a radio button is invisible, its text is the next element)
    const clicked = step.point().find((s) => one(s.at) === choice || one(s.at) === choice.nextElementSibling);
    if (clicked) spot = clicked;
    advanceSoon(step);
  }, true); // capture: a click on a site redraws the list, so afterwards the clicked row is no longer in the page
  document.addEventListener("pointerdown", (event) => {
    byKeyboard = false;
    if (playing && !card.contains(event.target)) setPlaying(0); // the user takes over
  }, true);
  document.addEventListener("keydown", (event) => {
    byKeyboard = true;
    // Escape closes an open info text (app.js) or the valuation window first, then the guide
    if (event.key === "Escape" && index >= 0 && byId("popover").hidden && !document.querySelector("dialog[open]")) {
      event.stopPropagation();
      close();
    }
  }, true);

  // The guide never opens by itself, only from the Guide button
  byId("tour-start").addEventListener("click", () => show(0));
  byId("tour-start").hidden = false;
}
