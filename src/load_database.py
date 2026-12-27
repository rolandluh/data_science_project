#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["psycopg[binary]>=3.2", "pyarrow>=15", "openpyxl>=3.1"]
# ///
"""Copy the EV charging project's data files into a Postgres database.

Made for the free Neon Postgres database that Vercel creates (Vercel > Storage),
but it works with any Postgres database. Each data file becomes a table, and
some files become several:

* every table gets a ``row_id`` primary key that keeps the row order of its file;
* point layers get ``lat`` and ``lon`` columns; other shapes keep their GeoJSON
  geometry in a ``geometry`` (jsonb) column;
* column names become lower-case snake_case without umlauts, for example
  ``Nennleistung Ladeeinrichtung [kW]`` -> ``nennleistung_ladeeinrichtung_kw``;
  the original name is kept as the column's comment;
* the table ``_dataset_info`` lists every table with its source file, row count,
  original column names and the file's metadata.

Running it again is safe: each table is dropped and loaded again from its file.
Files without a hand-written description below (the page files in app/, the model tables in model/, new layers)
become tables too: Parquet and GeoJSON as they are, JSON with "columns" and "rows" as a table, any other JSON as a
one-row table holding the whole document. Model binaries (.joblib) and the weekly history are not copied.

--replace-all is what the scheduled server refresh (src/refresh.py) uses: every table is first loaded into a
separate schema (ev_staging); only when all of them loaded and their row counts match are the old tables dropped and
the new ones moved into place, in one transaction. Readers see either the complete old data or the complete new
data, never a mix, and a failed load leaves the old data untouched. Tables this script did not create are kept.

--website does the same for the tables that change with every refresh (WEBSITE_TABLES and the page files app_*) and
leaves every other table alone. The monthly refresh uses it: it needs far less space than --replace-all (free Neon
plan: 1 GB) and keeps tables whose files are not part of a release (operators, mock-up).

Run it from the project folder with uv, which installs the three packages it needs:

    uv run src/load_database.py                 # load everything
    uv run src/load_database.py --dry-run       # only read and check the files
    uv run src/load_database.py --only ladesaeulen kreise_bw
    uv run src/load_database.py --replace-all --release 2026-12-14_0300   # atomic swap (server refresh)

Deployment and the scheduled refresh: docs/deployment.md.

The connection string is read from DATABASE_URL_UNPOOLED (or
POSTGRES_URL_NON_POOLING, DATABASE_URL, POSTGRES_URL), taken from the
environment or from .env.local, the file `vercel env pull` writes.
"""
from __future__ import annotations

import argparse
import contextlib
import functools
import json
import math
import os
import re
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time as dtime
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

ROOT = Path(__file__).resolve().parent.parent  # project folder
DEFAULT_PROCESSED = ROOT / "data" / "processed"
DEFAULT_OPERATORS_XLSX = ROOT / "data" / "EV_Charging_Operators_Baden_Wuerttemberg.xlsx"  # not in git, like data/
ENV_FILES = (ROOT / ".env.local", ROOT / ".env")  # git-ignored
URL_VARIABLES = ("DATABASE_URL_UNPOOLED", "POSTGRES_URL_NON_POOLING", "DATABASE_URL", "POSTGRES_URL")
INFO_TABLE = "_dataset_info"
INT4_MIN, INT4_MAX = -(2**31), 2**31 - 1
INT8_MIN, INT8_MAX = -(2**63), 2**63 - 1
WHOLE_NUMBER_TYPES = ("integer", "bigint", "numeric")


# --------------------------------------------------------------------------- tables


@dataclass
class Table:
    """One database table: its columns, their Postgres types and its rows."""

    name: str
    source: str  # where the data comes from, relative to the project folder
    description: str
    columns: list[str]  # column names as they appear in the source
    types: list[str]  # Postgres type of each column
    rows: Callable[[], Iterable[Sequence[Any]]]
    row_count: int
    metadata: dict = field(default_factory=dict)
    indexes: list[tuple[str, ...]] = field(default_factory=list)  # source column names
    db_columns: list[str] = field(init=False)

    def __post_init__(self) -> None:
        self.db_columns = unique([column_name(c) for c in self.columns])


GERMAN = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"})


def column_name(original: Any) -> str:
    """Return a lower-case ASCII snake_case column name of at most 63 characters."""
    text = str(original).strip().translate(GERMAN)
    if re.fullmatch(r"[a-z][A-Za-z0-9]*", text):  # camelCase key such as houseNumber
        text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", text)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^0-9A-Za-z]+", "_", text).strip("_").lower() or "column"
    if re.fullmatch(r"\d{4}_w\d{2}", text):  # ISO week such as 2026-W05
        text = "week_" + text
    elif text[0].isdigit():
        text = "c_" + text
    return text[:63]


def unique(names: list[str]) -> list[str]:
    """Make the names unique, and keep row_id free, by adding _2, _3, ..."""
    seen = {"row_id"}
    result = []
    for name in names:
        candidate, number = name, 2
        while candidate in seen:
            suffix = f"_{number}"
            candidate = name[: 63 - len(suffix)] + suffix
            number += 1
        seen.add(candidate)
        result.append(candidate)
    return result


