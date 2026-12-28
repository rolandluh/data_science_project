// "My sites": the bookmarked sites in one window, what they cost and earn together, and the Excel download.
// The numbers of one site come from valuation() (js/dcf.js), the sums from combine() (js/combination.js).
import { FINANCE, valuation } from "./dcf.js";
import { combine, downloadCombination, overlaps } from "./combination.js";
import { distanceM } from "./optimizer.js";
import { findSaved, inAccount, keyOf, savedSites, updateSaved } from "./savedSites.js";
import { escapeHtml, num } from "./util.js";
import { HEIGHT, MARGIN, SLIDERS, balanceChart, euro, percent, withChanges, yearTable, yearlyChart } from "./valuation.js";

// The other sliders of the single valuation have their own starting value at every site
const USED_SLIDERS = SLIDERS.filter(([key]) => ["usage", "priceGrowth", "energyGrowth", "taxRate"].includes(key));

const dialog = document.createElement("dialog");
dialog.className = "valuation mine";
dialog.setAttribute("aria-labelledby", "mine-title");
let page = null; // what the window needs from app.js, see openMySites()
let changes = {};
let entries = []; // [{ saved, site: input of valuation() or null if the site is no longer in the data }]
let result = null;
let marked = 1;

const part = (name) => dialog.querySelector(`[data-mine="${name}"]`);
const startValue = (key) => Math.round(FINANCE[key] * 1000) / 10;
const CLOSE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>';

function layout() {
  const sliders = USED_SLIDERS.map(([key, label, note, min, max, step]) => `<div class="val-slider">
      <label for="mine-${key}">${label}</label>
      <span class="val-exact"><b data-mine="value-${key}"></b></span>
      <input id="mine-${key}" type="range" min="${min}" max="${max}" step="${step}" value="${startValue(key)}" data-slider="${key}">
      <p class="hint">Default: ${num(startValue(key), 1)} %. ${note}</p>
    </div>`).join("");
  return `<div class="val-window">
    <header class="val-head">
      <div>
        <h2 id="mine-title">My sites</h2>
        <p class="hint" data-mine="where"></p>
      </div>
      <button class="icon-btn" type="button" data-action="close" aria-label="Close my sites">${CLOSE}</button>
    </header>
    <dl class="val-sum mine-sum" data-mine="sum" role="status"></dl>
    <div class="val-scroll">
      <p class="mine-empty" data-mine="empty">No saved sites yet. Press the bookmark next to a site in the results or on the map, then come back to see what your sites cost and earn together.</p>
      <div data-mine="full">
        <div class="mine-warning" data-mine="warning"></div>
        <div class="val-table-scroll"><table class="mine-table">
          <thead><tr><th scope="col">Build?</th><th scope="col">Site</th><th scope="col">Points</th><th scope="col">Investment</th><th scope="col">Sales, first year</th><th scope="col">Before tax</th><th scope="col">After tax</th><th scope="col"><span class="visually-hidden">Remove</span></th></tr></thead>
          <tbody data-mine="list"></tbody>
        </table></div>
        <p class="hint mine-hint">Tick the sites you want to build; all totals follow. Values are for the whole lifetime, in today's money, with the cost settings of the page.</p>
        <dl class="val-facts" data-mine="facts"></dl>
        <div class="val-body">
          <section class="val-controls" aria-labelledby="mine-controls-title">
            <h3 id="mine-controls-title">What if…</h3>
            ${sliders}
            <button class="btn-ghost small" type="button" data-action="reset">Reset sliders</button>
          </section>
          <section class="val-charts" aria-label="Charts per year">
            <h3>Revenue and costs per year, all ticked sites</h3>
            <p class="val-legend"><b data-mine="year"></b><span><i class="val-key revenue"></i>Revenue <b data-mine="revenue"></b></span><span><i class="val-key costs"></i>Energy and running costs <b data-mine="costs"></b></span></p>
            <svg data-chart="yearly" height="${HEIGHT}" role="img" aria-label="Columns with revenue and costs for each year. The table below has the same numbers."></svg>
            <h3>Money back so far</h3>
            <p class="val-legend"><b data-mine="year2"></b><span>All money in and out since building, after tax: <b data-mine="balance"></b></span></p>
            <svg data-chart="balance" height="${HEIGHT}" role="img" aria-label="Line that starts at minus the investment and changes with every year. The table below has the same numbers."></svg>
          </section>
        </div>
        <details class="val-table"><summary>All numbers per year</summary><div class="val-table-scroll" data-mine="table"></div></details>
        <p class="hint">Estimates for comparing sites. Each site is calculated as if it stood alone, and the predicted usage of a single site is uncertain.</p>
      </div>
    </div>
    <footer class="val-foot">
      <p class="hint" data-mine="message" role="status"></p>
      <button class="val-primary" type="button" data-action="excel">Download Excel</button>
    </footer>
  </div>`;
}

