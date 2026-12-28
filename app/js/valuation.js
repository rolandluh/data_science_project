// Valuation window of one site: verdict, sliders, charts per year and the Excel download.
// All numbers come from valuation() in js/dcf.js, the same calculation as in the Excel file.
import { BASE_YEAR } from "./optimizer.js";
import { FINANCE, downloadValuation, valuation } from "./dcf.js";
import { escapeHtml, num } from "./util.js";

// [key, label, note, minimum, maximum, step] in percent; "demand" changes the served hours, "rate" the cost settings, the
// others FINANCE. layout() writes the default value in front of the note
export const SLIDERS = [
  ["usage", "Share of predicted usage", "That is what the model predicts.", 40, 150, 5],
  ["demand", "Demand growth per year", "That is the average of the page's scenario for this site. Cars that find no free point are not counted.", -5, 20, 0.1],
  ["priceGrowth", "Charging price increase above inflation", `Per year. At 0 % the price rises only with inflation (${FINANCE.inflation * 100} %). If you raise it, think about raising the energy cost too.`, -2, 10, 0.5],
  ["energyGrowth", "Energy cost increase above inflation", "Per year. At 0 % it rises only with inflation.", -2, 10, 0.5],
  ["runningGrowth", "Running cost increase above inflation", "Per year, for maintenance and service. At 0 % it rises only with inflation.", -2, 10, 0.5],
  ["taxRate", "Tax on profit", "One flat rate for all years, our assumption. By law it is about 30 % in 2027 and about 25 % from 2032. At 0 % the result is the value before tax.", 0, 50, 1],
  ["rate", "Return you ask for per year", "Before inflation. A higher value makes the test stricter.", 0, 15, 0.5],
];

// The verdict says "only just" when a drop in usage of less than this share would turn the site into a loss (own choice)
const THIN_MARGIN = 0.2;

export const euro = (value) => `${Math.round(value) < 0 ? "−" : ""}€${num(Math.abs(Math.round(value)))}`;
const axisEuro = (value, thousands) => (thousands && value ? `${value < 0 ? "−" : ""}€${num(Math.abs(value) / 1000, Math.abs(value) % 1000 ? 1 : 0)}k` : euro(value));
export const percent = (share, digits = 1) => `${share < 0 ? "−" : ""}${num(Math.abs(share) * 100, digits)} %`;
const yearName = (t) => String(BASE_YEAR + t);

// The site with the slider values: { site, fin } for valuation() and the Excel file. changes: { key: percent }
export function withChanges(site, changes) {
  const fin = { ...FINANCE };
  const cost = { ...site.cost };
  let { served, demandText } = site;
  for (const [key, value] of Object.entries(changes)) {
    if (key === "rate") cost.rate = value / 100;
    else if (key === "demand") {
      served = site.servedAt(value / 100);
      demandText = `${num(value, 1)} % per year on average, chosen in the valuation window`;
    }
    else fin[key] = value / 100;
  }
  return { site: { ...site, cost, served, demandText }, fin };
}

// Round axis values that include zero
export function axisTicks(low, high, count = 4) {
  const span = Math.max(high, 0) - Math.min(low, 0) || 1;
  const power = 10 ** Math.floor(Math.log10(span / count));
  const step = [1, 2, 2.5, 5, 10].map((x) => x * power).find((x) => span / x <= count);
  const ticks = [];
  for (let k = Math.floor(Math.min(low, 0) / step); k <= Math.ceil(Math.max(high, 0) / step); k++) ticks.push(k * step);
  return ticks;
}

export const HEIGHT = 168;
export const MARGIN = { left: 54, right: 8, top: 10, bottom: 22 };

// Shared frame of both charts: one band per year (year 0 = building), so the years line up below each other
function frame(width, years, low, high) {
  const ticks = axisTicks(low, high);
  const bottom = HEIGHT - MARGIN.bottom;
  const y = (value) => bottom - ((value - ticks[0]) / (ticks.at(-1) - ticks[0])) * (bottom - MARGIN.top);
  const band = (width - MARGIN.left - MARGIN.right) / (years + 1);
  const x = (t) => MARGIN.left + band * (t + 0.5);
  const every = [1, 2, 5, 10].find((n) => band * n >= 36) || 10;
  const thousands = Math.max(-ticks[0], ticks.at(-1)) >= 10000; // one style per axis
  let svg = ticks.map((v) => `<line class="${v === 0 ? "val-zero" : "val-grid"}" x1="${MARGIN.left}" x2="${width - MARGIN.right}" y1="${y(v)}" y2="${y(v)}"/>
    <text class="val-axis" x="${MARGIN.left - 6}" y="${y(v) + 4}" text-anchor="end">${axisEuro(v, thousands)}</text>`).join("");
  for (let t = 0; t <= years; t += every) svg += `<text class="val-axis" x="${x(t)}" y="${HEIGHT - 5}" text-anchor="middle">${yearName(t)}</text>`;
  return { x, y, band, svg };
}

