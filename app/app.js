// EV charging site recommender for Baden-Württemberg.
// Reads the browser-sized files written by src/app_data.py (schema: app/README.md), runs the Erlang marginal-pair sizing
// over the lifetime and the optimizer (js/optimizer.js, optimizer_v1 sections 4 to 6) live on every input change, and
// explains every input and output with info points (explain.json).
import "./js/errorlog.js";
import { byId, escapeHtml, num, classIndex, storage } from "./js/util.js";
import { loadJSON, toast } from "./js/status.js";
import { initAccount } from "./js/account.js";
import { initTour } from "./js/tour.js";
import { initChat } from "./js/chat.js";
import { downloadValuation } from "./js/dcf.js";
import { downloadSites } from "./js/export.js";
import { openValuation } from "./js/valuation.js";
import { findSaved, initSaved, relinkSaved, savedSites, toggleSaved, updateSaved } from "./js/savedSites.js";
import { openMySites, refreshMySites } from "./js/mySites.js";
import { optimize as optimizeType, investment, sizes, sizeSite, curvesFor, bestSize, hourSlots, discount, BASE_YEAR, M_PER_DEG_LAT, mPerDegLon, distanceM, servedPerYear } from "./js/optimizer.js";

const account = initAccount(); // greeting and log-out button, without waiting for the data

const DATA = "../data/processed/app/";
const DATA_VERSION = 5; // must match APP_DATA_VERSION in src/app_data.py
const FILES = ["candidates", "cells", "stations", "overused", "sizing", "scenarios", "defaults", "places"];
const TYPES = ["AC", "DC"];
// Detailed cost table: [key in build_types, label, display factor (stored value x factor = shown value), step]
const COST_FIELDS = [
  ["site_eur", "Fixed cost per site (€)", 1, 500],
  ["grid_eur_per_kw", "Grid contribution (€ per kW above the free kW)", 1, 5],
  ["grid_free_kw", "Free grid power (kW)", 1, 5],
  ["point_eur", "Cost per point (€)", 1, 500],
  ["running_eur", "Running costs (€ per point per year)", 1, 50],
  ["lifetime", "Lifetime (years)", 1, 1],
  ["rate", "Discount rate (%)", 100, 0.5],
  ["delivered_kw", "Delivered power while plugged in (kW)", 1, 1],
  ["price", "Price, net (ct/kWh)", 100, 1],
  ["energy", "Energy cost (ct/kWh)", 100, 1],
  ["quota", "Greenhouse-gas quota (ct/kWh)", 100, 1],
];
const USAGE_BREAKS = [1.5, 2, 3, 4, 5, 7]; // hours per point per day
const USAGE_COLORS = ["#fff7ec", "#fee8c8", "#fdd49e", "#fdbb84", "#fc8d59", "#e34a33", "#b30000"];
const MAX_CANDIDATE_DOTS = 15000;
const RANKED_LIMIT = 200; // picks beyond this rank get a plain dot on the map and no list row (keeps big budgets fast)
const NEAR_LIMIT = 10; // "close to profitable" list: best site of up to this many municipalities without a pick
const RUN_DELAY_MS = 120;

const clone = (value) => JSON.parse(JSON.stringify(value));
const hours = (occupancy) => occupancy * 24;
const euro = (value) => `${value < 0 ? "−" : ""}€${num(Math.abs(Math.round(value)))}`;

// ---------------------------------------------------------------------------
// Theme, drawers
// ---------------------------------------------------------------------------
const root = document.documentElement;
const systemDark = matchMedia("(prefers-color-scheme: dark)");
const isDark = () => root.dataset.theme === "dark" || (root.dataset.theme !== "light" && systemDark.matches);

function themeChanged() {
  const dark = isDark();
  const button = byId("theme-toggle");
  button.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
  button.setAttribute("aria-pressed", String(dark));
  if (map) {
    map.getContainer().classList.toggle("tiles-muted", !dark);
    map.getContainer().classList.toggle("tiles-dark", dark);
    if (mask) mask.setStyle({ fillColor: dark ? "#000000" : "#475569", fillOpacity: dark ? 0.7 : 0.6 }); // grey outside BW
    styleKreise();
  }
}
byId("theme-toggle").addEventListener("click", () => {
  root.dataset.theme = isDark() ? "light" : "dark";
  storage.set("theme", root.dataset.theme);
  themeChanged();
});
systemDark.addEventListener("change", () => {
  if (!root.dataset.theme) themeChanged();
});

// Tab bar on phones (mobile.css): one view at a time; data-tab is the body class of the view, "" is the map
const tabs = [...document.querySelectorAll("[data-tab]")];
const phone = matchMedia("(max-width: 640px)");
function markTab() {
  const open = tabs.find((tab) => tab.dataset.tab && document.body.classList.contains(tab.dataset.tab));
  tabs.forEach((tab) => {
    const current = tab === (open || tabs.find((other) => !other.dataset.tab));
    tab.classList.toggle("is-current", current);
    tab.setAttribute("aria-current", String(current));
  });
}
function setLayers(open) {
  const siteOpen = document.querySelector(".map-wrap").classList.contains("popup-open");
  if (open) map.closePopup(); // an open site hides the layer card (app.css)
  if (open) document.querySelector(".layer-card").open = true; // the Layers tab of phones shows the switches at once
  document.body.classList.toggle("layers-open", open);
  markTab();
  if (open && phone.matches) showSitesBesideLayers(siteOpen);
}
// Phones: the layers are read together with the recommended sites. Coming from a single site, or when no site lies between
// the layer card and the legend, the map goes back to the whole area; otherwise it stays where the user moved it
function showSitesBesideLayers(siteOpen) {
  const box = byId("map").getBoundingClientRect();
  const legend = byId("legend");
  const top = document.querySelector(".layer-card").getBoundingClientRect().bottom - box.top;
  const bottom = legend.offsetHeight ? box.bottom - legend.getBoundingClientRect().top : 0;
  const free = L.bounds([0, top], [box.width, box.height - bottom]);
  const visible = [...markers.values()].some((marker) => free.contains(map.latLngToContainerPoint(marker.getLatLng())));
  if (siteOpen || (markers.size && !visible)) fitArea({ paddingTopLeft: [20, top + 14], paddingBottomRight: [20, bottom + 14] });
}
function showTab(view) {
  setSidebar(view === "sidebar-open");
  setResults(view === "results-open");
  setLayers(view === "layers-open");
}
tabs.forEach((tab) => tab.addEventListener("click", () => showTab(tab.dataset.tab)));
phone.addEventListener("change", () => showTab("")); // turning the phone or resizing starts at the map

const drawerOpen = () => document.body.classList.contains("sidebar-open") || document.body.classList.contains("results-open");
// The map behind an open drawer cannot be reached with the keyboard (drawers exist only on small screens)
function syncInert() {
  document.querySelector(".map-wrap").inert = drawerOpen() && (phone.matches || getComputedStyle(byId("sidebar-toggle")).display !== "none");
}
window.addEventListener("resize", syncInert);

function drawer(bodyClass, toggleId, closeId) {
  const button = byId(toggleId);
  const set = (open) => {
    document.body.classList.toggle(bodyClass, open);
    button.setAttribute("aria-expanded", String(open));
    byId("scrim").hidden = !drawerOpen();
    syncInert();
    markTab();
  };
  button.addEventListener("click", () => {
    const open = !document.body.classList.contains(bodyClass);
    set(open);
    if (open) byId(closeId).focus({ preventScroll: true });
  });
  byId(closeId).addEventListener("click", () => {
    set(false);
    button.focus();
  });
  byId("scrim").addEventListener("click", () => set(false));
  return set;
}
const setSidebar = drawer("sidebar-open", "sidebar-toggle", "sidebar-close");
const setResults = drawer("results-open", "results-toggle", "results-close");

// ---------------------------------------------------------------------------
// Info points (texts in explain.json)
// ---------------------------------------------------------------------------
let explain = {};
const popover = byId("popover");
let popoverOwner = null;
const infoButton = (key) => `<button class="info" type="button" data-info="${key}" aria-label="About: ${escapeHtml(explain[key]?.title || key)}">i</button>`;

function closePopover() {
  popover.hidden = true;
  if (popoverOwner) popoverOwner.setAttribute("aria-expanded", "false");
  popoverOwner = null;
}

function openPopover(button) {
  const key = button.dataset.info;
  const entry = explain[key];
  if (!entry) {
    toast(`No info text for "${key}" in explain.json`);
    return;
  }
  if (popoverOwner) popoverOwner.setAttribute("aria-expanded", "false");
  popoverOwner = button;
  button.setAttribute("aria-expanded", "true");
  byId("popover-title").textContent = entry.title;
  byId("popover-body").innerHTML = entry.items
    ? `<ul>${entry.items.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>`
    : `<p>${escapeHtml(entry.text)}</p>`;
  popover.hidden = false;
  const rect = button.getBoundingClientRect();
  const width = popover.offsetWidth;
  const height = popover.offsetHeight;
  const left = Math.min(Math.max(8, rect.left - 12), window.innerWidth - width - 8);
  let top = rect.bottom + 8;
  if (top + height > window.innerHeight - 8) top = Math.max(8, rect.top - height - 8);
  popover.style.left = `${left}px`;
  popover.style.top = `${top}px`;
  popover.focus({ preventScroll: true });
}

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-info]");
  if (button) {
    event.preventDefault();
    event.stopPropagation();
    if (popoverOwner === button && !popover.hidden) closePopover();
    else openPopover(button);
    return;
  }
  if (!popover.hidden && !popover.contains(event.target)) closePopover();
}, true);
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  if (!popover.hidden) {
    const owner = popoverOwner;
    closePopover();
    if (owner) owner.focus();
  } else if (document.querySelector(".map-wrap").classList.contains("popup-open") && !drawerOpen()) {
    const inside = document.activeElement.closest(".leaflet-popup");
    map.closePopup();
    if (inside) byId("map").focus({ preventScroll: true });
  } else if (drawerOpen()) {
    const toggle = byId(document.body.classList.contains("sidebar-open") ? "sidebar-toggle" : "results-toggle");
    setSidebar(false);
    setResults(false);
    toggle.focus();
  }
});
byId("popover-close").addEventListener("click", () => {
  const owner = popoverOwner;
  closePopover();
  if (owner) owner.focus();
});

// ---------------------------------------------------------------------------
// Map
// ---------------------------------------------------------------------------
const badenWuerttemberg = L.latLngBounds([47.5, 7.5], [49.8, 10.5]);
// The view never reaches further than VIEW_MARGIN_KM beyond Baden-Wuerttemberg (pan and zoom out are limited)
const VIEW_MARGIN_KM = 30;
const viewBounds = L.latLngBounds(
  [47.5 - VIEW_MARGIN_KM / 111, 7.5 - VIEW_MARGIN_KM / (111 * Math.cos((47.5 * Math.PI) / 180))],
  [49.8 + VIEW_MARGIN_KM / 111, 10.5 + VIEW_MARGIN_KM / (111 * Math.cos((49.8 * Math.PI) / 180))],
);
const map = L.map("map", { preferCanvas: true, zoomControl: false, maxBounds: viewBounds, maxBoundsViscosity: 1 });
const MIN_ZOOM = 8; // the scale bar then reads 30 km
const limitZoom = () => map.setMinZoom(Math.max(MIN_ZOOM, map.getBoundsZoom(viewBounds))); // at least the zoom at which the whole area just fits
map.fitBounds(badenWuerttemberg);
limitZoom();
L.control.zoom({ position: "bottomright" }).addTo(map);
L.control.scale({ position: "bottomright", imperial: false }).addTo(map);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
}).addTo(map);
map.createPane("mask");
map.getPane("mask").style.zIndex = 250;
map.getPane("mask").style.pointerEvents = "none";
map.createPane("usage");
map.getPane("usage").style.zIndex = 300;
map.getPane("usage").style.pointerEvents = "none";
map.createPane("picks");
map.getPane("picks").style.zIndex = 650;
let mask = null;
let kreiseLayer = null;
themeChanged();