function listRow({ saved, site, v }) {
  const key = escapeHtml(keyOf(saved));
  const remove = `<td class="mine-remove"><button class="icon-btn" type="button" data-remove="${key}" aria-label="Remove this site" title="Remove">${CLOSE}</button></td>`;
  if (!site) return `<tr><td></td><td class="mine-site" colspan="6">${escapeHtml(saved.type)} site at ${saved.lat.toFixed(4)}, ${saved.lon.toFixed(4)}<span class="hint">No longer in the data after an update, not counted.</span></td>${remove}</tr>`;
  const name = `${site.type} site in ${site.place}`;
  return `<tr class="${saved.on ? "" : "is-off"}">
    <td class="mine-build"><input type="checkbox" data-build="${key}" ${saved.on ? "checked" : ""} aria-label="Build the ${escapeHtml(name)}"></td>
    <td class="mine-site"><button class="mine-link" type="button" data-show="${key}" title="Show on the map">${escapeHtml(name)}</button><span class="hint">${escapeHtml(site.parking)}${site.warnings.length ? ' · <span class="tag-low">low conf.</span>' : ""}</span></td>
    <td data-label="Points"><input type="number" min="1" max="40" step="1" value="${site.points}" data-count="${key}" class="${saved.points ? "is-override" : ""}" aria-label="Charging points, ${escapeHtml(name)}"></td>
    <td data-label="Investment">${euro(v.inv)}</td><td data-label="Sales, first year">${euro(v.revenue[1])}</td>
    <td data-label="Before tax">${euro(v.npvBefore)}</td><td data-label="After tax"><b>${euro(v.npvAfter)}</b></td>${remove}
  </tr>`;
}

function drawCharts() {
  if (!result.L) return;
  for (const [name, draw] of [["yearly", yearlyChart], ["balance", balanceChart]]) {
    const svg = dialog.querySelector(`[data-chart="${name}"]`);
    const width = Math.max(240, Math.floor(svg.parentElement.clientWidth));
    svg.setAttribute("viewBox", `0 0 ${width} ${HEIGHT}`);
    svg.setAttribute("width", width);
    svg.innerHTML = draw(result, width, marked);
  }
  const year = marked ? String(page.baseYear + marked) : `${page.baseYear} (building)`;
  part("year").textContent = year;
  part("year2").textContent = year;
  part("revenue").textContent = euro(result.revenue[marked]);
  part("costs").textContent = euro(-result.energy[marked] - result.running[marked]);
  part("balance").textContent = euro(result.cumulative[marked]);
}

const chosen = () => entries.filter(({ saved, site }) => site && saved.on);

function update() {
  for (const entry of entries) {
    if (!entry.site) continue;
    const { site, fin } = withChanges(entry.site, changes);
    entry.v = valuation(site, fin);
  }
  const on = chosen();
  result = combine(on.map(({ v }) => v));
  marked = Math.min(marked, result.L);
  const count = entries.length;
  part("where").textContent = inAccount() ? "Saved in your account." : page.login
    ? "Saved in this browser only. Log in to keep them in your account." : "Saved in this browser.";
  part("empty").hidden = count > 0;
  part("full").hidden = count === 0;
  part("sum").hidden = count === 0;
  dialog.querySelector('[data-action="excel"]').disabled = !entries.some(({ site }) => site);

  const points = on.reduce((sum, { site }) => sum + site.points, 0);
  part("sum").innerHTML = [
    ["You invest", result.inv, `${on.length} of ${count} ${count === 1 ? "site" : "sites"}, ${points} charging points`],
    ["Lifetime profit before tax", result.npvBefore, "in today's money"],
    ["Lifetime profit after tax", result.npvAfter, on.length === 0 ? "tick a site below" : result.npvAfter > 0 ? "worth more than it costs" : "costs more than it is worth"],
  ].map(([name, value, note]) => `<div><dt>${name}</dt><dd><b>${euro(value)}</b><span class="hint">${note}</span></dd></div>`).join("");
  part("facts").innerHTML = [
    ["Sales, first year", euro(result.revenue[1] ?? 0)],
    ["Left after costs, first year", euro(result.operating[1] ?? 0), "before tax and investment"],
    ["Paid back after", !on.length ? "–" : result.payback === null ? `more than ${result.L} years` : `${num(result.payback, 1)} years`, "after tax"],
    ["Return per year", result.irrAfter === null ? "–" : percent(result.irrAfter), result.rate === null ? "after tax" : `after tax; you ask for ${percent(result.rate)}`],
  ].map(([name, value, note]) => `<div><dt>${name}</dt><dd><b>${value}</b>${note ? `<span class="hint">${note}</span>` : ""}</dd></div>`).join("");

  const near = overlaps(on.map(({ site }) => site), page.spacing, distanceM);
  part("warning").hidden = !near.length;
  part("warning").innerHTML = near.length ? `<b>The total is too high:</b> some sites are so close together that they would share the same cars.<ul>${near.slice(0, 5).map(({ a, b, metres }) =>
    `<li>${escapeHtml(a.type)} in ${escapeHtml(a.place)} and ${escapeHtml(b.type)} in ${escapeHtml(b.place)}: ${num(metres / 1000, 1)} km apart, the page keeps at least ${num(page.spacing[a.type] / 1000, 1)} km</li>`).join("")}${near.length > 5 ? `<li>and ${near.length - 5} more pairs</li>` : ""}</ul>` : "";

  // The list is written again, so the focus has to go back to the same field
  const focused = dialog.contains(document.activeElement) ? Object.entries(document.activeElement.dataset)[0] : null;
  part("list").innerHTML = entries.map(listRow).join("");
  if (focused && !document.activeElement?.closest("dialog button, dialog input")) dialog.querySelector(`[data-${focused[0]}="${CSS.escape(focused[1])}"]`)?.focus();
  for (const [key] of USED_SLIDERS) {
    const value = changes[key] ?? startValue(key);
    part(`value-${key}`).textContent = `${num(value, 1)} %`;
    dialog.querySelector(`#mine-${key}`).value = value;
    dialog.querySelector(`#mine-${key}`).setAttribute("aria-valuetext", `${num(value, 1)} %`);
  }
  dialog.querySelector('[data-action="reset"]').disabled = !Object.keys(changes).length;
  part("table").innerHTML = result.L ? yearTable(result) : "";
  if (part("message").dataset.fixed !== "1") part("message").textContent = count ? "The Excel file has every formula, three scenarios and a sheet that shows what happens if things go worse." : "";
  drawCharts();
}