function column(x, width, yTop, yBase, className) {
  const h = yBase - yTop;
  if (h <= 0) return "";
  const r = Math.min(4, h, width / 2);
  return `<path class="${className}" d="M${x} ${yBase}v${-(h - r)}q0 ${-r} ${r} ${-r}h${width - 2 * r}q${r} 0 ${r} ${r}v${h - r}z"/>`;
}

export function yearlyChart(v, width, marked) {
  const costs = v.energy.map((e, t) => -e - v.running[t]);
  const f = frame(width, v.L, 0, Math.max(...v.revenue, ...costs, 1));
  const w = Math.max(2, Math.min(16, (f.band - 6) / 2));
  let marks = "";
  for (let t = 1; t <= v.L; t++) {
    marks += `<g class="${t === marked ? "" : "val-quiet"}">${column(f.x(t) - w - 1, w, f.y(v.revenue[t]), f.y(0), "val-revenue")}${column(f.x(t) + 1, w, f.y(costs[t]), f.y(0), "val-costs")}</g>`;
  }
  return f.svg + marks;
}

export function balanceChart(v, width, marked) {
  const f = frame(width, v.L, Math.min(...v.cumulative), Math.max(...v.cumulative));
  const points = v.cumulative.map((value, t) => `${f.x(t)},${f.y(value)}`).join(" ");
  let svg = `${f.svg}<line class="val-cross" x1="${f.x(marked)}" x2="${f.x(marked)}" y1="${MARGIN.top}" y2="${HEIGHT - MARGIN.bottom}"/>
    <polyline class="val-line" points="${points}"/><circle class="val-dot" cx="${f.x(marked)}" cy="${f.y(v.cumulative[marked])}" r="4.5"/>`;
  if (v.payback !== null) {
    const x = f.x(v.payback);
    const left = x > width * 0.6;
    svg += `<circle class="val-payback" cx="${x}" cy="${f.y(0)}" r="5"/><text class="val-note" x="${x + (left ? -9 : 9)}" y="${f.y(0) + (left ? -9 : 17)}" text-anchor="${left ? "end" : "start"}">Paid back after ${num(v.payback, 1)} years</text>`;
  }
  return svg;
}

const dialog = document.createElement("dialog");
dialog.className = "valuation";
dialog.setAttribute("aria-labelledby", "val-title");
let current = null; // { site, changes, result, marked }

const part = (name) => dialog.querySelector(`[data-val="${name}"]`);
const pageValue = (key) => Math.round(({ rate: current.site.cost.rate, demand: current.site.demandGrowth }[key] ?? FINANCE[key]) * 1000) / 10;

function layout(site) {
  const rows = SLIDERS.map(([key, label, note, min, max, step]) => {
    const value = pageValue(key);
    return `<div class="val-slider">
      <label for="val-${key}">${label}</label>
      <span class="val-exact"><input type="number" min="${Math.min(min, value)}" max="${Math.max(max, value)}" step="any" value="${value}" data-exact="${key}" aria-label="${label}, exact value in percent"> %</span>
      <input id="val-${key}" type="range" min="${Math.min(min, value)}" max="${Math.max(max, value)}" step="${step}" value="${value}" data-slider="${key}">
      <p class="hint">Default: ${num(value, 1)} %. ${note}</p>
    </div>`;
  }).join("");
  return `<div class="val-window">
    <header class="val-head">
      <div>
        <h2 id="val-title">Is this site worth building?</h2>
        <p class="hint">${escapeHtml(site.type)} site in ${escapeHtml(site.place)}, ${site.points} charging points, ${site.served.length} years</p>
      </div>
      <button class="icon-btn" type="button" data-action="close" aria-label="Close valuation"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
    </header>
    <p class="val-verdict" data-val="verdict" role="status"></p>
    <dl class="val-sum" data-val="sum"></dl>
    <div class="val-scroll">
      <dl class="val-facts" data-val="facts"></dl>
      <div class="val-body">
        <section class="val-controls" aria-labelledby="val-controls-title">
          <h3 id="val-controls-title">What if…</h3>
          ${rows}
          <button class="btn-ghost small" type="button" data-action="reset">Reset sliders</button>
        </section>
        <section class="val-charts" aria-label="Charts per year">
          <h3>Revenue and costs per year</h3>
          <p class="val-legend"><b data-val="year"></b><span><i class="val-key revenue"></i>Revenue <b data-val="revenue"></b></span><span><i class="val-key costs"></i>Energy and running costs <b data-val="costs"></b></span></p>
          <svg data-chart="yearly" height="${HEIGHT}" role="img" aria-label="Columns with revenue and costs for each year. The table below has the same numbers."></svg>
          <h3>Money back so far</h3>
          <p class="val-legend"><b data-val="year2"></b><span>All money in and out since building, after tax: <b data-val="balance"></b></span></p>
          <svg data-chart="balance" height="${HEIGHT}" role="img" aria-label="Line that starts at minus the investment and changes with every year. The table below has the same numbers."></svg>
        </section>
      </div>
      <details class="val-table"><summary>All numbers per year</summary><div class="val-table-scroll" data-val="table"></div></details>
      ${site.warnings.length ? `<p class="hint"><span class="tag-low">Low confidence</span> ${escapeHtml(site.warnings.join("; "))}</p>` : ""}
      <p class="hint">An estimate for comparing sites, after tax, with ${percent(FINANCE.inflation, 0)} inflation per year. The predicted usage of a single site is uncertain, so try lower usage too.</p>
    </div>
    <footer class="val-foot">
      <p class="hint" data-val="message" role="status">The Excel file contains every formula and starts with your slider values.</p>
      <button class="val-primary" type="button" data-action="excel">Download Excel</button>
    </footer>
  </div>`;
}