def infer_type(values: Iterable[Any]) -> str:
    """Pick the Postgres type that holds every value of a column without loss.

    Numbers that are all whole (counts saved as 12.0, for example) get an integer type.
    """
    kinds: set[str] = set()
    low = high = 0
    whole = True
    midnight_only, with_timezone = True, False
    for value in values:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            continue
        if isinstance(value, bool):
            kinds.add("bool")
        elif isinstance(value, int):
            kinds.add("int")
            low, high = min(low, value), max(high, value)
        elif isinstance(value, float):
            kinds.add("float")
            if whole and value.is_integer():
                low, high = min(low, int(value)), max(high, int(value))
            else:
                whole = False
        elif isinstance(value, str):
            kinds.add("str")
        elif isinstance(value, datetime):
            kinds.add("datetime")
            midnight_only = midnight_only and value.time() == dtime(0)
            with_timezone = with_timezone or value.tzinfo is not None
        elif isinstance(value, date):
            kinds.add("date")
        elif isinstance(value, dtime):
            kinds.add("time")
        elif isinstance(value, (dict, list)):
            kinds.add("json")
        else:
            kinds.add("other")
    if kinds == {"bool"}:
        return "boolean"
    if kinds and kinds <= {"int", "float"}:
        if not whole:
            return "double precision"
        if INT4_MIN <= low and high <= INT4_MAX:
            return "integer"
        return "bigint" if INT8_MIN <= low and high <= INT8_MAX else "numeric"
    if kinds and kinds <= {"date", "datetime"}:
        if with_timezone:
            return "timestamptz"
        return "date" if midnight_only else "timestamp"
    if kinds == {"time"}:
        return "time"
    if kinds == {"json"}:
        return "jsonb"
    return "text"  # strings, empty columns and columns with mixed types


def db_text(value: Any, pg_type: str) -> str | None:
    """Return a value as the text COPY reads for a column of `pg_type` (None = NULL)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isnan(value):
            return None
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        if pg_type in WHOLE_NUMBER_TYPES:
            return str(int(value))
        return repr(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, datetime):
        return value.date().isoformat() if pg_type == "date" else value.isoformat(sep=" ")
    if isinstance(value, (date, dtime)):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        return json_text(value)
    return str(value)


def json_text(value: Any) -> str:
    """Serialise to JSON; NaN and Infinity, which JSON cannot hold, become null."""
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except ValueError:
        return json.dumps(finite(value), ensure_ascii=False, separators=(",", ":"))


def finite(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: finite(item) for key, item in value.items()}
    if isinstance(value, list):
        return [finite(item) for item in value]
    return value


# --------------------------------------------------------------------------- readers


def read_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def rows_table(name, source, description, columns, rows, metadata=None, indexes=()) -> Table:
    """Build a table from rows that are lists in the order of `columns`."""
    width = len(columns)
    fixed = []
    for number, row in enumerate(rows, start=1):
        row = list(row)
        if len(row) > width:
            raise ValueError(f"{name}: row {number} has {len(row)} values for {width} columns")
        fixed.append(row + [None] * (width - len(row)))
    types = [infer_type(row[i] for row in fixed) for i in range(width)]
    columns = [str(c) for c in columns]
    return Table(name, source, description, columns, types, lambda: fixed, len(fixed), metadata or {}, list(indexes))


def dicts_table(name, source, description, records, metadata=None) -> Table:
    """Build a table from a list of JSON objects; their keys become the columns."""
    columns = list(dict.fromkeys(key for record in records for key in record))
    rows = [[record.get(key) for key in columns] for record in records]
    return rows_table(name, source, description, columns, rows, metadata)


def json_rows_table(name, processed: Path, rel: str, description: str, ignore=()) -> Table:
    """A JSON file of the form {"columns": [...], "rows": [[...], ...], ...}."""
    data = read_json(processed / rel)
    metadata = {key: value for key, value in data.items() if key not in {"columns", "rows", *ignore}}
    return rows_table(name, f"data/processed/{rel}", description, data["columns"], data["rows"], metadata)


def json_points_table(name, processed: Path, rel: str, description: str, columns: list[str]) -> Table:
    """A JSON file that is a plain list of [lat, lon, value] rows."""
    return rows_table(name, f"data/processed/{rel}", description, columns, read_json(processed / rel))


def geojson_table(name, processed: Path, rel: str, description: str) -> Table:
    """GeoJSON: properties become columns; points get lat/lon, other shapes a geometry column."""
    data = read_json(processed / rel)
    features = data.get("features") or []
    properties = [feature.get("properties") or {} for feature in features]
    geometries = [feature.get("geometry") for feature in features]
    keys = list(dict.fromkeys(key for item in properties for key in item))
    kinds = sorted({geometry.get("type") for geometry in geometries if geometry})
    rows = [[item.get(key) for key in keys] for item in properties]
    if set(kinds) <= {"Point"}:
        columns = keys + ["lat", "lon"]
        for row, geometry in zip(rows, geometries):
            coordinates = (geometry or {}).get("coordinates") or [None, None]
            row += [coordinates[1], coordinates[0]]
    else:
        columns = keys + ["geometry"]
        for row, geometry in zip(rows, geometries):
            row.append(geometry)
    metadata = {key: value for key, value in data.items() if key not in ("type", "features")}
    metadata["geometry_types"] = kinds
    return rows_table(name, f"data/processed/{rel}", description, columns, rows, metadata)


def parquet_table(name, processed: Path, rel: str, description: str, indexes=()) -> Table:
    """Parquet keeps its own column types; rows are streamed in batches."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    data = pq.read_table(processed / rel)
    types = []
    for column, column_type in zip(data.columns, data.schema.types):
        if pa.types.is_boolean(column_type):
            types.append("boolean")
        elif pa.types.is_integer(column_type) or pa.types.is_floating(column_type):
            inferred = infer_type(column.to_pylist())  # whole-number floats become integers
            types.append("double precision" if inferred == "text" else inferred)  # "text" = no values
        elif pa.types.is_timestamp(column_type):
            if column_type.tz:
                types.append("timestamptz")
            else:
                midnight = pc.all(pc.equal(column, pc.floor_temporal(column, unit="day"))).as_py()
                types.append("timestamp" if midnight is False else "date")
        elif pa.types.is_date(column_type):
            types.append("date")
        else:
            types.append("text")

    def rows() -> Iterable[Sequence[Any]]:
        for batch in data.to_batches(max_chunksize=50_000):
            yield from zip(*(column.to_pylist() for column in batch.columns))

    metadata = {"parquet_types": {f.name: str(f.type) for f in data.schema}}
    return Table(
        name, f"data/processed/{rel}", description, data.column_names, types, rows, data.num_rows,
        metadata, list(indexes),
    )


