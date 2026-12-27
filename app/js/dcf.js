// Discounted cash flow (DCF) valuation of one site as an Excel file with live formulas.
// valuation() is a pure function with the numbers (checked by tests/test_dcf.py); downloadValuation() writes the same
// calculation as Excel formulas, with these numbers as the stored results, so previews show values too.
//
// The served hours per year come from the page's own model (js/optimizer.js). The file adds what a financial valuation
// needs on top of it: inflation, yearly price and cost increases above inflation, tax and depreciation. The increases
// start at 0 = price and costs rise with inflation only; then the value before tax is exactly the page's lifetime profit
// (real and nominal calculation agree).
import { BASE_YEAR, investment } from "./optimizer.js";

// Starting values of the file that the page does not have. Every one is an input cell in the Excel file.
export const FINANCE = {
  inflation: 0.02, // European Central Bank target
  priceGrowth: 0, // charging price per year on top of inflation; 0 = constant in real terms, as in the page's model
  energyGrowth: 0,
  runningGrowth: 0,
  usage: 1, // share of the predicted usage
  residual: 0, // value at the end of the lifetime, share of the investment
  depreciationYears: 10, // tax offices accept 6 to 10 years for public charging stations
  solidarity: 0.055, // solidarity surcharge on corporate income tax
  tradeBase: 0.035, // trade tax base rate (Steuermesszahl)
  tradeMultiplier: 4, // municipal multiplier (Hebesatz) 400 %, own assumption: differs per municipality
};
// Corporate income tax rate per year (section 23 of the Corporate Income Tax Act)
const CORPORATE_TAX = { 2027: 0.15, 2028: 0.14, 2029: 0.13, 2030: 0.12, 2031: 0.11 };
export const corporateTax = (year) => (year <= 2027 ? 0.15 : CORPORATE_TAX[year] ?? 0.1);

const EXCELJS = {
  src: "https://unpkg.com/exceljs@4.4.0/dist/exceljs.min.js", // MIT licence, loaded on the first download only
  integrity: "sha384-Pqp51FUN2/qzfxZxBCtF0stpc9ONI6MYZpVqmo8m20SoaQCzf+arZvACkLkirlPz",
};

const sum = (values) => values.reduce((a, b) => a + b, 0);
const NOT_AVAILABLE = "n/a";
const NOT_REACHED = "not within lifetime";

// Interest rate at which the cash flow (year 0 first) is worth zero; null if there is none
export function internalRate(flow) {
  const npv = (rate) => flow.reduce((total, x, t) => total + x / (1 + rate) ** t, 0);
  let low = -0.95;
  let high = 10;
  if (!(npv(low) > 0 && npv(high) < 0)) return null;
  for (let i = 0; i < 200; i++) {
    const middle = (low + high) / 2;
    if (npv(middle) > 0) low = middle;
    else high = middle;
  }
  return (low + high) / 2;
}

function paybackYears(cumulative, flow) {
  for (let t = 1; t < flow.length; t++) {
    if (cumulative[t - 1] < 0 && cumulative[t] >= 0) return t - 1 - cumulative[t - 1] / flow[t];
  }
  return null;
}

// site: { points, served: [hours per day in year 1..L], cost: build type of the page }, fin: FINANCE or changed values
export function valuation(site, fin = FINANCE) {
  const { cost, points } = site;
  const L = site.served.length;
  const inv = investment(points, cost);
  const rate = (1 + cost.rate) * (1 + fin.inflation) - 1;
  const depreciationYears = Math.min(fin.depreciationYears, L);
  const rise = (growth, t) => ((1 + fin.inflation) * (1 + growth)) ** t; // inflation and the increase on top of it
  // Every list starts with year 0 (building the site)
  const list = (f) => [0, ...Array.from({ length: L }, (_, i) => f(i + 1))];
  const served = list((t) => site.served[t - 1] * fin.usage);
  const kwh = served.map((h) => h * 365 * cost.delivered_kw);
  const price = list((t) => (cost.price + cost.quota) * rise(fin.priceGrowth, t));
  const energyPrice = list((t) => cost.energy * rise(fin.energyGrowth, t));
  const revenue = kwh.map((x, t) => x * price[t]);
  const energy = kwh.map((x, t) => -x * energyPrice[t]);
  const gross = revenue.map((x, t) => x + energy[t]);
  const running = list((t) => -points * cost.running_eur * rise(fin.runningGrowth, t));
  const operating = gross.map((x, t) => x + running[t]);
  const residual = list((t) => (t === L ? inv * fin.residual : 0));
  const depreciation = list((t) => (t <= depreciationYears ? -inv / depreciationYears : 0));
  const profit = operating.map((x, t) => x + residual[t] + depreciation[t]);
  const taxRate = list((t) => corporateTax(BASE_YEAR + t) * (1 + fin.solidarity) + fin.tradeBase * fin.tradeMultiplier);
  const tax = profit.map((x, t) => -x * taxRate[t]);
  const invest = [-inv, ...Array(L).fill(0)];
  const flowBefore = invest.map((x, t) => x + operating[t] + residual[t]);
  const flowAfter = flowBefore.map((x, t) => x + tax[t]);
  const discount = flowAfter.map((_, t) => (1 + rate) ** -t);
  const valueBefore = flowBefore.map((x, t) => x * discount[t]);
  const valueAfter = flowAfter.map((x, t) => x * discount[t]);
  const cumulate = (values) => values.map((_, t) => sum(values.slice(0, t + 1)));
  const cumulative = cumulate(flowAfter);
  const cumulativeValue = cumulate(valueAfter);
  const npvBefore = sum(valueBefore);
  const npvAfter = sum(valueAfter);
  // Value after tax of one more euro per kWh (today's price) and of the whole margin between price and energy cost
  const perPrice = sum(kwh.map((x, t) => x * rise(fin.priceGrowth, t) * (1 - taxRate[t]) * discount[t]));
  const perUsage = sum(gross.map((x, t) => x * (1 - taxRate[t]) * discount[t]));
  return {
    L, inv, rate, depreciationYears, served, kwh, price, energyPrice, revenue, energy, gross, running, operating, residual,
    depreciation, profit, taxRate, tax, invest, flowBefore, flowAfter, discount, valueBefore, valueAfter, cumulative, cumulativeValue,
    npvBefore, npvAfter, irrBefore: internalRate(flowBefore), irrAfter: internalRate(flowAfter),
    payback: paybackYears(cumulative, flowAfter), discountedPayback: paybackYears(cumulativeValue, valueAfter),
    breakEvenPrice: perPrice > 0 ? cost.price + cost.quota - npvAfter / perPrice : null,
    breakEvenUsage: perUsage > 0 ? 1 - npvAfter / perUsage : null,
  };
}