function drawCharts() {
  const { result: v, marked } = current;
  for (const [name, draw] of [["yearly", yearlyChart], ["balance", balanceChart]]) {
    const svg = dialog.querySelector(`[data-chart="${name}"]`);
    const width = Math.max(240, Math.floor(svg.parentElement.clientWidth));
    svg.setAttribute("viewBox", `0 0 ${width} ${HEIGHT}`);
    svg.setAttribute("width", width);
    svg.innerHTML = draw(v, width, marked);
  }
  part("year").textContent = marked ? yearName(marked) : `${yearName(0)} (building)`;
  part("year2").textContent = part("year").textContent;
  part("revenue").textContent = euro(v.revenue[marked]);
  part("costs").textContent = euro(-v.energy[marked] - v.running[marked]);
  part("balance").textContent = euro(v.cumulative[marked]);
}

function update() {
  const { site, fin } = withChanges(current.site, current.changes);
  const v = valuation(site, fin);
  current.result = v;
  const good = v.npvAfter > 0;
  const spare = v.breakEvenUsage === null ? 1 : 1 - v.breakEvenUsage; // drop in usage the site can take
  const thin = good && spare < THIN_MARGIN;
  part("verdict").className = `val-verdict ${good ? (thin ? "thin" : "good") : "bad"}`;
  part("verdict").innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${thin ? "M12 4v10M12 19v.5" : good ? "M5 12.5l4.5 4.5L19 7.5" : "M6 6l12 12M18 6 6 18"}"/></svg>
    <span><b>${thin ? "Yes, but only just." : good ? "Yes, it pays off." : "No, it does not pay off."}</b> ${good
      ? `After tax it is worth ${euro(v.npvAfter)} more than it costs, in today's money.${thin ? ` If usage is ${percent(spare, 0)} lower, that is gone.` : ""}`
      : `After tax it falls ${euro(-v.npvAfter)} short of the return you ask for, in today's money.`}</span>`;
  const before = Math.round(v.npvBefore);
  const after = Math.round(v.npvAfter);
  const listed = Math.round(site.pageNpv);
  const sums = [
    ["Before tax", before, before === listed ? "same as the lifetime profit in the list" : `lifetime profit in the list: ${euro(listed)}`],
    ["Tax", after - before, `over ${v.L} years`],
    ["After tax", after, "in today's money"],
  ];
  part("sum").innerHTML = sums.map(([name, value, note]) => `<div><dt>${name}</dt><dd><b>${euro(value)}</b><span class="hint">${note}</span></dd></div>`).join("");
  const needed = v.breakEvenUsage === null ? null : v.breakEvenUsage * fin.usage;
  const facts = [
    ["Investment", euro(v.inv)],
    ["Paid back after", v.payback === null ? `more than ${v.L} years` : `${num(v.payback, 1)} years`],
    ["Return per year", v.irrAfter === null ? "none" : percent(v.irrAfter), `you ask for ${percent(v.rate)} with inflation`],
    ["Usage needed to pay off", needed === null ? "not possible" : percent(needed, 0), needed === null ? "energy costs more than the price" : "of the prediction"],
  ];
  part("facts").innerHTML = facts.map(([name, value, note]) => `<div><dt>${name}</dt><dd><b>${value}</b>${note ? `<span class="hint">${note}</span>` : ""}</dd></div>`).join("");
  for (const [key] of SLIDERS) {
    const value = current.changes[key] ?? pageValue(key);
    const slider = dialog.querySelector(`#val-${key}`);
    const exact = dialog.querySelector(`[data-exact="${key}"]`);
    if (document.activeElement !== slider) slider.value = value;
    if (document.activeElement !== exact) exact.value = value;
    slider.setAttribute("aria-valuetext", `${num(value, 1)} %`);
  }
  dialog.querySelector('[data-action="reset"]').disabled = !Object.keys(current.changes).length;
  part("table").innerHTML = yearTable(v);
  drawCharts();
}