const areaLayer = L.layerGroup().addTo(map);
const picksLayer = L.layerGroup().addTo(map);
const candidatesLayer = L.layerGroup();
const candidateRenderer = L.canvas({ padding: 0.5, tolerance: 6 }); // tolerance: small dots stay easy to hit
const overusedLayer = L.layerGroup();
const stationsLayer = L.layerGroup();
const markers = new Map(); // candidate id -> pick marker

// ---------------------------------------------------------------------------
// Data
// ---------------------------------------------------------------------------
let D = null; // all loaded files
let C = null; // candidates as typed arrays
let kreisFeatures = []; // index-aligned with D.candidates.kreise
let kreisGrowth = null; // { Kreis index: { "2030": factor, "2035": factor } } from scenarios.json, null without the scenario workbook
let SLOTS = null; // { AC, DC }: 48 hour slots of the Erlang sizing (sizing.json)
const curveCache = new Map(); // candidate id -> served curves (js/optimizer.js curvesFor); cleared when the area changes
const places = new Map(); // datalist label -> [lat, lon]

function fatal(message) {
  byId("fatal-text").innerHTML = message;
  byId("fatal").hidden = false;
}

async function loadAll() {
  explain = await loadJSON("explain.json", "info texts").catch((error) => {
    console.error("Could not load explain.json", error);
    toast("Info texts (app/explain.json) could not be loaded; info points stay empty.");
    return {};
  });
  // The address stays the same, so the browser keeps the files. It asks the server every time whether they changed
  // ("Cache-Control: no-cache" in deploy/Caddyfile and src/serve.py) and downloads only new ones.
  const results = await Promise.allSettled(FILES.map((name) => loadJSON(`${DATA}${name}.json`, `${name}.json`)));
  const missing = FILES.filter((name, i) => results[i].status === "rejected");
  if (missing.length) {
    results.forEach((result) => result.status === "rejected" && console.error("App data", result.reason));
    fatal(`Could not load ${missing.map((name) => `<code>data/processed/app/${name}.json</code>`).join(", ")}. ` +
      "The data folder is not in git; generate it on this computer:");
    return false;
  }
  D = Object.fromEntries(FILES.map((name, i) => [name, results[i].value]));
  const outdated = FILES.filter((name) => (D[name].meta || {}).version !== DATA_VERSION);
  if (outdated.length) {
    console.error("App data outdated", outdated);
    fatal(`${outdated.map((name) => `<code>${name}.json</code>`).join(", ")} ${outdated.length === 1 ? "has" : "have"} a data version other than ${DATA_VERSION} ` +
      "(made by a different version of <code>src/app_data.py</code>). Run it again; it rewrites the files:");
    return false;
  }
  return true;
}

function prepareCandidates() {
  const { columns, rows } = D.candidates;
  const col = Object.fromEntries(columns.map((name, i) => [name, i]));
  const n = rows.length;
  const arrays = {
    n,
    col,
    rows,
    lat: new Float64Array(n),
    lon: new Float64Array(n),
    occ: new Float32Array(n),
    demand: new Float64Array(n), // offered point-hours per day today (pipeline inversion of occ, optimizer_v1 §4)
    sat: new Uint8Array(n), // 1 = prediction near the ceiling, offered demand capped
    kreis: new Uint8Array(n),
    gem: new Uint16Array(n), // municipality index into D.candidates.gemeinden
    oor: new Uint8Array(n), // number of key features outside the training range
    type: new Uint8Array(n), // 0 AC, 1 DC
    low: new Uint8Array(n), // derived from feedM and the user's low-confidence distance (setLowConfidence)
    feedM: new Float32Array(n),
    existM: new Float32Array(n), // metres to the nearest existing station of the same type (existing-station spacing)
    byId: new Map(), // candidate id -> row index
  };
  rows.forEach((row, i) => {
    arrays.lat[i] = row[col.lat];
    arrays.lon[i] = row[col.lon];
    arrays.occ[i] = row[col.occ];
    arrays.demand[i] = row[col.demand];
    arrays.sat[i] = row[col.sat];
    arrays.kreis[i] = row[col.kreis];
    arrays.gem[i] = row[col.gemeinde];
    arrays.type[i] = row[col.type] === "DC" ? 1 : 0;
    arrays.feedM[i] = row[col.feed_m];
    arrays.oor[i] = row[col.out_of_range];
    arrays.existM[i] = row[col.existing_m];
    arrays.byId.set(row[col.id], i);
  });
  return arrays;
}

// Low confidence = nearest station with usage data further away than the user's distance, or key features outside the
// range the model was trained on (decision record v2 section 7)
function setLowConfidence(km) {
  const limit = km * 1000;
  let count = 0;
  for (let i = 0; i < C.n; i++) {
    C.low[i] = C.feedM[i] > limit || C.oor[i] > 0 ? 1 : 0;
    count += C.low[i];
  }
  return count;
}

function lowReasons(i) {
  const reasons = [];
  if (C.feedM[i] > state.lowConfKm * 1000) reasons.push("far from stations with usage data");
  if (C.oor[i] > 0) reasons.push(`unusual location: ${C.oor[i]} feature${C.oor[i] === 1 ? "" : "s"} outside the range the model was trained on`);
  return reasons;
}

function prepareFactors() {
  const byAgs = D.scenarios.factors || {};
  kreisGrowth = Object.keys(byAgs).length
    ? Object.fromEntries(D.candidates.kreise.map((k, i) => [i, byAgs[k.ags]]).filter(([, f]) => f)) : null;
  SLOTS = { AC: hourSlots(D.sizing, "AC"), DC: hourSlots(D.sizing, "DC") };
}

// Spelling without special letters: "Tübingen", "Tuebingen" and "Tubingen" are the same
const foldName = (text) => text.trim().toLowerCase().replace(/ß/g, "ss").replace(/ä|ae/g, "a").replace(/ö|oe/g, "o").replace(/ü|ue/g, "u");

function findPlace(text) {
  const query = foldName(text);
  const all = [...places.values()];
  return places.get(text.trim().toLowerCase()) || all.find((p) => foldName(p.label) === query) || all.find((p) => foldName(p.label).startsWith(query));
}

function preparePlaces() {
  const { columns, rows } = D.places;
  const col = Object.fromEntries(columns.map((name, i) => [name, i]));
  const kreisName = Object.fromEntries(D.candidates.kreise.map((k) => [k.ags, k.name]));
  const counts = {};
  rows.forEach((row) => { counts[row[col.name]] = (counts[row[col.name]] || 0) + 1; });
  rows.forEach((row) => {
    const name = row[col.name];
    // Towns with the same name get their Kreis added
    const label = counts[name] > 1 ? `${name} (${kreisName[row[col.kreis_ags]] || row[col.kreis_ags]})` : name;
    places.set(label.toLowerCase(), { label, latlng: [row[col.lat], row[col.lon]] });
  });
  byId("place-list").innerHTML = [...places.values()].map((p) => `<option value="${escapeHtml(p.label)}"></option>`).join("");
}

// ---------------------------------------------------------------------------
// State and inputs (everything starts empty; Advanced and cost components start at their defaults)
// ---------------------------------------------------------------------------
const state = {
  areaMode: null, // "radius" | "kreis"
  center: null, // [lat, lon]
  centerLabel: "", // town name of the centre, empty after a map click
  radiusKm: null,
  kreise: new Set(),
  charger: null, // "ac" | "dc" | "both"
  budgetMode: "simple",
  budget: { AC: null, DC: null },
  cost: null,
  maxPts: { AC: 8, DC: 12 },
  spacing: { AC: 500, DC: 3000 },
  existing: { AC: 250, DC: 1000 }, // minimum distance to an existing station of the same type (0 = off)
  hideLow: false,
  growth: { on: true, rate: 0.05 }, // demand growth over the lifetime (Kreis factors replace the rate when available)
  lowConfKm: 2,
  lowCount: 0,
  overrides: new Map(), // candidate id -> points
  tab: "AC",
  active: null, // selected pick id
  edited: null, // last change of the number of points: { id, before }, for the note when the site leaves the list
  fitPending: false, // zoom to the area after the next run
};

const activeTypes = () => (!state.charger ? [] : state.charger === "both" ? TYPES : [state.charger.toUpperCase()]);
const costFor = (type) => (state.budgetMode === "detailed" ? state.cost[type] : D.defaults.build_types[type]);
const radioValue = (name) => {
  const checked = document.querySelector(`input[name="${name}"]:checked`);
  return checked ? checked.value : null;
};
const numberOrNull = (input) => {
  const value = Number(input.value);
  return input.value.trim() === "" || !Number.isFinite(value) ? null : value;
};
const numberOf = (input, fallback) => numberOrNull(input) ?? fallback;

function areaComplete() {
  if (state.areaMode === "radius") return Boolean(state.center && state.radiusKm > 0);
  if (state.areaMode === "kreis") return state.kreise.size > 0;
  return false;
}

// What is still missing before the optimizer can run (shown as a checklist)
function missingInputs() {
  const steps = [];
  steps.push({ label: "Area", done: areaComplete(),
    hint: !state.areaMode ? "choose Radius or Landkreise" :
      state.areaMode === "radius" ? (!state.center ? "set a centre (town or map click)" : "enter a radius in km") : "pick at least one Landkreis" });
  steps.push({ label: "Charger type", done: activeTypes().length > 0, hint: "AC, DC or both" });
  const budgetsDone = activeTypes().length > 0 && activeTypes().every((t) => state.budget[t] > 0);
  steps.push({ label: "Budget", done: budgetsDone,
    hint: activeTypes().length ? `enter the ${activeTypes().filter((t) => !(state.budget[t] > 0)).join(" and ")} budget` : "after the charger type" });
  return steps;
}

let timer = null;
function schedule() {
  clearTimeout(timer);
  timer = setTimeout(run, RUN_DELAY_MS);
}

function buildCostTable() {
  const recheck = (D.defaults.recheck || []).map((text) => `<tr class="recheck-row"><td colspan="3"><span class="warn-note">⚠ To be rechecked: ${escapeHtml(text)}</span></td></tr>`).join("");
  byId("cost-body").innerHTML = COST_FIELDS.map(([key, label, , step]) =>
    `<tr><th scope="row">${label}</th>${TYPES.map((t) =>
      `<td data-type="${t}"><input type="number" min="0" step="${step}" data-cost="${t}.${key}" aria-label="${t} ${label}"></td>`).join("")}</tr>` +
    (key === "energy" ? recheck : "")).join("");
  fillCostInputs();
  document.querySelectorAll("[data-cost]").forEach((input) => input.addEventListener("input", readInputs));
}

const costFactor = (key) => COST_FIELDS.find((field) => field[0] === key)[2];

function fillCostInputs() {
  document.querySelectorAll("[data-cost]").forEach((input) => {
    const [t, key] = input.dataset.cost.split(".");
    input.value = Number((state.cost[t][key] * costFactor(key)).toFixed(4));
  });
}

function buildKreisList() {
  const list = byId("kreis-list");
  list.innerHTML = D.candidates.kreise.map((k, i) =>
    `<li data-name="${escapeHtml(k.name.toLowerCase())}"><label><input type="checkbox" value="${i}"> ${escapeHtml(k.name)}<span class="kreis-type">${escapeHtml(k.type)}</span></label></li>`).join("");
  list.addEventListener("change", (event) => {
    const i = Number(event.target.value);
    if (event.target.checked) state.kreise.add(i);
    else state.kreise.delete(i);
    state.fitPending = true;
    kreiseChanged();
  });
  byId("kreis-filter").addEventListener("input", (event) => {
    const query = event.target.value.trim().toLowerCase();
    list.querySelectorAll("li").forEach((li) => {
      li.hidden = query !== "" && !li.dataset.name.includes(query);
    });
  });
  byId("kreis-chips").addEventListener("click", (event) => {
    const chip = event.target.closest(".chip");
    if (!chip) return;
    state.kreise.delete(Number(chip.dataset.kreis));
    kreiseChanged();
    (document.querySelector("#kreis-chips .chip") || list.querySelector("input")).focus({ preventScroll: true });
  });
}