@functools.lru_cache(maxsize=4)
def workbook(path: Path) -> dict[str, list[list[Any]]]:
    """All sheets of a workbook as lists of row values (formulas as their saved results)."""
    import openpyxl

    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        return {sheet.title: [list(row) for row in sheet.iter_rows(values_only=True)] for sheet in book.worksheets}
    finally:
        book.close()


def blank(row: Sequence[Any]) -> bool:
    return not any(value is not None and str(value).strip() != "" for value in row)


def line_text(row: Sequence[Any]) -> str:
    return " | ".join(str(value).strip() for value in row if value is not None and str(value).strip() != "")


def sheet_table(name, path: Path, sheet: str, description: str, header_row: int, keep_title=True) -> Table:
    """A sheet table: a header row, then data rows up to the first blank row.

    Rows above the header (titles) and below the table (notes) go into the metadata.
    """
    rows = workbook(path)[sheet]
    end = header_row + 1
    while end < len(rows) and not blank(rows[end]):
        end += 1
    header, body = rows[header_row], rows[header_row + 1 : end]
    width = max([len(header)] + [len(row) for row in body])
    header = list(header) + [None] * (width - len(header))
    keep = [i for i in range(width) if header[i] is not None or any(i < len(r) and r[i] is not None for r in body)]
    columns = [str(header[i]).strip() if header[i] is not None else f"column_{i + 1}" for i in keep]
    data = [[row[i] if i < len(row) else None for i in keep] for row in body]
    metadata: dict[str, Any] = {"sheet": sheet}
    if keep_title and (title := [line_text(r) for r in rows[:header_row] if not blank(r)]):
        metadata["title_rows"] = title
    if notes := [line_text(r) for r in rows[end:] if not blank(r)]:
        metadata["notes_below_table"] = notes
    return rows_table(name, f"{path.name} (sheet {sheet})", description, columns, data, metadata)


def pairs_table(name, path: Path, sheet: str, description: str, first: int, last: int, labels=("item", "value")) -> Table:
    """A block of label / value rows (rows first..last, counted from 0)."""
    rows = [row for row in workbook(path)[sheet][first : last + 1] if not blank(row)]
    width = max(len(labels), max(max(i for i, v in enumerate(r) if v is not None) + 1 for r in rows))
    columns = list(labels) + [f"column_{i + 1}" for i in range(len(labels), width)]
    data = [(list(row) + [None] * width)[:width] for row in rows]
    return rows_table(name, f"{path.name} (sheet {sheet})", description, columns, data, {"sheet": sheet})


def lines_table(name, path: Path, sheet: str, description: str) -> Table:
    """A text sheet: every non-blank row becomes one line."""
    data = [[line_text(row)] for row in workbook(path)[sheet] if not blank(row)]
    return rows_table(name, f"{path.name} (sheet {sheet})", description, ["text"], data, {"sheet": sheet})


# --------------------------------------------------------------------------- what to load


@dataclass
class Source:
    tables: list[str]
    files: list[Path]
    build: Callable[[], list[Table]]


