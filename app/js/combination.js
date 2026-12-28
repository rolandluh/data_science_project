// Several sites together: combine() adds the valuations of js/dcf.js year by year (checked by tests/test_combination.py),
// downloadCombination() writes the same calculation as an Excel file with live formulas, where every site can be switched
// on (1) and off (0).
import { BASE_YEAR } from "./optimizer.js";
import { COLOR, DECIMAL, EURO, EURO_KWH, NUMBER, PERCENT, columnLetter, heading, internalRate, loadExcelJS, paybackYears, put, title, valuation } from "./dcf.js";

const TYPES = ["AC", "DC"];
// Scenarios of the Excel file, as factors on the inputs. Own assumptions, not measured: input cells in the file.
// "Expected" is the page itself, so all its factors are 1
export const SCENARIOS = {
  Careful: { usage: 0.8, price: 0.95, energy: 1.1, invest: 1.15 },
  Expected: { usage: 1, price: 1, energy: 1, invest: 1 },
  Optimistic: { usage: 1.2, price: 1.05, energy: 0.9, invest: 0.95 },
};
const WORSE = 0.2; // step of the table "What matters most"
const LISTS = ["kwh", "revenue", "energy", "running", "operating", "depreciation", "profit", "tax", "invest", "flowBefore", "flowAfter",
  "valueBefore", "valueAfter"];
const add = (values) => values.reduce((a, b) => a + b, 0);

// list: results of valuation(). A site whose lifetime is over adds nothing to the later years
export function combine(list) {
  const L = Math.max(0, ...list.map((v) => v.L));
  const years = Array.from({ length: L + 1 }, (_, t) => t);
  const total = Object.fromEntries(LISTS.map((key) => [key, years.map((t) => add(list.map((v) => v[key][t] ?? 0)))]));
  const cumulative = years.map((t) => add(total.flowAfter.slice(0, t + 1)));
  const rates = new Set(list.map((v) => v.rate));
  return {
    L, ...total, cumulative, inv: add(list.map((v) => v.inv)), rate: rates.size === 1 ? [...rates][0] : null,
    npvBefore: add(list.map((v) => v.npvBefore)), npvAfter: add(list.map((v) => v.npvAfter)),
    irrAfter: internalRate(total.flowAfter), payback: paybackYears(cumulative, total.flowAfter),
  };
}

// Pairs of sites of one type that are closer than the page's distance between new sites: they would share the same cars
export function overlaps(sites, spacing, distance) {
  const pairs = [];
  sites.forEach((a, i) => sites.slice(i + 1).forEach((b) => {
    if (a.type !== b.type) return;
    const metres = distance(a.lat, a.lon, b.lat, b.lon);
    if (metres < spacing[a.type]) pairs.push({ a, b, metres });
  }));
  return pairs;
}

// The site with changed inputs: factors on usage, price, energy, running and investment, "shift" on the yearly return
export function scaled(site, fin, { usage = 1, price = 1, energy = 1, running = 1, invest = 1, shift = 0 }) {
  const c = site.cost;
  const nominal = (1 + c.rate) * (1 + fin.inflation) - 1 + shift;
  const cost = { ...c, price: c.price * price, quota: c.quota * price, energy: c.energy * energy, running_eur: c.running_eur * running,
    site_eur: c.site_eur * invest, grid_eur_per_kw: c.grid_eur_per_kw * invest, point_eur: c.point_eur * invest,
    rate: (1 + nominal) / (1 + fin.inflation) - 1 };
  return valuation({ ...site, cost }, { ...fin, usage: fin.usage * usage });
}

// ---------------------------------------------------------------------------
// Excel file
// ---------------------------------------------------------------------------
const NOT_AVAILABLE = "n/a";
const NOT_REACHED = "not within lifetime";
const INPUT = { color: COLOR.input, fill: "FFFFFF00" };
const GREY = { color: COLOR.grey };
const RATIO = '"€"0.00;[Red]\\("€"0.00\\)';

