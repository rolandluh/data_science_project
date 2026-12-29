"""Web interface to the project's results (Flask), read from the Postgres database that src/load_database.py fills.

Run on a team computer:  python src/api.py              ->  http://localhost:5000/api/health
Run on the server:       gunicorn --chdir src api:app   (docker-compose.yml, service "api")

    GET  /api/health             is the service up?  ?database=1 also asks the database
    GET  /api/release            data release in the database and the rows per table
    GET  /api/districts          the 44 districts and their number of candidate sites
    GET  /api/candidates         candidate sites, highest predicted occupancy first
                                 ?district=08416  ?type=AC|DC  ?min_occupancy=0.2  ?limit=100  ?offset=0
    GET  /api/candidates/<id>    one candidate site
    GET  /api/stations           existing charging stations
                                 ?bbox=west,south,east,north  ?min_kw=50  ?limit=100  ?offset=0
    GET  /api/assistant          is the language model of the chat on?   POST: what does a chat message mean? (src/assistant.py)
    POST /log-error              error reports of the web pages -> logs/error.log

The connection string comes from DATABASE_URL (or .env.local, see src/load_database.py). The map does not depend on
this service: it reads the release files, so it keeps working when the database is down.
"""
from __future__ import annotations

import math
import time
from functools import lru_cache

import psycopg
from flask import Flask, abort, jsonify, request
from psycopg.rows import dict_row

import assistant
from error_log import log_error, log_frontend_report
from load_database import database_url

CACHE_SECONDS = 300  # answers are kept this long; the data changes once a month
MAX_LIMIT, DEFAULT_LIMIT = 1000, 100
MAX_REPORT_BYTES = 20_000
CONNECT_TIMEOUT_SECONDS = 15  # a sleeping Neon database needs a moment to wake up

CANDIDATE_COLUMNS = ("id, lat, lon, kreis, gemeinde, type, occ, low_conf, dc_reason, residents_1km, destinations_500m, "
                     "major_road_m, existing_m, parking")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_REPORT_BYTES
app.json.sort_keys = False


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------


def connection_string() -> str:
    try:
        return database_url()
    except SystemExit as error:  # not configured: for this service the same as a database that is down
        raise psycopg.OperationalError("no connection string configured") from error


@lru_cache(maxsize=256)
def _cached_query(sql: str, params: tuple, period: int) -> list[dict]:
    # prepare_threshold=None: the pooled Neon address does not support prepared statements
    with psycopg.connect(connection_string(), connect_timeout=CONNECT_TIMEOUT_SECONDS, row_factory=dict_row,
                         prepare_threshold=None, application_name="ev-api") as connection:
        connection.read_only = True
        return connection.execute(sql, params).fetchall()