function kreiseChanged() {
  byId("kreis-list").querySelectorAll("input").forEach((input) => {
    input.checked = state.kreise.has(Number(input.value));
  });
  byId("kreis-chips").innerHTML = state.kreise.size
    ? [...state.kreise].map((i) =>
      `<button type="button" class="chip" data-kreis="${i}" aria-label="Remove ${escapeHtml(D.candidates.kreise[i].name)}">${escapeHtml(D.candidates.kreise[i].name)}<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>`).join("")
    : '<span class="hint">No Kreis selected yet: tick one below or click the map.</span>';
  schedule();
}

function setCenter(latlng, label) {
  state.center = latlng;
  state.centerLabel = label || "";
  byId("place").value = state.centerLabel;
  byId("place-error").hidden = true;
  state.fitPending = true;
  schedule();
}

// Lifetime used in the flat-rate growth note: the longest of the chosen charger types (both types before a choice)
const growthYears = () => Math.round(Math.max(...(activeTypes().length ? activeTypes() : TYPES).map((t) => state.cost[t].lifetime)));

function readInputs() {
  const previousRadius = state.radiusKm;
  state.areaMode = radioValue("area-mode");
  state.radiusKm = numberOrNull(byId("radius"));
  if (state.radiusKm !== null && state.radiusKm <= 0) state.radiusKm = null;
  if (state.radiusKm !== previousRadius) state.fitPending = true;
  state.charger = radioValue("charger");
  state.budgetMode = radioValue("budget-mode");
  state.hideLow = byId("hide-low").checked;
  state.growth.on = byId("growth-on").checked;
  state.growth.rate = Math.min(1, Math.max(-0.5, numberOf(byId("growth-rate"), D.defaults.growth.rate * 100) / 100));
  byId("growth-rate-field").hidden = Boolean(kreisGrowth);
  byId("growth-rate").disabled = !state.growth.on;
  byId("growth-note").textContent = !state.growth.on ? "Off: every year has today's predicted demand."
    : kreisGrowth ? "Each site's demand changes with its Kreis scenario factor for 2030 and 2035 (StandortTOOL demand ÷ supply trend), interpolated per year. A scenario, not a forecast."
      : `Demand per point grows ${num(state.growth.rate * 100, 1)} % per year (×${num((1 + state.growth.rate) ** growthYears(), 2)} after ${growthYears()} years). A scenario, not a forecast.`;
  const lowConfKm = Math.max(0.1, numberOf(byId("lowconf-km"), D.candidates.meta.low_confidence_m / 1000));
  if (lowConfKm !== state.lowConfKm || !state.lowCount) {
    state.lowConfKm = lowConfKm;
    state.lowCount = setLowConfidence(lowConfKm);
  }
  byId("lowconf-note").textContent = `${num((state.lowCount / C.n) * 100, 1)} % of all candidates`;
  TYPES.forEach((t) => {
    const budget = numberOrNull(byId(`budget-${t}`));
    state.budget[t] = budget === null ? null : Math.max(0, budget);
    state.maxPts[t] = Math.max(1, Math.round(numberOf(byId(`maxpts-${t}`), D.defaults.max_points[t])));
    state.spacing[t] = Math.max(0, numberOf(byId(`spacing-${t}`), D.defaults.spacing_m[t]));
    state.existing[t] = Math.max(0, numberOf(byId(`existing-${t}`), D.defaults.existing_spacing_m[t]));
  });
  document.querySelectorAll("[data-cost]").forEach((input) => {
    const [t, key] = input.dataset.cost.split(".");
    const factor = costFactor(key);
    const value = Math.max(0, numberOf(input, D.defaults.build_types[t][key] * factor) / factor);
    // Lifetime must stay positive (annuity), rate below 100 %
    state.cost[t][key] = key === "lifetime" ? Math.max(1, value) : key === "rate" ? Math.min(value, 0.99) : value;
  });

  byId("area-hint").hidden = Boolean(state.areaMode);
  byId("area-radius").hidden = state.areaMode !== "radius";
  byId("area-kreis").hidden = state.areaMode !== "kreis";
  byId("budget-hint").hidden = activeTypes().length > 0;
  byId("cost-detail").hidden = state.budgetMode !== "detailed" || !activeTypes().length;
  document.querySelectorAll("[data-type]").forEach((el) => el.classList.toggle("is-off", !activeTypes().includes(el.dataset.type)));
  if (activeTypes().length && !activeTypes().includes(state.tab)) setTab(activeTypes()[0]);
  schedule();
}

function setTab(type) {
  state.tab = type;
  const input = document.querySelector(`input[name="picks-tab"][value="${type}"]`);
  if (input) input.checked = true;
}

function initInputs() {
  const d = D.defaults;
  state.cost = clone(d.build_types);
  state.growth = { ...d.growth };
  byId("growth-on").checked = d.growth.on;
  byId("growth-rate").value = Number((d.growth.rate * 100).toFixed(2));
  TYPES.forEach((t) => {
    byId(`budget-${t}`).value = "";
    byId(`budget-${t}`).placeholder = `e.g. ${num(d.budget_eur[t])}`;
    byId(`maxpts-${t}`).value = d.max_points[t];
    byId(`spacing-${t}`).value = d.spacing_m[t];
    byId(`existing-${t}`).value = d.existing_spacing_m[t];
  });
  byId("radius").value = "5";
  byId("lowconf-km").value = D.candidates.meta.low_confidence_m / 1000;
  byId("place").value = "";
  document.querySelectorAll('input[name="area-mode"], input[name="charger"]').forEach((input) => { input.checked = false; });
  buildCostTable();
  buildKreisList();
  kreiseChanged();

  document.querySelectorAll(".inputs input:not([data-cost]):not(#kreis-filter):not(#place):not([type=checkbox][value])")
    .forEach((input) => input.addEventListener(input.type === "radio" || input.type === "checkbox" ? "change" : "input", readInputs));
  document.querySelectorAll('input[name="area-mode"]').forEach((input) => input.addEventListener("change", () => {
    state.fitPending = true;
    if (input.value === "kreis") byId("kreis-filter").focus(); // ready to type a Landkreis
  }));
  document.querySelectorAll('input[name="charger"]').forEach((input) => input.addEventListener("change", () => {
    byId(input.value === "dc" ? "budget-DC" : "budget-AC").focus(); // the first budget field shown
  }));
  byId("place").addEventListener("change", (event) => {
    const text = event.target.value.trim();
    if (!text) return;
    const place = findPlace(text);
    if (place) {
      setCenter(place.latlng, place.label);
      return;
    }
    // The old results stay, so the field must not show the unknown name
    event.target.value = state.centerLabel;
    byId("place-error").textContent = `"${text}" is not a town in Baden-Württemberg.${state.center ? ` The map still shows ${state.centerLabel || "your last centre"}.` : ""} Choose one from the list or click the map.`;
    byId("place-error").hidden = false;
  });
  document.querySelectorAll('input[name="picks-tab"]').forEach((input) => input.addEventListener("change", () => {
    state.tab = radioValue("picks-tab");
    renderResults();
  }));
  byId("cost-reset").addEventListener("click", () => {
    state.cost = clone(d.build_types);
    fillCostInputs();
    readInputs();
  });
  byId("override-reset").addEventListener("click", () => {
    const ids = [...state.overrides.keys()];
    state.overrides.clear();
    ids.forEach(keepSavedPoints);
    schedule();
  });
  ["layer-candidates", "layer-usage", "layer-overused", "layer-stations"].forEach((id) => byId(id).addEventListener("change", applyLayers));
  document.querySelectorAll('input[name="usage-type"]').forEach((input) => input.addEventListener("change", () => {
    usageLayer.redraw();
    renderLegend();
  }));
}

// ---------------------------------------------------------------------------
// Area
// ---------------------------------------------------------------------------
function areaFilter() {
  if (!areaComplete()) return () => false;
  if (state.areaMode === "radius") {
    const [clat, clon] = state.center;
    const r = state.radiusKm * 1000;
    const dLat = r / M_PER_DEG_LAT;
    const dLon = r / mPerDegLon(clat);
    return (i) => Math.abs(C.lat[i] - clat) <= dLat && Math.abs(C.lon[i] - clon) <= dLon && distanceM(C.lat[i], C.lon[i], clat, clon) <= r;
  }
  return (i) => state.kreise.has(C.kreis[i]);
}