def sources(processed: Path, operators_xlsx: Path | None) -> list[Source]:
    """Every table this script creates, grouped by the file(s) it reads."""
    found: list[Source] = []

    def add(tables: list[str], files: list[Path], build: Callable[[], list[Table]]) -> None:
        found.append(Source(tables, files, build))

    def one(reader: Callable[..., Table], name: str, rel: str, description: str, **options: Any) -> None:
        add([name], [processed / rel], lambda: [reader(name, processed, rel, description, **options)])

    # Charging stations and their occupancy
    one(json_rows_table, "ladesaeulen", "ladesaeulen.json",
        "Charging units in Baden-Württemberg from the Bundesnetzagentur charging register (Ladesäulenregister).")
    one(geojson_table, "historie_bw", "historie_bw.geojson",
        "Charging stations in the MobiData BW status history snapshot, with charge-point status counts.")
    one(parquet_table, "auslastung_taeglich_bw", "auslastung_taeglich_bw.parquet",
        "Time-weighted occupancy per BW charging station and day (MobiData BW history). "
        "Averages should use rows with valid = true only.", indexes=[("id", "date")])
    one(parquet_table, "auslastung_stationen_bw", "auslastung_stationen_bw.parquet",
        "Name, operator, place and power of the stations in auslastung_taeglich_bw.")

    report = processed / "auslastung_bw.xlsx"
    add(["auslastung_bw_readme", "auslastung_bw_daily", "auslastung_bw_weekly", "auslastung_bw_weekday_profile",
         "auslastung_bw_stations", "auslastung_bw_stations_by_week"], [report], lambda: [
        lines_table("auslastung_bw_readme", report, "Read me",
                    "How the occupancy figures are calculated, and their limits (occupancy report, Read me sheet)."),
        sheet_table("auslastung_bw_daily", report, "Daily",
                    "Occupancy per day over all BW stations in the feed (occupancy report, Daily sheet).", 0),
        sheet_table("auslastung_bw_weekly", report, "Weekly",
                    "Occupancy per ISO week (occupancy report, Weekly sheet).", 0),
        sheet_table("auslastung_bw_weekday_profile", report, "Weekday profile",
                    "Occupancy per weekday (occupancy report, Weekday profile sheet).", 0),
        sheet_table("auslastung_bw_stations", report, "Stations",
                    "Occupancy per station over the whole period (occupancy report, Stations sheet).", 0),
        sheet_table("auslastung_bw_stations_by_week", report, "Stations by week",
                    "Weekly occupancy per station; empty means no valid day that week "
                    "(occupancy report, Stations by week sheet).", 0),
    ])

    # Population, income, electric cars and demand
    one(json_points_table, "bevoelkerung_500m", "bevoelkerung_500m.json",
        "Zensus 2022 residents per 500 m grid cell (lat/lon of the cell centre).", columns=["lat", "lon", "einwohner"])
    one(json_points_table, "bevoelkerung_1km", "bevoelkerung_1km.json",
        "Zensus 2022 residents per 1 km grid cell (lat/lon of the cell centre).", columns=["lat", "lon", "einwohner"])
    one(json_rows_table, "einkommen_500m_bw", "einkommen_500m_bw.json",
        "Median wage (Bundesagentur für Arbeit) and employees per 500 m cell; "
        "income_source tells which level the wage comes from.")
    one(json_rows_table, "zensus_merkmale_500m_bw", "zensus_merkmale_500m_bw.json",
        "Zensus 2022 attributes per 500 m cell (resident-weighted from 100 m cells, else the 1 km value): average age, "
        "shares 65+ and under 18, household size, living space per person, net rent per square metre.")
    one(json_rows_table, "ev_bevoelkerung_500m_bw", "ev_bevoelkerung_500m_bw.json",
        "Electric-car share of the KBA 5 km grid applied to the Zensus residents of each 500 m cell.")
    one(json_rows_table, "nachfrage_luecke_500m_bw", "nachfrage_luecke_500m_bw.json",
        "Estimated public charging demand and existing charging supply per 500 m cell (demand gap).")
    one(geojson_table, "ev_anteil_5km_bw", "ev_anteil_5km_bw.geojson",
        "Share of electric cars per 5 km grid cell (KBA), with the cell polygons.")
    one(geojson_table, "gemeinden_ev", "gemeinden_ev.geojson",
        "Municipalities with counts of passenger cars (pkw), battery-electric (bev) and "
        "plug-in hybrid (phev) cars, with their boundaries.")

    # Boundaries
    one(geojson_table, "kreise_bw", "kreise_bw.geojson",
        "The 44 districts of Baden-Württemberg (BKG VG250), with their boundaries.")
    one(geojson_table, "laender", "laender.geojson", "The 16 German states (BKG VG250), with their boundaries.")

    # Parking, roads, places, power grid and traffic
    one(geojson_table, "parkplaetze_bw", "parkplaetze_bw.geojson",
        "Parking sites from MobiData BW (off-street and street parking).")
    one(geojson_table, "parkplaetze_osm_bw", "parkplaetze_osm_bw.geojson",
        "Parking areas from OpenStreetMap (amenity=parking).")
    one(geojson_table, "parkplaetze_kombiniert_bw", "parkplaetze_kombiniert_bw.geojson",
        "Candidate parking sites: OpenStreetMap parking joined with MobiData BW details "
        "(source = osm, mobidata or osm+mobidata).")
    one(geojson_table, "strassen_osm_bw", "strassen_osm_bw.geojson",
        "Motorways, trunk roads and primary roads from OpenStreetMap, as lines.")
    one(geojson_table, "strassenpunkte_osm_bw", "strassenpunkte_osm_bw.geojson",
        "Motorway junctions, rest areas and service areas from OpenStreetMap.")
    one(geojson_table, "poi_osm_bw", "poi_osm_bw.geojson",
        "Places from OpenStreetMap: supermarkets, shops, offices, industry, hospitals, universities, rail stations, "
        "park and ride, leisure, tourism, fuel stations and food.")
    one(geojson_table, "umspannwerke_osm_bw", "umspannwerke_osm_bw.geojson",
        "Electrical substations from OpenStreetMap (power=substation).")
    one(geojson_table, "verkehr_svz_bw", "verkehr_svz_bw.geojson",
        "Traffic counting stations with average daily traffic (Verkehrsmonitoring BW 2024).")
    one(geojson_table, "recommendations_bw", "recommendations_bw.geojson",
        "Recommended charging sites for the illustrative EUR 500,000 budget.")

    # Operator dashboard
    dashboard = processed / "operator_dashboard.json"

    def operator_dashboard() -> list[Table]:
        data = read_json(dashboard)
        source = "data/processed/operator_dashboard.json"
        metadata = {key: value for key, value in data.items() if key not in ("operators", "contacts", "stations")}
        return [
            dicts_table("operator_dashboard_operators", source,
                        "Charging operators in BW with their charging units, points and municipalities "
                        "(operator dashboard).", data["operators"], metadata),
            dicts_table("operator_dashboard_contacts", source,
                        "Public contact routes checked for priority operators (operator dashboard).",
                        data["contacts"], metadata),
            dicts_table("operator_dashboard_stations", source,
                        "Charging units in BW with address, power, opening hours and payment details "
                        "(operator dashboard).", data["stations"], metadata),
        ]

    add(["operator_dashboard_operators", "operator_dashboard_contacts", "operator_dashboard_stations"],
        [dashboard], operator_dashboard)

    # Site Recommender mock-up
    candidates = processed / "mockup" / "candidates.json"

    def mockup_candidates() -> list[Table]:
        data = read_json(candidates)
        source = "data/processed/mockup/candidates.json"
        metadata = {key: value for key, value in data.items() if key not in ("columns", "rows", "kreise")}
        districts = [[i, k.get("ags"), k.get("name"), k.get("type")] for i, k in enumerate(data["kreise"])]
        return [
            rows_table("mockup_candidates", source,
                       "Candidate sites of the Site Recommender mock-up. kreis is the kreis number in "
                       "mockup_kreise; occ is synthetic.", data["columns"], data["rows"], metadata),
            rows_table("mockup_kreise", source,
                       "Districts referred to by mockup_candidates.kreis (kreis = position in the list).",
                       ["kreis", "ags", "name", "type"], districts, {"meta": data.get("meta")}),
        ]

    add(["mockup_candidates", "mockup_kreise"], [candidates], mockup_candidates)
    one(json_rows_table, "mockup_cells", "mockup/cells.json",
        "500 m cells of the mock-up's demand layer; occ is synthetic.")
    one(json_rows_table, "mockup_overused", "mockup/overused.json",
        "Observed occupancy per station as used by the mock-up (thresholds in the metadata).")
    one(json_rows_table, "mockup_places", "mockup/places.json",
        "Municipality names and positions for the mock-up's place search.")
    one(json_rows_table, "mockup_stations", "mockup/stations.json",
        "Existing charging stations shown in the mock-up.")

    settings = ["defaults", "scenarios", "sizing"]
    add(["mockup_settings"], [processed / "mockup" / f"{s}.json" for s in settings], lambda: [
        rows_table("mockup_settings", "data/processed/mockup/{defaults,scenarios,sizing}.json",
                   "Settings files of the mock-up (defaults, scenarios, sizing), one JSON document each.",
                   ["name", "content"], [[s, read_json(processed / "mockup" / f"{s}.json")] for s in settings]),
    ])

    # Operators workbook (outside the data folder)
    if operators_xlsx is not None:
        book = operators_xlsx
        add(["ev_operators_companies", "ev_operators_tuebingen", "ev_operators_bw_stations",
             "ev_operators_contacts", "ev_operators_method", "ev_operators_second_source_checks",
             "ev_operators_outreach_guide"], [book], lambda: [
            sheet_table("ev_operators_companies", book, "Companies",
                        "Registered charging operators in BW with their counts (operators workbook, Companies sheet).", 6),
            sheet_table("ev_operators_tuebingen", book, "Tuebingen",
                        "Charging units in the city of Tübingen with full register details "
                        "(operators workbook, Tuebingen sheet).", 6),
            sheet_table("ev_operators_bw_stations", book, "BW stations",
                        "All registered charging units in BW (operators workbook, BW stations sheet).", 6),
            sheet_table("ev_operators_contacts", book, "Contacts",
                        "Priority operators for project outreach, with public contact routes "
                        "(operators workbook, Contacts sheet).", 6),
            pairs_table("ev_operators_method", book, "Method & checks",
                        "Method, limitations and check figures (operators workbook, Method & checks sheet).", 3, 34),
            sheet_table("ev_operators_second_source_checks", book, "Method & checks",
                        "Operator locations checked against a second source "
                        "(operators workbook, Method & checks sheet).", 37, keep_title=False),
            pairs_table("ev_operators_outreach_guide", book, "Outreach guide",
                        "How to ask operators for project feedback, with a draft message "
                        "(operators workbook, Outreach guide sheet).", 3, 40, labels=("topic", "text")),
        ])
    return found


