"""Server refresh (src/refresh.py), release checks (src/release_checks.py) and automatic tables (src/load_database.py).

The pipeline steps are replaced by a stand-in that writes small valid files, so these tests need no data and no
network. Tests that switch the `current` link need symbolic links (Linux, the Docker image, CI); on Windows without
the right to create them they are skipped.
"""
import gzip
import json
import os
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pandas as pd
import pytest
import sklearn

import download as D
import load_database as LD
import page_files as PF
import refresh as RF
import release_checks as RC

APP_VERSION = RC.app_data_version(Path("app/app.js"))


def _symlinks_work(tmp_path):
    try:
        os.symlink(tmp_path, tmp_path / "probe", target_is_directory=True)
        return True
    except OSError:
        return False


@pytest.fixture
def store(tmp_path, monkeypatch):
    if not _symlinks_work(tmp_path):
        pytest.skip("symbolic links are not allowed here (Windows without developer mode)")
    monkeypatch.setattr(RF, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(RF, "MIN_FREE_GB", 0)
    monkeypatch.setattr(RF, "NOTIFY_URL", "")
    monkeypatch.setattr(RF, "HEALTHCHECK_URL", "")
    return RF.Store(tmp_path / "data-root")


# ---------------------------------------------------------------------------
# A minimal but complete data/processed folder
# ---------------------------------------------------------------------------


def _json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def write_file(processed: Path, name: str, rows: int = 100, occ: float = 0.2) -> None:
    path = processed / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if name == "ladesaeulen.json":
        _json(path, {"columns": ["id", "Breitengrad", "Längengrad"], "rows": [[i, 48.5, 9.0] for i in range(rows)]})
    elif name == "app/scenarios.json":
        _json(path, {"meta": {"version": APP_VERSION}, "factors": {f"08{i:03d}": {"2030": 1.2} for i in range(RC.DISTRICTS)}})
    elif name.startswith("app/"):
        _json(path, {"meta": {"version": APP_VERSION}, "columns": ["a"], "rows": [[i] for i in range(rows)]})
    elif name == "model/model_meta.json":
        _json(path, {"sklearn": sklearn.__version__, "main_variant": "monotone_weighted", "generated": "2026-12-10"})
    elif name.endswith(".joblib"):
        path.write_bytes(b"trained forest")
    elif name == "model/candidate_predictions.parquet":
        pd.DataFrame({"cand_id": range(rows), "occ": [occ] * rows}).to_parquet(path)
    elif name.endswith(".parquet"):
        pd.DataFrame({"x": range(rows)}).to_parquet(path)
    elif name.endswith(".geojson"):
        _json(path, {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [9.0, 48.5]}, "properties": {"i": i}}
            for i in range(rows)]})
    else:
        _json(path, {"columns": ["a"], "rows": [[i] for i in range(rows)]})


ALL_FILES = sorted(set(RC.APP_FILES + RC.LAYER_FILES + RC.TRAINING_FILES + RC.INPUT_FILES + RC.MODEL_FILES + list(RF.REFRESHED_OUTPUTS)
                       + RF.RESCORED + ["model/model_monotone_weighted.joblib"]))


def write_all(processed: Path, only_missing: bool = False, **options) -> list[str]:
    written = []
    for name in ALL_FILES:
        if not (only_missing and (processed / name).exists()):
            write_file(processed, name, **options)
            written.append(name)
    return written


def online_release(store: RF.Store, name="2026-10-01_0300", register_date="2026-09-01") -> Path:
    release = store.releases / name
    write_all(release / "data" / "processed")
    _json(release / "docs" / "results" / "metrics.json", {"cv": {}})
    _json(release / "release.json", {"release": name, "created": "2026-10-01T03:00:00+02:00", "kind": "import",
                                      "register": {"date": register_date}})
    store.publish(release)
    return release