// All years with a total row. The last column repeats "before tax" in today's money: its total is the lifetime profit
export function yearTable(v) {
  const total = (values) => euro(values.reduce((a, b) => a + b, 0));
  const costs = v.energy.map((x, t) => v.invest[t] + x + v.running[t]);
  const head = ["Year", "Revenue", "Costs", "Before tax", "Tax", "After tax", "Money back so far", "Before tax, in today's money"];
  const rows = v.flowAfter.map((flow, t) => `<tr><th scope="row">${t ? yearName(t) : `${yearName(0)} (building)`}</th><td>${t ? euro(v.revenue[t]) : ""}</td><td>${euro(costs[t])}</td><td>${euro(v.flowBefore[t])}</td><td>${t ? euro(v.tax[t]) : ""}</td><td>${euro(flow)}</td><td>${euro(v.cumulative[t])}</td><td>${euro(v.valueBefore[t])}</td></tr>`);
  return `<table><thead><tr>${head.map((name) => `<th scope="col">${name}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody>
    <tfoot><tr><th scope="row">Total</th><td>${total(v.revenue)}</td><td>${total(costs)}</td><td>${total(v.flowBefore)}</td><td>${total(v.tax)}</td><td>${total(v.flowAfter)}</td><td></td><td>${total(v.valueBefore)}</td></tr></tfoot></table>
    <p class="hint">In today's money: every later year counts ${v.rate === null ? "" : `${percent(v.rate)} `}less, because of inflation and the return you ask for. A positive tax means a loss that saves the operator tax on other profits.</p>`;
}

export function openValuation(site) {
  current = { site, changes: {}, result: null, marked: 1 };
  dialog.innerHTML = layout(site);
  if (!dialog.isConnected) document.body.append(dialog);
  dialog.showModal();
  update();
}

async function saveExcel(button) {
  const message = part("message");
  button.disabled = true;
  message.textContent = "Creating the Excel file…";
  try {
    const { site, fin } = withChanges(current.site, current.changes);
    message.textContent = `${await downloadValuation(site, fin)} downloaded. Change its yellow cells to test more.`;
  } catch (error) {
    console.error("Excel valuation failed", error);
    message.textContent = `The Excel file could not be created: ${error.message}. Try again.`;
  } finally {
    button.disabled = false;
  }
}

dialog.addEventListener("input", (event) => {
  const { slider, exact } = event.target.dataset;
  if (!slider && (!exact || event.target.value === "" || !event.target.checkValidity())) return; // half-typed or out of range
  const key = slider || exact;
  const value = Number(event.target.value);
  if (value === pageValue(key)) delete current.changes[key]; // back at the default: use the page's exact value, not the rounded one
  else current.changes[key] = value;
  update();
});
// Leaving a box with an unusable entry puts the value in use back
dialog.addEventListener("focusout", (event) => {
  const key = event.target.dataset.exact;
  if (key) event.target.value = current.changes[key] ?? pageValue(key);
});
dialog.addEventListener("click", (event) => {
  const action = event.target.closest("[data-action]")?.dataset.action;
  if (action === "close" || event.target === dialog) dialog.close(); // a click on the dialog itself is the backdrop
  if (action === "excel") saveExcel(event.target.closest("button"));
  if (action === "reset") {
    current.changes = {};
    update();
    dialog.querySelector("[data-slider]").focus(); // the button is disabled now and would drop the focus
  }
});
// Pointing at a year in one chart marks it in both
const mark = (event) => {
  const svg = event.target.closest("[data-chart]");
  if (!svg) return;
  const box = svg.getBoundingClientRect();
  const band = (box.width - MARGIN.left - MARGIN.right) / (current.result.L + 1);
  const t = Math.max(0, Math.min(current.result.L, Math.floor((event.clientX - box.left - MARGIN.left) / band)));
  if (t !== current.marked) {
    current.marked = t;
    drawCharts();
  }
};
dialog.addEventListener("pointermove", mark);
dialog.addEventListener("pointerdown", mark);
// Escape closes only this window, not the guide or an open popup behind it
dialog.addEventListener("keydown", (event) => event.stopPropagation());
window.addEventListener("resize", () => { if (dialog.open) drawCharts(); });