# Where each table's data is used, from the code that reads the files (app/, mockup/, src/)
# and from docs/model_inputs.md. Shown in _dataset_info.used_by.
MOCKUP = "mock-up (Site Recommender)"
USED_BY = {
    "ladesaeulen": "web map; mock-up via mockup_stations; model: existing supply",
    "historie_bw": "web map; mock-up via mockup_overused; model: observed usage (join key to locations)",
    "auslastung_taeglich_bw": "model: observed usage; mock-up via mockup_overused",
    "auslastung_stationen_bw": "occupancy step: station details for auslastung_taeglich_bw",
    "auslastung_bw_readme": "occupancy report (auslastung_bw.xlsx) for reading",
    "auslastung_bw_daily": "occupancy report (auslastung_bw.xlsx) for reading",
    "auslastung_bw_weekly": "occupancy report (auslastung_bw.xlsx) for reading",
    "auslastung_bw_weekday_profile": "occupancy report (auslastung_bw.xlsx) for reading",
    "auslastung_bw_stations": "occupancy report (auslastung_bw.xlsx) for reading",
    "auslastung_bw_stations_by_week": "occupancy report (auslastung_bw.xlsx) for reading",
    "bevoelkerung_500m": "web map; mock-up via mockup_cells and mockup_candidates; model: demand",
    "bevoelkerung_1km": "pipeline only (not on the map)",
    "einkommen_500m_bw": "web map; model: demand (income)",
    "zensus_merkmale_500m_bw": "model: demand (census features)",
    "ev_bevoelkerung_500m_bw": "web map; model: demand",
    "nachfrage_luecke_500m_bw": "web map (demand gap)",
    "ev_anteil_5km_bw": "web map; model: demand",
    "gemeinden_ev": "pipeline only (not on the map)",
    "kreise_bw": "web map; mock-up; model: results per district",
    "laender": "web map; mock-up; Baden-Württemberg filter",
    "parkplaetze_bw": "model: candidate sites (input of parkplaetze_kombiniert_bw)",
    "parkplaetze_osm_bw": "model: candidate sites (input of parkplaetze_kombiniert_bw)",
    "parkplaetze_kombiniert_bw": "web map; mock-up via mockup_candidates; model: candidate sites",
    "strassen_osm_bw": "web map; mock-up via mockup_candidates; model: through traffic",
    "strassenpunkte_osm_bw": "web map; mock-up via mockup_candidates; model: through traffic",
    "poi_osm_bw": "web map; mock-up via mockup_candidates; model: destinations",
    "umspannwerke_osm_bw": "web map; model: grid connection (rough proxy)",
    "verkehr_svz_bw": "web map; model: through traffic",
    "recommendations_bw": "web map (budget recommendations)",
    "operator_dashboard_operators": "operator dashboard / outreach",
    "operator_dashboard_contacts": "operator dashboard / outreach",
    "operator_dashboard_stations": "operator dashboard / outreach",
    **{name: MOCKUP for name in ("mockup_candidates", "mockup_kreise", "mockup_cells", "mockup_overused",
                                 "mockup_places", "mockup_stations", "mockup_settings")},
    **{name: "outreach to charging operators (operators workbook)" for name in (
        "ev_operators_companies", "ev_operators_tuebingen", "ev_operators_bw_stations", "ev_operators_contacts",
        "ev_operators_method", "ev_operators_second_source_checks", "ev_operators_outreach_guide")},
}


def unhandled_files(processed: Path, found: list[Source]) -> list[Path]:
    known = {path.resolve() for source in found for path in source.files}
    return [path for path in sorted(processed.rglob("*")) if path.is_file() and path.resolve() not in known]


# Never copied: the weekly history (~44 GB), the quick test models, copies for the browser (src/page_files.py), and files
# that are not tables
SKIPPED_PATTERNS = ("historie_parquet/*", "model/quick/*", "app/borders.geojson", "*.gz")
TABLE_SUFFIXES = (".parquet", ".geojson", ".json")
# used_by for tables found automatically, by the folder of their file
GENERIC_USED_BY = {"app": "recommender page (app/)", "model": "model pipeline (src/prepare.py ... src/optimize.py)",
                   "mockup": "mock-up (mockup/)", "": "pipeline / data explorer (explorer/)"}