// ---------------------------------------------------------------------------
// Excel file
// ---------------------------------------------------------------------------
const EURO = '"€"#,##0;[Red]\\("€"#,##0\\);"-"';
const EURO_KWH = '"€"0.000';
const PERCENT = "0.0%";
const NUMBER = '#,##0;[Red]\\(#,##0\\);"-"';
const DECIMAL = "#,##0.0";
const COLOR = { input: "FF0000FF", link: "FF008000", text: "FF000000", grey: "FF64748B", head: "FF1E3A8A", white: "FFFFFFFF" };
const fill = (argb) => ({ type: "pattern", pattern: "solid", fgColor: { argb } });

function columnLetter(n) {
  let text = "";
  for (let k = n; k > 0; k = Math.floor((k - 1) / 26)) text = String.fromCharCode(65 + ((k - 1) % 26)) + text;
  return text;
}

// style: { bold, color, format, fill, align, wrap, size, italic }; value: a constant or { formula, result }
function put(sheet, address, value, style = {}) {
  const cell = sheet.getCell(address);
  cell.value = value;
  cell.font = { name: "Arial", size: style.size || 10, bold: Boolean(style.bold), italic: Boolean(style.italic), color: { argb: style.color || COLOR.text } };
  if (style.format) cell.numFmt = style.format;
  if (style.fill) cell.fill = fill(style.fill);
  cell.alignment = { horizontal: style.align, vertical: "top", wrapText: Boolean(style.wrap) };
  if (style.top) cell.border = { top: { style: "thin", color: { argb: COLOR.text } } };
  return cell;
}

const heading = (sheet, row, text, columns) => {
  for (let c = 1; c <= columns; c++) put(sheet, `${columnLetter(c)}${row}`, c === 1 ? text : null, { bold: true, color: COLOR.white, fill: COLOR.head });
};
const title = (sheet, text, sub) => {
  put(sheet, "A1", text, { bold: true, size: 15 });
  put(sheet, "A2", sub, { color: COLOR.grey });
};