function readSites() {
  entries = savedSites().map((saved) => ({ saved, site: page.siteOf(saved) }));
}

/** After a change of the list, also from another tab. */
export function refreshMySites() {
  if (!dialog.open) return;
  readSites();
  update();
}

/** options: { siteOf(saved): input of valuation() or null, show(saved), spacing: { AC, DC } in metres, login: has a login page,
 *  baseYear, facts: () => [text] for the notes of the Excel file } */
export function openMySites(options) {
  page = options;
  changes = {};
  marked = 1;
  readSites();
  dialog.innerHTML = layout();
  if (!dialog.isConnected) document.body.append(dialog);
  dialog.showModal();
  update();
}

async function saveExcel(button) {
  const message = part("message");
  message.dataset.fixed = "1";
  button.disabled = true;
  message.textContent = "Creating the Excel file…";
  try {
    const known = entries.filter(({ site }) => site);
    const { fin } = withChanges(known[0].site, changes);
    const near = overlaps(chosen().map(({ site }) => site), page.spacing, distanceM);
    const notes = [...page.facts(), ...near.map(({ a, b, metres }) => `Too close together: ${a.type} in ${a.place} and ${b.type} in ${b.place}, ${num(metres / 1000, 1)} km apart. Together they earn less than shown.`)];
    message.textContent = `${await downloadCombination(known.map(({ saved, site }) => ({ ...site, on: saved.on })), fin, notes, near.length ? "Careful: some sites are too close together, so the totals are too high (sheet Notes)." : "")} downloaded.`;
  } catch (error) {
    console.error("Excel file of the saved sites failed", error);
    message.textContent = `The Excel file could not be created: ${error.message}. Try again.`;
  } finally {
    button.disabled = false;
  }
}

const savedBy = (key) => savedSites().find((site) => keyOf(site) === key);

dialog.addEventListener("input", (event) => {
  const key = event.target.dataset.slider;
  if (!key) return;
  const value = Number(event.target.value);
  if (value === startValue(key)) delete changes[key];
  else changes[key] = value;
  update();
});
dialog.addEventListener("change", (event) => {
  const { build, count } = event.target.dataset;
  if (build) updateSaved(savedBy(build), { on: event.target.checked });
  if (count) {
    const value = Math.round(Number(event.target.value));
    updateSaved(savedBy(count), { points: value >= 1 ? Math.min(value, 40) : null }); // empty = the page's own number again
  }
});
dialog.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (event.target === dialog || button?.dataset.action === "close") dialog.close(); // the dialog itself is the backdrop
  if (!button) return;
  if (button.dataset.remove) {
    page.remove(savedBy(button.dataset.remove));
    (part("list").querySelector("button") || dialog.querySelector('[data-action="close"]')).focus();
  }
  if (button.dataset.show) {
    dialog.close();
    page.show(findSaved(savedBy(button.dataset.show)));
  }
  if (button.dataset.action === "excel") saveExcel(button);
  if (button.dataset.action === "reset") {
    changes = {};
    update();
    dialog.querySelector("[data-slider]").focus();
  }
});
const mark = (event) => {
  const svg = event.target.closest("[data-chart]");
  if (!svg || !result.L) return;
  const box = svg.getBoundingClientRect();
  const band = (box.width - MARGIN.left - MARGIN.right) / (result.L + 1);
  const t = Math.max(0, Math.min(result.L, Math.floor((event.clientX - box.left - MARGIN.left) / band)));
  if (t !== marked) {
    marked = t;
    drawCharts();
  }
};
dialog.addEventListener("pointermove", mark);
dialog.addEventListener("pointerdown", mark);
dialog.addEventListener("keydown", (event) => event.stopPropagation()); // Escape closes only this window
window.addEventListener("resize", () => { if (dialog.open) drawCharts(); });