function pointInRing(lat, lon, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if (yi > lat !== yj > lat && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

function kreisAt(lat, lon) {
  return kreisFeatures.findIndex((feature) => {
    if (!feature) return false;
    const polygons = feature.geometry.type === "Polygon" ? [feature.geometry.coordinates] : feature.geometry.coordinates;
    return polygons.some((rings) => rings.reduce((inside, ring) => (pointInRing(lat, lon, ring) ? !inside : inside), false));
  });
}

function drawArea() {
  areaLayer.clearLayers();
  if (state.areaMode === "radius" && state.center) {
    if (state.radiusKm > 0) {
      L.circle(state.center, { radius: state.radiusKm * 1000, color: "#2563eb", weight: 2, dashArray: "6 6", fillOpacity: 0.04, interactive: false }).addTo(areaLayer);
    }
    L.circleMarker(state.center, { radius: 5, color: "#ffffff", weight: 2, fillColor: "#2563eb", fillOpacity: 1, interactive: false }).addTo(areaLayer);
  }
  byId("center-label").textContent = state.center
    ? `Centre ${state.center[0].toFixed(3)}, ${state.center[1].toFixed(3)}. Click the map to move it.`
    : "No centre yet: type a town or click the map.";
  styleKreise();
}

function styleKreise() {
  if (!kreiseLayer) return;
  const dark = isDark();
  kreiseLayer.eachLayer((layer) => {
    const selected = state.areaMode === "kreis" && state.kreise.has(layer.feature.properties.index);
    layer.setStyle({
      color: selected ? "#2563eb" : dark ? "#94a3b8" : "#475569",
      weight: selected ? 2.5 : state.areaMode === "kreis" ? 1 : 0.6,
      opacity: state.areaMode === "kreis" || selected ? 0.9 : 0.4,
      fillColor: "#2563eb",
      fillOpacity: selected ? 0.08 : 0,
    });
  });
}

const calmMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const flight = () => (calmMotion.matches ? { animate: false } : { duration: 0.6 });

function fitArea(room = { padding: [30, 30] }) {
  if (state.areaMode === "radius" && state.center) {
    if (state.radiusKm > 0) map.flyToBounds(L.latLng(state.center).toBounds(state.radiusKm * 2000), { ...room, ...flight() });
    else map.flyTo(state.center, Math.max(map.getZoom(), 11), flight());
  } else if (state.areaMode === "kreis" && state.kreise.size && kreiseLayer) {
    const bounds = L.latLngBounds([]);
    kreiseLayer.eachLayer((layer) => state.kreise.has(layer.feature.properties.index) && bounds.extend(layer.getBounds()));
    if (bounds.isValid()) map.flyToBounds(bounds, { ...room, ...flight() });
  }
}

// A click beside an open popup only closes it (Leaflet does that on "preclick") and must not move the search area
let closesPopup = false;
map.on("preclick", () => { closesPopup = document.querySelector(".map-wrap").classList.contains("popup-open"); });
map.on("click", (event) => {
  if (!D || closesPopup) return;
  const { lat, lng } = event.latlng;
  if (state.areaMode === "radius") {
    setCenter([lat, lng], "");
  } else if (state.areaMode === "kreis") {
    const i = kreisAt(lat, lng);
    if (i < 0) return;
    if (state.kreise.has(i)) state.kreise.delete(i);
    else state.kreise.add(i);
    kreiseChanged();
  }
});

// ---------------------------------------------------------------------------
// Sizing and optimizer: js/optimizer.js (decision record v2 section 5 and 9), run on today's prediction
// ---------------------------------------------------------------------------
// Existing-station spacing (params.EXISTING_SPACING_M): a candidate closer than the distance to an existing station
// of its own type is not eligible (same rule in src/optimize.py)
function eligible(i) {
  return C.existM[i] >= state.existing[TYPES[C.type[i]]];
}

function settingsFor(type, budget) {
  return {
    cost: costFor(type),
    slots: SLOTS[type],
    growth: { on: state.growth.on, rate: state.growth.rate, factors: kreisGrowth },
    maxPoints: state.maxPts[type],
    spacing: state.spacing[type],
    budget,
    overrides: state.overrides,
    cache: curveCache,
  };
}

// What the optimizer needs of candidate i
function candidateInput(i) {
  return { id: C.rows[i][C.col.id], lat: C.lat[i], lon: C.lon[i], demand: C.demand[i], sat: C.sat[i], kreis: C.kreis[i] };
}

function optimize(type, inArea) {
  const t = type === "AC" ? 0 : 1;
  const active = activeTypes().includes(type);
  const budget = active ? state.budget[type] || 0 : 0;
  const empty = { type, budget, used: 0, picks: [], near: [], inArea: 0, profitable: 0, skippedSpacing: 0, skippedBudget: 0, nearExisting: 0 };
  if (!active) return empty;
  const list = [];
  let nearExisting = 0;
  for (let i = 0; i < C.n; i++) {
    if (C.type[i] !== t || (state.hideLow && C.low[i]) || !inArea(i)) continue;
    if (!eligible(i)) { nearExisting++; continue; } // existing-station spacing: not eligible, never reaches the optimizer
    list.push(candidateInput(i));
  }
  const settings = settingsFor(type, budget);
  const result = optimizeType(list, settings);
  result.type = type;
  result.nearExisting = nearExisting;
  result.picks = result.picks.map((pick) => {
    const i = C.byId.get(pick.id);
    return { ...pick, i, type, points: pick.n, low: Boolean(C.low[i]) };
  });
  result.near = budget > 0 ? nearProfitable(type, list, result, settings) : [];
  return result;
}

// "Close to profitable": for every municipality in the area without a pick of this type, its best candidate.
// Either it is profitable but was not picked (blocked by the spacing rule or the budget), or it is unprofitable and we
// show how many hours per point per day it would need to break even. Display only; the optimizer is unchanged.
// One candidate sized and priced like a pick, with the hours per point it would need to break even over its lifetime:
// lifetime margin R and lifetime cost K (investment + discounted running costs); about R / K of the needed usage
function breakEven(npv, investment, n, hoursPerPoint, s) {
  const sumDisc = discount(s.cost).reduce((a, b) => a + b, 0);
  const cost = investment + n * s.cost.running_eur * sumDisc;
  const revenue = npv + cost;
  return {
    neededPerPoint: revenue > 0 ? (hoursPerPoint * cost) / revenue : Infinity,
    shortfall: npv > 0 ? 0 : revenue > 0 ? 1 - revenue / cost : 1,
  };
}

function candidateEntry(i, type, s) {
  const cand = candidateInput(i);
  const site = sizeSite(cand, s);
  return { ...site, id: cand.id, i, type, points: site.n, low: Boolean(C.low[i]), near: true,
    ...breakEven(site.npv, site.investment, site.n, site.hoursPerPoint, s) };
}

// The same ranking values as candidateEntry, without the full popup detail (scored for every candidate in the area)
function candidateScore(i, s) {
  const cand = candidateInput(i);
  const e = curvesFor(cand, s);
  const best = bestSize(e, cand, s);
  const hoursPerPoint = e.curves[best.n] / best.n; // year 1 (t = 0)
  return { i, id: cand.id, npv: best.npv, ...breakEven(best.npv, best.investment, best.n, hoursPerPoint, s) };
}

// Popup for a clicked candidate dot; a candidate that is a pick or in the near list opens that entry instead
function openCandidate(i) {
  const type = TYPES[C.type[i]];
  const id = C.rows[i][C.col.id];
  if (markers.has(id)) {
    selectPick(id, false);
    markers.get(id).openPopup();
    return;
  }
  const pick = candidateEntry(i, type, settingsFor(type, 0));
  L.popup(popupOptions()).setLatLng([C.lat[i], C.lon[i]]).setContent(() => popupContent(pick, 0)).openOn(map);
}

function nearProfitable(type, list, result, s) {
  const picked = new Set(result.picks.map((p) => C.gem[p.i]));
  const best = new Map(); // municipality -> entry
  for (const cand of list) {
    const i = C.byId.get(cand.id);
    const g = C.gem[i];
    if (picked.has(g)) continue;
    const entry = candidateScore(i, s);
    const prev = best.get(g);
    if (!prev || entry.shortfall < prev.shortfall || (entry.shortfall === prev.shortfall && entry.npv > prev.npv)) best.set(g, entry);
  }
  return [...best.values()].sort((a, b) => a.shortfall - b.shortfall || b.npv - a.npv || a.id - b.id).slice(0, NEAR_LIMIT)
    .map((x) => candidateEntry(x.i, type, s)); // full detail only for the entries shown
}

// ---------------------------------------------------------------------------
// Run and render
// ---------------------------------------------------------------------------
let results = { AC: null, DC: null };
let lastAreaKey = "";
let lastCacheKey = "";
let ready = false;
const modelMeta = {}; // filled from candidates.json meta.model

function run() {
  if (!D) return;
  const steps = missingInputs();
  ready = steps.every((s) => s.done);
  const start = performance.now();
  const inArea = areaFilter();
  const cacheKey = `${state.areaMode}|${state.center}|${state.radiusKm}|${[...state.kreise]}`;
  if (cacheKey !== lastCacheKey) {
    lastCacheKey = cacheKey;
    state.edited = null;
    curveCache.clear(); // the served-curve cache holds only the candidates of the current area
  }
  results = ready ? { AC: optimize("AC", inArea), DC: optimize("DC", inArea) } : { AC: null, DC: null };
  const elapsed = performance.now() - start;
  if (!ready) state.active = null;
  drawArea();
  renderStart(steps);
  renderPicks();
  renderResults();
  renderLegend();
  announceResult();
  if (state.fitPending && areaComplete()) {
    state.fitPending = false;
    fitArea();
  }
  const areaKey = `${state.areaMode}|${state.center}|${state.radiusKm}|${[...state.kreise]}|${state.charger}|${state.hideLow}|${state.lowConfKm}`;
  if (areaKey !== lastAreaKey) {
    lastAreaKey = areaKey;
    if (byId("layer-candidates").checked) drawCandidates();
  }
  byId("override-count").textContent = state.overrides.size ? `${state.overrides.size} active.` : "";
  byId("override-reset").disabled = state.overrides.size === 0;
  byId("timing").textContent = ready
    ? `Optimizer ran in ${num(elapsed, 0)} ms over ${num(results.AC.inArea + results.DC.inArea)} candidates in the area. Usage model: ${escapeHtml(modelMeta.variant || "?")}, trained ${escapeHtml(modelMeta.trained || "?")}.` : "";
}

// One short sentence for screen readers, once typing has paused
let statusTimer = null;
function announceResult() {
  clearTimeout(statusTimer);
  statusTimer = setTimeout(() => {
    byId("result-status").textContent = ready ? activeTypes().map((type) =>
      `${type}: ${results[type].picks.length} recommended sites for ${euro(results[type].used)}.`).join(" ") : "";
  }, 1000);
}

function renderStart(steps) {
  const box = byId("start");
  byId("summary-block").hidden = !ready;
  byId("picks-block").hidden = !ready;
  box.hidden = ready;
  if (ready) return;
  box.innerHTML = `<p class="start-title">Set the inputs to get recommendations</p>
    <ol class="start-steps">${steps.map((s) => `<li class="${s.done ? "is-done" : ""}">
      <span class="start-check" aria-hidden="true">${s.done ? "✓" : ""}</span>
      <span><b>${s.label}</b>${s.done ? "" : ` <span class="hint-inline">${escapeHtml(s.hint)}</span>`}</span></li>`).join("")}</ol>
    <p class="hint">Advanced settings and cost components already hold default values.</p>`;
}

function kreisName(i) {
  return D.candidates.kreise[C.kreis[i]].name;
}

function gemName(i) {
  return D.candidates.gemeinden[C.gem[i]].name;
}

// Parking types of OpenStreetMap and MobiData BW in plain words
const PARKING_NAMES = {
  surface: "open-air car park", street_side: "roadside parking", lane: "roadside parking", layby: "lay-by", rooftop: "rooftop car park",
  underground: "underground car park", "multi-storey": "multi-storey car park", on_kerb: "roadside parking", half_on_kerb: "roadside parking",
};

function parkingLabel(pick) {
  const parking = C.rows[pick.i][C.col.parking];
  return PARKING_NAMES[parking] || (parking ? `car park (${parking.replace(/[_-]/g, " ")})` : "car park");
}

const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);

// "Laupheim, open-air car park, 3.2 km away" (from the centre): tells sites in the same town apart
function placeLabel(pick) {
  const km = state.areaMode === "radius" && state.center ? map.distance(state.center, [C.lat[pick.i], C.lon[pick.i]]) / 1000 : null;
  return `${gemName(pick.i)}, ${parkingLabel(pick)}${km === null ? "" : `, ${num(km, 1)} km away`}`;
}

function nearNote(pick) {
  if (!pick.near) return "";
  if (!ready) return `<p class="near-note">Lifetime profit ${euro(pick.npv)}. Choose area, charger type and budget to see whether it is proposed.</p>`;
  if (pick.npv > 0) {
    return `<p class="near-note">Not proposed although profitable (lifetime profit ${euro(pick.npv)}): the spacing rule or the budget left no room for it.</p>`;
  }
  const needed = Number.isFinite(pick.neededPerPoint)
    ? `It would need about <b>${num(pick.neededPerPoint, 1)} h</b> per point per day in year 1 to break even over its lifetime; the prediction gives <b>${num(pick.hoursPerPoint, 1)} h</b> (${num(pick.shortfall * 100, 0)} % short).`
    : "The price does not cover the energy cost, so no site can break even.";
  return `<p class="near-note">Not proposed: lifetime profit ${euro(pick.npv)}. ${needed}</p>`;
}

function reasonText(pick) {
  const reason = C.rows[pick.i][C.col.dc_reason];
  const m = D.candidates.meta.dc_rule_m;
  return pick.type === "DC" ? `DC: ${reason} nearby`
    : `AC: no motorway within ${m.motorway} m, primary road within ${m.primary_road} m or supermarket within ${m.supermarket} m`;
}

const paybackText = (years) => (years === null ? "not within the lifetime" : `${num(years, 1)} yr`);
const calendarYear = (t) => BASE_YEAR + t; // year t of operation (t = 1 is the first year)

function pointIcons(pick) {
  return `<span class="point-icons" aria-hidden="true">${'<i></i>'.repeat(Math.min(pick.points, 40))}</span>`;
}

// Demand and served hours over the lifetime (year 1, 2030 and 2035 if inside the lifetime, last year) from the cached curves
function lifetimeTable(pick) {
  const s = settingsFor(pick.type, 0);
  const e = curvesFor(candidateInput(pick.i), s);
  const K = e.nTop + 1;
  const L = e.g.length;
  const years = [...new Set([0, 2030 - BASE_YEAR - 1, 2035 - BASE_YEAR - 1, L - 1])].filter((t) => t >= 0 && t < L).sort((a, b) => a - b);
  const cell = (t) => e.curves[t * K + pick.points];
  return `<table class="demand-table">
      <caption>Demand over the lifetime ${infoButton("demand_years")}</caption>
      <thead><tr><th></th>${years.map((t) => `<th scope="col">${calendarYear(t + 1)}</th>`).join("")}</tr></thead>
      <tbody>
        <tr><th scope="row">Arriving point-h / day</th>${years.map((t) => `<td>${num(C.demand[pick.i] * e.g[t], 1)}</td>`).join("")}</tr>
        <tr><th scope="row">Served h / point / day</th>${years.map((t) => `<td>${(cell(t) / pick.points).toFixed(1)}</td>`).join("")}</tr>
      </tbody></table>`;
}

// Pair-by-pair justification: what each pair of points rescues and whether that pays over the lifetime
function pairTable(pick) {
  if (!pick.pairs.length) return "";
  const last = pick.years;
  return `<table class="demand-table pair-table">
      <caption>Why ${pick.points} points ${infoButton("pairs")}</caption>
      <thead><tr><th scope="col">Points</th><th scope="col">Rescued h / day<br>${calendarYear(1)} → ${calendarYear(last)}</th><th scope="col">Value / cost over the lifetime</th><th scope="col">Pays?</th></tr></thead>
      <tbody>${pick.pairs.map((p) => `<tr class="${p.k <= pick.points ? "is-built" : ""}"><th scope="row">${p.k - 1}–${p.k}</th>
        <td>${num(p.rescued1, 1)} → ${num(p.rescuedL, 1)}</td><td>${euro(p.value)} / ${euro(p.cost)}</td><td>${p.pays ? "yes" : "no"}</td></tr>`).join("")}</tbody></table>`;
}

// Per-pick facts, shared by the map popup and the expanded list row
function pickInfoHtml(pick) {
  const row = C.rows[pick.i];
  const plan = [
    pick.expansionYear ? `expand to ${pick.points + 2} in ${calendarYear(pick.expansionYear)}` : "",
    pick.gridPoints > pick.points ? `connect the grid for ${pick.gridPoints}` : "",
  ].filter(Boolean).join(" · ");
  const capped = pick.capped
    ? `<p class="hint flush">Cap applied: another pair would pay, but the maximum is ${state.maxPts[pick.type]} points.</p>` : "";
  const ceiling = pick.sat
    ? '<p class="hint flush warn-note">Near the ceiling: the prediction is almost full at 2 points, so the arriving demand is capped and the size may be too small.</p>' : "";
  const reasons = lowReasons(pick.i);
  const answer = pick.near ? "" : `<p class="pick-answer">Expected to earn <b>${euro(pick.npv)}</b> more than it costs over ${pick.years} years, before tax. ${pick.payback === null
    ? "The investment is not paid back within that time." : `The ${euro(pick.investment)} investment is paid back after about ${num(pick.payback, 1)} years.`} Sites are ranked by profit per euro invested.</p>`;
  return `${nearNote(pick)}${answer}
    <div class="points-cue">${pointIcons(pick)}<span><b>${pick.points}</b> charging points now${pick.override ? ' <span class="hint-inline">(your override)</span>' : ""}${plan ? ` <span class="hint-inline">· ${plan}</span>` : ""}
      ${infoButton("points")}</span></div>
    <p class="dcf-row"><button class="btn-ghost small strong" type="button" data-valuation="${pick.id}">Show valuation</button>
      <button class="btn-ghost small" type="button" data-dcf="${pick.id}">Excel</button>
      ${saveButton(pick.i, true)}
      ${infoButton("dcf")}</p>
    <dl class="pick-facts">
      <dt>Lifetime profit ${infoButton("lifetime_profit")}</dt><dd><b>${euro(pick.npv)}</b> <span class="hint-inline">over ${pick.years} years, in today's money</span></dd>
      <dt>Investment ${infoButton("site_cost")}</dt><dd>${euro(pick.investment)}</dd>
      <dt>Payback</dt><dd>${paybackText(pick.payback)}</dd>
      <dt>Usage</dt><dd>${num(pick.hoursPerPoint, 1)} hours per point per day in ${calendarYear(1)}</dd>
      <dt>Nearby</dt><dd>${num(row[C.col.residents_1km])} residents within 1 km · ${num(row[C.col.destinations_500m])} destinations within 500 m</dd>
      <dt>Nearest existing station</dt><dd>${num(row[C.col.station_m] / 1000, 2)} km</dd>
    </dl>
    ${ceiling}${capped}
    ${reasons.length ? `<div class="pick-flags"><span class="tag-low">Low confidence</span> ${escapeHtml(reasons.join("; "))} ${infoButton("confidence")}</div>` : ""}
    <details class="pick-calc"><summary>Show the calculation</summary>
    <dl class="pick-facts">
      <dt>Arriving demand ${infoButton("demand")}</dt><dd>${num(pick.demand, 1)} point-hours per day in ${calendarYear(1)}</dd>
      <dt>Served</dt><dd>${num(pick.served, 1)} point-hours per day (${num(pick.hoursPerPoint, 1)} h per point); ${num(pick.turnAway * 100, 0)} % turned away</dd>
      <dt>Energy</dt><dd>${num(pick.kwhPerDay, 0)} kWh per day in ${calendarYear(1)}</dd>
      <dt>Sales / energy cost</dt><dd>${euro(pick.sales)} / ${euro(pick.energyCost)} in ${calendarYear(1)}</dd>
      <dt>Running cost</dt><dd>${euro(pick.running)} per year</dd>
    </dl>
    ${pairTable(pick)}${lifetimeTable(pick)}
    <p class="hint flush">Estimates: costs and prices from the project's cost table, usage from the usage model.</p>
    <dl class="pick-facts">
      <dt>Type ${infoButton("dc_reason")}</dt><dd>${escapeHtml(reasonText(pick))}</dd>
      <dt>Nearest station with usage data ${infoButton("nearest_station")}</dt><dd>${num(row[C.col.feed_m] / 1000, 1)} km</dd>
    </dl></details>`;
}

// What the valuation (js/dcf.js) needs to know about one site: current cost settings, demand growth and points
function valuationSite(id, overrides = state.overrides) {
  const i = C.byId.get(id);
  const type = TYPES[C.type[i]];
  const s = { ...settingsFor(type, 0), overrides, ...(overrides !== state.overrides && { cache: new Map() }) };
  const pick = candidateEntry(i, type, s);
  const e = curvesFor(candidateInput(i), s);
  const served = Array.from({ length: pick.years }, (_, t) => e.curves[t * (e.nTop + 1) + pick.points]);
  const years = e.g.length;
  return {
    demandGrowth: e.g[years - 1] ** (1 / years) - 1, // average per year of the page's demand scenario for this site
    servedAt: (rate) => servedPerYear(C.demand[i], pick.points, e.g, rate, s.slots),
    id, type, place: gemName(i), kreis: kreisName(i), parking: parkingLabel(pick), lat: C.lat[i], lon: C.lon[i],
    points: pick.points, served, cost: s.cost, pageNpv: pick.npv, warnings: lowReasons(i), trained: modelMeta.trained,
  };
}

async function exportValuation(button) {
  button.disabled = true;
  try {
    const name = await downloadValuation(valuationSite(Number(button.dataset.dcf)));
    toast(`Excel file ${name} downloaded. Change the yellow cells on the Inputs sheet.`, "info");
  } catch (error) {
    console.error("Excel valuation failed", error);
    toast(`The Excel file could not be created: ${error.message}.`);
  } finally {
    button.disabled = false;
  }
}
// Capture: the map popup keeps its clicks to itself, and a click inside a list row would close the row
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-dcf], [data-valuation]");
  if (!button) return;
  event.stopPropagation();
  if (button.dataset.valuation) openValuation(valuationSite(Number(button.dataset.valuation)));
  else exportValuation(button);
}, true);