// Inputs sheet: one value per row in column B; returns the absolute address of every input by key
function writeInputs(sheet, site, fin) {
  const { cost } = site;
  const page = "From the page (cost settings when you downloaded the file)";
  const share = { type: "decimal", operator: "between", showErrorMessage: true, errorTitle: "Check the value", error: "Enter a percentage between -50% and 100%.", formulae: [-0.5, 1] };
  title(sheet, "Inputs", "Change the yellow cells. Everything else in the file recalculates by itself.");
  const ref = {};
  let row = 4;
  const section = (text) => { row += 1; heading(sheet, row, text, 4); row += 1; };
  const add = (key, label, value, format, unit, note, check) => {
    put(sheet, `A${row}`, label);
    put(sheet, `B${row}`, value, { color: COLOR.input, fill: "FFFFFF00", format });
    put(sheet, `C${row}`, unit, { color: COLOR.grey });
    put(sheet, `D${row}`, note, { color: COLOR.grey, wrap: true });
    if (check) sheet.getCell(`B${row}`).dataValidation = check;
    ref[key] = `Inputs!$B$${row}`;
    row += 1;
  };
  const formula = (key, label, text, result, format, unit, note) => {
    put(sheet, `A${row}`, label);
    put(sheet, `B${row}`, { formula: text, result }, { format });
    put(sheet, `C${row}`, unit, { color: COLOR.grey });
    put(sheet, `D${row}`, note, { color: COLOR.grey, wrap: true });
    ref[key] = `Inputs!$B$${row}`;
    row += 1;
  };
  const v = valuation(site, fin);

  row = 3;
  section("Yearly increases");
  add("priceGrowth", "Charging price increase above inflation", fin.priceGrowth, PERCENT, "per year", "0% = rises with inflation only, as in the page's model. The free EVI-FAST model uses the same kind of yearly increase.", share);
  add("energyGrowth", "Energy cost increase above inflation", fin.energyGrowth, PERCENT, "per year", "0% = rises with inflation only. Raise it to test rising electricity costs.", share);
  add("runningGrowth", "Running cost increase above inflation", fin.runningGrowth, PERCENT, "per year", "0% = rises with inflation only (maintenance, service, communication).", share);
  add("inflation", "Expected inflation", fin.inflation, PERCENT, "per year", "European Central Bank target. The Bundesbank forecast of December 2026 is higher: 3.2% (2027), 2.6% (2028), 2.1% (2029).", share);

  section("Revenue");
  add("usage", "Usage compared with the prediction", fin.usage, "0%", "of prediction", "100% = the page's prediction. Use 80% to test weaker demand.",
    { ...share, error: "Enter a percentage between 0% and 300%.", formulae: [0, 3] });
  add("price", "Charging price today, without value-added tax", cost.price, EURO_KWH, "per kWh", page);
  add("quota", "Greenhouse-gas quota revenue today", cost.quota, EURO_KWH, "per kWh", `${page}. Grows like the charging price.`);
  add("deliveredKw", "Delivered power while a car is plugged in", cost.delivered_kw, DECIMAL, "kW", page);

  section("Costs");
  add("energy", "Energy cost today, without value-added tax", cost.energy, EURO_KWH, "per kWh", page);
  add("running", "Running cost today", cost.running_eur, EURO, "per point per year", page);
  add("siteCost", "Fixed cost per site (grid connection, civil works)", cost.site_eur, EURO, "per site", page);
  add("pointCost", "Cost per charging point", cost.point_eur, EURO, "per point", page);
  add("gridCost", "Grid contribution above the free power", cost.grid_eur_per_kw, '"€"#,##0.0', "per kW", page);
  add("gridFree", "Free grid power", cost.grid_free_kw, NUMBER, "kW", page);
  add("pointKw", "Connected power per point", cost.kw_per_point, NUMBER, "kW", page);
  put(sheet, `A${row}`, "Charging points");
  put(sheet, `B${row}`, site.points, { format: NUMBER, bold: true });
  put(sheet, `C${row}`, "points", { color: COLOR.grey });
  put(sheet, `D${row}`, "Fixed in this file: the served hours depend on it. For another size, change the points on the page and download again.", { color: COLOR.grey, wrap: true });
  ref.points = `Inputs!$B$${row}`;
  row += 1;
  const at = (key) => ref[key].replace("Inputs!", "");
  formula("investment", "Investment", `${at("siteCost")}+${at("gridCost")}*MAX(0,${at("points")}*${at("pointKw")}-${at("gridFree")})+${at("pointCost")}*${at("points")}`, v.inv, EURO, "", "Fixed cost + grid contribution + cost per point × points");
  add("residual", "Value at the end of the lifetime", fin.residual, PERCENT, "of investment", "Assumption: worth nothing after the last year (careful choice).", { ...share, error: "Enter a percentage between 0% and 100%.", formulae: [0, 1] });

  section("Discount rate");
  add("realRate", "Discount rate before inflation (real)", cost.rate, PERCENT, "per year", `${page}. 4% is optimistic for a private investor: analysts valued the charging company Fastned with 10.9% (July 2025, includes inflation).`, share);
  formula("rate", "Discount rate including inflation (nominal)", `(1+${at("realRate")})*(1+${at("inflation")})-1`, v.rate, "0.00%", "per year", "Used for discounting, because the cash flow includes inflation.");

  section("Tax");
  add("depreciationYears", "Depreciation period", v.depreciationYears, NUMBER, "years", `Tax offices accept 6 to 10 years for public charging stations. At most the lifetime (${v.L} years).`,
    { type: "whole", operator: "between", showErrorMessage: true, errorTitle: "Check the value", error: `Enter whole years between 1 and ${v.L}.`, formulae: [1, v.L] });
  add("solidarity", "Solidarity surcharge", fin.solidarity, PERCENT, "of corporate tax", "Law: 5.5% of corporate income tax.", share);
  add("tradeBase", "Trade tax base rate", fin.tradeBase, PERCENT, "of profit", "Law: 3.5% (Steuermesszahl).", share);
  add("tradeMultiplier", "Trade tax multiplier of the municipality", fin.tradeMultiplier, "0%", "", "Assumption: 400%. Look up the Hebesatz of the municipality.",
    { ...share, error: "Enter a percentage between 200% and 1000%.", formulae: [2, 10] });

  sheet.columns = [{ width: 50 }, { width: 14 }, { width: 19 }, { width: 84 }];
  sheet.views = [{ state: "frozen", ySplit: 3, showGridLines: false }];
  return ref;
}