@pytest.fixture
def fake_pipeline(monkeypatch):
    """Stand-in for the pipeline: records which files were missing when a step ran, then writes them."""
    calls = {"steps": [], "rebuilt": [], "env": None}

    def run_step(step, cwd, env, log):
        calls["steps"].append(step)
        calls["env"] = env
        calls["rebuilt"] += write_all(Path(cwd) / "data" / "processed", only_missing=True)
        return 0.0

    monkeypatch.setattr(RF, "run_step", run_step)
    monkeypatch.setattr(RF, "discover_register", lambda: ("https://example.org/Ladesaeulenregister_2026-12-08.csv",
                                                          "2026-12-08"))
    return calls


# ---------------------------------------------------------------------------
# Register discovery and schedule
# ---------------------------------------------------------------------------


def test_newest_register_picks_latest_date_and_resolves_links():
    page = ('<a href="/files/Ladesaeulenregister_BNetzA_2026-09-01.csv">old</a>'
            '<a href="https://data.example.de/Ladesaeulenregister_BNetzA_2026-12-08.csv">new</a>'
            '<a href="https://data.example.de/Ladesaeulenregister_BNetzA_2026-12-08.xlsx">excel</a>')
    url, date = D.newest_register(page, base="https://www.example.de/page.html")
    assert (url, date) == ("https://data.example.de/Ladesaeulenregister_BNetzA_2026-12-08.csv", "2026-12-08")
    url, _ = D.newest_register(page.split("<a href=\"https")[0], base="https://www.example.de/page.html")
    assert url == "https://www.example.de/files/Ladesaeulenregister_BNetzA_2026-09-01.csv"


def test_newest_register_without_link_raises():
    with pytest.raises(ValueError):
        D.newest_register("<html>no csv here</html>")


def test_refresh_is_due_only_after_interval_at_refresh_hour(store, monkeypatch):
    monkeypatch.setattr(RF, "REFRESH_INTERVAL_DAYS", 61)
    monkeypatch.setattr(RF, "REFRESH_HOUR", 3)
    online_release(store)  # created 1 Oct 2026, 03:00
    tz = RF.TIMEZONE
    assert not RF.is_due(store, datetime(2026, 11, 30, 3, 5, tzinfo=tz))[0]  # 60 days
    assert not RF.is_due(store, datetime(2026, 12, 1, 2, 0, tzinfo=tz))[0]  # day 61, before 03:00
    assert RF.is_due(store, datetime(2026, 12, 1, 3, 5, tzinfo=tz))[0]
    assert RF.is_due(store, datetime(2026, 12, 20, 3, 5, tzinfo=tz))[0]  # missed runs are caught up, at night
    store.write_status(last_attempt="2026-12-20T03:00:00+01:00", state="failed")
    assert not RF.is_due(store, datetime(2026, 12, 20, 3, 30, tzinfo=tz))[0]  # one attempt per day
    assert RF.is_due(store, datetime(2026, 12, 21, 3, 5, tzinfo=tz))[0]


def test_nothing_online_is_never_due(tmp_path):
    assert RF.is_due(RF.Store(tmp_path), datetime.now(RF.TIMEZONE)) == (False, "nothing online yet")


# ---------------------------------------------------------------------------
# Full refresh with the stand-in pipeline
# ---------------------------------------------------------------------------


def test_refresh_rebuilds_changing_sources_keeps_model_and_goes_online(store, fake_pipeline):
    before = online_release(store)
    frozen = {n: RC.sha256(before / "data/processed" / n) for n in RC.TRAINING_FILES + RC.model_files(before / "data/processed")}

    release = RF.refresh(store, retrain=False, use_db=False)

    assert store.current() == release != before
    assert fake_pipeline["steps"] == ["extract", "prepare", "predict", "optimize", "app_data"]
    assert fake_pipeline["env"]["CHARGERS_URL"].endswith("2026-12-08.csv")
    rebuilt = set(fake_pipeline["rebuilt"])
    assert set(RF.REFRESHED_OUTPUTS) <= rebuilt and set(RF.RESCORED) <= rebuilt and set(RC.APP_FILES) <= rebuilt
    assert not rebuilt & set(frozen)  # the trained model and its training data were never deleted
    for name, digest in frozen.items():
        assert RC.sha256(release / "data/processed" / name) == digest
    manifest = json.loads((release / "release.json").read_text(encoding="utf-8"))
    assert manifest["register"]["date"] == "2026-12-08" and manifest["model"]["retrained_now"] is False
    assert not (release / "data" / "raw").exists()  # downloads are deleted after the run
    assert json.loads(store.public_status.read_text())["release"] == release.name