// ---------------------------------------------------------------------------
// Saved sites (js/savedSites.js) and the window "My sites" (js/mySites.js)
// ---------------------------------------------------------------------------
const RELINK_M = 50; // after a data update a saved site is the nearest candidate of its type within this distance

const savedItem = (i) => ({ id: C.rows[i][C.col.id], lat: C.lat[i], lon: C.lon[i], type: TYPES[C.type[i]] });

function saveButton(i, withText = false) {
  const saved = Boolean(findSaved(savedItem(i)));
  return `<button class="${withText ? "btn-ghost small" : ""} save-btn" type="button" data-save="${i}" aria-pressed="${saved}" title="${saved ? "Remove from my sites" : "Save to my sites"}"${withText ? "" : ' aria-label="Save to my sites"'}>
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h12v18l-6-4.5L6 21Z"/></svg>${withText ? `<span>${saved ? "Saved" : "Save"}</span>` : ""}</button>`;
}

// Row of the saved site in the current data, or null
function savedRow(site) {
  const same = (i) => i !== undefined && TYPES[C.type[i]] === site.type && C.lat[i] === site.lat && C.lon[i] === site.lon;
  const known = C.byId.get(site.id);
  if (same(known)) return known;
  const type = TYPES.indexOf(site.type);
  let best = null;
  let nearest = RELINK_M;
  for (let i = 0; i < C.n; i++) {
    if (C.type[i] !== type || Math.abs(C.lat[i] - site.lat) > 0.001) continue;
    const metres = distanceM(site.lat, site.lon, C.lat[i], C.lon[i]);
    if (metres < nearest) { best = i; nearest = metres; }
  }
  return best;
}

function savedChanged() {
  relinkSaved((site) => {
    const i = savedRow(site);
    return i === null ? {} : savedItem(i);
  });
  const count = savedSites().length;
  for (const id of ["my-sites-count", "my-sites-badge"]) byId(id).textContent = count || "";
  for (const id of ["my-sites", "my-sites-tab"]) byId(id).setAttribute("aria-label", `My sites, ${count} saved`);
  document.querySelectorAll("[data-save]").forEach((button) => {
    const saved = Boolean(findSaved(savedItem(Number(button.dataset.save))));
    button.setAttribute("aria-pressed", String(saved));
    button.title = saved ? "Remove from my sites" : "Save to my sites";
    const text = button.querySelector("span");
    if (text) text.textContent = saved ? "Saved" : "Save";
  });
  refreshMySites();
}

// A number of points changed in the result list also holds for the saved site
function keepSavedPoints(id) {
  updateSaved(savedItem(C.byId.get(id)), { points: state.overrides.get(id) ?? null });
}

function savedValuation(site) {
  const i = savedRow(site);
  if (i === null) return null;
  const id = C.rows[i][C.col.id];
  return valuationSite(id, new Map(site.points ? [[id, site.points]] : []));
}

function showSaved(site) {
  const i = savedRow(site);
  if (i === null) return;
  if (phone.matches) showTab("");
  map.flyTo([C.lat[i], C.lon[i]], Math.max(map.getZoom(), 16), flight());
  setTimeout(() => openCandidate(i), calmMotion.matches ? 0 : 650);
}

async function startSaved() {
  const user = await account;
  await initSaved(user, savedChanged);
  const open = () => openMySites({
    siteOf: savedValuation, show: showSaved, remove: toggleSaved, spacing: state.spacing, login: Boolean(user), baseYear: BASE_YEAR,
    facts: () => [`Usage model trained ${modelMeta.trained || "?"}. Cost settings: those of the page when you downloaded the file.`],
  });
  for (const id of ["my-sites", "my-sites-tab"]) { // the second one is in the tab bar of phones
    byId(id).hidden = false;
    byId(id).addEventListener("click", open);
  }
}

// Capture: a click on the bookmark must not open or close the list row or reach the map
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-save]");
  if (!button) return;
  event.stopPropagation();
  const item = savedItem(Number(button.dataset.save));
  const before = savedSites().length;
  if (toggleSaved({ ...item, points: state.overrides.get(item.id) ?? null, on: true })) {
    if (before === 0) toast('Saved. Open "My sites" to see all your sites together.', "info");
  }
}, true);

