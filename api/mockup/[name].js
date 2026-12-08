// Site Recommender mock-up data from the project database (Neon Postgres, set up through Vercel).
//
// GET /api/mockup/<name>          the same JSON as data/processed/mockup/<name>.json, so mockup/mockup.js can use either
// GET /api/mockup/<name>?part=N   tables with many rows come in parts (see PAGE_ROWS); the answer says how many: "parts"
// GET /api/mockup/state-bw        Baden-Württemberg outline (from laender), for the grey mask around the state
// GET /api/mockup/kreise-bw       Kreis boundaries (from kreise_bw)
//
// The connection string comes from the environment (Vercel project setting DATABASE_URL, or .env.local for
// `vercel dev`). It is only used here on the server and never sent to the browser. Tables: docs/database.md.
import { neon } from "@neondatabase/serverless";

// Tables loaded by src/load_database.py from data/processed/mockup/*.json
const ROW_TABLES = {
  candidates: "mockup_candidates",
  cells: "mockup_cells",
  stations: "mockup_stations",
  overused: "mockup_overused",
  places: "mockup_places",
};
const SETTINGS = new Set(["defaults", "scenarios", "sizing"]); // one JSON document each in mockup_settings
const BOUNDARIES = {
  "state-bw": { table: "laender", where: "WHERE ags = '08'", properties: { AGS: "ags", GEN: "gen" } },
  "kreise-bw": { table: "kreise_bw", where: "", properties: { AGS: "ags", GEN: "gen", BEZ: "bez" } },
};

// Vercel answers can be at most 4.5 MB. 40,000 candidate rows are about 3 MB of JSON.
const PAGE_ROWS = 40000;
// The data changes only when someone reloads the database, so Vercel's network may keep an answer for an hour
// (and serve the old one for up to a day while it fetches a fresh one). Browsers always ask again.
const CACHE = "public, max-age=0, s-maxage=3600, stale-while-revalidate=86400";

class RequestError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

const quote = (identifier) => `"${identifier.replaceAll('"', '""')}"`;

async function tableInfo(sql, table) {
  const [info] = await sql.query("SELECT column_list, metadata, row_count FROM _dataset_info WHERE table_name = $1", [table]);
  if (!info) throw new Error(`Table ${table} is not in _dataset_info; load it with src/load_database.py`);
  return info;
}

// Rows in file order (row_id), with the column names of the file
async function rowsPart(sql, name, part) {
  const table = ROW_TABLES[name];
  const info = await tableInfo(sql, table);
  const parts = Math.max(1, Math.ceil(info.row_count / PAGE_ROWS));
  if (part >= parts) throw new RequestError(400, `${name} has ${parts} part(s): use part=0 to part=${parts - 1}`);
  const columns = info.column_list.map((column) => quote(column.column)).join(", ");
  const rows = await sql.query(
    `SELECT ${columns} FROM ${quote(table)} WHERE row_id > $1 AND row_id <= $2 ORDER BY row_id`,
    [part * PAGE_ROWS, (part + 1) * PAGE_ROWS],
    { arrayMode: true },
  );
  const answer = { ...info.metadata, columns: info.column_list.map((column) => column.source_name), rows, part, parts };
  if (name === "candidates") {
    // kreis in each row is the position in this list
    const kreise = await sql.query("SELECT ags, name, type FROM mockup_kreise ORDER BY kreis");
    answer.kreise = kreise;
  }
  return answer;
}

async function settings(sql, name) {
  const [row] = await sql.query("SELECT content FROM mockup_settings WHERE name = $1", [name]);
  if (!row) throw new Error(`mockup_settings has no row "${name}"; load it with src/load_database.py`);
  return row.content;
}

async function boundaries(sql, name) {
  const { table, where, properties } = BOUNDARIES[name];
  const rows = await sql.query(`SELECT ${Object.values(properties).map(quote).join(", ")}, geometry FROM ${quote(table)} ${where} ORDER BY row_id`);
  return {
    type: "FeatureCollection",
    features: rows.map((row) => ({
      type: "Feature",
      properties: Object.fromEntries(Object.entries(properties).map(([key, column]) => [key, row[column]])),
      geometry: row.geometry,
    })),
  };
}

function partNumber(value) {
  if (value === undefined || value === "") return 0;
  if (!/^\d{1,4}$/.test(String(value))) throw new RequestError(400, "part must be a whole number (0, 1, 2, …)");
  return Number(value);
}

export default async function handler(req, res) {
  const name = String(req.query.name || "");
  try {
    if (req.method !== "GET" && req.method !== "HEAD") throw new RequestError(405, "Only GET is supported");
    const known = name in ROW_TABLES || SETTINGS.has(name) || name in BOUNDARIES;
    if (!known) {
      const names = [...Object.keys(ROW_TABLES), ...SETTINGS, ...Object.keys(BOUNDARIES)].join(", ");
      throw new RequestError(404, `Unknown data set "${name}". Known: ${names}`);
    }
    const url = process.env.DATABASE_URL || process.env.POSTGRES_URL;
    if (!url) throw new Error("DATABASE_URL is not set (Vercel project settings, or .env.local for vercel dev)");
    const sql = neon(url);
    let body;
    if (name in ROW_TABLES) body = await rowsPart(sql, name, partNumber(req.query.part));
    else if (SETTINGS.has(name)) body = await settings(sql, name);
    else body = await boundaries(sql, name);
    res.setHeader("Cache-Control", CACHE);
    res.status(200).json(body);
  } catch (error) {
    const status = error.status || 500;
    // Details go to the Vercel log only; the browser gets a short message without connection details
    if (status === 500) console.error(`/api/mockup/${name}`, error);
    res.setHeader("Cache-Control", "no-store");
    res.status(status).json({ error: status === 500 ? "The database could not be read. Details are in the Vercel log." : error.message });
  }
}