def test_same_register_date_keeps_the_register(store, fake_pipeline):
    online_release(store, register_date="2026-12-08")
    RF.refresh(store, use_db=False)
    assert "ladesaeulen.json" not in fake_pipeline["rebuilt"]
    assert "CHARGERS_URL" not in fake_pipeline["env"]


def test_broken_download_is_not_published(store, fake_pipeline, monkeypatch):
    before = online_release(store)

    def broken_step(step, cwd, env, log):
        processed = Path(cwd) / "data" / "processed"
        if step == "extract":
            write_file(processed, "parkplaetze_kombiniert_bw.geojson", rows=10)  # 90 % of the parking sites lost
        write_all(processed, only_missing=True)
        return 0.0

    monkeypatch.setattr(RF, "run_step", broken_step)
    with pytest.raises(RF.RefreshError, match="parkplaetze_kombiniert_bw.geojson"):
        RF.refresh(store, use_db=False)
    assert store.current() == before
    assert store.read_status()["state"] == "failed"
    assert not list(store.releases.glob("*.partial")) and store.complete_releases() == [before]


def test_kept_files_are_reported_as_not_refreshed(store, fake_pipeline, monkeypatch):
    before = online_release(store)

    def parking_server_down(step, cwd, env, log):
        processed = Path(cwd) / "data" / "processed"
        assert env[D.PREVIOUS_ENV] == str(before / "data" / "processed")
        for name in RF.REFRESHED_OUTPUTS:
            if name != "parkplaetze_osm_bw.geojson" and not (processed / name).exists():
                write_file(processed, name, rows=101)  # new content; the parking file stays as it was
        write_all(processed, only_missing=True)
        return 0.0

    monkeypatch.setattr(RF, "run_step", parking_server_down)
    manifest = json.loads((RF.refresh(store, use_db=False) / "release.json").read_text(encoding="utf-8"))
    assert manifest["kept_files"] == ["parkplaetze_osm_bw.geojson"]
    assert "OpenStreetMap parking (Overpass)" not in manifest["refreshed_sources"]
    assert "MobiData BW parking" in manifest["refreshed_sources"]


def test_failing_step_keeps_the_current_release(store, monkeypatch):
    before = online_release(store)
    monkeypatch.setattr(RF, "discover_register", lambda: (_ for _ in ()).throw(OSError("offline")))

    def failing(step, cwd, env, log):
        raise RF.RefreshError(f"step {step} failed (exit code 1)")

    monkeypatch.setattr(RF, "run_step", failing)
    with pytest.raises(RF.RefreshError):
        RF.refresh(store, use_db=False)
    assert store.current() == before


@pytest.fixture
def healthcheck(store, monkeypatch, tmp_path):
    """A local server in the place of Healthchecks.io; returns the signals it received."""
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append((self.path, self.rfile.read(int(self.headers["Content-Length"])).decode()))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(RF, "HEALTHCHECK_URL", f"http://127.0.0.1:{server.server_port}/secret-id")
    monkeypatch.setattr(RF.error_log, "LOG_PATH", tmp_path / "error.log")
    yield received
    server.shutdown()
    server.server_close()


def test_healthcheck_hears_about_success_and_failure(store, fake_pipeline, healthcheck, monkeypatch):
    online_release(store)
    release = RF.refresh(store, use_db=False)
    assert healthcheck == [("/secret-id", f"refresh done, release {release.name} is online")]

    def failing(step, cwd, env, log):
        raise RF.RefreshError("password=secret")

    monkeypatch.setattr(RF, "run_step", failing)
    with pytest.raises(RF.RefreshError):
        RF.refresh(store, use_db=False)
    path, message = healthcheck[1]
    assert len(healthcheck) == 2 and path == "/secret-id/fail" and "secret" not in message