// All recommended sites of the chosen charger types, with what a decision on building them needs (js/export.js)
function exportSites() {
  const rows = [];
  const totals = [];
  activeTypes().forEach((type) => {
    const { picks, budget, used } = results[type];
    picks.forEach((pick, rank) => {
      const row = C.rows[pick.i];
      const lat = C.lat[pick.i];
      const lon = C.lon[pick.i];
      const reasons = lowReasons(pick.i);
      const notes = [
        ...reasons,
        pick.sat ? "demand is capped, the site may be too small" : "",
        state.maxPts[type] <= pick.points && pick.capped ? "maximum number of points reached" : "",
        pick.override ? "number of points set by hand" : "",
      ].filter(Boolean).join("; ");
      rows.push({
        type, rank: rank + 1, town: gemName(pick.i), kreis: kreisName(pick.i), parking: capital(parkingLabel(pick)),
        points: pick.points, power: costFor(type).kw_per_point, investment: Math.round(pick.investment), npv: Math.round(pick.npv),
        ratio: pick.ratio, payback: pick.payback, sales: Math.round(pick.sales), energyCost: Math.round(pick.energyCost),
        running: Math.round(pick.running), kwh: Math.round(pick.kwhPerDay), hours: pick.hoursPerPoint, turnAway: pick.turnAway,
        expansion: pick.expansionYear ? calendarYear(pick.expansionYear) : null, gridPoints: pick.gridPoints,
        station: row[C.col.station_m] / 1000, residents: row[C.col.residents_1km], destinations: row[C.col.destinations_500m],
        confidence: reasons.length ? "Low" : "Normal", notes, lat, lon,
        map: `https://www.google.com/maps?q=${lat.toFixed(6)},${lon.toFixed(6)}`,
      });
    });
    totals.push({ type, sites: picks.length, points: picks.reduce((sum, p) => sum + p.points, 0), budget, used: Math.round(used),
      npv: Math.round(picks.reduce((sum, p) => sum + p.npv, 0)) });
  });
  const area = state.areaMode === "radius"
    ? `${num(state.radiusKm, 1)} km around ${state.centerLabel || state.center.map((v) => v.toFixed(4)).join(", ")}`
    : [...state.kreise].map((i) => D.candidates.kreise[i].name).join(", ");
  const summary = {
    facts: [["Date", new Date().toLocaleDateString("de-DE")], ["Area", area], ["Usage model trained", modelMeta.trained || "?"]],
    totals,
    notes: [
      "Estimates, not a site survey: costs and prices from the project's cost table, usage from a usage model. Profit is before tax.",
      "The usage data cover only part of the charging stations and favour large networks.",
      "Parking permission, grid connection and land ownership are not checked.",
    ],
  };
  return { rows, summary };
}

document.querySelectorAll("[data-export]").forEach((button) => button.addEventListener("click", async () => {
  const { rows, summary } = exportSites();
  if (!rows.length) {
    toast("There are no recommended sites to download. Raise the budget or widen the area.", "info");
    return;
  }
  button.disabled = true;
  try {
    toast(`${await downloadSites(button.dataset.export, rows, summary)} downloaded (${rows.length} sites).`, "info");
  } catch (error) {
    console.error("Site export failed", error);
    toast(`The file could not be created: ${error.message}.`);
  } finally {
    button.disabled = false;
  }
}));

// Popup: facts on the left, Google Street View on the right (same keyless embed as app/js/streetview.js)
function popupContent(pick, rank) {
  const ll = `${C.lat[pick.i].toFixed(6)},${C.lon[pick.i].toFixed(6)}`;
  const box = document.createElement("div");
  box.className = "sv-bubble pick-bubble";
  box.innerHTML = `<div class="sv-info pick-info">
      <p class="eyebrow">${pick.near ? `${pick.type} · not proposed` : `${pick.type} site #${rank + 1}`}</p>
      <p class="popup-title">${escapeHtml(capital(parkingLabel(pick)))} in ${escapeHtml(gemName(pick.i))}${gemName(pick.i) === kreisName(pick.i) ? "" : ` (${escapeHtml(kreisName(pick.i))})`}</p>
      ${pickInfoHtml(pick)}
      <p class="sv-links"><a href="https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${ll}" target="_blank" rel="noopener noreferrer">Street View in Google Maps ↗</a>
        ${infoButton("streetview")}</p>
    </div>`;
  const iframe = document.createElement("iframe");
  iframe.title = "Google Street View";
  iframe.referrerPolicy = "no-referrer";
  iframe.allow = "accelerometer; gyroscope; fullscreen";
  iframe.loading = "lazy";
  iframe.src = `https://www.google.com/maps?layer=c&cbll=${ll}&cbp=12,0,0,0,0&output=svembed`;
  box.appendChild(iframe);
  const { width, height, stacked } = popupLayout();
  box.style.width = `${width}px`;
  box.style.setProperty("--popup-height", `${height}px`);
  if (!stacked) iframe.style.width = `${width - 280}px`;
  return box;
}

// Popup size follows the map area: info and Street View side by side when there is room, stacked otherwise
function popupLayout() {
  const width = Math.max(260, Math.min(780, map.getSize().x - 60));
  const height = Math.max(240, Math.min(680, map.getSize().y - 80)); // leaves room for the tip and the map edge
  return { width, height, stacked: width < 600 };
}

function popupOptions() {
  const { width, stacked } = popupLayout();
  return { minWidth: width, maxWidth: width, className: `sv-popup pick-popup${stacked ? " stacked" : ""}`,
    autoPanPaddingTopLeft: [20, 20], autoPanPaddingBottomRight: [20, 20] };
}

function renderPicks() {
  picksLayer.clearLayers();
  markers.clear();
  TYPES.forEach((type) => {
    const res = results[type];
    if (!res) return;
    res.picks.forEach((pick, rank) => {
      const cls = `pick-marker ${type.toLowerCase()}${pick.low ? " low" : ""}${state.active === pick.id ? " is-active" : ""}`;
      const marker = rank < RANKED_LIMIT
        ? L.marker([C.lat[pick.i], C.lon[pick.i]], {
          pane: "picks",
          icon: L.divIcon({
            className: "",
            html: `<div class="${cls}"><span class="pick-num">${rank + 1}</span><span class="pick-pts" title="${pick.points} charging points">${pick.points}</span></div>`,
            iconSize: [24, 24],
            iconAnchor: [12, 12],
          }),
          title: `${type} #${rank + 1}: ${pick.points} points`,
          keyboard: false,
        })
        : L.circleMarker([C.lat[pick.i], C.lon[pick.i]], { pane: "picks", radius: 3 + Math.min(pick.points, 12) / 3, color: "#ffffff", weight: 1, fillColor: cssVar(type === "AC" ? "--ac" : "--dc"), fillOpacity: 0.9, bubblingMouseEvents: false });
      marker.bindPopup(() => popupContent(pick, rank), popupOptions());
      marker.on("click", () => selectPick(pick.id, false));
      marker.addTo(picksLayer);
      markers.set(pick.id, marker);
    });
    res.near.forEach((pick) => {
      const marker = L.marker([C.lat[pick.i], C.lon[pick.i]], {
        pane: "picks",
        icon: L.divIcon({
          className: "",
          html: `<div class="near-marker ${type.toLowerCase()}${state.active === pick.id ? " is-active" : ""}" aria-hidden="true">?</div>`,
          iconSize: [20, 20],
          iconAnchor: [10, 10],
        }),
        title: `${type}, not proposed: ${gemName(pick.i)}`,
        keyboard: false,
      });
      marker.bindPopup(() => popupContent(pick, 0), popupOptions());
      marker.on("click", () => selectPick(pick.id, false));
      marker.addTo(picksLayer);
      markers.set(pick.id, marker);
    });
  });
}

// The list is rebuilt on every change; the keyboard focus goes back to the same row or field afterwards
function renderResults() {
  const focused = document.activeElement.closest("#picks [data-id], #near [data-id]");
  const id = focused?.dataset.id;
  const inPoints = Boolean(document.activeElement.dataset.points);
  renderResultLists();
  if (!id || focused.isConnected) return;
  const row = document.querySelector(`#picks [data-id="${id}"], #near [data-id="${id}"]`);
  const target = row && ((inPoints && row.querySelector("[data-points]")) || row.querySelector(".pick-main") || row);
  if (target) target.focus({ preventScroll: true });
}

// Says why a site is gone after its number of points was changed, with a way back
function removedNote() {
  const { id, before } = state.edited || {};
  if (id === undefined || !state.overrides.has(id)) return "";
  const i = C.byId.get(id);
  const type = TYPES[C.type[i]];
  if (type !== state.tab || !activeTypes().includes(type) || results[type].picks.some((p) => p.id === id)) return "";
  const pick = candidateEntry(i, type, settingsFor(type, 0));
  const why = pick.npv > 0 ? "it no longer fits the budget or the distance to better sites" : `it would lose ${euro(-pick.npv)} over ${pick.years} years`;
  return `<li class="picks-note" role="status">The ${escapeHtml(parkingLabel(pick))} in ${escapeHtml(gemName(i))} left the list: with ${pick.points} points ${why}.
    <button class="btn-ghost small" type="button" data-undo="${id}" data-before="${before ?? ""}">Undo</button></li>`;
}

function whyEmpty(type) {
  const res = results[type];
  return !res || !activeTypes().includes(type) ? `${type} is not selected.` :
    res.inArea === 0 ? `There are no ${type} candidates in this area. Try a larger area.` :
      res.profitable === 0 ? "No site in this area is profitable with these prices and costs, so another budget would not help. Try a larger area, or change prices and costs under Budget, Detailed." :
        `The cheapest profitable ${type} site needs ${euro(res.cheapest)}, the budget is ${euro(res.budget)}. Raise the budget.`;
}

function renderResultLists() {
  if (!ready) {
    byId("picks").innerHTML = "";
    return;
  }
  byId("summary").innerHTML = TYPES.map((type) => {
    const res = results[type];
    if (!activeTypes().includes(type)) {
      return `<div class="summary-card ${type.toLowerCase()}"><div class="summary-top"><strong>${type}</strong><span class="summary-empty">not selected</span></div></div>`;
    }
    const share = res.budget > 0 ? Math.min(100, (res.used / res.budget) * 100) : 0;
    const points = res.picks.reduce((sum, p) => sum + p.points, 0);
    const profit = res.picks.reduce((sum, p) => sum + p.profit, 0);
    const lifetime = res.picks.reduce((sum, p) => sum + p.npv, 0);
    return `<div class="summary-card ${type.toLowerCase()}">
      <div class="summary-top"><strong>${type} · ${res.picks.length} site${res.picks.length === 1 ? "" : "s"}, ${points} points</strong><span>${euro(res.used)}</span></div>
      <div class="bar" role="img" aria-label="${num(share, 0)} % of the ${type} budget used"><span style="width:${share}%"></span></div>
      <div class="summary-sub">Budget ${euro(res.budget)} · used ${euro(res.used)} · left ${euro(res.budget - res.used)}</div>
      <div class="summary-sub">Lifetime profit <b>${euro(lifetime)}</b> · on average <b>${euro(profit)}</b> per year</div>
      <div class="summary-sub">Profitable candidates in the area: <b>${num(res.profitable)}</b> of ${num(res.inArea)}</div>
      ${res.nearExisting > 0 ? `<div class="summary-sub">Not eligible: ${num(res.nearExisting)} candidates within ${num(state.existing[type])} m of an existing ${type} station</div>` : ""}
      ${res.skippedSpacing > 0 ? `<div class="summary-sub">Left out: ${num(res.skippedSpacing)} profitable sites closer than ${num(state.spacing[type])} m to a better one (change under Advanced)</div>` : ""}
      ${res.inArea === 0 ? `<div class="summary-sub">No eligible ${type} candidates in the area.</div>` :
        res.profitable === 0 ? `<div class="summary-sub warn-note">No site in this area is profitable with the current cost settings.</div>` : ""}
    </div>`;
  }).join("");

  TYPES.forEach((type) => {
    byId(`tab-count-${type}`).textContent = results[type] ? results[type].picks.length : 0;
  });
  byId("tab-badge").textContent = TYPES.reduce((sum, type) => sum + (results[type] ? results[type].picks.length : 0), 0) || "";
  const res = results[state.tab];
  const list = byId("picks");
  renderNear(res);
  if (!res || !res.picks.length) {
    list.innerHTML = `${removedNote()}<li class="picks-empty">No recommended sites. ${whyEmpty(state.tab)}</li>`;
    return;
  }
  const more = res.picks.length - RANKED_LIMIT;
  list.innerHTML = removedNote() + res.picks.slice(0, RANKED_LIMIT).map((pick, rank) => `
    <li class="pick ${pick.type.toLowerCase()}${state.active === pick.id ? " is-active" : ""}" data-id="${pick.id}">
      <div class="pick-main" role="button" tabindex="0" aria-expanded="${state.active === pick.id}">
        <span class="pick-rank">${rank + 1}</span>
        ${saveButton(pick.i)}
        <span class="pick-what">
          <span class="pick-value"><span class="pick-hours">${euro(pick.npv)}</span>
          ${pick.low ? '<span class="tag-low" title="Low confidence">low conf.</span>' : ""}</span>
          <span class="pick-where">${escapeHtml(placeLabel(pick))}<br>Paid back: ${paybackText(pick.payback)}, usage: ${pick.hoursPerPoint.toFixed(1)} h per point a day</span>
        </span>
        <span class="pick-points"><input type="number" min="1" max="40" step="1" value="${pick.points}" class="${pick.override ? "is-override" : ""}" aria-label="Points at pick ${rank + 1}" data-points="${pick.id}"></span>
        <span class="pick-cost">${euro(pick.investment)}</span>
      </div>
      ${state.active === pick.id ? `<div class="pick-detail">${SHOW_ON_MAP}${pickInfoHtml(pick)}</div>` : ""}
    </li>`).join("") + (more > 0 ? `<li class="picks-empty">+ ${num(more)} more ${state.tab} sites (shown as dots on the map; click one for details).</li>` : "");
}