def generic_table_name(rel: str) -> str:
    """Table name for a file without a hand-written entry: model/site_features.parquet -> model_site_features."""
    return column_name(rel.rsplit(".", 1)[0].replace("/", "_"))


def skipped(rel: str) -> bool:
    from fnmatch import fnmatch

    return any(fnmatch(rel, pattern) for pattern in SKIPPED_PATTERNS)


def json_document_table(name: str, processed: Path, rel: str, description: str) -> Table:
    """JSON that is not a list of rows: {"columns", "rows"} becomes a table, anything else one row with the document."""
    data = read_json(processed / rel)
    if isinstance(data, dict) and isinstance(data.get("columns"), list) and isinstance(data.get("rows"), list):
        return json_rows_table(name, processed, rel, description)
    if isinstance(data, dict) and data.get("type") == "FeatureCollection":
        return geojson_table(name, processed, rel, description)
    return rows_table(name, f"data/processed/{rel}", description + " One row holding the whole JSON document.",
                      ["document"], [[data]])


def generic_sources(processed: Path, found: list[Source]) -> tuple[list[Source], list[Path]]:
    """A table for every data file without a hand-written entry; also returns the files that are left out."""
    taken = {name for source in found for name in source.tables}
    extra, left_out = [], []
    for path in unhandled_files(processed, found):
        rel = path.relative_to(processed).as_posix()
        if skipped(rel) or path.suffix.lower() not in TABLE_SUFFIXES:
            left_out.append(path)
            continue
        name = generic_table_name(rel)
        if name in taken:
            raise RuntimeError(f"{rel} would become table {name}, which already exists; add it to sources() by hand")
        taken.add(name)
        description = f"Copied automatically from data/processed/{rel}."
        reader = {".parquet": parquet_table, ".geojson": geojson_table}.get(path.suffix.lower(), json_document_table)
        extra.append(Source([name], [path], lambda r=reader, n=name, p=rel, d=description: [r(n, processed, p, d)]))
        folder = rel.split("/", 1)[0] if "/" in rel else ""
        USED_BY.setdefault(name, GENERIC_USED_BY.get(folder, GENERIC_USED_BY[""]))
    return extra, left_out


# --------------------------------------------------------------------------- database

INFO_DDL = f"""
CREATE TABLE IF NOT EXISTS {INFO_TABLE} (
    table_name  text PRIMARY KEY,
    source_file text NOT NULL,
    description text NOT NULL,
    row_count   integer NOT NULL,
    column_list jsonb NOT NULL,
    metadata    jsonb NOT NULL,
    loaded_at   timestamptz NOT NULL DEFAULT now(),
    used_by     text
);
ALTER TABLE {INFO_TABLE} ADD COLUMN IF NOT EXISTS used_by text;
COMMENT ON TABLE {INFO_TABLE} IS 'One row per table: its source file, row count, columns (with their names in the source), the metadata stored in the source file, and where the data is used.';
COMMENT ON COLUMN {INFO_TABLE}.used_by IS 'Where the data is used: web map (app/), mock-up (mockup/), model (docs/model_inputs.md), reports.'
"""

USED_BY_UPDATE = f"UPDATE {INFO_TABLE} SET used_by = %s WHERE table_name = %s"

INFO_UPSERT = f"""
INSERT INTO {INFO_TABLE} (table_name, source_file, description, row_count, column_list, metadata, loaded_at)
VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, now())
ON CONFLICT (table_name) DO UPDATE SET
    source_file = EXCLUDED.source_file, description = EXCLUDED.description,
    row_count = EXCLUDED.row_count, column_list = EXCLUDED.column_list,
    metadata = EXCLUDED.metadata, loaded_at = EXCLUDED.loaded_at
"""

SIZES = """
SELECT c.relname, pg_total_relation_size(c.oid)
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r'
ORDER BY 2 DESC
"""


# Rebuilt by every data refresh (REFRESHED_OUTPUTS in src/refresh.py); src/api.py reads the app_ tables
WEBSITE_TABLES = ("ladesaeulen", "nachfrage_luecke_500m_bw", "parkplaetze_bw", "parkplaetze_osm_bw",
                  "parkplaetze_kombiniert_bw", "strassen_osm_bw", "strassenpunkte_osm_bw", "poi_osm_bw",
                  "umspannwerke_osm_bw", "stromleitungen_osm_bw")
STAGING = "ev_staging"  # schema the new data is loaded into before it replaces the old (--replace-all)
RELEASE_TABLE = "_release"  # one row: which data release the database holds (--replace-all)
SIZE_LIMIT_VARIABLE = "MAX_DATABASE_MB"  # 0 = no limit
DEFAULT_SIZE_LIMIT_MB = 900  # the free Neon plan refuses to write above 1 GB


def start_staging(connection) -> None:
    """Empty staging schema; every following unqualified CREATE TABLE goes there."""
    from psycopg import sql

    connection.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(STAGING)))
    connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(STAGING)))
    connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(STAGING)))
    connection.execute(INFO_DDL)


@contextlib.contextmanager
def staging_removed_on_failure(connection):
    """A load that stops halfway must not leave its copy behind: it would use up space until the next load."""
    try:
        yield
    except BaseException:
        if connection is not None:
            try:
                connection.execute(f"DROP SCHEMA IF EXISTS {STAGING} CASCADE")
            except Exception as error:  # e.g. connection lost; the next load removes it (start_staging)
                print(f"Could not remove the unfinished copy {STAGING}: {error.__class__.__name__}")
        raise