function writeWorkbook(ExcelJS, site, fin) {
  const v = valuation(site, fin);
  const { L } = v;
  const book = new ExcelJS.Workbook();
  book.creator = "EV Charging Site Recommender";
  book.calcProperties.fullCalcOnLoad = true;
  const page = (orientation) => ({ pageSetup: { paperSize: 9, orientation, fitToPage: true, fitToWidth: 1, fitToHeight: 0 } });
  const summary = book.addWorksheet("Valuation", page("portrait"));
  const inputs = book.addWorksheet("Inputs", page("landscape"));
  const flow = book.addWorksheet("Cash flow", page("landscape"));
  const sensitivity = book.addWorksheet("Sensitivity", page("landscape"));
  const notes = book.addWorksheet("Notes", page("portrait"));
  const I = writeInputs(inputs, site, fin);

  // --- Cash flow: column C = year 0 (building), then one column per year of operation -------------------------------
  const col = (t) => columnLetter(3 + t);
  const first = col(1);
  const last = col(L);
  const lines = [ // [key, label, unit, format, values, formula(t), options]
    ["t", "Year of operation", "", "0", v.discount.map((_, t) => t), null],
    ["servedPage", "Served hours per day (page's model)", "hours", DECIMAL, [null, ...site.served], null, { input: true, from: 1 }],
    ["corporate", "Corporate income tax rate", "", PERCENT, v.taxRate.map((_, t) => (t ? corporateTax(BASE_YEAR + t) : null)), null, { input: true, from: 1 }],
    [null, "Revenue"],
    ["served", "Served hours per day, all points", "hours", DECIMAL, v.served, (t, r) => `${col(t)}${r.servedPage}*${I.usage}`, { from: 1 }],
    ["perPoint", "Hours per point per day", "hours", DECIMAL, v.served.map((h) => h / site.points), (t, r) => `${col(t)}${r.served}/${I.points}`, { from: 1 }],
    ["kwh", "Energy sold", "kWh", NUMBER, v.kwh, (t, r) => `${col(t)}${r.served}*365*${I.deliveredKw}`, { from: 1 }],
    ["price", "Charging price and quota", "€ per kWh", EURO_KWH, v.price, (t, r) => `(${I.price}+${I.quota})*((1+${I.inflation})*(1+${I.priceGrowth}))^${col(t)}$${r.t}`, { from: 1 }],
    ["revenue", "Expected revenue", "€", EURO, v.revenue, (t, r) => `${col(t)}${r.kwh}*${col(t)}${r.price}`, { from: 1, bold: true }],
    [null, "Costs"],
    ["energyPrice", "Energy cost per kWh", "€ per kWh", EURO_KWH, v.energyPrice, (t, r) => `${I.energy}*((1+${I.inflation})*(1+${I.energyGrowth}))^${col(t)}$${r.t}`, { from: 1 }],
    ["energy", "Energy cost", "€", EURO, v.energy, (t, r) => `-${col(t)}${r.kwh}*${col(t)}${r.energyPrice}`, { from: 1 }],
    ["running", "Running cost", "€", EURO, v.running, (t, r) => `-${I.points}*${I.running}*((1+${I.inflation})*(1+${I.runningGrowth}))^${col(t)}$${r.t}`, { from: 1 }],
    ["operating", "Operating profit before depreciation (EBITDA)", "€", EURO, v.operating, (t, r) => `${col(t)}${r.revenue}+${col(t)}${r.energy}+${col(t)}${r.running}`, { from: 1, bold: true, top: true }],
    [null, "Tax"],
    ["residual", "Value at the end of the lifetime", "€", EURO, v.residual, (t, r) => `IF(${col(t)}$${r.t}=${L},${I.investment}*${I.residual},0)`, { from: 1 }],
    ["depreciation", "Depreciation", "€", EURO, v.depreciation, (t, r) => `IF(${col(t)}$${r.t}<=MIN(${I.depreciationYears},${L}),-${I.investment}/MIN(${I.depreciationYears},${L}),0)`, { from: 1 }],
    ["profit", "Profit before tax", "€", EURO, v.profit, (t, r) => `${col(t)}${r.operating}+${col(t)}${r.residual}+${col(t)}${r.depreciation}`, { from: 1, top: true }],
    ["taxRate", "Total tax rate", "", PERCENT, v.taxRate, (t, r) => `${col(t)}${r.corporate}*(1+${I.solidarity})+${I.tradeBase}*${I.tradeMultiplier}`, { from: 1 }],
    ["tax", "Tax (a loss saves tax elsewhere in the company)", "€", EURO, v.tax, (t, r) => `-${col(t)}${r.profit}*${col(t)}${r.taxRate}`, { from: 1 }],
    [null, "Cash flow"],
    ["invest", "Investment", "€", EURO, v.invest, (t) => (t === 0 ? `-${I.investment}` : null)],
    ["flowBefore", "Free cash flow before tax", "€", EURO, v.flowBefore, (t, r) => (t === 0 ? `C${r.invest}` : `${col(t)}${r.operating}+${col(t)}${r.residual}`)],
    ["flowAfter", "Free cash flow after tax", "€", EURO, v.flowAfter, (t, r) => (t === 0 ? `C${r.flowBefore}` : `${col(t)}${r.flowBefore}+${col(t)}${r.tax}`), { bold: true, top: true }],
    ["cumulative", "Cumulative cash flow after tax", "€", EURO, v.cumulative, (t, r) => (t === 0 ? `C${r.flowAfter}` : `${col(t - 1)}${r.cumulative}+${col(t)}${r.flowAfter}`)],
    [null, "Discounting"],
    ["discount", "Discount factor", "", "0.000", v.discount, (t, r) => `1/(1+${I.rate})^${col(t)}$${r.t}`],
    ["valueBefore", "Present value before tax", "€", EURO, v.valueBefore, (t, r) => `${col(t)}${r.flowBefore}*${col(t)}${r.discount}`],
    ["valueAfter", "Present value after tax", "€", EURO, v.valueAfter, (t, r) => `${col(t)}${r.flowAfter}*${col(t)}${r.discount}`, { bold: true }],
    ["cumulativeValue", "Cumulative present value after tax", "€", EURO, v.cumulativeValue, (t, r) => (t === 0 ? `C${r.valueAfter}` : `${col(t - 1)}${r.cumulativeValue}+${col(t)}${r.valueAfter}`)],
    ["paidBack", "Paid back in year (helper)", "years", DECIMAL, null, (t, r) => paybackFormula(t, r, "cumulative", "flowAfter"), { from: 1, payback: ["cumulative", "flowAfter"] }],
    ["paidBackValue", "Paid back in year, discounted (helper)", "years", DECIMAL, null, (t, r) => paybackFormula(t, r, "cumulativeValue", "valueAfter"), { from: 1, payback: ["cumulativeValue", "valueAfter"] }],
  ];
  function paybackFormula(t, r, total, part) {
    return `IF(AND(${col(t - 1)}${r[total]}<0,${col(t)}${r[total]}>=0),${col(t - 1)}$${r.t}-${col(t - 1)}${r[total]}/${col(t)}${r[part]},"")`;
  }
  title(flow, "Cash flow per year", "Costs are negative and in brackets. Blue numbers are inputs, black numbers are formulas. You can overwrite the blue rows year by year.");
  heading(flow, 4, "Year", 3 + L);
  put(flow, "B4", "Unit", { bold: true, color: COLOR.white, fill: COLOR.head });
  for (let t = 0; t <= L; t++) put(flow, `${col(t)}4`, t === 0 ? `${BASE_YEAR} (build)` : String(BASE_YEAR + t), { bold: true, color: COLOR.white, fill: COLOR.head, align: "right" });
  const R = {};
  lines.forEach((line, i) => { if (line[0]) R[line[0]] = 5 + i; });
  lines.forEach(([key, label, unit, format, values, make, options = {}], i) => {
    const row = 5 + i;
    if (!key) {
      put(flow, `A${row}`, label, { bold: true, color: COLOR.head });
      return;
    }
    put(flow, `A${row}`, label, { bold: options.bold, top: options.top });
    put(flow, `B${row}`, unit, { color: COLOR.grey, top: options.top });
    for (let t = options.from || 0; t <= L; t++) {
      const style = { format, bold: options.bold, top: options.top };
      if (!make) {
        put(flow, `${col(t)}${row}`, values[t], options.input ? { ...style, color: COLOR.input, fill: "FFFFFFCC" } : style);
        continue;
      }
      const text = make(t, R);
      if (!text) continue;
      let result = values ? values[t] : "";
      if (options.payback) {
        const [total, part] = options.payback;
        if (v[total][t - 1] < 0 && v[total][t] >= 0) result = t - 1 - v[total][t - 1] / v[part][t];
      }
      put(flow, `${col(t)}${row}`, { formula: text, result }, style);
    }
  });
  flow.columns = [{ width: 48 }, { width: 11 }, { width: 13 }, ...Array.from({ length: L }, () => ({ width: 11 }))];
  flow.views = [{ state: "frozen", xSplit: 2, ySplit: 4, showGridLines: false }];

  const range = (key, from = 1) => `'Cash flow'!$${col(from)}$${R[key]}:$${last}$${R[key]}`;
  const cellOf = (key, t) => `'Cash flow'!${col(t)}${R[key]}`;

  // --- Valuation: result, comparison with the page, year-by-year table ----------------------------------------------
  title(summary, `Valuation of a ${site.type} charging site in ${site.place}`, `${site.parking}, ${site.kreis} · ${site.lat.toFixed(5)}, ${site.lon.toFixed(5)} · candidate ${site.id} · ${site.points} charging points · ${L} years of operation`);
  heading(summary, 4, "Result", 5);
  const good = v.npvAfter > 0;
  const N = {};
  const results = [
    ["npvAfter", "Net present value after tax (NPV)", `SUM(${range("valueAfter", 0)})`, v.npvAfter, EURO, "Today's value of all cash flows. Above zero: worth more than it costs."],
    ["npvBefore", "Net present value before tax", `SUM(${range("valueBefore", 0)})`, v.npvBefore, EURO, "Comparable with the lifetime profit on the page."],
    ["investment", "Investment", I.investment, v.inv, EURO, `Paid in ${BASE_YEAR}.`],
    ["irrAfter", "Internal rate of return after tax (IRR)", `IFERROR(IRR(${range("flowAfter", 0)}),"${NOT_AVAILABLE}")`, v.irrAfter ?? NOT_AVAILABLE, PERCENT, "Yearly return of the site. Compare it with the discount rate below."],
    ["irrBefore", "Internal rate of return before tax", `IFERROR(IRR(${range("flowBefore", 0)}),"${NOT_AVAILABLE}")`, v.irrBefore ?? NOT_AVAILABLE, PERCENT, ""],
    ["rate", "Discount rate including inflation", I.rate, v.rate, PERCENT, "The return an investor asks for."],
    ["payback", "Payback after tax", `IF(COUNT(${range("paidBack")})=0,"${NOT_REACHED}",MIN(${range("paidBack")}))`, v.payback ?? NOT_REACHED, DECIMAL, "Years until the investment is earned back."],
    ["discountedPayback", "Payback after tax, discounted", `IF(COUNT(${range("paidBackValue")})=0,"${NOT_REACHED}",MIN(${range("paidBackValue")}))`, v.discountedPayback ?? NOT_REACHED, DECIMAL, "The same, with the discount rate included."],
    ["breakEvenPrice", "Break-even price today", `IFERROR(IF(SUMPRODUCT(${range("kwh")}*((1+${I.inflation})*(1+${I.priceGrowth}))^${range("t")}*(1-${range("taxRate")})*${range("discount")})>0,${I.price}+${I.quota}-B5/SUMPRODUCT(${range("kwh")}*((1+${I.inflation})*(1+${I.priceGrowth}))^${range("t")}*(1-${range("taxRate")})*${range("discount")}),"${NOT_AVAILABLE}"),"${NOT_AVAILABLE}")`, v.breakEvenPrice ?? NOT_AVAILABLE, EURO_KWH, "Lowest price per kWh (without value-added tax) at which the site pays off."],
    ["breakEvenUsage", "Break-even usage", `IFERROR(IF(SUMPRODUCT((${range("revenue")}+${range("energy")})*(1-${range("taxRate")})*${range("discount")})>0,${I.usage}*(1-B5/SUMPRODUCT((${range("revenue")}+${range("energy")})*(1-${range("taxRate")})*${range("discount")})),"${NOT_AVAILABLE}"),"${NOT_AVAILABLE}")`, v.breakEvenUsage === null ? NOT_AVAILABLE : fin.usage * v.breakEvenUsage, "0%", "Share of the predicted usage the site needs to pay off."],
    ["decision", "Decision rule", `IF(B5>0,"Pays off: NPV above zero","Does not pay off: NPV zero or below")`, good ? "Pays off: NPV above zero" : "Does not pay off: NPV zero or below", undefined, "Holds only for the inputs in this file."],
  ];
  results.forEach(([key, label, text, result, format, note], i) => {
    const row = 5 + i;
    N[key] = `B${row}`;
    const strong = key === "npvAfter" || key === "decision";
    put(summary, `A${row}`, label, { bold: strong });
    put(summary, `B${row}`, { formula: text, result }, { format, bold: strong, align: "right", color: text.startsWith("Inputs!") ? COLOR.link : COLOR.text });
    put(summary, `C${row}`, note, { color: COLOR.grey });
  });

  let row = 5 + results.length + 1;
  heading(summary, row, "Check against the page", 5);
  put(summary, `A${row + 1}`, "Lifetime profit shown on the page");
  put(summary, `B${row + 1}`, site.pageNpv, { format: EURO, color: COLOR.input });
  put(summary, `C${row + 1}`, "Before tax, in today's money.", { color: COLOR.grey });
  put(summary, `A${row + 2}`, "Difference to the value before tax in this file");
  put(summary, `B${row + 2}`, { formula: `ROUND(${N.npvBefore}-B${row + 1},0)`, result: Math.round(v.npvBefore - site.pageNpv) || 0 }, { format: EURO });
  put(summary, `C${row + 2}`, "Zero with unchanged inputs. Otherwise it shows the effect of your changes.", { color: COLOR.grey });

  row += 4;
  heading(summary, row, "Expected revenue, costs and cash flow per year", 5);
  ["Year", "Expected revenue", "All operating costs", "Free cash flow after tax", "Cumulative present value"].forEach((text, i) =>
    put(summary, `${columnLetter(i + 1)}${row + 1}`, text, { bold: true, align: i ? "right" : "left" }));
  for (let t = 0; t <= L; t++) {
    const r = row + 2 + t;
    put(summary, `A${r}`, t === 0 ? `${BASE_YEAR} (build)` : String(BASE_YEAR + t));
    const cells = [
      t && [cellOf("revenue", t), v.revenue[t]],
      t && [`${cellOf("energy", t)}+${cellOf("running", t)}`, v.energy[t] + v.running[t]],
      [cellOf("flowAfter", t), v.flowAfter[t]],
      [cellOf("cumulativeValue", t), v.cumulativeValue[t]],
    ];
    cells.forEach((c, i) => c && put(summary, `${columnLetter(i + 2)}${r}`, { formula: c[0], result: c[1] }, { format: EURO, color: COLOR.link }));
  }
  const totals = row + 3 + L;
  put(summary, `A${totals}`, "Total", { bold: true, top: true });
  [v.revenue, v.energy.map((x, t) => x + v.running[t]), v.flowAfter].forEach((values, i) => {
    const c = columnLetter(i + 2);
    put(summary, `${c}${totals}`, { formula: `SUM(${c}${row + 2}:${c}${totals - 1})`, result: sum(values) }, { format: EURO, bold: true, top: true });
  });
  put(summary, `E${totals}`, null, { top: true });
  if (site.warnings.length) put(summary, `A${totals + 2}`, `Low confidence in the predicted usage: ${site.warnings.join("; ")}.`, { color: "FFB45309", bold: true });
  put(summary, `A${totals + 3}`, "Estimates for comparing sites, not financial advice. Change assumptions on the Inputs sheet.", { color: COLOR.grey, italic: true });
  summary.columns = [{ width: 50 }, { width: 34 }, { width: 22 }, { width: 25 }, { width: 27 }];
  summary.views = [{ state: "frozen", ySplit: 3, showGridLines: false }];

  // --- Sensitivity: net present value after tax when two assumptions change together --------------------------------
  title(sensitivity, "How sensitive is the result?", "Net present value after tax. The highlighted cell in each table is the current result. Red numbers in brackets are losses.");
  const tax = range("taxRate");
  const years = range("t");
  const fixedPart = `${range("running")}*(1-${tax})+${range("residual")}*(1-${tax})-${range("depreciation")}*${tax}`;
  const table = (top, name, across, down, acrossLabel, downLabel, format, make, compute) => {
    heading(sensitivity, top, name, 6);
    put(sensitivity, `B${top + 1}`, acrossLabel, { color: COLOR.grey });
    put(sensitivity, `A${top + 2}`, downLabel, { color: COLOR.grey });
    across.forEach((a, i) => put(sensitivity, `${columnLetter(i + 2)}${top + 2}`, a.cell, { bold: true, format: a.format || format, color: a.cell.formula ? COLOR.text : COLOR.input }));
    down.forEach((d, j) => {
      const r = top + 3 + j;
      put(sensitivity, `A${r}`, d.cell, { bold: true, format: d.format || format, align: "left", color: d.cell.formula ? COLOR.text : COLOR.input });
      across.forEach((a, i) => {
        const c = columnLetter(i + 2);
        const isBase = a.base && d.base;
        put(sensitivity, `${c}${r}`, { formula: make(`${c}$${top + 2}`, `$A${r}`), result: compute(a.value, d.value) }, { format: EURO, bold: isBase, fill: isBase ? "FFE0EBFF" : undefined });
      });
    });
  };
  const run = (change, cost = {}) => valuation({ ...site, cost: { ...site.cost, ...cost } }, { ...fin, ...change }).npvAfter;
  const step = (value) => ({ cell: value, value, base: value === 0 });
  const POINTS = '+0.0%;-0.0%;"no change"';
  table(4, "Usage and discount rate",
    [0.7, 0.85, 1, 1.15, 1.3].map((x) => ({ cell: x, value: x, base: x === 1, format: "0%" })),
    [-0.02, 0, 0.02, 0.04, 0.06].map((x) => ({ cell: { formula: `${I.rate}${x < 0 ? "-" : "+"}${Math.abs(x)}`, result: v.rate + x }, value: v.rate + x, base: x === 0, format: "0.0%" })),
    "Usage compared with the usage in this file", "Discount rate including inflation", null,
    (a, d) => `'Cash flow'!$C$${R.invest}+SUMPRODUCT(((${range("revenue")}+${range("energy")})*${a}*(1-${tax})+${fixedPart})/(1+${d})^${years})`,
    (usage, rate) => run({ usage: fin.usage * usage }, { rate: (1 + rate) / (1 + fin.inflation) - 1 }));
  table(14, "Yearly increase of price and costs above inflation",
    [-0.02, -0.01, 0, 0.01, 0.02].map(step), [-0.01, 0, 0.01, 0.02, 0.03].map(step),
    "Charging price: percentage points more or less per year than in the inputs", "Energy and running cost: points per year", POINTS,
    (a, d) => `'Cash flow'!$C$${R.invest}+SUMPRODUCT((${range("kwh")}*((${I.price}+${I.quota})*((1+${I.inflation})*(1+${I.priceGrowth}+${a}))^${years}-${I.energy}*((1+${I.inflation})*(1+${I.energyGrowth}+${d}))^${years})*(1-${tax})`
      + `-${I.points}*${I.running}*((1+${I.inflation})*(1+${I.runningGrowth}+${d}))^${years}*(1-${tax})+${range("residual")}*(1-${tax})-${range("depreciation")}*${tax})*${range("discount")})`,
    (up, costUp) => run({ priceGrowth: fin.priceGrowth + up, energyGrowth: fin.energyGrowth + costUp, runningGrowth: fin.runningGrowth + costUp }));
  sensitivity.columns = [{ width: 42 }, ...Array.from({ length: 5 }, () => ({ width: 15 }))];
  sensitivity.views = [{ showGridLines: false }];

  // --- Notes --------------------------------------------------------------------------------------------------------
  title(notes, "How the valuation works", `Created on ${new Date().toISOString().slice(0, 10)}. Usage model trained ${site.trained || "?"}.`);
  const blocks = [
    ["Method", [
      "Discounted cash flow: expected cash of every year, divided by (1 + discount rate) for each year of waiting, minus the investment.",
      "The served hours per day come from the page's usage model, the number of charging points and the demand growth. Everything after that is calculated in this file.",
      `Demand growth used: ${site.demandText || "the page's scenario for this site"}.`,
      `Prices and costs are entered in ${BASE_YEAR} money. The first year of operation (${BASE_YEAR + 1}) already includes one year of inflation and of the increases above it.`,
      "Money is without value-added tax. No loan is included: the value is for the whole site, not for an owner with debt.",
      "Tax = corporate income tax with solidarity surcharge + trade tax. In a year with a loss, the tax is positive, because the operator can use the loss against other profits.",
      "The same discount rate is used before and after tax.",
    ]],
    ["Limits", [
      "The predicted usage is uncertain, especially for a single site. Always look at the sensitivity tables.",
      "The charging price is what drivers pay without a contract. With roaming contracts the operator receives less, so revenue is an upper limit.",
      "Not included: rent for the land, loans, subsidies, replacement of broken parts and dismantling.",
      "Changing the usage scales all years by the same factor. Very high values can exceed 24 hours per point per day; check the row 'Hours per point per day'.",
    ]],
    ["Sources", [
      "Prices, energy cost, running cost and investment: notes and concepts/charging_cost_table.md in the project.",
      "Structure compared with EVI-FAST, the free financial model for charging stations of the US National Laboratory of the Rockies: https://www.nlr.gov/transportation/evi-fast",
      "Depreciation of 6 to 10 years: IWW, AStW 06/2021, page 408 (agreed between federal and state tax authorities): https://www.iww.de/astw/sonstige-steuern/abschreibung-fuer-abnutzung-betriebliche-nutzungsdauer-von-ladeinfrastruktur-fuer-e-mobilitaet-f137903",
      "Corporate income tax of 15% until 2027, falling by one point per year to 10% from 2032: https://www.gesetze-im-internet.de/kstg_1977/__23.html",
      "Inflation forecast: Deutsche Bundesbank, 18 December 2026: https://www.bundesbank.de/de/presse/pressemitteilungen/deutschland-prognose-der-bundesbank-deutsche-wirtschaft-im-aufschwung-1019294",
      "Discount rate of 10.9% for Fastned: Degroof Petercam, 3 July 2025: https://www.fastnedcharging.com/media/0rwfjvy4/20250703-degroof-petercam-fastned-gearing-up-for-a-growth-spurt.pdf",
    ]],
  ];
  let line = 4;
  blocks.forEach(([name, texts]) => {
    heading(notes, line, name, 1);
    texts.forEach((text, i) => put(notes, `A${line + 1 + i}`, text, { wrap: true }));
    line += texts.length + 2;
  });
  notes.columns = [{ width: 120 }];
  notes.views = [{ showGridLines: false }];
  return book;
}

export const buildWorkbook = writeWorkbook; // for the check against Excel itself

let library = null;
export function loadExcelJS() {
  if (!library) {
    library = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = EXCELJS.src;
      script.integrity = EXCELJS.integrity;
      script.crossOrigin = "anonymous";
      script.onload = () => resolve(window.ExcelJS);
      script.onerror = () => {
        library = null; // the next click tries again
        script.remove();
        reject(new Error("the Excel library could not be loaded (no internet connection?)"));
      };
      document.head.append(script);
    });
  }
  return library;
}

// site: { id, type, place, kreis, parking, lat, lon, points, served, cost, pageNpv, warnings, trained }
export async function downloadValuation(site, fin = FINANCE) {
  const book = writeWorkbook(await loadExcelJS(), site, fin);
  const data = await book.xlsx.writeBuffer();
  const url = URL.createObjectURL(new Blob([data], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `DCF_${site.type}_${site.place.replace(/[^\p{L}\p{N}]+/gu, "-")}_${site.id}.xlsx`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
  return link.download;
}