// sites: [{ ...site for valuation(), on }], fin: FINANCE with the slider values, notes: [text], warning: text for the first sheet
export function combinationWorkbook(ExcelJS, sites, fin, notes = [], warning = "") {
  const values = sites.map((site) => valuation(site, fin));
  const chosen = values.filter((_, i) => sites[i].on);
  const all = combine(chosen);
  const L = Math.max(...values.map((v) => v.L));
  const book = new ExcelJS.Workbook();
  book.creator = "EV Charging Site Recommender";
  book.calcProperties.fullCalcOnLoad = true;
  const page = (orientation, fitToHeight = 0) => ({ views: [{ showGridLines: false }], pageSetup: { paperSize: 9, orientation, fitToPage: true, fitToWidth: 1, fitToHeight } });
  const summary = book.addWorksheet("Combination", page("portrait"));
  const list = book.addWorksheet("Sites", page("landscape"));
  const inputs = book.addWorksheet("Inputs", page("landscape"));
  const sensitivity = book.addWorksheet("Sensitivity", page("landscape"));
  const flow = book.addWorksheet("Per year", page("landscape", 1));
  const perSite = book.addWorksheet("Per site", page("landscape"));
  const usage = book.addWorksheet("Usage", page("landscape"));
  const checks = book.addWorksheet("Checks", page("portrait"));
  const info = book.addWorksheet("Notes", page("portrait"));
  const lastRow = 4 + sites.length;
  const column = (letter) => `Sites!$${letter}$5:$${letter}$${lastRow}`;
  const ON = `(${column("A")}=1)`;
  const isType = (type) => `(${column("C")}="${type}")`;

  // --- Inputs: shared values in column B; cost settings of the page per charger type in columns B (AC) and C (DC) --------
  title(inputs, "Inputs", "Change the yellow cells. Everything else in the file recalculates by itself.");
  heading(inputs, 4, "For all sites", 6);
  const I = {};
  [["usage", "Usage compared with the prediction", fin.usage, "0%", "100% = the page's prediction."],
    ["priceGrowth", "Charging price increase above inflation", fin.priceGrowth, PERCENT, "Per year. 0% = rises with inflation only."],
    ["energyGrowth", "Energy cost increase above inflation", fin.energyGrowth, PERCENT, "Per year. 0% = rises with inflation only."],
    ["runningGrowth", "Running cost increase above inflation", fin.runningGrowth, PERCENT, "Per year. 0% = rises with inflation only."],
    ["inflation", "Expected inflation", fin.inflation, PERCENT, "Per year. European Central Bank target."],
    ["taxRate", "Tax on profit", fin.taxRate, PERCENT, "Assumption: one flat rate for all years. 0% = no tax."],
    ["depreciationYears", "Depreciation period (years)", fin.depreciationYears, NUMBER, "At most the lifetime."],
  ].forEach(([key, label, value, format, note], i) => {
    put(inputs, `A${5 + i}`, label);
    put(inputs, `B${5 + i}`, value, { ...INPUT, format });
    put(inputs, `F${5 + i}`, note, GREY);
    I[key] = `Inputs!$B$${5 + i}`;
  });
  heading(inputs, 13, "Cost settings of the page", 6);
  const costOf = Object.fromEntries(TYPES.map((type) => [type, sites.find((site) => site.type === type)?.cost]));
  const T = { AC: {}, DC: {} };
  TYPES.forEach((type, c) => put(inputs, `${"BC"[c]}13`, type, { bold: true, color: COLOR.white, fill: COLOR.head, align: "right" }));
  [["price", "Charging price today, without value-added tax (€ per kWh)", EURO_KWH], ["quota", "Greenhouse-gas quota today (€ per kWh)", EURO_KWH],
    ["energy", "Energy cost today (€ per kWh)", EURO_KWH], ["running_eur", "Running cost today (€ per point per year)", EURO],
    ["delivered_kw", "Delivered power while a car is plugged in (kW)", DECIMAL], ["site_eur", "Fixed cost per site", EURO],
    ["point_eur", "Cost per charging point", EURO], ["grid_eur_per_kw", "Grid contribution above the free power (€ per kW)", DECIMAL],
    ["grid_free_kw", "Free grid power (kW)", NUMBER], ["kw_per_point", "Connected power per point (kW)", NUMBER],
    ["rate", "Discount rate before inflation", PERCENT],
  ].forEach(([key, label, format], i) => {
    put(inputs, `A${14 + i}`, label);
    TYPES.forEach((type, c) => {
      T[type][key] = `Inputs!$${"BC"[c]}$${14 + i}`;
      if (costOf[type]) put(inputs, `${"BC"[c]}${14 + i}`, costOf[type][key], { ...INPUT, format });
    });
  });
  put(inputs, "A25", "Lifetime (years)");
  put(inputs, "F25", "Fixed in this file: the usage per year depends on it.", GREY);
  put(inputs, "A26", "Discount rate including inflation");
  TYPES.forEach((type, c) => {
    const letter = "BC"[c];
    T[type].L = `Inputs!$${letter}$25`;
    T[type].nominal = `Inputs!$${letter}$26`;
    if (!costOf[type]) return;
    const v = values[sites.findIndex((site) => site.type === type)];
    put(inputs, `${letter}25`, v.L, { format: NUMBER });
    put(inputs, `${letter}26`, { formula: `(1+${letter}24)*(1+$B$9)-1`, result: v.rate }, { format: "0.00%" });
  });
  heading(inputs, 28, "Scenarios: factors on the inputs above", 6);
  const names = Object.keys(SCENARIOS);
  names.forEach((name, c) => put(inputs, `${"BCD"[c]}28`, name, { bold: true, color: COLOR.white, fill: COLOR.head, align: "right" }));
  put(inputs, "E28", "In use", { bold: true, color: COLOR.white, fill: COLOR.head, align: "right" });
  const F = {}; // factor in use
  const factor = {}; // factor of every scenario
  [["usage", "Usage", "Own assumptions, not measured. Change them if you know better."], ["price", "Charging price and quota", ""], ["energy", "Energy cost", ""],
    ["invest", "Investment", "Choose the scenario on the sheet Combination."]].forEach(([key, label, note], i) => {
    const r = 29 + i;
    put(inputs, `A${r}`, label);
    names.forEach((name, c) => {
      put(inputs, `${"BCD"[c]}${r}`, SCENARIOS[name][key], { ...INPUT, format: "0%" });
      inputs.getCell(`${"BCD"[c]}${r}`).dataValidation = { type: "decimal", operator: "between", showErrorMessage: true, errorTitle: "Check the value", error: "Enter a percentage between 1% and 300%.", formulae: [0.01, 3] };
    });
    put(inputs, `E${r}`, { formula: `INDEX(B${r}:D${r},MATCH(Combination!$B$5,$B$28:$D$28,0))`, result: 1 }, { format: "0%", bold: true });
    put(inputs, `F${r}`, note, GREY);
    F[key] = `Inputs!$E$${r}`;
    factor[key] = (c) => `Inputs!$${"BCD"[c]}$${r}`;
  });
  inputs.columns = [{ width: 56 }, { width: 14 }, { width: 14 }, { width: 14 }, { width: 14 }, { width: 60 }];

  // --- Per year: one block for each type, then all sites together ---------------------------------------------------------
  const col = (t) => columnLetter(2 + t); // column B = year 0 (building)
  const across = (row, from = 1) => `'Per year'!$${col(from)}$${row}:$${col(L)}$${row}`;
  title(flow, "Per year", "All sites with a 1 in the column \"Build?\" of the sheet Sites. Costs are negative and in brackets.");
  heading(flow, 4, "Year", 2 + L);
  put(flow, "A5", "Year of operation");
  for (let t = 0; t <= L; t++) {
    put(flow, `${col(t)}4`, t ? String(BASE_YEAR + t) : `${BASE_YEAR} (build)`, { bold: true, color: COLOR.white, fill: COLOR.head, align: "right" });
    put(flow, `${col(t)}5`, t, { format: "0" });
  }
  const R = { AC: {}, DC: {}, all: {} };
  let row = 7;
  const block = (name, group, lines) => {
    put(flow, `A${row}`, name, { bold: true, color: COLOR.head });
    lines.forEach(([key], i) => { group[key] = row + 1 + i; });
    lines.forEach(([key, label, format, results, formula, options = {}]) => {
      const r = group[key];
      put(flow, `A${r}`, label, options);
      for (let t = options.from ?? 0; t <= L; t++) put(flow, `${col(t)}${r}`, { formula: formula(col(t), t), result: results(t) }, { ...options, format });
    });
    row += lines.length + 2;
  };
  const rise = (growth, c) => `((1+${I.inflation})*(1+${I[growth]}))^${c}$5`;
  for (const type of TYPES) {
    if (!costOf[type]) continue;
    const x = T[type];
    const g = R[type];
    const v = values[sites.findIndex((site) => site.type === type)]; // prices, rates and lifetime are the same for the type
    const own = combine(chosen.filter((_, i) => sites.filter((site) => site.on)[i].type === type));
    const at = (key) => (t) => own[key][t] ?? 0;
    const growth = (key, t) => ((1 + fin.inflation) * (1 + fin[key])) ** t;
    const points = add(sites.filter((site) => site.on && site.type === type).map((site) => site.points));
    block(`${type} sites`, g, [
      ["kwh", "Energy sold (kWh)", NUMBER, at("kwh"), (c) => `SUMPRODUCT(${ON}*${isType(type)}*Usage!${c}$5:${c}$${lastRow})*365*${x.delivered_kw}*${I.usage}*${F.usage}`, { from: 1 }],
      ["price", "Charging price and quota (€ per kWh)", EURO_KWH, (t) => (costOf[type].price + costOf[type].quota) * growth("priceGrowth", t), (c) => `(${x.price}+${x.quota})*${F.price}*${rise("priceGrowth", c)}`, { from: 1 }],
      ["energyPrice", "Energy cost (€ per kWh)", EURO_KWH, (t) => costOf[type].energy * growth("energyGrowth", t), (c) => `${x.energy}*${F.energy}*${rise("energyGrowth", c)}`, { from: 1 }],
      ["perPoint", "Running cost per point", EURO, (t) => (t <= v.L ? costOf[type].running_eur * growth("runningGrowth", t) : 0), (c) => `IF(${c}$5<=${x.L},${x.running_eur}*${rise("runningGrowth", c)},0)`, { from: 1 }],
      ["share", "Share of the investment written off", PERCENT, (t) => (t <= v.depreciationYears ? 1 / v.depreciationYears : 0), (c) => `IF(${c}$5<=MIN(${I.depreciationYears},${x.L}),1/MIN(${I.depreciationYears},${x.L}),0)`, { from: 1 }],
      ["discount", "Discount factor", "0.000", (t) => (1 + v.rate) ** -t, (c) => `1/(1+${x.nominal})^${c}$5`],
      ["revenue", "Revenue", EURO, at("revenue"), (c) => `${c}${g.kwh}*${c}${g.price}`, { from: 1 }],
      ["energy", "Energy cost", EURO, at("energy"), (c) => `-${c}${g.kwh}*${c}${g.energyPrice}`, { from: 1 }],
      ["running", "Running cost", EURO, (t) => (points ? at("running")(t) : 0), (c) => `-SUMPRODUCT(${ON}*${isType(type)}*${column("G")})*${c}${g.perPoint}`, { from: 1 }],
      ["invest", "Investment", EURO, at("invest"), (c, t) => (t ? "0" : `-SUMPRODUCT(${ON}*${isType(type)}*${column("H")})`)],
      ["flowBefore", "Cash flow before tax", EURO, at("flowBefore"), (c, t) => (t ? `${c}${g.revenue}+${c}${g.energy}+${c}${g.running}` : `${c}${g.invest}`)],
      ["tax", "Tax", EURO, at("tax"), (c) => `-(${c}${g.flowBefore}+$B${g.invest}*${c}${g.share})*${I.taxRate}`, { from: 1 }],
      ["valueBefore", "Today's value before tax", EURO, at("valueBefore"), (c) => `${c}${g.flowBefore}*${c}${g.discount}`],
      ["valueAfter", "Today's value after tax", EURO, at("valueAfter"), (c) => `(${c}${g.flowBefore}+${c}${g.tax})*${c}${g.discount}`],
    ]);
  }
  const present = TYPES.filter((type) => costOf[type]);
  const both = (key) => (c) => present.map((type) => `${c}${R[type][key]}`).join("+");
  const total = (key) => (t) => all[key][t] ?? 0;
  const A = R.all;
  const costs = (t) => (all.energy[t] ?? 0) + (all.running[t] ?? 0);
  const paid = (t) => (all.cumulative[t - 1] < 0 && all.cumulative[t] >= 0 ? t - 1 - all.cumulative[t - 1] / all.flowAfter[t] : "");
  block("All sites together", A, [
    ["revenue", "Revenue", EURO, total("revenue"), both("revenue"), { from: 1, bold: true }],
    ["costs", "Energy and running costs", EURO, costs, (c) => `${both("energy")(c)}+${both("running")(c)}`, { from: 1 }],
    ["invest", "Investment", EURO, total("invest"), both("invest")],
    ["flowBefore", "Cash flow before tax", EURO, total("flowBefore"), both("flowBefore")],
    ["tax", "Tax", EURO, total("tax"), both("tax"), { from: 1 }],
    ["flowAfter", "Cash flow after tax", EURO, total("flowAfter"), (c) => `${c}${A.flowBefore}+${c}${A.tax}`, { bold: true, top: true }],
    ["cumulative", "Money back so far, after tax", EURO, (t) => all.cumulative[t] ?? all.cumulative.at(-1), (c, t) => (t ? `${col(t - 1)}${A.cumulative}+${c}${A.flowAfter}` : `${c}${A.flowAfter}`)],
    ["paid", "Paid back in year (helper)", DECIMAL, paid, (c, t) => `IF(AND(${col(t - 1)}${A.cumulative}<0,${c}${A.cumulative}>=0),${col(t - 1)}$5-${col(t - 1)}${A.cumulative}/${c}${A.flowAfter},"")`, { from: 1 }],
    ["valueBefore", "Today's value before tax", EURO, total("valueBefore"), both("valueBefore")],
    ["valueAfter", "Today's value after tax", EURO, total("valueAfter"), both("valueAfter")],
  ]);
  flow.columns = [{ width: 38 }, { width: 13 }, ...Array.from({ length: L }, () => ({ width: 12 }))];
  flow.views = [{ state: "frozen", xSplit: 1, ySplit: 4, showGridLines: false }];

  // --- Usage: served hours per day of every site, from the page's model ----------------------------------------------------
  title(usage, "Usage", "Hours per day in which cars charge, all points of a site together. From the page's usage model; you can overwrite the blue numbers.");
  heading(usage, 4, "Site", 2 + L);
  for (let t = 1; t <= L; t++) put(usage, `${col(t)}4`, String(BASE_YEAR + t), { bold: true, color: COLOR.white, fill: COLOR.head, align: "right" });
  sites.forEach((site, i) => {
    put(usage, `A${5 + i}`, `${i + 1}. ${site.type} ${site.place}`);
    site.served.forEach((hours, t) => put(usage, `${col(t + 1)}${5 + i}`, hours, { format: DECIMAL, color: COLOR.input }));
  });
  usage.columns = [{ width: 38 }, { width: 3 }, ...Array.from({ length: L }, () => ({ width: 10 }))];

  // --- Per site: cash flow after tax of every site, for its return and payback ---------------------------------------------
  title(perSite, "Per site", "Cash flow after tax of every site, also of those you leave out. From this come the return and the payback on the sheet Sites.");
  const back = 5 + sites.length + 2; // heading row of the second block
  [[4, "Cash flow after tax"], [back, "Money back so far, after tax"]].forEach(([r, text]) => {
    heading(perSite, r, text, 2 + L);
    for (let t = 0; t <= L; t++) put(perSite, `${col(t)}${r}`, t ? String(BASE_YEAR + t) : `${BASE_YEAR} (build)`, { bold: true, color: COLOR.white, fill: COLOR.head, align: "right" });
  });
  sites.forEach((site, i) => {
    const r = 5 + i;
    const x = T[site.type];
    const g = R[site.type];
    const v = values[i];
    for (const row of [r, back + 1 + i]) put(perSite, `A${row}`, `${i + 1}. ${site.type} ${site.place}`);
    for (let t = 0; t <= L; t++) {
      const c = col(t);
      const cash = `(Usage!${c}${r}*365*${x.delivered_kw}*${I.usage}*${F.usage}*('Per year'!${c}$${g.price}-'Per year'!${c}$${g.energyPrice})-Sites!$G${r}*'Per year'!${c}$${g.perPoint})`;
      put(perSite, `${c}${r}`, { formula: t ? `${cash}*(1-${I.taxRate})+Sites!$H${r}*'Per year'!${c}$${g.share}*${I.taxRate}` : `-Sites!$H${r}`, result: v.flowAfter[t] ?? 0 }, { format: EURO });
      put(perSite, `${c}${back + 1 + i}`, { formula: t ? `${col(t - 1)}${back + 1 + i}+${c}${r}` : `${c}${r}`, result: v.cumulative[t] ?? v.cumulative.at(-1) }, { format: EURO });
    }
  });
  perSite.columns = [{ width: 38 }, { width: 13 }, ...Array.from({ length: L }, () => ({ width: 12 }))];

  // --- Sites: one row per site, with its own result ------------------------------------------------------------------------
  title(list, "Sites", "Yellow column: 1 = build this site, 0 = leave it out. All totals follow.");
  const HEAD = ["Build?", "No.", "Type", "Town", "Landkreis", "Parking type", "Points", "Investment", "Sales, first year", "Value before tax", "Tax", "Value after tax",
    "Value per € invested", "Return per year", "Paid back (years)", "Check before building", "Map"];
  heading(list, 4, HEAD[0], HEAD.length);
  HEAD.forEach((text, c) => {
    list.getCell(4, c + 1).value = text;
    list.getCell(4, c + 1).alignment = { horizontal: c >= 6 && c <= 14 ? "right" : "left", vertical: "middle", wrapText: true };
  });
  list.getRow(4).height = 28;
  sites.forEach((site, i) => {
    const r = 5 + i;
    const v = values[i];
    const x = T[site.type];
    const g = R[site.type];
    put(list, `A${r}`, site.on ? 1 : 0, { ...INPUT, align: "center" });
    list.getCell(`A${r}`).dataValidation = { type: "list", allowBlank: false, showErrorMessage: true, errorTitle: "Check the value", error: "Enter 1 (build) or 0 (leave out).", formulae: ['"1,0"'] };
    [i + 1, site.type, site.place, site.kreis, site.parking].forEach((value, c) => put(list, `${columnLetter(c + 2)}${r}`, value));
    put(list, `G${r}`, site.points, { format: NUMBER });
    put(list, `H${r}`, { formula: `(${x.site_eur}+${x.grid_eur_per_kw}*MAX(0,G${r}*${x.kw_per_point}-${x.grid_free_kw})+${x.point_eur}*G${r})*${F.invest}`, result: v.inv }, { format: EURO });
    put(list, `I${r}`, { formula: `Usage!$${col(1)}$${r}*365*${x.delivered_kw}*${I.usage}*${F.usage}*'Per year'!$${col(1)}$${g.price}`, result: v.revenue[1] }, { format: EURO });
    const hours = `Usage!$${col(1)}$${r}:$${col(L)}$${r}`;
    put(list, `J${r}`, { formula: `-H${r}+SUMPRODUCT((${hours}*365*${x.delivered_kw}*${I.usage}*${F.usage}*(${across(g.price)}-${across(g.energyPrice)})-G${r}*${across(g.perPoint)})*${across(g.discount)})`, result: v.npvBefore }, { format: EURO });
    put(list, `K${r}`, { formula: `-${I.taxRate}*(J${r}+H${r}-H${r}*SUMPRODUCT(${across(g.share)}*${across(g.discount)}))`, result: v.npvAfter - v.npvBefore }, { format: EURO });
    put(list, `L${r}`, { formula: `J${r}+K${r}`, result: v.npvAfter }, { format: EURO, bold: true });
    put(list, `M${r}`, { formula: `IF(H${r}>0,L${r}/H${r},"${NOT_AVAILABLE}")`, result: v.inv > 0 ? v.npvAfter / v.inv : NOT_AVAILABLE }, { format: RATIO, align: "right" });
    const own = (from) => `'Per site'!$${col(0)}$${from}:$${col(L)}$${from}`;
    const total = own(back + 1 + i);
    put(list, `N${r}`, { formula: `IFERROR(IRR(${own(r)}),"${NOT_AVAILABLE}")`, result: v.irrAfter ?? NOT_AVAILABLE }, { format: PERCENT, align: "right" });
    put(list, `O${r}`, { formula: `IF('Per site'!$${col(L)}$${back + 1 + i}<0,"${NOT_REACHED}",COUNTIF(${total},"<0")-1-INDEX(${total},COUNTIF(${total},"<0"))/INDEX(${own(r)},COUNTIF(${total},"<0")+1))`, result: v.payback ?? NOT_REACHED }, { format: DECIMAL, align: "right" });
    put(list, `P${r}`, site.warnings.join("; "), { ...GREY, wrap: true });
    put(list, `Q${r}`, { text: "Open map", hyperlink: `https://www.google.com/maps?q=${site.lat.toFixed(6)},${site.lon.toFixed(6)}` }, { color: COLOR.input });
  });
  const totalRow = lastRow + 1;
  "ABCDEFGHIJKLMNO".split("").forEach((letter) => put(list, `${letter}${totalRow}`, letter === "A" ? "Total of the sites to build" : null, { bold: true, top: true }));
  const chosenSum = (f) => add(sites.map((site, i) => (site.on ? f(site, values[i]) : 0)));
  [["G", (site) => site.points, NUMBER], ["H", (_, v) => v.inv, EURO], ["I", (_, v) => v.revenue[1], EURO], ["J", (_, v) => v.npvBefore, EURO],
    ["K", (_, v) => v.npvAfter - v.npvBefore, EURO], ["L", (_, v) => v.npvAfter, EURO]].forEach(([letter, f, format]) =>
    put(list, `${letter}${totalRow}`, { formula: `SUMPRODUCT(($A$5:$A$${lastRow}=1)*${letter}$5:${letter}$${lastRow})`, result: chosenSum(f) }, { format, bold: true, top: true }));
  list.columns = [7, 5, 6, 24, 22, 24, 8, 14, 15, 16, 14, 16, 12, 11, 19, 46, 11].map((width) => ({ width }));
  list.views = [{ state: "frozen", xSplit: 4, ySplit: 4, showGridLines: false }];

  // --- Value after tax with other inputs, relative to the file as it is now. All inputs except the return act linearly --------
  const valueWith = ({ u = "1", p = "1", e = "1", r = "1", v = "1", shift = null }) => present.map((type) => {
    const g = R[type];
    const discounts = shift ? `(1+${T[type].nominal}+${shift})^-${across(5)}` : across(g.discount);
    return `SUMPRODUCT((${across(g.kwh)}*(${across(g.price)}*${p}-${across(g.energyPrice)}*${e})*${u}+${across(g.running)}*${r})*${discounts})*(1-${I.taxRate})`
      + `+'Per year'!$B$${g.invest}*${v}*(1-${I.taxRate}*SUMPRODUCT(${across(g.share)}*${discounts}))`;
  }).join("+");
  const on = sites.filter((site) => site.on);
  const with_ = (change) => add(on.map((site) => scaled(site, fin, change).npvAfter));

  // --- Combination: the result, the scenarios and all years at one glance ----------------------------------------------------
  title(summary, "Your combination of charging sites", `Created on ${new Date().toISOString().slice(0, 10)}. Yellow: choose a scenario here, switch sites on and off on the sheet Sites.`);
  if (warning) put(summary, "A3", warning, { color: "FFB45309", bold: true });
  heading(summary, 4, "Result", 5);
  put(summary, "A5", "Scenario in use");
  put(summary, "B5", "Expected", { ...INPUT, align: "right", bold: true });
  put(summary, "C5", "Click the yellow cell and choose. Expected = the page.", GREY);
  summary.getCell("B5").dataValidation = { type: "list", allowBlank: false, showErrorMessage: true, errorTitle: "Check the value", error: "Choose one of the three scenarios.", formulae: [`"${names.join(",")}"`] };
  const S = (letter) => `Sites!$${letter}$${totalRow}`;
  const CHECKS = 5; // number of rows on the sheet Checks
  const nominal = present.map((type) => T[type].nominal).join(",");
  const [YES, NO] = ["Pays off", "Does not pay off"];
  const now = "Combination!$B$12";
  [["Decision", `IF(B12>0,"${YES}","${NO}")`, all.npvAfter > 0 ? YES : NO, undefined, "Pays off = value after tax above zero."],
    ["Sites to build", `SUMPRODUCT(${ON}*1)`, chosen.length, NUMBER, ""],
    ["Charging points", S("G"), chosenSum((site) => site.points), NUMBER, ""],
    ["Investment", S("H"), all.inv, EURO, `Paid in ${BASE_YEAR}.`],
    ["Sales, first year", S("I"), chosenSum((_, v) => v.revenue[1]), EURO, `In ${BASE_YEAR + 1}, before all costs.`],
    ["Value before tax", `SUM(${across(A.valueBefore, 0)})`, all.npvBefore, EURO, "Without changes: the lifetime profits of the page added up."],
    ["Value after tax", `SUM(${across(A.valueAfter, 0)})`, all.npvAfter, EURO, "Net present value: what is left in today's money."],
    ["Value after tax per € invested", "IF(B9>0,B12/B9,0)", all.inv > 0 ? all.npvAfter / all.inv : 0, RATIO, "Useful to compare combinations of different size."],
    ["Return per year after tax", `IFERROR(IRR(${across(A.flowAfter, 0)}),"${NOT_AVAILABLE}")`, all.irrAfter ?? NOT_AVAILABLE, PERCENT, "Internal rate of return. Compare it with the next line."],
    ["Return you ask for", `MAX(${nominal})`, Math.max(...values.map((v) => v.rate)), PERCENT, "Discount rate including inflation."],
    ["Paid back after (years)", `IF(COUNT(${across(A.paid)})=0,"${NOT_REACHED}",MIN(${across(A.paid)}))`, all.payback ?? NOT_REACHED, DECIMAL, "After tax."],
    ["Checks of the file", `IF(SUM(Checks!$C$5:$C$${4 + CHECKS})=${CHECKS},"all fine","look at the sheet Checks")`, "all fine", undefined, "The file tests itself."],
  ].forEach(([label, formula, result, format, note], i) => {
    const strong = label === "Value after tax" || label === "Decision";
    put(summary, `A${6 + i}`, label, { bold: strong });
    put(summary, `B${6 + i}`, { formula, result }, { format, bold: strong, align: "right" });
    put(summary, `C${6 + i}`, note, GREY);
  });
  heading(summary, 19, "Scenarios side by side", 5);
  names.forEach((name, c) => put(summary, `${"BCD"[c]}19`, name, { bold: true, color: COLOR.white, fill: COLOR.head, align: "right" }));
  ["Investment", "Sales, first year", "Value after tax", "Decision"].forEach((label, i) => put(summary, `A${20 + i}`, label, { bold: i === 2 }));
  names.forEach((name, c) => {
    const letter = "BCD"[c];
    const f = SCENARIOS[name];
    const rel = (key) => `(${factor[key](c)}/${F[key]})`;
    const value = with_(f);
    const cells = on.map((site) => scaled(site, fin, f));
    put(summary, `${letter}20`, { formula: `${S("H")}*${rel("invest")}`, result: add(cells.map((v) => v.inv)) }, { format: EURO });
    put(summary, `${letter}21`, { formula: `${S("I")}*${rel("usage")}*${rel("price")}`, result: add(cells.map((v) => v.revenue[1])) }, { format: EURO });
    put(summary, `${letter}22`, { formula: valueWith({ u: rel("usage"), p: rel("price"), e: rel("energy"), v: rel("invest") }), result: value }, { format: EURO, bold: true });
    put(summary, `${letter}23`, { formula: `IF(${letter}22>0,"${YES}","${NO}")`, result: value > 0 ? YES : NO }, { align: "right" });
  });
  put(summary, "A24", "The scenarios are our own assumptions (sheet Inputs), not a forecast.", GREY);
  const top = 26;
  heading(summary, top, "Year", 5);
  ["Revenue", "Costs", "After tax", "Money back so far"].forEach((text, c) => put(summary, `${"BCDE"[c]}${top}`, text, { bold: true, color: COLOR.white, fill: COLOR.head, align: "right" }));
  for (let t = 0; t <= L; t++) {
    const r = top + 1 + t;
    const cell = (key) => `'Per year'!${col(t)}${A[key]}`;
    put(summary, `A${r}`, t ? String(BASE_YEAR + t) : `${BASE_YEAR} (build)`);
    if (t) put(summary, `B${r}`, { formula: cell("revenue"), result: total("revenue")(t) }, { format: EURO });
    put(summary, `C${r}`, { formula: cell(t ? "costs" : "invest"), result: t ? costs(t) : total("invest")(0) }, { format: EURO });
    put(summary, `D${r}`, { formula: cell("flowAfter"), result: total("flowAfter")(t) }, { format: EURO });
    put(summary, `E${r}`, { formula: cell("cumulative"), result: all.cumulative[t] ?? all.cumulative.at(-1) }, { format: EURO });
  }
  summary.columns = [{ width: 38 }, { width: 20 }, { width: 20 }, { width: 20 }, { width: 24 }];

  // --- Sensitivity ---------------------------------------------------------------------------------------------------------
  title(sensitivity, "What if things go worse?", "Value after tax of the sites to build, starting from the scenario in use. Red numbers in brackets are losses.");
  heading(sensitivity, 4, "What matters most", 6);
  put(sensitivity, "A5", "One input gets worse by");
  put(sensitivity, "B5", WORSE, { ...INPUT, format: "0%" });
  sensitivity.getCell("B5").dataValidation = { type: "decimal", operator: "between", showErrorMessage: true, errorTitle: "Check the value", error: "Enter a percentage between 1% and 100%.", formulae: [0.01, 1] };
  ["Input", "Value after tax", "Change", "No profit left if it is worse by"].forEach((text, c) => put(sensitivity, `${"ABCD"[c]}6`, text, { bold: true, align: c ? "right" : "left" }));
  [["Usage is lower", "usage", "u", -1], ["Charging price is lower", "price", "p", -1], ["Energy cost is higher", "energy", "e", 1], ["Running cost is higher", "running", "r", 1],
    ["Investment is higher", "invest", "v", 1]].forEach(([label, key, short, sign], i) => {
    const r = 7 + i;
    const value = with_({ [key]: 1 + sign * WORSE });
    const change = value - all.npvAfter;
    put(sensitivity, `A${r}`, label);
    put(sensitivity, `B${r}`, { formula: valueWith({ [short]: `(1${sign < 0 ? "-" : "+"}$B$5)` }), result: value }, { format: EURO });
    put(sensitivity, `C${r}`, { formula: `B${r}-${now}`, result: change }, { format: EURO });
    put(sensitivity, `D${r}`, { formula: `IF(${now}<=0,"already a loss",IF(C${r}<0,-$B$5*${now}/C${r},"${NOT_AVAILABLE}"))`, result: all.npvAfter <= 0 ? "already a loss" : change < 0 ? (-WORSE * all.npvAfter) / change : NOT_AVAILABLE }, { format: "0%", align: "right" });
  });
  put(sensitivity, "A12", "A small percentage in the last column means: this input is dangerous. More than 100% for usage or price cannot happen.", GREY);
  const table = (row, name, note, columns, rows, format, formula, compute) => {
    heading(sensitivity, row, name, 6);
    put(sensitivity, `A${row + 1}`, note, GREY);
    columns.forEach((a, c) => put(sensitivity, `${"BCDEF"[c]}${row + 2}`, a, { bold: true, format: format[0], color: COLOR.input }));
    rows.forEach((d, i) => {
      const r = row + 3 + i;
      put(sensitivity, `A${r}`, d, { bold: true, format: format[1], align: "left", color: COLOR.input });
      columns.forEach((a, c) => {
        const base = a === format[2] && d === format[3];
        put(sensitivity, `${"BCDEF"[c]}${r}`, { formula: formula(`${"BCDEF"[c]}$${row + 2}`, `$A${r}`), result: compute(a, d) }, { format: EURO, bold: base, fill: base ? "FFE0EBFF" : undefined });
      });
    });
  };
  table(14, "Usage and the return you ask for", "Across: usage compared with now. Down: percentage points more or less return per year.", [0.6, 0.8, 1, 1.2, 1.4], [-0.02, 0, 0.02, 0.04, 0.06],
    ["0%", '+0.0%;-0.0%;"no change"', 1, 0], (a, d) => valueWith({ u: a, shift: d }), (a, d) => with_({ usage: a, shift: d }));
  table(24, "Charging price and energy cost", "Across: charging price compared with now. Down: energy cost compared with now.", [0.8, 0.9, 1, 1.1, 1.2], [0.8, 1, 1.2, 1.4, 1.6],
    ["0%", "0%", 1, 1], (a, d) => valueWith({ p: a, e: d }), (a, d) => with_({ price: a, energy: d }));
  sensitivity.columns = [{ width: 34 }, { width: 17 }, { width: 17 }, { width: 28 }, { width: 17 }, { width: 17 }];

  // --- Checks: 1 = fine, 0 = something is wrong -------------------------------------------------------------------------------
  title(checks, "Checks", "The file tests itself. 1 = fine, 0 = please look at it.");
  heading(checks, 4, "Check", 3);
  put(checks, "C4", "Result", { bold: true, color: COLOR.white, fill: COLOR.head, align: "right" });
  const siteFlows = `'Per site'!$${col(0)}$5:$${col(L)}$${lastRow}`;
  [["The sum of the years equals the sum of the sites", `IF(ABS(${now}-${S("L")})<1,1,0)`],
    ["The cash flows of the sites add up to the total", `IF(ABS(SUMPRODUCT(${ON}*${siteFlows})-SUM(${across(A.flowAfter, 0)}))<1,1,0)`],
    ["The scenario in use has the same value in the comparison", `IF(ABS(${now}-INDEX(Combination!$B$22:$D$22,MATCH(Combination!$B$5,Combination!$B$19:$D$19,0)))<1,1,0)`],
    ["The column \"Build?\" has only 1 or 0", `IF(COUNTIF(${column("A")},1)+COUNTIF(${column("A")},0)=${sites.length},1,0)`],
    ["No charging point is used more than 24 hours a day", `IF(SUMPRODUCT(--(Usage!$${col(1)}$5:$${col(L)}$${lastRow}*${I.usage}*${F.usage}>24*${column("G")}))=0,1,0)`,
      sites.every((site) => Math.max(...site.served) * fin.usage <= 24 * site.points) ? 1 : 0],
  ].forEach(([label, formula, result = 1], i) => {
    put(checks, `A${5 + i}`, label);
    put(checks, `C${5 + i}`, { formula, result }, { format: "0", bold: true });
  });
  if (checks.getCell("C9").value.result === 0) summary.getCell("B17").value = { ...summary.getCell("B17").value, result: "look at the sheet Checks" };
  checks.columns = [{ width: 60 }, { width: 3 }, { width: 10 }];

  title(info, "Notes", "Read this before using the numbers.");
  [...notes,
    "Each site is calculated as if it stood alone. Sites of the same type close to each other share cars, so their total is too high.",
    "Costs, prices, tax and depreciation work as in the valuation of a single site (button \"Excel\" at a site, sheet Notes).",
    "The scenarios (sheet Inputs) are our own assumptions for a quick test, not a forecast. The scenario Expected gives the numbers of the page.",
    "Not included: loans, subsidies, rent for the land, replacement of broken parts and dismantling.",
    "If two types have different lifetimes, the shorter one simply ends; it is not built again.",
    "The usage data cover only part of the charging stations and favour large networks. The usage of a single site is uncertain.",
    "Parking permission, grid connection and land ownership are not checked. Estimates for comparing sites, not financial advice.",
  ].forEach((text, i) => put(info, `A${4 + i}`, text, { wrap: true }));
  info.columns = [{ width: 110 }];
  return book;
}

export async function downloadCombination(sites, fin, notes, warning) {
  const book = combinationWorkbook(await loadExcelJS(), sites, fin, notes, warning);
  const data = await book.xlsx.writeBuffer();
  const url = URL.createObjectURL(new Blob([data], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `my_charging_sites_${new Date().toLocaleDateString("sv-SE")}.xlsx`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
  return link.download;
}