def check_size(connection) -> None:
    """Stop before the database is full. While a staged load runs, the old and the new tables both count."""
    limit = float(os.environ.get(SIZE_LIMIT_VARIABLE) or DEFAULT_SIZE_LIMIT_MB)
    size = connection.execute("SELECT pg_database_size(current_database())").fetchone()[0]
    if limit and size > limit * 1024 * 1024:
        raise SystemExit(f"Stopped: the database has {megabytes(size)}, more than the {limit:g} MB allowed by "
                         f"{SIZE_LIMIT_VARIABLE}. Tables that were not replaced yet are unchanged. Delete tables that "
                         f"are no longer needed, or raise the limit if the database plan allows more.")


def write_release(connection, release: str, processed: Path) -> None:
    connection.execute(f"CREATE TABLE {RELEASE_TABLE} (release_id text NOT NULL, source_folder text NOT NULL, "
                       f"loaded_at timestamptz NOT NULL DEFAULT now())")
    connection.execute(f"COMMENT ON TABLE {RELEASE_TABLE} IS 'The data release the tables come from "
                       f"(src/refresh.py, docs/deployment.md).'")
    connection.execute(f"INSERT INTO {RELEASE_TABLE} (release_id, source_folder) VALUES (%s, %s)",
                       (release, str(processed)))