// Small screens only: the results drawer covers the map
const SHOW_ON_MAP = '<button class="btn-ghost small only-compact" type="button" data-show-map>Show on map</button>';
byId("results").addEventListener("click", (event) => {
  if (!event.target.closest("[data-show-map]")) return;
  setResults(false);
  byId("map").focus({ preventScroll: true });
});

function renderNear(res) {
  const box = byId("near");
  const near = res && activeTypes().includes(res.type) ? res.near : [];
  box.hidden = !near.length;
  if (!near.length) {
    box.innerHTML = "";
    return;
  }
  box.innerHTML = `<h3 class="near-title">Close to profitable, not proposed ${infoButton("near_profitable")}</h3>
    <p class="hint flush">Best site of each municipality in the area without a ${res.type} pick.</p>
    <ol class="near-list">${near.map((pick) => `
      <li class="near-item${state.active === pick.id ? " is-active" : ""}" data-id="${pick.id}" role="button" tabindex="0" aria-expanded="${state.active === pick.id}">
        <span class="near-town">${escapeHtml(gemName(pick.i))}${pick.low ? ' <span class="tag-low" title="Low confidence">low conf.</span>' : ""}</span>
        <span class="near-gap">${pick.npv > 0 ? "profitable, blocked by spacing or budget"
          : Number.isFinite(pick.neededPerPoint) ? `${num(pick.hoursPerPoint, 1)} of ${num(pick.neededPerPoint, 1)} h needed · ${num(pick.shortfall * 100, 0)} % short` : "price below energy cost"}</span>
        <span class="near-profit">${euro(pick.npv)} lifetime</span>
      </li>
      ${state.active === pick.id ? `<li class="pick-detail near-detail">${SHOW_ON_MAP}${pickInfoHtml(pick)}</li>` : ""}`).join("")}</ol>`;
}

byId("near").addEventListener("click", (event) => {
  if (event.target.closest("[data-info]")) return;
  const item = event.target.closest(".near-item");
  if (item) selectPick(Number(item.dataset.id), true);
});
byId("near").addEventListener("keydown", (event) => {
  if ((event.key === "Enter" || event.key === " ") && event.target.classList.contains("near-item")) {
    event.preventDefault();
    selectPick(Number(event.target.dataset.id), true);
  }
});

byId("picks").addEventListener("click", (event) => {
  const undo = event.target.closest("[data-undo]");
  if (undo) {
    const id = Number(undo.dataset.undo);
    if (undo.dataset.before) state.overrides.set(id, Number(undo.dataset.before));
    else state.overrides.delete(id);
    keepSavedPoints(id);
    state.edited = null;
    state.active = id;
    schedule();
    return;
  }
  if (event.target.closest("input, [data-info], [data-save], .pick-detail")) return; // a click inside the details keeps them open
  const item = event.target.closest(".pick");
  if (item) selectPick(Number(item.dataset.id), true);
});
byId("picks").addEventListener("keydown", (event) => {
  if ((event.key === "Enter" || event.key === " ") && event.target.classList.contains("pick-main")) {
    event.preventDefault();
    selectPick(Number(event.target.closest(".pick").dataset.id), true);
  }
});
byId("picks").addEventListener("change", (event) => {
  const input = event.target.closest("[data-points]");
  if (!input) return;
  const id = Number(input.dataset.points);
  const value = Math.round(Number(input.value));
  state.edited = { id, before: state.overrides.get(id) };
  if (Number.isFinite(value) && value >= 1) state.overrides.set(id, Math.min(value, 40));
  else state.overrides.delete(id);
  keepSavedPoints(id);
  state.active = id;
  schedule();
});

function selectPick(id, fly) {
  // A second click in the list closes the details. On phones the list is hidden then, so a tap always goes to the site
  state.active = state.active === id && fly && !phone.matches ? null : id;
  const pick = [...(results.AC?.picks || []), ...(results.DC?.picks || []), ...(results.AC?.near || []), ...(results.DC?.near || [])]
    .find((p) => p.id === id);
  if (pick && pick.type !== state.tab) setTab(pick.type);
  renderResults();
  if (fly) renderPicks(); // markers are only rebuilt from the list, so a marker click keeps its popup open
  if (pick && state.active === id) {
    if (fly && phone.matches) showTab(""); // the list covers the map on phones
    if (fly) map.flyTo([C.lat[pick.i], C.lon[pick.i]], Math.max(map.getZoom(), 16), flight());
    const marker = markers.get(id);
    if (marker && fly) setTimeout(() => marker.openPopup(), calmMotion.matches ? 0 : 650);
    const row = byId("picks").querySelector(`[data-id="${id}"]`) || byId("near").querySelector(`[data-id="${id}"]`);
    if (row && !phone.matches) row.scrollIntoView({ block: "nearest" }); // on phones the list is closed now
  }
}

map.on("popupopen", (event) => {
  document.querySelector(".map-wrap").classList.add("popup-open");
  // A site popup is tall: without this the map moves back inside its limits and cuts off the top of the popup
  if (event.popup.options.className?.includes("pick-popup")) map.setMaxBounds(null);
});
// Phones only (mobile.css): hides the badges with the number of points while the sites are close together
const markZoom = () => document.querySelector(".map-wrap").classList.toggle("zoomed-out", map.getZoom() < 13);
map.on("zoomend", markZoom);
markZoom();
map.on("popupclose", () => {
  document.querySelector(".map-wrap").classList.remove("popup-open");
  if (!map.options.maxBounds) map.setMaxBounds(viewBounds);
});
map.on("resize", () => {
  limitZoom();
  if (ready) renderPicks();
});

// ---------------------------------------------------------------------------
// Layers and legend
// ---------------------------------------------------------------------------
function cssVar(name) {
  return getComputedStyle(root).getPropertyValue(name).trim();
}

function drawCandidates() {
  candidatesLayer.clearLayers();
  const inArea = areaFilter();
  const types = (activeTypes().length ? activeTypes() : TYPES).map((t) => (t === "AC" ? 0 : 1));
  let drawn = 0;
  let total = 0;
  const colors = [cssVar("--ac"), cssVar("--dc")];
  for (let i = 0; i < C.n; i++) {
    if (!types.includes(C.type[i]) || (state.hideLow && C.low[i]) || !inArea(i) || !eligible(i)) continue;
    total++;
    if (drawn >= MAX_CANDIDATE_DOTS) continue;
    drawn++;
    const dot = L.circleMarker([C.lat[i], C.lon[i]], {
      renderer: candidateRenderer, radius: 2.5, stroke: false, fillColor: colors[C.type[i]], fillOpacity: 0.55,
      bubblingMouseEvents: false, // a click on a candidate must not toggle the Landkreis or move the radius centre
    });
    dot.on("click", () => openCandidate(i));
    dot.addTo(candidatesLayer);
  }
  candidatesLayer.total = total;
  candidatesLayer.drawn = drawn;
  renderLegend();
}

// 500 m cells drawn into canvas tiles (fast for ~49k cells)
const cellBuckets = new Map();
const usageSlot = () => (radioValue("usage-type") === "occ_dc" ? 3 : 2); // AC or DC value of a cell
const UsageLayer = L.GridLayer.extend({
  createTile(coords) {
    const tile = document.createElement("canvas");
    const size = this.getTileSize();
    tile.width = size.x;
    tile.height = size.y;
    const ctx = tile.getContext("2d");
    const origin = coords.scaleBy(size);
    const nw = map.unproject(origin, coords.z);
    const se = map.unproject(origin.add(size), coords.z);
    const dLat = 0.00225;
    for (let b = Math.floor(se.lat / 0.1) - 1; b <= Math.floor(nw.lat / 0.1) + 1; b++) {
      for (let a = Math.floor(nw.lng / 0.1) - 1; a <= Math.floor(se.lng / 0.1) + 1; a++) {
        const cells = cellBuckets.get(`${b},${a}`);
        if (!cells) continue;
        const slot = usageSlot();
        for (const cell of cells) {
          const lat = cell[0];
          const lon = cell[1];
          const occ = cell[slot];
          const dLon = dLat / Math.cos((lat * Math.PI) / 180);
          const p1 = map.project([lat + dLat, lon - dLon], coords.z).subtract(origin);
          const p2 = map.project([lat - dLat, lon + dLon], coords.z).subtract(origin);
          ctx.fillStyle = USAGE_COLORS[classIndex(hours(occ), USAGE_BREAKS)];
          ctx.fillRect(p1.x, p1.y, Math.max(1, p2.x - p1.x), Math.max(1, p2.y - p1.y));
        }
      }
    }
    return tile;
  },
});
const usageLayer = new UsageLayer({ pane: "usage", opacity: 0.7 });

function prepareCells() {
  const { columns, rows } = D.cells;
  const col = Object.fromEntries(columns.map((name, i) => [name, i]));
  rows.forEach((row) => {
    const lat = row[col.lat];
    const lon = row[col.lon];
    const key = `${Math.floor(lat / 0.1)},${Math.floor(lon / 0.1)}`;
    if (!cellBuckets.has(key)) cellBuckets.set(key, []);
    cellBuckets.get(key).push([lat, lon, row[col.occ], row[col.occ_dc]]);
  });
}

let overusedBuilt = false;
function buildOverused() {
  if (overusedBuilt) return;
  overusedBuilt = true;
  const { columns, rows, meta } = D.overused;
  const col = Object.fromEntries(columns.map((name, i) => [name, i]));
  rows.filter((row) => row[col.overused]).forEach((row) => {
    const type = row[col.type];
    L.circleMarker([row[col.lat], row[col.lon]], { radius: 5, color: "#ffffff", weight: 1.5, fillColor: "#dc2626", fillOpacity: 0.9 })
      .bindPopup(`<p class="popup-title">Overused ${type} station</p>
        <p>${escapeHtml(row[col.name] || "")}<br><span class="hint" style="margin:0">${escapeHtml(row[col.operator] || "")}</span></p>
        <p>Fully occupied hour on <b>${num(row[col.full_share] * 100, 0)} %</b> of ${row[col.days]} days with usage data
        (target ${num(meta.targets[type] * 100, 0)} %). Mean occupancy ${num(hours(row[col.occ]), 1)} h per point per day.</p>`)
      .addTo(overusedLayer);
  });
}

let stationsBuilt = false;
function buildStations() {
  if (stationsBuilt) return;
  stationsBuilt = true;
  const { columns, rows } = D.stations;
  const col = Object.fromEntries(columns.map((name, i) => [name, i]));
  rows.forEach((row) => {
    const dc = row[col.kw] >= 50;
    L.circleMarker([row[col.lat], row[col.lon]], { radius: dc ? 3.5 : 2.5, color: "#0f172a", weight: 0.6, fillColor: dc ? "#64748b" : "#cbd5e1", fillOpacity: 0.9 })
      .bindPopup(() => `<p class="popup-title">${escapeHtml(row[col.operator] || "Charging station")}</p>
        <p>${escapeHtml(row[col.city] || "")} · ${row[col.points] ?? "?"} points · ${num(row[col.kw], 0)} kW</p>`)
      .addTo(stationsLayer);
  });
}