def query(sql: str, params: tuple = ()) -> list[dict]:
    """Rows of a read-only query; the same question within CACHE_SECONDS is answered from memory."""
    return _cached_query(sql, params, int(time.time() // CACHE_SECONDS))


def lookups() -> tuple[list[dict], list[dict]]:
    """Districts and municipalities; the candidate table refers to them by their position in these lists."""
    rows = query("SELECT metadata FROM _dataset_info WHERE table_name = 'app_candidates'")
    if not rows:
        raise psycopg.DataError("table app_candidates is not loaded (python src/load_database.py --website)")
    return rows[0]["metadata"]["kreise"], rows[0]["metadata"]["gemeinden"]


# ---------------------------------------------------------------------------
# Reading the request
# ---------------------------------------------------------------------------


def number(name: str, default: float | None = None, low: float = -math.inf, high: float = math.inf,
           kind: type = float) -> float | None:
    text = request.args.get(name)
    if text is None:
        return default
    try:
        value = kind(text)
    except ValueError:
        value = math.nan
    if not low <= value <= high:  # also false for "nan"
        abort(400, f"{name} must be a number between {low:g} and {high:g}")
    return value


def page() -> tuple[int, int]:
    return number("limit", DEFAULT_LIMIT, 1, MAX_LIMIT, int), number("offset", 0, 0, 10_000_000, int)


def answer(rows: list[dict], total: int, limit: int, offset: int):
    return jsonify({"total": total, "limit": limit, "offset": offset, "rows": rows})


def candidate(row: dict, districts: list[dict], towns: list[dict]) -> dict:
    """Column names of the table -> readable names; positions -> names."""
    district = districts[row["kreis"]]
    return {"id": row["id"], "lat": row["lat"], "lon": row["lon"], "type": row["type"],
            "district": district["ags"], "district_name": district["name"],
            "municipality": towns[row["gemeinde"]]["name"] if row["gemeinde"] is not None else None,
            "predicted_occupancy": row["occ"], "low_confidence": bool(row["low_conf"]),
            "reason_for_fast_charging": row["dc_reason"] or None, "residents_1km": row["residents_1km"],
            "destinations_500m": row["destinations_500m"], "major_road_m": row["major_road_m"],
            "nearest_station_same_type_m": row["existing_m"], "parking": row["parking"] or None}


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@app.get("/api/health")
def health():
    # Docker asks every minute. That must not wake the database: the free Neon plan pays for the hours it is awake.
    if "database" not in request.args:
        return jsonify(status="ok")
    # Still 200 when the database is down: the service itself runs
    try:
        query("SELECT 1 AS ok")
        return jsonify(status="ok", database="ok")
    except psycopg.Error:
        return jsonify(status="ok", database="unavailable")


@app.get("/api/release")
def release():
    rows = query("SELECT release_id, loaded_at FROM _release")
    tables = query("SELECT table_name, row_count, loaded_at FROM _dataset_info ORDER BY table_name")
    return jsonify(release=rows[0]["release_id"] if rows else None,
                   loaded_at=rows[0]["loaded_at"].isoformat() if rows else None,
                   tables=[{"name": t["table_name"], "rows": t["row_count"], "loaded_at": t["loaded_at"].isoformat()}
                           for t in tables])


@app.get("/api/districts")
def districts():
    names, _ = lookups()
    counts = {(r["kreis"], r["type"]): r["n"]
              for r in query("SELECT kreis, type, count(*) AS n FROM app_candidates GROUP BY kreis, type")}
    return jsonify([{"district": d["ags"], "name": d["name"], "kind": d["type"],
                     "candidates_ac": counts.get((i, "AC"), 0), "candidates_dc": counts.get((i, "DC"), 0)}
                    for i, d in enumerate(names)])


@app.get("/api/candidates")
def candidates():
    limit, offset = page()
    names, towns = lookups()
    where, params = ["occ >= %s"], [number("min_occupancy", 0.0, 0, 1)]
    if "district" in request.args:
        position = {d["ags"]: i for i, d in enumerate(names)}.get(request.args["district"])
        if position is None:
            abort(400, "unknown district; /api/districts lists the five-digit keys")
        where.append("kreis = %s")
        params.append(position)
    if "type" in request.args:
        if request.args["type"] not in ("AC", "DC"):
            abort(400, "type must be AC or DC")
        where.append("type = %s")
        params.append(request.args["type"])
    condition = " AND ".join(where)  # fixed text only; every value goes through params
    total = query(f"SELECT count(*) AS n FROM app_candidates WHERE {condition}", tuple(params))[0]["n"]
    rows = query(f"SELECT {CANDIDATE_COLUMNS} FROM app_candidates WHERE {condition} "
                 "ORDER BY occ DESC, id LIMIT %s OFFSET %s", (*params, limit, offset))
    return answer([candidate(r, names, towns) for r in rows], total, limit, offset)


@app.get("/api/candidates/<int:candidate_id>")
def one_candidate(candidate_id: int):
    if candidate_id > 2**31 - 1:
        abort(404, "no candidate with this id")
    rows = query(f"SELECT {CANDIDATE_COLUMNS} FROM app_candidates WHERE id = %s", (candidate_id,))
    if not rows:
        abort(404, "no candidate with this id")
    return jsonify(candidate(rows[0], *lookups()))


@app.get("/api/stations")
def stations():
    limit, offset = page()
    where, params = ["coalesce(kw, 0) >= %s"], [number("min_kw", 0.0, 0, 10_000)]
    if "bbox" in request.args:
        try:
            west, south, east, north = (float(v) for v in request.args["bbox"].split(","))
        except ValueError:
            west = math.nan
        if math.isnan(west) or not all(map(math.isfinite, (west, south, east, north))):
            abort(400, "bbox must be four numbers: west,south,east,north")
        where.append("lon BETWEEN %s AND %s AND lat BETWEEN %s AND %s")
        params += [west, east, south, north]
    condition = " AND ".join(where)
    total = query(f"SELECT count(*) AS n FROM app_stations WHERE {condition}", tuple(params))[0]["n"]
    rows = query(f"SELECT lat, lon, points, kw, operator, city FROM app_stations WHERE {condition} "
                 "ORDER BY row_id LIMIT %s OFFSET %s", (*params, limit, offset))
    return answer(rows, total, limit, offset)


@app.get("/api/assistant")
def assistant_status():
    return jsonify(on=assistant.is_on())


@app.post("/api/assistant")
def assistant_answer():
    settings = assistant.read_message(request.get_data())
    return (jsonify(error="the assistant is not available right now"), 503) if settings is None else jsonify(settings)


@app.post("/log-error")
def frontend_error():
    return ("", 204) if log_frontend_report(request.get_data()) else ("", 400)


# ---------------------------------------------------------------------------
# Errors as JSON; details only in logs/error.log, never in the answer
# ---------------------------------------------------------------------------


@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(405)
@app.errorhandler(413)
def request_error(error):
    return jsonify(error=error.description), error.code


@app.errorhandler(psycopg.Error)
def database_error(error):
    # Only the kind of error: connection messages can contain the server address and user name
    log_error("backend:api.py", f"{request.path}: database error {type(error).__name__}")
    return jsonify(error="the database is not available right now"), 503


if __name__ == "__main__":
    app.run(port=5000)