def swap_in_staging(connection, keep_others: bool = False) -> tuple[int, int]:
    """In one transaction: drop the tables a previous run created in public and move the staged ones there.

    Only tables listed in public._dataset_info (and that list itself, and _release) count as ours; anything else in
    public is left alone unless a new table has the same name. keep_others: only tables that were staged are replaced, and
    their rows in _dataset_info are updated. Returns (tables dropped, tables moved in).
    """
    from psycopg import sql

    with connection.transaction():
        connection.execute("SET LOCAL lock_timeout = '60s'")  # wait for running readers, but not forever
        staged = [row[0] for row in connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = %s", (STAGING,)).fetchall()]
        public = {row[0] for row in connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()}
        ours = set()
        if INFO_TABLE in public:
            ours = {row[0] for row in connection.execute(f"SELECT table_name FROM public.{INFO_TABLE}").fetchall()}
        if keep_others and INFO_TABLE in public:
            connection.execute(f"""INSERT INTO {STAGING}.{INFO_TABLE} (table_name, source_file, description, row_count,
                column_list, metadata, loaded_at, used_by)
                SELECT table_name, source_file, description, row_count, column_list, metadata, loaded_at, used_by
                FROM public.{INFO_TABLE} ON CONFLICT (table_name) DO NOTHING""")
        old = sorted(((set() if keep_others else ours) | {INFO_TABLE, RELEASE_TABLE} | set(staged)) & public)
        for name in old:
            connection.execute(sql.SQL("DROP TABLE public.{} CASCADE").format(sql.Identifier(name)))
        for name in staged:
            connection.execute(sql.SQL("ALTER TABLE {}.{} SET SCHEMA public").format(
                sql.Identifier(STAGING), sql.Identifier(name)))
        connection.execute(sql.SQL("DROP SCHEMA {}").format(sql.Identifier(STAGING)))
    connection.execute("SET search_path TO public")
    return len(old), len(staged)


def read_env_files() -> dict[str, str]:
    values: dict[str, str] = {}
    for path in ENV_FILES:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip().removeprefix("export ").strip(), value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values.setdefault(key, value)
    return values


def database_url() -> str:
    from_files = read_env_files()
    for variable in URL_VARIABLES:
        if value := os.environ.get(variable) or from_files.get(variable):
            return value
    raise SystemExit(
        "No database connection string found. Run `vercel env pull --environment=development` in the project folder to write .env.local, "
        "or set DATABASE_URL."
    )


def load(connection, table: Table) -> None:
    """Drop and re-create the table, copy its rows in, then check the row count (one transaction)."""
    from psycopg import sql

    name = sql.Identifier(table.name)
    columns = [sql.Identifier(c) for c in table.db_columns]
    definitions = sql.SQL(", ").join(sql.SQL("{} {}").format(c, sql.SQL(t)) for c, t in zip(columns, table.types))
    extras = [
        sql.SQL("COMMENT ON TABLE {} IS {}").format(name, sql.Literal(f"{table.description} Source: {table.source}")),
        sql.SQL("COMMENT ON COLUMN {}.row_id IS {}").format(
            name, sql.Literal("Position of the row in the source (1 = first row).")),
    ]
    for db_column, original in zip(table.db_columns, table.columns):
        if db_column != original:
            extras.append(sql.SQL("COMMENT ON COLUMN {}.{} IS {}").format(
                name, sql.Identifier(db_column), sql.Literal(f"Source column: {original}")))
    for index in table.indexes:
        targets = [sql.Identifier(table.db_columns[table.columns.index(c)]) for c in index]
        extras.append(sql.SQL("CREATE INDEX ON {} ({})").format(name, sql.SQL(", ").join(targets)))
    column_list = [{"column": c, "source_name": o, "type": t}
                   for c, o, t in zip(table.db_columns, table.columns, table.types)]

    with connection.transaction():
        connection.execute(sql.SQL("DROP TABLE IF EXISTS {} CASCADE").format(name))
        connection.execute(sql.SQL(
            "CREATE TABLE {} (row_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY, {})").format(name, definitions))
        with connection.cursor() as cursor:
            statement = sql.SQL("COPY {} ({}) FROM STDIN").format(name, sql.SQL(", ").join(columns))
            with cursor.copy(statement) as copy:
                for row in table.rows():
                    copy.write_row([db_text(value, pg_type) for value, pg_type in zip(row, table.types)])
        connection.execute(sql.SQL("; ").join(extras))
        count = connection.execute(sql.SQL("SELECT count(*) FROM {}").format(name)).fetchone()[0]
        if count != table.row_count:
            raise RuntimeError(f"{table.name}: {table.row_count} rows read but {count} in the database")
        connection.execute(INFO_UPSERT, (
            table.name, table.source, table.description, table.row_count,
            json_text(column_list), json_text(table.metadata),
        ))


def check(table: Table) -> None:
    """Dry run: convert every value as a load would, without a database."""
    count = 0
    for row in table.rows():
        if len(row) != len(table.types):
            raise ValueError(f"{table.name}: row {count + 1} has {len(row)} values for {len(table.types)} columns")
        for value, pg_type in zip(row, table.types):
            db_text(value, pg_type)
        count += 1
    if count != table.row_count:
        raise RuntimeError(f"{table.name}: expected {table.row_count} rows, read {count}")


def megabytes(size: int) -> str:
    return f"{size / 1024 / 1024:,.1f} MB"


# --------------------------------------------------------------------------- main


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copy the project's data files into a Postgres database.")
    parser.add_argument("--dry-run", action="store_true", help="read and check every file without a database")
    parser.add_argument("--only", nargs="+", metavar="TABLE", help="load only these tables")
    parser.add_argument("--show-columns", action="store_true", help="print each table's columns and types")
    parser.add_argument("--processed", type=Path, default=DEFAULT_PROCESSED,
                        help="folder with the processed data files (default: %(default)s)")
    parser.add_argument("--operators-xlsx", type=Path, default=DEFAULT_OPERATORS_XLSX,
                        help="operators workbook (default: %(default)s)")
    parser.add_argument("--replace-all", action="store_true",
                        help="load everything into a staging schema, then replace the old tables in one transaction")
    parser.add_argument("--website", action="store_true",
                        help="like --replace-all, but only for the tables that every refresh changes; keeps all others")
    parser.add_argument("--release", default="manual",
                        help="release name stored in the _release table (--replace-all, --website)")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if sum(map(bool, (args.replace_all, args.website, args.only))) > 1:
        raise SystemExit("use only one of --replace-all, --website and --only")
    staged_load = args.replace_all or args.website

    if not args.processed.is_dir():
        raise SystemExit(f"Data folder not found: {args.processed}")
    operators = args.operators_xlsx if args.operators_xlsx.is_file() else None
    if operators is None:
        print(f"Note: {args.operators_xlsx} not found, so its tables are skipped.")
    found = sources(args.processed, operators)
    # A file that is not there (older or newer data folder) is skipped, not an error
    missing = [s for s in found if not all(path.is_file() for path in s.files)]
    for source in missing:
        print(f"Note: {', '.join(p.name for p in source.files if not p.is_file())} not found, "
              f"so {', '.join(source.tables)} {'is' if len(source.tables) == 1 else 'are'} skipped.")
    found = [s for s in found if s not in missing]
    extra, left_out = generic_sources(args.processed, found)
    found += extra
    names = [name for source in found for name in source.tables]
    wanted = set(args.only or names)
    if args.website:
        wanted = {name for name in names if name in WEBSITE_TABLES or name.startswith("app_")}
        if not {"app_candidates", "app_stations"} <= wanted:
            raise SystemExit(f"{args.processed} has no page files (app/candidates.json, app/stations.json)")
    if unknown := sorted(wanted - set(names)):
        raise SystemExit(f"Unknown table(s): {', '.join(unknown)}\nTables: {', '.join(names)}")
    for path in left_out:
        if not skipped(path.relative_to(args.processed).as_posix()):
            print(f"Note: no table for {path.relative_to(args.processed)}, so it is not copied.")

    connection = None
    if not args.dry_run:
        import psycopg

        connection = psycopg.connect(database_url(), autocommit=True, connect_timeout=30,
                                     application_name="ev-data-migration")
        if staged_load:
            start_staging(connection)
        else:
            connection.execute(INFO_DDL)
        print(f"Connected to database {connection.info.dbname} on {connection.info.host}"
              f"{f' (loading into schema {STAGING} first)' if staged_load else ''}\n")

    started_all, tables_done, rows_done = time.perf_counter(), 0, 0
    with staging_removed_on_failure(connection if staged_load else None):
        for source in found:
            if not wanted & set(source.tables):
                continue
            built = source.build()
            if [table.name for table in built] != source.tables:
                raise RuntimeError(f"Table list mismatch: {[t.name for t in built]} != {source.tables}")
            for table in built:
                if table.name not in wanted:
                    continue
                started = time.perf_counter()
                try:
                    if connection is None:
                        check(table)
                    else:
                        load(connection, table)
                        check_size(connection)
                except Exception:
                    print(f"\nFailed on table {table.name} ({table.source}). Nothing of this table was saved.")
                    raise
                tables_done, rows_done = tables_done + 1, rows_done + table.row_count
                print(f"{table.name:<36} {table.row_count:>9,} rows {len(table.columns):>4} columns "
                      f"{time.perf_counter() - started:7.1f} s")
                if args.show_columns:
                    for db_column, original, pg_type in zip(table.db_columns, table.columns, table.types):
                        renamed = f"   (source: {original})" if db_column != original else ""
                        print(f"      {db_column:<40} {pg_type:<17}{renamed}")
            del built

        elapsed = time.perf_counter() - started_all
        print(f"\n{'Checked' if connection is None else 'Loaded'} {tables_done} tables, {rows_done:,} rows "
              f"in {elapsed:.0f} s.")
        if unlisted := sorted(set(names) - set(USED_BY)):
            print(f"Note: no used_by entry for {', '.join(unlisted)}")
        if connection is not None:
            with connection.cursor() as cursor:
                cursor.executemany(USED_BY_UPDATE, [(used, name) for name, used in USED_BY.items()])
            if staged_load:
                write_release(connection, args.release, args.processed)
                dropped, moved = swap_in_staging(connection, keep_others=args.website)
                print(f"Replaced {dropped} old tables with {moved} new ones in one transaction (release {args.release}).")
    if connection is not None:
        sizes = connection.execute(SIZES).fetchall()
        total = connection.execute("SELECT pg_database_size(current_database())").fetchone()[0]
        print("\nLargest tables (with indexes):")
        for relation, size in sizes[:8]:
            print(f"  {relation:<36} {megabytes(size):>10}")
        print(f"Database size: {megabytes(total)} (limit {SIZE_LIMIT_VARIABLE}: "
              f"{os.environ.get(SIZE_LIMIT_VARIABLE) or DEFAULT_SIZE_LIMIT_MB} MB; free Neon plan: 1 GB)")
        connection.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