def test_healthcheck_hears_about_an_interrupted_update(store, healthcheck):
    online_release(store)
    store.write_status(state="running")
    assert RF.recover_interrupted(store)
    assert [path for path, _ in healthcheck] == ["/secret-id/fail"]


@pytest.mark.parametrize("address", ["http://127.0.0.1:1/secret-id", "secret-id without http"])
def test_unreachable_healthcheck_never_stops_the_update(store, fake_pipeline, monkeypatch, tmp_path, address):
    monkeypatch.setattr(RF, "HEALTHCHECK_URL", address)
    monkeypatch.setattr(RF.error_log, "LOG_PATH", tmp_path / "error.log")
    online_release(store)
    release = RF.refresh(store, use_db=False)
    assert store.current() == release
    log = (tmp_path / "error.log").read_text()
    assert "signal to Healthchecks.io failed" in log and "secret-id" not in log


def test_test_signal_command(store, healthcheck, monkeypatch, capsys):
    monkeypatch.setattr(RF, "DATA_ROOT", store.root)
    assert RF.main(["test-signal"]) == 0 and healthcheck == [("/secret-id", "test signal")]
    monkeypatch.setattr(RF, "HEALTHCHECK_URL", "")
    assert RF.main(["test-signal"]) == 1


def test_cleanup_keeps_newest_releases_and_rollback_goes_back(store, fake_pipeline, monkeypatch):
    monkeypatch.setattr(RF, "KEEP_RELEASES", 2)
    first = online_release(store)
    second = RF.refresh(store, use_db=False)
    third = RF.refresh(store, use_db=False)
    assert store.complete_releases() == [second, third] and not first.exists()
    assert RF.rollback(store, use_db=False) == second and store.current() == second
    with pytest.raises(RF.RefreshError):
        RF.rollback(store, use_db=False)


def test_run_killed_from_outside_is_cleaned_up(store):
    before = online_release(store)
    (store.releases / "2026-12-14_2202.partial" / "data" / "raw").mkdir(parents=True)  # what a killed run leaves
    store.write_status(state="running", kind="refresh", last_attempt="2026-12-14T22:02:50+01:00")

    assert RF.recover_interrupted(store) is True
    assert store.read_status()["state"] == "interrupted"
    assert not list(store.releases.glob("*.partial")) and store.current() == before
    assert RF.recover_interrupted(store) is False  # nothing left to do


def test_import_needs_the_training_data(store, fake_pipeline, tmp_path):
    team = tmp_path / "team" / "data"
    write_all(team / "processed")
    (team / "processed" / "auslastung_stundenprofil_bw.json").unlink()
    with pytest.raises(RF.RefreshError, match="auslastung_stundenprofil_bw.json"):
        RF.import_release(store, team.parent, use_db=False)
    assert store.current() is None


def test_import_needs_the_future_demand_workbook(store, fake_pipeline, tmp_path):
    team = tmp_path / "team" / "data"
    write_all(team / "processed")
    (team / "processed" / "future_demand_now_bw.xlsx").unlink()
    with pytest.raises(RF.RefreshError, match="future_demand_now_bw.xlsx"):
        RF.import_release(store, team.parent, use_db=False)
    assert store.current() is None


def test_import_copies_static_inputs_but_not_downloads_or_history(store, fake_pipeline, tmp_path):
    team = tmp_path / "team" / "data"
    write_all(team / "processed")
    for name in ("vg250.zip", "kba_pkw_elektro_gitterzellen_2025.csv", "baden-wuerttemberg-latest.osm.pbf",
                 "Ladesaeulenregister_BNetzA_2026-09-01.csv"):
        (team / "raw").mkdir(parents=True, exist_ok=True)
        (team / "raw" / name).write_bytes(b"x")
    (team / "raw" / "historie").mkdir()
    (team / "raw" / "historie" / "202605.csv.gz").write_bytes(b"x")

    release = RF.import_release(store, team.parent, use_db=False)

    assert store.current() == release
    assert sorted(p.name for p in store.static_raw.iterdir()) == ["kba_pkw_elektro_gitterzellen_2025.csv", "vg250.zip"]
    assert "analyze" not in fake_pipeline["steps"]  # the model in the folder is used, not retrained


