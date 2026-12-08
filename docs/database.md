# Project database and hosting

All processed data is also in one Postgres database, so the team and the hosted mock-up can read it without passing
files around. The mock-up on Vercel reads its data from this database; locally everything still works with the files in
`data/processed`.

- **Database:** Postgres, run by Neon on its free plan, created through Vercel (team `arun-pakhrin`, project
  `ev-charging-database`, database `neondb`, region AWS US East `us-east-1`).
- **Contents:** 45 tables, 1,731,227 rows: every file in `data/processed` plus the operators workbook
  `EV_Charging_Operators_Baden_Wuerttemberg.xlsx`. The table `_dataset_info` has one row per table with its source file,
  row count, columns (with their names in the source), the metadata stored in the source file and where it is used.
- **Look at the tables:** Vercel → project `ev-charging-database` → Storage → the Neon database → Open in Neon → Tables.
- **Load or update:** `src/load_database.py` (see [Load or update the data](#load-or-update-the-data)).
- **Read from the mock-up:** `api/mockup/[name].js` (see [How the mock-up reads the database](#how-the-mock-up-reads-the-database)).

## How the mock-up reads the database

A web page cannot talk to the database directly: anything in the page's JavaScript can be read by every visitor, and
that would include the database password. So a small server program sits in between. It runs on Vercel, holds the
password, and sends the page only the data:

```
browser (mockup/mockup.js) ──► /api/mockup/<name>  (api/mockup/[name].js on Vercel) ──► Neon database
                           ◄── the same JSON as data/processed/mockup/<name>.json
```

- `GET /api/mockup/<name>` returns exactly the JSON of `data/processed/mockup/<name>.json` for `candidates`, `cells`,
  `stations`, `overused`, `places`, `defaults`, `scenarios` and `sizing`. `state-bw` (Baden-Württemberg outline from
  `laender`) and `kreise-bw` (from `kreise_bw`) return GeoJSON for the map outlines.
- **Parts:** a Vercel answer can be at most 4.5 MB, and `candidates.json` is 8.5 MB. Tables with more than 40,000 rows
  therefore come in parts: the first answer says how many (`"parts": 3`), the page asks for `?part=1`, `?part=2` and
  joins the rows. Every answer stays near 3 MB or less.
- **Which source the page uses:** on start, `mockup.js` asks `/api/mockup/defaults`. "Not found" means there is no
  API (local `python src/serve.py`, GitHub Pages), so it reads the files as before. Any other answer means the API is
  there, and the page reads everything from the database and shows database errors instead of hiding them.
- **Caching:** Vercel keeps each answer for an hour (and serves the old one for up to a day while it fetches a new
  one), so most visits do not wake the database. After loading new data, deploy again or wait an hour.
- **Checked:** every answer was compared value by value with the files in `data/processed/mockup/` and the two
  boundary files (8 data sets and 2 outlines: all identical), and the page's own loading code rebuilds identical data
  from the parts.

## The connection string (password)

The connection string contains the database password. It is kept in exactly two places:

- **Vercel**, as the project setting `DATABASE_URL` (added automatically when the database was created). The API reads
  it there.
- **`.env.local`** in the project folder on your computer, written by the Vercel command-line tool. It is git-ignored
  (`.env*` in `.gitignore`), and so is the Vercel link folder `.vercel/`.

Never put it into code, a commit, a document or a chat. Before every push, check that no secret is staged:

```bash
git status --short                                   # .env.local and .vercel/ must not be listed
git diff --cached | grep -iE "postgres(ql)?://|npg_" # must print nothing
```

If it ever ends up in git or in public, reset the database password in the Neon console (Vercel → Storage → Open in
Neon), check that Vercel's `DATABASE_URL` setting shows the new one, and have everyone pull `.env.local` again.
Deleting the commit is not enough: the old password stays in the git history.

## Set up on your computer

You need Node.js (for the Vercel command-line tool) and, to load data, Python with [uv](https://docs.astral.sh/uv/).
Access to the Vercel team `arun-pakhrin` is needed to download the connection string; ask Arun.

```bash
npx vercel login
npx vercel link --project ev-charging-database      # creates .vercel/ (git-ignored)
npx vercel env pull --environment=development       # writes .env.local (git-ignored)
```

Vercel stores the Production and Preview values as "sensitive", so only the Development values can be downloaded;
they point to the same database.

From Python: `psycopg.connect(url)`, or `pandas.read_sql(query, connection)`.

## Load or update the data

`src/load_database.py` copies the files from `data/processed` into the database. Each table is dropped and loaded again
in one transaction, and the row count is checked afterwards, so running it again is safe.

```bash
uv run src/load_database.py                         # everything (a few minutes)
uv run src/load_database.py --dry-run               # only read and check the files, no database needed
uv run src/load_database.py --only ladesaeulen      # single tables
# after `python src/mockup_data.py`, load the mock-up tables:
uv run src/load_database.py --only mockup_candidates mockup_kreise mockup_cells mockup_overused mockup_places mockup_stations mockup_settings
```

Without uv: `pip install "psycopg[binary]" pyarrow openpyxl`, then `python src/load_database.py`. The operators
workbook is read from `data/EV_Charging_Operators_Baden_Wuerttemberg.xlsx` (or `--operators-xlsx <path>`); without it,
its tables are skipped. The mock-up checks `meta.version` against `DATA_VERSION` in the database too, so load the
mock-up tables again whenever `src/mockup_data.py` changes its version.

## Put the mock-up online (Vercel)

The website and the API are hosted on Vercel's free Hobby plan (for personal, non-commercial projects). Only what the
mock-up needs is uploaded (`.vercelignore`): `api/`, `mockup/`, the shared scripts and styles in `app/`, `package.json`
and `vercel.json`. No data files are uploaded; the data comes from the database. `vercel.json` sends the main address
to `/mockup/`.

```bash
npm install                    # the database driver @neondatabase/serverless
npx vercel deploy              # test version with its own link (preview)
npx vercel deploy --prod       # the public version
```

Notes:

- `npx vercel dev` (local Vercel test server) needs permission to create links on Windows (Developer Mode); without it
  it fails with `EPERM ... symlink`. Locally, use `python src/serve.py` (files), or test on a preview deployment.
- The functions run in Vercel's default region (Washington, `iad1`), next to the database in `us-east-1`.
- The data map (`app/index.html`) is not on Vercel yet: it still needs the files in `data/processed`.

## What is in the database

| Topic | Tables |
|---|---|
| Charging stations | `ladesaeulen` (Bundesnetzagentur register), `historie_bw` (MobiData BW snapshot) |
| Occupancy | `auslastung_taeglich_bw` (866,235 station-days), `auslastung_stationen_bw`, `auslastung_bw_readme`, `auslastung_bw_daily`, `auslastung_bw_weekly`, `auslastung_bw_weekday_profile`, `auslastung_bw_stations`, `auslastung_bw_stations_by_week` |
| Population, income, electric vehicles, demand | `bevoelkerung_500m`, `bevoelkerung_1km`, `einkommen_500m_bw`, `ev_bevoelkerung_500m_bw`, `nachfrage_luecke_500m_bw`, `ev_anteil_5km_bw`, `gemeinden_ev` |
| Boundaries | `kreise_bw`, `laender` |
| Parking, roads, places, grid, traffic | `parkplaetze_bw`, `parkplaetze_osm_bw`, `parkplaetze_kombiniert_bw`, `strassen_osm_bw`, `strassenpunkte_osm_bw`, `poi_osm_bw`, `umspannwerke_osm_bw`, `verkehr_svz_bw` |
| Results | `recommendations_bw` |
| Operator dashboard | `operator_dashboard_operators`, `operator_dashboard_contacts`, `operator_dashboard_stations` |
| Site Recommender mock-up | `mockup_candidates`, `mockup_kreise`, `mockup_cells`, `mockup_overused`, `mockup_places`, `mockup_stations`, `mockup_settings` |
| Operators workbook | `ev_operators_companies`, `ev_operators_tuebingen`, `ev_operators_bw_stations`, `ev_operators_contacts`, `ev_operators_method`, `ev_operators_second_source_checks`, `ev_operators_outreach_guide` |

Which part of the project uses each table is in the `used_by` column of `_dataset_info`.

`parkplaetze_bw` was loaded from an older file with 5,882 off-street sites; the newer version has 28,475 (off-street
and street). All 28,475 MobiData sites are in `parkplaetze_kombiniert_bw`. When the newer file is available, run
`uv run src/load_database.py --only parkplaetze_bw`.

### How the tables are built

- `row_id` is the primary key: the row's position in the source file (1 = first).
- Point layers have `lat` and `lon` columns. Polygons and lines keep their GeoJSON geometry in a `geometry` (jsonb)
  column.
- Column names are lower-case snake_case without umlauts, for example `Nennleistung Ladeeinrichtung [kW]` →
  `nennleistung_ladeeinrichtung_kw`. The original name is the column's comment and is listed in
  `_dataset_info.column_list`.
- Types follow the source: text stays text (AGS codes keep their leading 0, German dates like `11.01.2020` stay as
  written), and numbers saved as whole floats (`12.0`) become integers.
- `historie_bw.id` is a number but `auslastung_taeglich_bw.id` is text, so join them with
  `historie_bw.id::text = auslastung_taeglich_bw.id`.
- `mockup_candidates.kreis` refers to `mockup_kreise.kreis`. In the mock-up tables `occ` is synthetic (see their
  metadata in `_dataset_info`).

### What is not in the database, and why

- **The MobiData BW history** (~44 GB of weekly Parquet files in `data/processed/historie_parquet/`, ~33 GB of raw
  gzip CSVs in `data/raw/historie/`). It is far larger than the free plan (1 GB), and neither the web map nor the
  mock-up reads it. Its results are in the database: `auslastung_taeglich_bw`, `auslastung_stationen_bw`, the
  `auslastung_bw_*` report tables and `historie_bw`. The public weekly archive can be downloaded again with
  `download_historic_weeks()` in `src/extract.py`.
- **The raw downloads in `data/raw/`.** They are the pipeline's inputs; the database holds the processed results.

## Free plan limits

- Neon: 1 GB of storage (312 MB used on 8 Dec 2026) and 100 compute hours a month. The database sleeps after 5 minutes
  without queries; the first query after a pause takes about a second.
- Vercel Hobby: personal, non-commercial use; at most 4.5 MB per function answer (hence the parts).
