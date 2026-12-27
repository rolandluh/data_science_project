// Export of the recommended sites: the same rows as CSV or as a formatted Excel workbook (sheets "Summary" and "Sites").
import { loadExcelJS } from "./dcf.js";

// [key, header, Excel number format, column width]; the keys are those of exportSites() in app.js
export const COLUMNS = [
  ["type", "Type", null, 7],
  ["rank", "Priority", "0", 9],
  ["town", "Town", null, 22],
  ["kreis", "Landkreis", null, 22],
  ["parking", "Parking type", null, 22],
  ["points", "Charging points", "0", 10],
  ["power", "Power per point (kW)", "0", 11],
  ["investment", "Investment (€)", "#,##0", 14],
  ["npv", "Lifetime profit, today's money, before tax (€)", "#,##0", 18],
  ["ratio", "Profit per € invested", "0.00", 11],
  ["payback", "Payback (years)", "0.0", 10],
  ["sales", "Sales, first year (€)", "#,##0", 13],
  ["energyCost", "Energy cost, first year (€)", "#,##0", 13],
  ["running", "Running cost per year (€)", "#,##0", 13],
  ["kwh", "Energy per day, first year (kWh)", "#,##0", 13],
  ["hours", "Hours used per point per day, first year", "0.0", 13],
  ["turnAway", "Demand turned away", "0%", 10],
  ["expansion", "Add 2 points in year", "0", 11],
  ["gridPoints", "Size grid connection for (points)", "0", 13],
  ["station", "Nearest existing station (km)", "0.00", 13],
  ["residents", "Residents within 1 km", "#,##0", 11],
  ["destinations", "Destinations within 500 m", "#,##0", 12],
  ["confidence", "Confidence", null, 11],
  ["notes", "Check before building", null, 45],
  ["lat", "Latitude", "0.000000", 12],
  ["lon", "Longitude", "0.000000", 12],
  ["map", "Map", null, 14],
];

// Semicolon and decimal comma, as Excel expects with German settings
function csvText(rows) {
  const cell = (value) => {
    let text = value === null ? "" : typeof value === "number" ? String(Math.round(value * 1e6) / 1e6).replace(".", ",") : String(value);
    if (typeof value === "string" && /^[=+\-@]/.test(text)) text = `'${text}`; // never run as a formula
    return /[;"\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  return [COLUMNS.map(([, header]) => cell(header)), ...rows.map((row) => COLUMNS.map(([key]) => cell(row[key])))]
    .map((line) => line.join(";")).join("\r\n");
}

const HEAD = { font: { name: "Arial", size: 10, bold: true, color: { argb: "FFFFFFFF" } }, fill: { type: "pattern", pattern: "solid", fgColor: { argb: "FF1E3A8A" } } };

function headerRow(row) {
  row.eachCell((cell) => Object.assign(cell, HEAD, { alignment: { vertical: "middle", wrapText: true } }));
}

// summary: { facts: [[label, value]], totals: [{ type, sites, points, budget, used, npv }], notes: [text] }
function workbook(ExcelJS, rows, summary) {
  const book = new ExcelJS.Workbook();
  const font = { name: "Arial", size: 10 };

  const top = book.addWorksheet("Summary", { views: [{ showGridLines: false }], pageSetup: { paperSize: 9, fitToPage: true, fitToHeight: 0 } });
  top.columns = [{ width: 24 }, { width: 10 }, { width: 16 }, { width: 18 }, { width: 18 }, { width: 24 }];
  top.addRow(["Proposed EV charging sites"]).font = { ...font, size: 16, bold: true };
  top.addRow([]);
  summary.facts.forEach(([label, value]) => {
    const row = top.addRow([label, value]);
    row.font = font;
    row.getCell(1).font = { ...font, bold: true };
    row.getCell(2).alignment = { horizontal: "left" };
  });
  top.addRow([]);
  headerRow(top.addRow(["Charger type", "Sites", "Charging points", "Budget (€)", "Investment (€)", "Lifetime profit (€)"]));
  summary.totals.forEach((t) => {
    const row = top.addRow([t.type, t.sites, t.points, t.budget, t.used, t.npv]);
    row.font = font;
    [4, 5, 6].forEach((c) => { row.getCell(c).numFmt = "#,##0"; });
  });
  top.addRow([]);
  summary.notes.forEach((text) => {
    const row = top.addRow([text]);
    top.mergeCells(row.number, 1, row.number, 6);
    row.getCell(1).font = { ...font, color: { argb: "FF64748B" } };
    row.getCell(1).alignment = { wrapText: true, vertical: "top" };
    row.height = 28;
  });

  const sheet = book.addWorksheet("Sites", {
    views: [{ state: "frozen", xSplit: 3, ySplit: 1 }],
    pageSetup: { paperSize: 9, orientation: "landscape", fitToPage: true, fitToHeight: 0, printTitlesRow: "1:1" },
  });
  sheet.columns = COLUMNS.map(([key, header, numFmt, width]) => ({ key, header, width, style: { font, alignment: { vertical: "top" }, ...(numFmt && { numFmt }) } }));
  headerRow(sheet.getRow(1));
  sheet.getRow(1).height = 42;
  rows.forEach((data) => {
    const row = sheet.addRow({ ...data, map: { text: "Open map", hyperlink: data.map } });
    row.getCell("map").font = { ...font, color: { argb: "FF2563EB" }, underline: true };
    row.getCell("notes").alignment = { vertical: "top", wrapText: true };
  });
  sheet.autoFilter = { from: { row: 1, column: 1 }, to: { row: rows.length + 1, column: COLUMNS.length } };
  return book;
}

function save(data, mime, name) {
  const url = URL.createObjectURL(new Blob([data], { type: mime }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

// format: "csv" | "xlsx". Returns the file name.
export async function downloadSites(format, rows, summary) {
  const name = `charging_sites_${new Date().toLocaleDateString("sv-SE")}.${format}`;
  if (format === "csv") {
    save(`﻿${csvText(rows)}`, "text/csv;charset=utf-8", name); // the byte order mark keeps umlauts right in Excel
  } else {
    const book = workbook(await loadExcelJS(), rows, summary);
    save(await book.xlsx.writeBuffer(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", name);
  }
  return name;
}
