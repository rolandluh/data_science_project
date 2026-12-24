"""Web interface (src/api.py) and the partial database update it relies on (src/load_database.py --website).

The first part needs no database. The second part needs an empty Postgres database whose address is in
TEST_DATABASE_URL (GitHub Actions starts one); it is skipped otherwise. Never point it at a real database: it
replaces tables.
"""
import json
import os

import psycopg
import pytest

import api
import error_log
import load_database as LD

TEST_URL = os.environ.get("TEST_DATABASE_URL", "")
needs_database = pytest.mark.skipif(not TEST_URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(error_log, "LOG_PATH", tmp_path / "error.log")
    api._cached_query.cache_clear()
    yield api.app.test_client()
    api._cached_query.cache_clear()


@pytest.fixture
def broken_database(monkeypatch):
    def refuse(*args, **kwargs):
        raise psycopg.OperationalError("connection to server at secret-host failed for user secret-user")

    monkeypatch.setattr(api, "database_url", lambda: "postgresql://unused")
    monkeypatch.setattr(api.psycopg, "connect", refuse)


def test_database_outage_is_reported_without_details(client, broken_database, tmp_path):
    assert client.get("/api/health").json == {"status": "ok"}
    health = client.get("/api/health?database=1")
    assert health.status_code == 200 and health.json["database"] == "unavailable"
    response = client.get("/api/districts")
    assert response.status_code == 503 and "secret" not in response.text
    assert "secret" not in (tmp_path / "error.log").read_text()


def test_missing_setting_is_an_outage_not_a_crash(client, monkeypatch):
    def not_configured():
        raise SystemExit("No database connection string found.")

    monkeypatch.setattr(api, "database_url", not_configured)
    assert client.get("/api/health?database=1").json["database"] == "unavailable"
    assert client.get("/api/stations").status_code == 503


@pytest.mark.parametrize("url", ["/api/stations?limit=0", "/api/stations?limit=1001", "/api/stations?limit=ten",
                                 "/api/stations?offset=-1", "/api/stations?min_kw=nan", "/api/stations?bbox=1,2,3",
                                 "/api/stations?bbox=a,b,c,d", "/api/stations?bbox=8,48,inf,49"])
def test_wrong_input_is_refused_before_the_database_is_asked(client, broken_database, url):
    assert client.get(url).status_code == 400


def test_unknown_page_is_json(client):
    response = client.get("/api/nothing")
    assert response.status_code == 404 and "error" in response.json


def test_error_report_is_logged(client, tmp_path):
    assert client.post("/log-error", data=json.dumps({"message": "boom", "url": "/app/"})).status_code == 204
    assert "frontend | boom @ /app/" in (tmp_path / "error.log").read_text()
    assert client.post("/log-error", data="not json").status_code == 400
    assert client.post("/log-error", data="x" * (api.MAX_REPORT_BYTES + 1)).status_code == 413


# ---------------------------------------------------------------------------
# With a database
# ---------------------------------------------------------------------------


def write_page_files(processed, occupancies):
    (processed / "app").mkdir(parents=True, exist_ok=True)
    columns = ["id", "lat", "lon", "kreis", "type", "occ", "low_conf", "feed_m", "out_of_range", "dc_reason",
               "residents_1km", "destinations_500m", "major_road_m", "station_m", "parking", "source", "gemeinde",
               "existing_m", "demand", "sat"]
    rows = [[i, 48.5, 9.0 + i / 100, i % 2, "DC" if i == 3 else "AC", occ, 0, 10, 0, "", 500, 3, 20, 100, "surface", "osm",
             0, 300, 1.5, 0] for i, occ in enumerate(occupancies, 1)]
    kreise = [{"ags": "08111", "name": "Stuttgart", "type": "Stadtkreis"},
              {"ags": "08416", "name": "Tübingen", "type": "Landkreis"}]
    (processed / "app" / "candidates.json").write_text(json.dumps(
        {"meta": {}, "kreise": kreise, "gemeinden": [{"ags": "08416041", "name": "Tübingen"}], "columns": columns, "rows": rows}), encoding="utf-8")
    (processed / "app" / "stations.json").write_text(json.dumps(
        {"meta": {}, "columns": ["lat", "lon", "points", "kw", "operator", "city"],
         "rows": [[48.5, 9.05, 2, 22.0, "A", "Tübingen"], [48.8, 9.2, 4, 300.0, "B", "Stuttgart"],
                  [48.6, 9.1, 1, None, "C", "Tübingen"]]}), encoding="utf-8")


@pytest.fixture
def database(tmp_path, monkeypatch, client):
    for name in LD.URL_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", TEST_URL)
    monkeypatch.setattr(LD, "ENV_FILES", ())
    with psycopg.connect(TEST_URL, autocommit=True) as connection:
        connection.execute("DROP SCHEMA public CASCADE")
        connection.execute("CREATE SCHEMA public")
        write_page_files(tmp_path, [0.1, 0.3, 0.2])
        assert LD.main(["--processed", str(tmp_path), "--website", "--release", "first"]) == 0
        yield connection


def staging_exists(connection) -> bool:
    return connection.execute("SELECT count(*) FROM pg_namespace WHERE nspname = %s", (LD.STAGING,)).fetchone()[0] > 0


@needs_database
def test_candidates_are_filtered_and_sorted(client, database):
    everything = client.get("/api/candidates").json
    assert everything["total"] == 3 and [r["id"] for r in everything["rows"]] == [2, 3, 1]
    tuebingen = client.get("/api/candidates?district=08416&type=AC&min_occupancy=0.05").json
    assert [r["id"] for r in tuebingen["rows"]] == [1]
    assert tuebingen["rows"][0]["district_name"] == "Tübingen" == tuebingen["rows"][0]["municipality"]
    second_page = client.get("/api/candidates?limit=1&offset=1").json
    assert second_page["total"] == 3 and [r["id"] for r in second_page["rows"]] == [3]
    assert client.get("/api/candidates?district=99999").status_code == 400
    assert client.get("/api/candidates?type=AC' OR '1'='1").status_code == 400
    assert client.get("/api/candidates/2").json["predicted_occupancy"] == 0.3
    assert client.get("/api/candidates/77").status_code == 404
    assert client.get("/api/candidates/99999999999").status_code == 404


@needs_database
def test_districts_stations_and_release(client, database):
    assert client.get("/api/districts").json[1] == {"district": "08416", "name": "Tübingen", "kind": "Landkreis",
                                                    "candidates_ac": 1, "candidates_dc": 1}
    assert client.get("/api/stations").json["total"] == 3  # also the station without a power value
    assert [r["city"] for r in client.get("/api/stations?min_kw=50").json["rows"]] == ["Stuttgart"]
    assert client.get("/api/stations?bbox=9.0,48.4,9.15,48.7").json["total"] == 2
    release = client.get("/api/release").json
    assert release["release"] == "first" and {t["name"] for t in release["tables"]} == {"app_candidates", "app_stations"}
    assert client.get("/api/health?database=1").json["database"] == "ok"


@needs_database
def test_update_replaces_its_tables_and_keeps_all_others(client, database, tmp_path):
    database.execute("CREATE TABLE ev_operators (name text)")
    database.execute("INSERT INTO ev_operators VALUES ('kept')")
    database.execute("INSERT INTO _dataset_info (table_name, source_file, description, row_count, column_list, metadata) "
                     "VALUES ('ev_operators', 'x.xlsx', 'by hand', 1, '[]', '{}')")
    write_page_files(tmp_path, [0.4, 0.5])
    LD.main(["--processed", str(tmp_path), "--website", "--release", "second"])
    api._cached_query.cache_clear()
    assert client.get("/api/candidates").json["total"] == 2
    assert client.get("/api/release").json["release"] == "second"
    assert database.execute("SELECT name FROM ev_operators").fetchone() == ("kept",)
    listed = {r[0] for r in database.execute("SELECT table_name FROM _dataset_info").fetchall()}
    assert listed == {"app_candidates", "app_stations", "ev_operators"}


@needs_database
def test_failed_update_leaves_the_old_data(client, database, tmp_path, monkeypatch):
    write_page_files(tmp_path, [0.9])
    real_load = LD.load

    def fails_on_stations(connection, table):
        if table.name == "app_stations":
            raise RuntimeError("connection lost")
        real_load(connection, table)

    monkeypatch.setattr(LD, "load", fails_on_stations)
    with pytest.raises(RuntimeError):
        LD.main(["--processed", str(tmp_path), "--website", "--release", "broken"])
    assert client.get("/api/candidates").json["total"] == 3
    assert client.get("/api/release").json["release"] == "first"
    assert not staging_exists(database)


@needs_database
def test_update_stops_before_the_database_is_full(client, database, tmp_path, monkeypatch):
    write_page_files(tmp_path, [0.9])
    monkeypatch.setenv(LD.SIZE_LIMIT_VARIABLE, "1")  # an empty Postgres database is already larger
    with pytest.raises(SystemExit, match="Stopped: the database has"):
        LD.main(["--processed", str(tmp_path), "--website", "--release", "too-large"])
    assert client.get("/api/candidates").json["total"] == 3
    assert client.get("/api/release").json["release"] == "first"
    assert not staging_exists(database)
    monkeypatch.setenv(LD.SIZE_LIMIT_VARIABLE, "0")  # no limit
    assert LD.main(["--processed", str(tmp_path), "--website", "--release", "second"]) == 0


@needs_database
def test_repeated_updates_do_not_pile_up(client, database, tmp_path):
    def tables():
        return database.execute("SELECT schemaname, tablename FROM pg_tables WHERE schemaname NOT IN "
                                "('pg_catalog', 'information_schema') ORDER BY 1, 2").fetchall()

    before = tables()
    for release in ("second", "third"):
        LD.main(["--processed", str(tmp_path), "--website", "--release", release])
    assert tables() == before


@needs_database
def test_queries_cannot_write(client, database):
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        api.query("DELETE FROM app_candidates")