# ---------------------------------------------------------------------------
# Release checks
# ---------------------------------------------------------------------------


def test_checks_pass_on_a_complete_release(tmp_path):
    write_all(tmp_path)
    assert [c for c in RC.check_files(tmp_path) if c[0] == RC.ERROR] == []
    assert RC.check_app_version(tmp_path, Path("app/app.js")) == []
    assert RC.check_future_demand(tmp_path) == []
    assert RC.check_register_in_bw(tmp_path) == [] and RC.check_predictions(tmp_path) == []
    assert RC.check_sklearn(tmp_path) == []


def test_checks_find_problems(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    write_all(old)
    write_all(new)
    write_file(new, "app/candidates.json")
    _json(new / "app" / "cells.json", {"meta": {"version": -1}, "rows": []})
    _json(new / "app" / "scenarios.json", {"meta": {"version": APP_VERSION}, "factors": {}})
    _json(new / "ladesaeulen.json", {"columns": ["Breitengrad", "Längengrad"], "rows": [[52.5, 13.4]] * 100})
    write_file(new, "model/candidate_predictions.parquet", occ=1.7)
    write_file(new, "poi_osm_bw.geojson", rows=50)
    (new / "model" / "model_monotone_weighted.joblib").write_bytes(b"another forest")

    assert "app/cells.json" in RC.check_app_version(new, Path("app/app.js"))[0][1]
    assert "0 of 44 districts" in RC.check_future_demand(new)[0][1]
    assert "outside Baden-Württemberg" in RC.check_register_in_bw(new)[0][1]
    assert "outside 0..1" in RC.check_predictions(new)[0][1]
    drop = RC.check_row_counts(new, old, ["poi_osm_bw.geojson", "kreise_bw.geojson"], 0.2)
    assert len(drop) == 1 and "poi_osm_bw.geojson" in drop[0][1] and drop[0][0] == RC.ERROR
    changed = RC.check_unchanged(new, old, RC.model_files(new), "the trained model")
    assert "model_monotone_weighted.joblib" in changed[0][1]


def test_retrained_model_must_not_rank_worse(tmp_path):
    def metrics(folder, ac, dc):
        _json(folder / "metrics.json", {"cv": {cls: {"monotone_weighted": {"spearman": {"mean": v}}}
                                               for cls, v in (("AC", ac), ("DC", dc))}})
    metrics(tmp_path / "old", 0.47, 0.40)
    metrics(tmp_path / "ok", 0.45, 0.41)
    metrics(tmp_path / "bad", 0.30, 0.41)
    assert RC.check_retrained(tmp_path / "ok", tmp_path / "old", "monotone_weighted", 0.05) == []
    bad = RC.check_retrained(tmp_path / "bad", tmp_path / "old", "monotone_weighted", 0.05)
    assert len(bad) == 1 and "AC" in bad[0][1]
    # A renamed main variant is compared with the old one, and never passes silently
    renamed = tmp_path / "renamed"
    _json(renamed / "metrics.json", {"cv": {c: {"extra_trees": {"spearman": {"mean": 0.30}}} for c in ("AC", "DC")}})
    assert len(RC.check_retrained(renamed, tmp_path / "old", "extra_trees", 0.05, "monotone_weighted")) == 2
    assert RC.check_retrained(renamed, tmp_path / "old", "extra_trees", 0.05)[0][0] == RC.WARNING


def test_old_model_format_is_not_a_model(tmp_path):
    write_file(tmp_path, "model/model_meta.json")
    write_file(tmp_path, "model/rf_monotone_weighted.joblib")
    assert not RF.has_model(tmp_path)
    write_file(tmp_path, "model/model_monotone_weighted.joblib")
    assert RF.has_model(tmp_path)


# ---------------------------------------------------------------------------
# Automatic tables in the database loader
# ---------------------------------------------------------------------------


def test_generic_tables_for_new_files(tmp_path):
    write_file(tmp_path, "app/candidates.json")
    _json(tmp_path / "app" / "defaults.json", {"meta": {"version": 4}, "budget": 1})
    write_file(tmp_path, "model/site_features.parquet", rows=7)
    (tmp_path / "model" / "model_x.joblib").write_bytes(b"binary")
    write_file(tmp_path, "historie_parquet/202605.parquet")

    extra, left_out = LD.generic_sources(tmp_path, [])
    tables = {t.name: t for source in extra for t in source.build()}
    assert set(tables) == {"app_candidates", "app_defaults", "model_site_features"}
    assert tables["app_candidates"].row_count == 100 and tables["model_site_features"].row_count == 7
    assert tables["app_defaults"].columns == ["document"] and tables["app_defaults"].types == ["jsonb"]
    assert {p.name for p in left_out} == {"model_x.joblib", "202605.parquet"}


# ---------------------------------------------------------------------------
# Rollback, uploads that are not complete, new code, sources that are down
# ---------------------------------------------------------------------------


def _created(release: Path, days_ago: float, **changes) -> None:
    file = release / "release.json"
    created = (datetime.now(RF.TIMEZONE) - timedelta(days=days_ago)).isoformat(timespec="seconds")
    _json(file, {**json.loads(file.read_text(encoding="utf-8")), "created": created, **changes})


def test_rollback_is_not_undone_by_the_next_refresh(store, fake_pipeline, monkeypatch):
    monkeypatch.setattr(RF, "KEEP_RELEASES", 2)
    good = online_release(store)
    _created(good, 33)
    bad = RF.refresh(store, use_db=False)
    RF.rollback(store, use_db=False)

    in_40_days = datetime.now(RF.TIMEZONE).replace(hour=RF.REFRESH_HOUR, minute=30) + timedelta(days=40)
    assert RF.is_due(store, in_40_days)[0] is False and not RF.needs_rebuild(store)
    RF.scheduler_check(store)
    assert store.current() == good
    assert json.loads(store.public_status.read_text())["paused"] is True

    store.write_status(paused=False)  # python src/refresh.py resume
    assert RF.is_due(store, in_40_days)[0] is True
    new = RF.refresh(store, use_db=False)
    assert store.complete_releases() == [good, new] and not bad.exists()  # the good release stays for a rollback


def test_a_successful_manual_refresh_ends_the_pause(store, fake_pipeline):
    online_release(store)
    RF.refresh(store, use_db=False)
    RF.rollback(store, use_db=False)
    RF.refresh(store, use_db=False)
    assert not store.read_status()["paused"]


def test_rollback_refuses_a_release_the_page_cannot_read(store, fake_pipeline):
    old = online_release(store)
    new = RF.refresh(store, use_db=False)
    _json(old / "data" / "processed" / "app" / "cells.json", {"meta": {"version": APP_VERSION - 1}, "rows": [[1]]})
    with pytest.raises(RF.RefreshError, match="does not fit the page"):
        RF.rollback(store, use_db=False)
    assert store.current() == new


@pytest.mark.parametrize("missing", ["model/model_meta.json", "model/model_monotone_weighted.joblib", "model/validation.json"])
def test_import_without_the_complete_model_stops_instead_of_training(store, fake_pipeline, tmp_path, missing):
    team = tmp_path / "team" / "data"
    write_all(team / "processed")
    (team / "processed" / missing).unlink()
    with pytest.raises(RF.RefreshError, match="trained model is incomplete"):
        RF.import_release(store, team.parent, use_db=False)
    assert fake_pipeline["steps"] == [] and store.current() is None
    RF.import_release(store, team.parent, retrain=True, use_db=False)
    assert "analyze" in fake_pipeline["steps"]  # only on purpose


def test_scheduler_waits_until_the_upload_is_finished(store, fake_pipeline, monkeypatch, tmp_path):
    team = tmp_path / "team" / "data"
    write_all(team / "processed")
    monkeypatch.setattr(RF, "AUTO_IMPORT_DIR", str(team.parent))
    monkeypatch.setattr(RF, "LOAD_DATABASE", False)
    state = RF.scheduler_check(store)
    assert state and store.current() is None
    (team / "raw").mkdir()
    (team / "raw" / "vg250.zip").write_bytes(b"still copying")
    state = RF.scheduler_check(store, state)
    assert state and store.current() is None
    assert RF.scheduler_check(store, state) is None and store.current() is not None


def test_new_code_rebuilds_the_results_but_keeps_data_and_date(store, fake_pipeline, healthcheck, monkeypatch):
    monkeypatch.setattr(RF, "LOAD_DATABASE", False)
    before = online_release(store)
    _created(before, 10, code=RF.code_fingerprint(), model={"trained": "2026-12-10"})
    RF.scheduler_check(store)
    assert store.current() == before and fake_pipeline["steps"] == []  # same code: nothing to do

    monkeypatch.setattr(RF, "code_fingerprint", lambda: "new code")
    data_date = json.loads((before / "release.json").read_text())["created"]
    RF.scheduler_check(store)
    release = store.current()
    manifest = json.loads((release / "release.json").read_text())
    assert release != before and manifest["kind"] == "rebuild" and manifest["code"] == "new code"
    assert manifest["data_created"] == data_date and manifest["model"] == {"trained": "2026-12-10"}
    assert "app/candidates.json" in fake_pipeline["rebuilt"] and "model/cells.parquet" in fake_pipeline["rebuilt"]
    assert "ladesaeulen.json" not in fake_pipeline["rebuilt"]  # no new download
    assert not {"analyze", "evaluate", "validate"} & set(fake_pipeline["steps"])
    assert healthcheck == []  # no new data, so no signal: a missing monthly refresh would stay hidden

    steps = len(fake_pipeline["steps"])
    RF.scheduler_check(store)
    assert len(fake_pipeline["steps"]) == steps
    due = datetime.fromisoformat(RF.next_refresh(store, datetime.now(RF.TIMEZONE)))
    assert due <= datetime.fromisoformat(data_date) + timedelta(days=RF.REFRESH_INTERVAL_DAYS + 1)


def test_failed_rebuild_is_reported_once_and_repeated_only_with_other_code(store, fake_pipeline, healthcheck, monkeypatch):
    monkeypatch.setattr(RF, "LOAD_DATABASE", False)
    before = online_release(store)
    monkeypatch.setattr(RF, "code_fingerprint", lambda: "broken code")
    works = RF.run_step

    def failing(step, cwd, env, log):
        raise RF.RefreshError("step predict failed")

    monkeypatch.setattr(RF, "run_step", failing)
    with pytest.raises(RF.RefreshError):
        RF.scheduler_check(store)
    RF.scheduler_check(store)
    assert store.current() == before and [path for path, _ in healthcheck] == ["/secret-id/fail"]

    monkeypatch.setattr(RF, "code_fingerprint", lambda: "repaired code")
    monkeypatch.setattr(RF, "run_step", works)
    RF.scheduler_check(store)
    assert store.current() != before and [path for path, _ in healthcheck] == ["/secret-id/fail", "/secret-id"]


def test_source_that_is_down_is_not_reported_as_success(store, fake_pipeline, healthcheck, monkeypatch):
    before = online_release(store)
    works = RF.run_step

    def parking_down(step, cwd, env, log):
        if step == "extract":
            for key in (D.PREVIOUS_ENV, D.UNAVAILABLE_ENV):
                monkeypatch.setenv(key, env[key])
            D.keep_previous(Path(cwd) / "data" / "processed" / "parkplaetze_osm_bw.geojson", OSError("down"))
        return works(step, cwd, env, log)

    monkeypatch.setattr(RF, "run_step", parking_down)
    release = RF.refresh(store, use_db=False)
    assert store.current() == release != before  # the rest is new, so it goes online
    assert store.manifest(release)["unavailable_sources"] == ["OpenStreetMap parking (Overpass)"]
    assert healthcheck[0][0] == "/secret-id/fail" and "OpenStreetMap parking" in healthcheck[0][1]
    assert json.loads(store.public_status.read_text())["sources_not_updated"] == ["OpenStreetMap parking (Overpass)"]
    assert not (release / "unavailable-sources.txt").exists()


def test_unreadable_register_page_is_reported(store, fake_pipeline, healthcheck, monkeypatch):
    online_release(store)
    monkeypatch.setattr(RF, "discover_register", lambda: (_ for _ in ()).throw(ValueError("page changed")))
    RF.refresh(store, use_db=False)
    assert healthcheck[0][0] == "/secret-id/fail" and "charging register" in healthcheck[0][1]


def test_full_disk_is_reported(store, fake_pipeline, healthcheck, monkeypatch):
    online_release(store)
    monkeypatch.setattr(RF, "MIN_FREE_GB", 1e9)
    with pytest.raises(RF.RefreshError, match="GB free"):
        RF.refresh(store, use_db=False)
    assert [path for path, _ in healthcheck] == ["/secret-id/fail"] and store.read_status()["state"] == "failed"


def test_damaged_status_file_does_not_stop_the_scheduler(store, fake_pipeline):
    release = online_release(store)
    _created(release, 1, code=RF.code_fingerprint())
    store.status_file.write_text('{"state": "ok", "last_', encoding="utf-8")
    RF.scheduler_check(store)
    assert store.current() == release and json.loads(store.status_file.read_text(encoding="utf-8")) == {}


def test_release_killed_before_it_went_online_is_removed(store):
    before = online_release(store)
    unfinished = store.releases / "2026-12-14_2202"
    _json(unfinished / "release.json", {"release": unfinished.name})
    store.write_status(state="running", release=unfinished.name)
    RF.recover_interrupted(store)
    assert store.complete_releases() == [before]


# ---------------------------------------------------------------------------
# Files for the browser (src/page_files.py)
# ---------------------------------------------------------------------------


def _write_borders_sources(processed: Path) -> None:
    ring = [[9.0, 48.0], [9.5, 48.0], [9.5, 48.5], [9.0, 48.0]]
    for name, ags in (("kreise_bw", "08111"), ("laender", "08")):
        _json(processed / f"{name}.geojson", {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"AGS": ags}, "geometry": {"type": "Polygon", "coordinates": [ring]}}] * 100})


def test_a_new_release_goes_online_with_its_browser_files(store, fake_pipeline):
    _write_borders_sources(online_release(store) / "data" / "processed")
    processed = RF.refresh(store, retrain=False, use_db=False) / "data" / "processed"
    assert PF.complete(processed)
    for name in RC.APP_FILES:
        assert gzip.decompress(PF.compressed(processed / name).read_bytes()) == (processed / name).read_bytes()


def test_scheduler_adds_browser_files_to_the_release_online_without_a_new_release(store, fake_pipeline, monkeypatch):
    release = online_release(store)
    _write_borders_sources(release / "data" / "processed")
    monkeypatch.setattr(RF, "is_due", lambda *_: (False, ""))
    monkeypatch.setattr(RF, "needs_rebuild", lambda *_: False)
    RF.scheduler_check(store)
    assert PF.complete(release / "data" / "processed") and store.current() == release and not fake_pipeline["steps"]


def test_problem_with_browser_files_does_not_stop_the_release(store, fake_pipeline, monkeypatch):
    before = online_release(store)
    monkeypatch.setattr(PF, "write_release", lambda _: (_ for _ in ()).throw(OSError("disk")))
    assert RF.refresh(store, retrain=False, use_db=False) == store.current() != before