function applyLayers() {
  const on = (id) => byId(id).checked;
  if (on("layer-candidates")) {
    drawCandidates();
    candidatesLayer.addTo(map);
  } else map.removeLayer(candidatesLayer);
  byId("usage-type").hidden = !on("layer-usage");
  if (on("layer-usage")) usageLayer.addTo(map);
  else map.removeLayer(usageLayer);
  if (on("layer-overused")) {
    buildOverused();
    overusedLayer.addTo(map);
  } else map.removeLayer(overusedLayer);
  if (on("layer-stations")) {
    buildStations();
    stationsLayer.addTo(map);
  } else map.removeLayer(stationsLayer);
  renderLegend();
}

function renderLegend() {
  const blocks = [];
  const picks = ready ? TYPES.flatMap((type) => results[type].picks) : [];
  const near = ready ? TYPES.flatMap((type) => results[type].near) : [];
  if (picks.length || near.length) {
    const has = (type) => picks.some((p) => p.type === type);
    const example = has("AC") || !picks.length ? "ac" : "dc";
    blocks.push(`<div class="legend-block"><p class="legend-title">Recommended sites</p><ul>
      ${has("AC") ? '<li><span class="pick-marker ac legend-marker">1</span>AC site<span class="legend-more"> (number = rank)</span></li>' : ""}
      ${has("DC") ? '<li><span class="pick-marker dc legend-marker">1</span>DC site<span class="legend-more"> (number = rank)</span></li>' : ""}
      ${picks.length ? '<li><span class="pick-pts legend-pts">4</span>Charging points<span class="legend-more"> at the site</span></li>' : ""}
      ${picks.some((p) => p.low) ? `<li><span class="pick-marker ${example} low legend-marker">1</span>Low confidence<span class="legend-more"> (dashed outline)</span></li>` : ""}
      ${near.length ? `<li><span class="near-marker ${near[0].type.toLowerCase()} legend-marker">?</span>Close to profitable, not recommended</li>` : ""}</ul></div>`);
  }
  if (byId("layer-usage").checked) {
    blocks.push(`<div class="legend-block"><p class="legend-title">Expected usage, typical ${radioValue("usage-type") === "occ_dc" ? "DC" : "AC"} station</p>
      <p class="legend-sub">Hours per point per day<span class="legend-more">, surface parking, no fee</span></p>
      <div class="ramp">${USAGE_COLORS.map((c) => `<span style="background:${c}"></span>`).join("")}</div>
      <div class="ramp-ends"><span>&lt; ${USAGE_BREAKS[0]} h</span><span>≥ ${USAGE_BREAKS[USAGE_BREAKS.length - 1]} h</span></div></div>`);
  }
  if (byId("layer-candidates").checked) {
    const text = !areaComplete() ? "Candidates: set an area first" :
      `Candidates: ${num(candidatesLayer.total || 0)}${candidatesLayer.total > candidatesLayer.drawn ? ` (first ${num(candidatesLayer.drawn)} shown)` : ""}`;
    blocks.push(`<div class="legend-block"><p class="legend-title">${text}</p>${areaComplete() ? `<ul>${(activeTypes().length ? activeTypes() : TYPES).map((type) =>
      `<li><span class="swatch dot" style="background:var(--${type.toLowerCase()})"></span>${type} candidate</li>`).join("")}</ul>` : ""}</div>`);
  }
  if (byId("layer-overused").checked) {
    blocks.push('<div class="legend-block"><ul><li><span class="swatch dot" style="background:#dc2626"></span>Overused station<span class="legend-more"> (usage data)</span></li></ul></div>');
  }
  if (byId("layer-stations").checked) {
    blocks.push(`<div class="legend-block"><ul><li><span class="swatch dot" style="background:#cbd5e1"></span>Register station, AC</li>
      <li><span class="swatch dot" style="background:#64748b"></span>Register station, DC (≥ 50 kW)</li></ul></div>`);
  }
  byId("legend").innerHTML = blocks.join("");
}

// Outlines: the small file for this page (src/page_files.py), or the two large ones when it was not written yet
const bordersFile = () => loadJSON(`${DATA}borders.geojson`, "borders");
const stateBorder = () => bordersFile().then((data) => data.state).catch(() =>
  loadJSON("../data/processed/laender.geojson", "state borders")
    .then((data) => data.features.find((feature) => feature.properties.AGS === "08")?.geometry));
const districtBorders = () => bordersFile().catch(() => loadJSON("../data/processed/kreise_bw.geojson", "Kreis boundaries"));

// Context layers from data/processed; failures only cost the outline, not the page
function loadContext() {
  stateBorder()
    .then((geometry) => {
      if (!geometry) return;
      const world = [[85, -180], [85, 180], [-85, 180], [-85, -180]];
      const parts = geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
      mask = L.polygon([world, ...parts.map((p) => p[0].map(([lon, lat]) => [lat, lon]))], { pane: "mask", interactive: false, stroke: false }).addTo(map);
      themeChanged();
    })
    .catch((error) => console.error("Could not load the state border", error));
  return districtBorders()
    .then((data) => {
      const index = Object.fromEntries(D.candidates.kreise.map((k, i) => [k.ags, i]));
      kreisFeatures = new Array(D.candidates.kreise.length).fill(null);
      data.features.forEach((feature) => {
        const i = index[feature.properties.AGS];
        if (i === undefined) return;
        feature.properties.index = i;
        kreisFeatures[i] = feature;
      });
      kreiseLayer = L.geoJSON(data, { interactive: false }).addTo(map);
      styleKreise();
    })
    .catch((error) => {
      console.error("Could not load kreise_bw.geojson", error);
      toast("Kreis boundaries (data/processed/kreise_bw.geojson) are missing: run python src/extract.py. Kreis selection still works from the list.");
    });
}

// ---------------------------------------------------------------------------
// Chat (js/chat.js): reads and fills in the same inputs as the user
// ---------------------------------------------------------------------------
const MAP_POINT = "the marked point"; // the centre after a click on the map has no town name

function chatCurrent() {
  if (!ready) return null;
  const radius = state.areaMode === "radius";
  return {
    place: radius ? state.centerLabel || MAP_POINT : null,
    radius: radius ? state.radiusKm : null,
    kreise: radius ? [] : [...state.kreise],
    charger: state.charger,
    budget: { ...state.budget },
  };
}

// Name of an area in a sentence
function chatArea(area) {
  if (area.kreise.length === D.candidates.kreise.length) return "in all of Baden-Württemberg";
  if (area.kreise.length) return `in ${area.kreise.map((i) => `${D.candidates.kreise[i].name} (${D.candidates.kreise[i].type})`).join(" and ")}`;
  return `within ${num(area.radius, area.radius % 1 ? 1 : 0)} km of ${area.place}`;
}

// The numbers of the optimizer that js/results.js needs for its answers
function chatResult(found = results, area = chatCurrent()) {
  if (!area) return [];
  return activeTypes().map((type) => {
    const { budget, used, inArea, profitable, cheapest, skippedSpacing, skippedBudget, nearExisting, picks } = found[type];
    return { type, area: chatArea(area), budget, used, inArea, profitable, cheapest, skippedSpacing, skippedBudget, nearExisting,
      sites: picks.map((pick, k) => ({ id: pick.id, rank: k + 1, where: placeLabel(pick), npv: pick.npv, investment: pick.investment, points: pick.points,
        payback: pick.payback, years: pick.years, hours: pick.hoursPerPoint, residents: C.rows[pick.i][C.col.residents_1km],
        destinations: C.rows[pick.i][C.col.destinations_500m], stationKm: C.rows[pick.i][C.col.station_m] / 1000, kwh: pick.kwhPerDay, low: lowReasons(pick.i) })) };
  });
}

// The result for other settings, without changing the page (to compare two towns)
function chatPreview(wanted) {
  const before = { ...state };
  const place = places.get(wanted.place.toLowerCase());
  try {
    Object.assign(state, { areaMode: "radius", center: place ? place.latlng : state.center, radiusKm: wanted.radius, charger: wanted.charger, budget: { ...wanted.budget } });
    return chatResult({ AC: optimize("AC", areaFilter()), DC: optimize("DC", areaFilter()) }, { ...wanted, kreise: [] });
  } finally {
    Object.assign(state, before);
  }
}

// Bookmarks sites of the current result; returns how many are new
function chatSave(ids) {
  return ids.filter((id) => {
    const item = savedItem(C.byId.get(id));
    return !findSaved(item) && toggleSaved({ ...item, points: state.overrides.get(id) ?? null, on: true });
  }).length;
}

function chatApply(wanted) {
  const choose = (name, value) => { document.querySelector(`input[name="${name}"][value="${value}"]`).checked = true; };
  choose("charger", wanted.charger);
  choose("area-mode", wanted.kreise.length ? "kreis" : "radius");
  if (wanted.kreise.length) {
    state.kreise = new Set(wanted.kreise);
    kreiseChanged();
  } else {
    byId("radius").value = wanted.radius;
    if (wanted.place !== MAP_POINT) {
      const place = places.get(wanted.place.toLowerCase());
      setCenter(place.latlng, place.label);
    }
  }
  readInputs();
  activeTypes().forEach((type) => {
    byId(`budget-${type}`).value = Math.round(wanted.budget[type]);
  });
  readInputs();
  state.active = null;
  state.fitPending = true;
  if (phone.matches) showTab("");
  clearTimeout(timer);
  run(); // now, not after the usual short delay: the answer needs the result

  const area = chatArea(wanted);
  return activeTypes().map((type) => {
    const res = results[type];
    const profit = res.picks.reduce((sum, pick) => sum + pick.npv, 0);
    return {
      type,
      text: res.picks.length
        ? `${type}: ${num(res.picks.length)} recommended site${res.picks.length === 1 ? "" : "s"} ${area}. Investment: ${euro(res.used)} of your ${euro(res.budget)}. Expected lifetime profit: ${euro(profit)} before tax.`
        : `${type}: no recommended site ${area}. ${whyEmpty(type)}`,
      sites: res.picks.map((pick) => ({ id: pick.id, text: `${placeLabel(pick)}: ${euro(pick.npv)} profit, ${pick.points} point${pick.points === 1 ? "" : "s"}` })),
    };
  });
}

function chatShow(id, closeChat) {
  if (!markers.has(id)) {
    toast("This site is no longer in the results. Ask again for the current ranking.");
    return;
  }
  closeChat(); // it would cover the site; the conversation stays
  state.active = null; // selectPick() would close a site that is already open
  selectPick(id, true);
}

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------
async function start() {
  try {
    if (!(await loadAll())) return;
    C = prepareCandidates();
    Object.assign(modelMeta, D.candidates.meta.model || {});
    prepareFactors();
    prepareCells();
    preparePlaces();
    initInputs();
    readInputs();
    await loadContext();
    applyLayers();
    run();
    startSaved();
    initChat({
      places: [...places.values()].map((p) => p.label), kreise: D.candidates.kreise, standard: D.defaults.budget_eur,
      explain: () => explain, facts: () => ({ kw: { AC: costFor("AC").kw_per_point, DC: costFor("DC").kw_per_point } }), minimum: () => Object.fromEntries(TYPES.map((type) => [type, investment(sizes(state.maxPts[type])[0], costFor(type))])), current: chatCurrent, apply: chatApply, show: chatShow, result: chatResult, preview: chatPreview, save: chatSave,
    });
    initTour({ state, map, missingInputs, activeTypes, setSidebar, setResults, setLayers, fitArea });
  } catch (error) {
    console.error("App failed to start", error);
    fatal(`The data could not be read (${escapeHtml(error.message)}). The files may be outdated or incomplete; regenerate them:`);
  }
}
start();
