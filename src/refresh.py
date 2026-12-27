"""Scheduled data refresh and release handling for the hosted app (Docker on a server, see docs/deployment.md).

Commands (on the server: docker compose exec scheduler python src/refresh.py <command>):
    import <folder> [--retrain]   first release from the team's data folder (a data/ folder with raw/ and processed/)
    run [--retrain] [--no-db]     refresh now (the scheduler does this on its own every REFRESH_INTERVAL_DAYS)
    schedule                      the scheduler container's loop; imports AUTO_IMPORT_DIR when nothing is online yet
    status                        releases on disk, the one online, the last result and the next refresh
    rebuild [--no-db]             same data, new code: score the sites and write the page files again (the scheduler does
                                  this on its own after a code update that changes them)
    rollback                      put the previous release back online (website and database); automatic updates pause
    resume                        switch automatic updates on again after a rollback
    load-db                       copy the release that is online into the database again
    test-signal                   send a test signal to Healthchecks.io (HEALTHCHECK_URL)

How a refresh works
-------------------
A release is a complete copy of data/processed (plus the reports in docs/results) in its own folder under
DATA_ROOT/releases/. The website serves DATA_ROOT/current, a link to one release; switching the link is a single
atomic step, so visitors always get one complete release, never a mix of old and new files.

1. A new release starts as a copy of the release that is online.
2. Only the outputs of sources that change are deleted: the charging register (the newest file is found on the
   Bundesnetzagentur download page), MobiData BW parking, OpenStreetMap parking, and the OpenStreetMap extract
   (roads, road points, places, substations, power lines). Static inputs (boundaries, Zensus 2022, KBA, income,
   traffic counts) and files the team added by hand stay as they are, in DATA_ROOT/static-raw.
3. The pipeline steps run as usual (src/extract.py ... src/app_data.py); each skips outputs that still exist.
4. The trained model is kept. The training data (occupancy from the ~44 GB weekly history, hourly profile,
   virtual sites) cannot be rebuilt on the server, so a retraining would learn from exactly the same observations;
   the refresh therefore only rebuilds the candidates and 500 m cells with the new data and scores them with the
   validated model (prepare -> predict -> optimize -> app_data). --retrain (or RETRAIN_MODEL=true) retrains instead,
   and the result is published only if it ranks sites at least as well as the current model (src/release_checks.py).
5. src/release_checks.py checks the release. Only if every check passes is it loaded into the database
   (one transaction, src/load_database.py --website) and put online. Then the downloaded raw files and all but
   the newest KEEP_RELEASES releases are deleted. Any failure leaves the current release online and untouched.

Code updates: every release records a fingerprint of the code that computes the results (RESULT_CODE). When the
running code differs, the scheduler rebuilds the release that is online with the new code, without new downloads.

Every value that controls this is in the settings block below and can be set in the server's .env file.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta
from fnmatch import fnmatch
from pathlib import Path
from zoneinfo import ZoneInfo

import error_log
import page_files as PF
import params as P
import release_checks as RC
from download import PREVIOUS_ENV, UNAVAILABLE_ENV, discover_register

# ---------------------------------------------------------------------------
# Settings (environment variables, set in the server's .env file; defaults here)
# ---------------------------------------------------------------------------


def _env(name, default):
    return os.environ.get(name, "").strip() or default


def _flag(name, default):
    return _env(name, str(default)).lower() in ("1", "true", "yes", "on")


DATA_ROOT = Path(_env("DATA_ROOT", "/data"))  # releases, static inputs and status (a Docker volume on the server)
REFRESH_INTERVAL_DAYS = int(_env("REFRESH_INTERVAL_DAYS", "30"))  # ~ every month
REFRESH_HOUR = int(_env("REFRESH_HOUR", "3"))  # local hour at which a due refresh starts (at night)
TIMEZONE = ZoneInfo(_env("TZ", "Europe/Berlin"))
KEEP_RELEASES = int(_env("KEEP_RELEASES", "2"))  # the one online and the one before it, for rollback
RETRAIN_MODEL = _flag("RETRAIN_MODEL", False)  # see point 4 of the module text
LOAD_DATABASE = _flag("LOAD_DATABASE", True)  # needs DATABASE_URL
MAX_ROW_DROP = float(_env("MAX_ROW_DROP", "0.2"))  # a refreshed file may lose at most 20 % of its rows
RETRAIN_MAX_SPEARMAN_DROP = float(_env("RETRAIN_MAX_SPEARMAN_DROP", "0.05"))
MIN_FREE_GB = float(_env("MIN_FREE_GB", "5"))  # the OpenStreetMap extract alone is ~0.6 GB, a release ~0.5 GB
STEP_TIMEOUT_HOURS = float(_env("STEP_TIMEOUT_HOURS", "6"))
CHECK_EVERY_SECONDS = int(_env("CHECK_EVERY_SECONDS", "900"))  # how often the scheduler looks at the clock
AUTO_IMPORT_DIR = _env("AUTO_IMPORT_DIR", "")  # the scheduler imports this folder when nothing is online
NOTIFY_URL = _env("NOTIFY_URL", "")  # optional webhook (Slack, Discord, ntfy ...) told about every result
# Secret address of a check at Healthchecks.io: it sends an email when an update fails or when no update arrives in time
HEALTHCHECK_URL = _env("HEALTHCHECK_URL", "")

SRC = Path(__file__).resolve().parent
PROJECT = SRC.parent
LOG_DIR = PROJECT / "logs"  # error.log (src/error_log.py) and one refresh-<release>.log per run

# Sources that change between refreshes: processed outputs rebuilt from a new download
REFRESHED_OUTPUTS = {
    "ladesaeulen.json": "Bundesnetzagentur charging register",
    "nachfrage_luecke_500m_bw.json": "supply gap (uses the register)",
    "parkplaetze_bw.geojson": "MobiData BW parking",
    "parkplaetze_osm_bw.geojson": "OpenStreetMap parking (Overpass)",
    "parkplaetze_kombiniert_bw.geojson": "combined parking",
    "strassen_osm_bw.geojson": "OpenStreetMap extract",
    "strassenpunkte_osm_bw.geojson": "OpenStreetMap extract",
    "poi_osm_bw.geojson": "OpenStreetMap extract",
    "umspannwerke_osm_bw.geojson": "OpenStreetMap extract",
    "stromleitungen_osm_bw.geojson": "OpenStreetMap extract",
}
REGISTER_OUTPUTS = ("ladesaeulen.json", "nachfrage_luecke_500m_bw.json")
# Raw files downloaded again every time (never kept in static-raw)
DOWNLOADED_RAW = ("Ladesaeulenregister_*.csv", "parkplaetze_bw_wfs.csv", "baden-wuerttemberg-latest.osm.pbf")
# Large downloads that never change (2020 boundaries, Zensus 2022): kept in static-raw after the first download
CACHED_DOWNLOADS = ("vg250.zip", "zensus2022_bevoelkerung_gitter.zip", "zensus2022_wohnungen_gebaeudetyp.zip",
                    # census attribute grids (extract.CENSUS_ATTRIBUTES)
                    *(f"zensus2022_{name}.zip" for name in (
                        "Durchschnittsalter_in_Gitterzellen", "Anteil_ab_65-jaehrige_in_Gitterzellen",
                        "Anteil_unter_18-jaehrige_in_Gitterzellen", "Durchschnittliche_Haushaltsgroesse_in_Gitterzellen",
                        "Durchschnittliche_Wohnflaeche_je_Bewohner_in_Gitterzellen",
                        "Zensus2022_Durchschn_Nettokaltmiete")))
NOT_IMPORTED = ("historie", "historie_parquet", "quick")  # weekly history (tens of GB) and quick test models
# Model outputs rebuilt with the new data; everything else in model/ is the trained model (RC.model_files)
RESCORED = ["model/candidates.parquet", "model/candidate_features.parquet", "model/cells.parquet",
            "model/cell_features.parquet", "model/candidate_predictions.parquet", "model/cell_predictions.parquet",
            "model/sensitivity.json"]
SCORE_STEPS = ["extract", "prepare", "predict", "optimize", "app_data"]
TRAIN_STEPS = ["analyze", "evaluate", "validate"]  # between prepare and predict
# Code that decides what the page shows; when one of these files changes, the release online is rebuilt
RESULT_CODE = ("params.py", "features.py", "prepare.py", "predict.py", "optimize.py", "app_data.py")


class RefreshError(Exception):
    """A problem that stops the refresh; the current release stays online."""


# ---------------------------------------------------------------------------
# Data folder layout
# ---------------------------------------------------------------------------


class Store:
    """DATA_ROOT: static-raw/, releases/<id>/{data/processed, docs/results, release.json}, current -> releases/<id>."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.static_raw = self.root / "static-raw"
        self.releases = self.root / "releases"
        self.current_link = self.root / "current"
        self.status_file = self.root / "refresh-status.json"
        self.public_status = self.root / "public" / "status.json"

    def current(self) -> Path | None:
        if self.current_link.exists():
            return self.current_link.resolve()
        return None

    def complete_releases(self) -> list[Path]:
        if not self.releases.is_dir():
            return []
        return sorted(p for p in self.releases.iterdir() if p.is_dir() and (p / "release.json").is_file())

    def new_release_dir(self, now: datetime) -> Path:
        self.releases.mkdir(parents=True, exist_ok=True)
        base = now.strftime("%Y-%m-%d_%H%M")
        name, n = base, 2
        while (self.releases / name).exists() or (self.releases / f"{name}.partial").exists():
            name, n = f"{base}_{n}", n + 1
        path = self.releases / f"{name}.partial"
        path.mkdir()
        return path

    def publish(self, release: Path) -> None:
        """Point `current` at the release in one atomic rename (the web server follows the link per request)."""
        tmp = self.root / "current.new"
        if tmp.is_symlink() or tmp.exists():
            tmp.unlink()
        os.symlink(Path("releases") / release.name, tmp, target_is_directory=True)
        os.replace(tmp, self.current_link)

    def manifest(self, release: Path | None) -> dict:
        if release is None or not (release / "release.json").is_file():
            return {}
        return json.loads((release / "release.json").read_text(encoding="utf-8"))

    def read_status(self) -> dict:
        try:
            return json.loads(self.status_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):  # ValueError: damaged file; it must not stop every later refresh
            return {}

    def write_status(self, **changes) -> dict:
        status = {**self.read_status(), **changes}
        write_whole(self.status_file, json.dumps(status, indent=1, ensure_ascii=False))
        current = self.current()
        info = self.manifest(current)
        public = {  # what anyone may see at /status.json: no paths, no error text
            "release": current.name if current else None, "data_updated": data_date(info),
            "register_date": (info.get("register") or {}).get("date"), "model": info.get("model"),
            "last_refresh": status.get("last_attempt"), "last_result": status.get("state"),
            "next_refresh": next_refresh(self, datetime.now(TIMEZONE)), "paused": bool(status.get("paused")),
            "sources_not_updated": info.get("unavailable_sources") or [],
        }
        self.public_status.parent.mkdir(parents=True, exist_ok=True)
        write_whole(self.public_status, json.dumps(public, indent=1))
        return status

    @contextmanager
    def lock(self):
        """Only one refresh at a time (scheduler and a manual run could otherwise collide)."""
        self.root.mkdir(parents=True, exist_ok=True)
        handle = open(self.root / ".refresh.lock", "w")
        try:
            try:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except ImportError:  # Windows (local tests): no lock
                pass
            except OSError:
                raise RefreshError("another refresh is running (lock file DATA_ROOT/.refresh.lock is held)")
            yield
        finally:
            handle.close()


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


class Log:
    """Prints with a timestamp and keeps a copy in logs/refresh-<release>.log."""

    def __init__(self, path: Path | None = None):
        self.file = None
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.file = open(path, "a", encoding="utf-8")

    def __call__(self, message: str, raw: bool = False) -> None:
        line = message if raw else f"[{datetime.now(TIMEZONE):%Y-%m-%d %H:%M:%S}] {message}\n"
        sys.stdout.write(line)
        sys.stdout.flush()
        if self.file:
            self.file.write(line)
            self.file.flush()

    def close(self):
        if self.file:
            self.file.close()


def write_whole(path: Path, text: str) -> None:
    """Write a file in one step: after a power cut there is the old or the new content, never half of it."""
    part = path.with_name(path.name + ".new")
    part.write_text(text, encoding="utf-8")
    os.replace(part, path)


def data_date(manifest: dict) -> str | None:
    """When the data was downloaded or imported. A rebuild with new code keeps this date."""
    return manifest.get("data_created") or manifest.get("created")


def code_fingerprint() -> str:
    digest = hashlib.sha256()
    for name in RESULT_CODE:
        digest.update((SRC / name).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:16]


def copy_tree(source: Path, target: Path) -> None:
    """Full copy (not hard links: the pipeline rewrites files in place, which would change the old release too)."""
    shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*NOT_IMPORTED))


def link_or_copy(source: Path, target: Path) -> None:
    try:
        os.symlink(source, target, target_is_directory=source.is_dir())
    except OSError:  # no symlink right (Windows): copy instead
        (shutil.copytree if source.is_dir() else shutil.copy2)(source, target)


def is_downloaded_raw(name: str) -> bool:
    return any(fnmatch(name, pattern) for pattern in DOWNLOADED_RAW)


def notify(message: str) -> None:
    if not NOTIFY_URL:
        return
    body = json.dumps({"text": message, "content": message}).encode()
    request = urllib.request.Request(NOTIFY_URL, data=body, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(request, timeout=20).close()
    except OSError as error:  # a broken webhook must never stop the refresh
        error_log.log_error("backend:refresh.py", f"notification failed: {error!r}")


def signal_healthcheck(ok: bool, message: str) -> bool:
    """Tell Healthchecks.io how an update ended (https://healthchecks.io/docs/http_api/). True = the signal arrived.

    The address is secret (whoever knows it can send signals), so it never enters the log; error details stay here too.
    """
    if not HEALTHCHECK_URL:
        return False
    try:
        address = HEALTHCHECK_URL.rstrip("/") + ("" if ok else "/fail")
        urllib.request.urlopen(urllib.request.Request(address, data=message.encode()), timeout=20).close()
        return True
    except Exception as error:  # a wrong address or an outage there must never stop the refresh
        reason = getattr(error, "code", None) or type(error).__name__
        error_log.log_error("backend:refresh.py", f"signal to Healthchecks.io failed: {reason}")
        return False


def package_versions() -> dict:
    from importlib.metadata import PackageNotFoundError, version

    found = {"python": platform.python_version()}
    for name in ("scikit-learn", "numpy", "pandas", "geopandas", "pyarrow", "osmium"):
        try:
            found[name] = version(name)
        except PackageNotFoundError:
            pass
    return found


def next_refresh(store: Store, now: datetime) -> str | None:
    """When the scheduler will next refresh (local time), or None when nothing is online or updates are paused."""
    # A refresh may start at any check within the hour REFRESH_HOUR:00-:59 once the release is REFRESH_INTERVAL_DAYS
    # old, at most once per day (a failed attempt is retried the next night, a missed one is caught up)
    created = data_date(store.manifest(store.current()))
    if not created or store.read_status().get("paused"):
        return None
    due = datetime.fromisoformat(created).astimezone(TIMEZONE) + timedelta(days=REFRESH_INTERVAL_DAYS)
    tried_on = store.read_status().get("last_attempt", "")[:10]
    day = max(due, now).date()
    for _ in range(3):
        start = datetime(day.year, day.month, day.day, REFRESH_HOUR, tzinfo=TIMEZONE)
        at = max(start, due, now)
        if at < start + timedelta(hours=1) and day.isoformat() != tried_on:
            return at.isoformat(timespec="minutes")
        day += timedelta(days=1)
    return None


def is_due(store: Store, now: datetime) -> tuple[bool, str]:
    current = store.current()
    if current is None:
        return False, "nothing online yet"
    if store.read_status().get("paused"):
        return False, "updates are paused after a rollback (switch on again: python src/refresh.py resume)"
    when = next_refresh(store, now)
    if when and datetime.fromisoformat(when) <= now:
        return True, f"release {current.name} is older than {REFRESH_INTERVAL_DAYS} days"
    return False, f"next refresh {when}"


def needs_rebuild(store: Store) -> bool:
    """The release online was computed with other code. A rebuild that failed is not repeated with the same code."""
    current, status = store.current(), store.read_status()
    if current is None or status.get("paused"):
        return False
    return code_fingerprint() not in (store.manifest(current).get("code"), status.get("rebuild_failed_with"))


def run_step(step: str, cwd: Path, env: dict, log: Log) -> float:
    """Run src/<step>.py in the release folder (paths in the scripts are relative to it); output goes to the log."""
    log(f"--- step {step}")
    started = time.time()
    process = subprocess.Popen([sys.executable, "-u", str(SRC / f"{step}.py")], cwd=cwd, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                               errors="replace")
    timer = threading.Timer(STEP_TIMEOUT_HOURS * 3600, process.kill)
    timer.start()
    try:
        for line in process.stdout:
            log("    " + line, raw=True)
        code = process.wait()
    finally:
        timer.cancel()
    minutes = (time.time() - started) / 60
    if code != 0:
        raise RefreshError(f"step {step} failed (exit code {code}) after {minutes:.1f} min; see the log above")
    log(f"    {step} done in {minutes:.1f} min")
    return round(minutes, 1)


def delete(processed: Path, names, log: Log, why: str) -> None:
    gone = []
    for name in names:
        for path in (sorted(processed.glob(name)) if "*" in name else [processed / name]):
            if path.is_file():
                path.unlink()
                gone.append(path.relative_to(processed).as_posix())
    if gone:
        log(f"Deleted {len(gone)} files to rebuild ({why}): {', '.join(gone)}")


def model_variant(processed: Path) -> str:
    meta = processed / "model" / "model_meta.json"
    if meta.is_file():
        return json.loads(meta.read_text(encoding="utf-8")).get("main_variant", P.MAIN_VARIANT)
    return P.MAIN_VARIANT


def has_model(processed: Path) -> bool:
    """True if the main model can be loaded; models saved before 23 Dec 2026 (rf_*.joblib) cannot."""
    return (processed / "model" / "model_meta.json").is_file() and \
        (processed / "model" / f"model_{model_variant(processed)}.joblib").is_file()


def file_inventory(processed: Path) -> dict:
    files = {}
    for name in RC.APP_FILES + RC.LAYER_FILES + list(REFRESHED_OUTPUTS) + RESCORED[:-1]:
        path = processed / name
        if path.is_file():
            files[name] = {"bytes": path.stat().st_size, "rows": RC.row_count(path)}
    return files


# ---------------------------------------------------------------------------
# Building, checking and publishing a release
# ---------------------------------------------------------------------------


def checks(release: Path, previous: Path | None, mode: str) -> list[tuple[str, str]]:
    processed = release / "data" / "processed"
    prev_processed = previous / "data" / "processed" if previous else None
    found = RC.check_files(processed) + RC.check_app_version(processed, PROJECT / "app" / "app.js")
    found += RC.check_future_demand(processed) + RC.check_register_in_bw(processed) + RC.check_predictions(processed) + RC.check_sklearn(processed)
    counted = list(REFRESHED_OUTPUTS) + RC.APP_FILES
    if mode == "import":  # new data from the team: differences are expected, so they are only reported
        found += [(RC.WARNING, m) for _, m in RC.check_row_counts(processed, prev_processed, counted, MAX_ROW_DROP)]
        return found
    if mode == "rebuild":  # same data: another number of rows comes from the reviewed code change
        found += [(RC.WARNING, m) for _, m in RC.check_row_counts(processed, prev_processed, counted, MAX_ROW_DROP)]
    else:
        found += RC.check_row_counts(processed, prev_processed, counted, MAX_ROW_DROP)
    found += RC.check_unchanged(processed, prev_processed, RC.TRAINING_FILES, "training data")
    if mode == "retrain":
        found += RC.check_retrained(release / "docs" / "results", previous / "docs" / "results" if previous else None,
                                    model_variant(processed), RETRAIN_MAX_SPEARMAN_DROP,
                                    model_variant(prev_processed) if prev_processed else None)
    else:
        found += RC.check_unchanged(processed, prev_processed, RC.model_files(processed), "the trained model")
    return found


def load_database(processed: Path, release_name: str, log: Log) -> None:
    if not LOAD_DATABASE:
        log("Database: skipped (LOAD_DATABASE=false)")
        return
    if not (os.environ.get("DATABASE_URL") or os.environ.get("DATABASE_URL_UNPOOLED")):
        raise RefreshError("LOAD_DATABASE is on but DATABASE_URL is not set")
    log("Database: loading the release into a staging schema, then replacing the old tables in one transaction")
    command = [sys.executable, "-u", str(SRC / "load_database.py"), "--processed", str(processed), "--website",
               "--release", release_name]
    process = subprocess.run(command, cwd=PROJECT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace")
    for line in process.stdout.splitlines():
        log("    " + line + "\n", raw=True)
    if process.returncode != 0:
        raise RefreshError(f"database load failed (exit code {process.returncode}); the database still holds the "
                           f"previous release")


def write_page_files(processed: Path, log) -> None:
    """Small and compressed copies for the browser. Without them the page works too, only slower."""
    started = time.monotonic()
    try:
        count = PF.write_release(processed)
        log(f"Compressed {count} files for the browser ({time.monotonic() - started:.0f} s)")
    except Exception as error:  # noqa: BLE001 (never a reason to keep a good release offline)
        log(f"WARNING: files for the browser not compressed, the page loads more slowly: {error}")


def add_missing_page_files(store: Store) -> None:
    """For a release that went online before src/page_files.py existed."""
    current = store.current()
    if current is None or PF.complete(current / "data" / "processed"):
        return
    try:
        with store.lock():
            write_page_files(current / "data" / "processed", lambda message: print(message, flush=True))
    except RefreshError:  # a run is going on; it writes the files for its own release
        pass


def finish(store: Store, partial: Path, release_id: str, manifest: dict, problems: list, log: Log,
           use_db: bool) -> Path:
    """Checks passed: name the release, load the database, put it online, clean up."""
    for level, message in problems:
        log(f"{level.upper()}: {message}")
    manifest["checks"] = [{"level": level, "message": message} for level, message in problems]
    (partial / "release.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    errors = [m for level, m in problems if level == RC.ERROR]
    if errors:
        raise RefreshError(f"{len(errors)} check(s) failed: " + " | ".join(errors))
    log("All checks passed")
    write_page_files(partial / "data" / "processed", log)
    release = partial.with_name(release_id)
    partial.rename(release)
    try:
        if use_db:
            load_database(release / "data" / "processed", release.name, log)
        store.publish(release)
    except Exception:
        shutil.rmtree(release, ignore_errors=True)
        raise
    log(f"Release {release.name} is online")
    cleanup(store, release, log)
    return release


def cleanup(store: Store, release: Path, log: Log) -> None:
    """Keep the cached static downloads, delete this run's raw files and all but the newest KEEP_RELEASES releases."""
    raw = release / "data" / "raw"
    if raw.is_dir():
        for name in CACHED_DOWNLOADS:
            path = raw / name
            if path.is_file() and not path.is_symlink() and not (store.static_raw / name).exists():
                store.static_raw.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), store.static_raw / name)
                log(f"Kept {name} in static-raw for the next refresh")
        shutil.rmtree(raw)
    current = store.current()
    releases = store.complete_releases()
    # A release that was rolled back does not take the place of a good one
    keep = [r for r in releases if not store.manifest(r).get("withdrawn")][-max(KEEP_RELEASES, 1):]
    for old in releases:
        if old != current and old not in keep:
            shutil.rmtree(old)
            log(f"Deleted old release {old.name}")
    for partial in store.releases.glob("*.partial"):
        if partial.is_dir():
            shutil.rmtree(partial)


def guarded(store: Store, kind: str, body) -> Path:
    """Run a release build with the lock, a log file, status, notification and clean-up on failure."""
    with store.lock():
        now = datetime.now(TIMEZONE)
        before = store.read_status()
        if shutil.disk_usage(store.root).free < MIN_FREE_GB * 1e9:
            message = f"less than {MIN_FREE_GB:g} GB free in {store.root}"
            error_log.log_error("backend:refresh.py", f"{kind} not started: {message}")
            store.write_status(last_attempt=now.isoformat(timespec="seconds"), state="failed", kind=kind, message=message)
            notify(f"EV charging app: {kind} not started, {message}.")
            signal_healthcheck(False, f"{kind} not started: the disk of the server is almost full")
            raise RefreshError(message)
        partial = store.new_release_dir(now)
        release_id = partial.name.removesuffix(".partial")
        log = Log(LOG_DIR / f"refresh-{release_id}.log")
        store.write_status(last_attempt=now.isoformat(timespec="seconds"), state="running", kind=kind,
                           release=release_id, message="")
        log(f"=== {kind} -> release {release_id} (data folder {store.root})")
        try:
            release = body(partial, release_id, now, log)
        except Exception as error:
            message = str(error) if isinstance(error, RefreshError) else f"{error!r}"
            log(f"FAILED: {message}")
            if not isinstance(error, RefreshError):
                log(traceback.format_exc(), raw=True)
            error_log.log_error("backend:refresh.py", f"{kind} {release_id} failed: {message}")
            shutil.rmtree(partial, ignore_errors=True)
            current = store.current()
            failed_with = {"rebuild_failed_with": code_fingerprint()} if kind == "rebuild" else {}
            store.write_status(state="failed", message=message[:2000], **failed_with)
            notify(f"EV charging app: {kind} {release_id} FAILED, {current.name if current else 'nothing'} stays "
                   f"online. {message[:500]}")
            signal_healthcheck(False, f"{kind} {release_id} failed; details: logs/refresh-{release_id}.log")
            log.close()
            raise
        store.write_status(state="ok", message="", paused=False, rebuild_failed_with=None,
                           last_success=datetime.now(TIMEZONE).isoformat(timespec="seconds"))
        result = f"{kind} done, release {release.name} is online"
        unavailable = store.manifest(release).get("unavailable_sources") if kind != "rebuild" else None
        if unavailable:
            result += f", but these sources could not be updated: {', '.join(unavailable)}"
        notify(f"EV charging app: {result}.")
        # Old data must not look like a success. A rebuild brings no new data, so it only takes back its own alarm
        if kind != "rebuild" or (before.get("kind") == "rebuild" and before.get("state") in ("failed", "interrupted")):
            signal_healthcheck(not unavailable, result)
        log.close()
        return release


def refresh(store: Store, retrain: bool = RETRAIN_MODEL, use_db: bool = True) -> Path:
    """Build a new release from the newest downloads and put it online if it passes every check."""
    previous = store.current()
    if previous is None:
        raise RefreshError("nothing is online yet; import the team's data first: python src/refresh.py import <folder>")
    mode = "retrain" if retrain else "refresh"
    if not retrain and not has_model(previous / "data" / "processed"):
        raise RefreshError(f"release {previous.name} has no model this version can load (rf_*.joblib is the old format); "
                           "import the team's current data folder, or run python src/refresh.py run --retrain")

    def body(partial: Path, release_id: str, now: datetime, log: Log) -> Path:
        processed = partial / "data" / "processed"
        log(f"Copying release {previous.name} as the starting point")
        copy_tree(previous / "data" / "processed", processed)
        if (previous / "docs" / "results").is_dir():
            copy_tree(previous / "docs" / "results", partial / "docs" / "results")
        before = store.manifest(previous)

        # Newest charging register; keep the current one if it is not newer or the page cannot be read
        to_delete = dict(REFRESHED_OUTPUTS)
        # A source that is down after all attempts keeps its file of the release online (download.keep_previous)
        record = partial / "unavailable-sources.txt"
        env = {**os.environ, "PYTHONUNBUFFERED": "1", PREVIOUS_ENV: str(previous / "data" / "processed"),
               UNAVAILABLE_ENV: str(record.resolve())}
        code, unavailable = code_fingerprint(), set()
        register = before.get("register") or {}
        try:
            url, date = discover_register()
            if register.get("date") and date <= register["date"]:
                log(f"Charging register: newest is {date}, same as online; kept")
                for name in REGISTER_OUTPUTS:
                    to_delete.pop(name)
            else:
                log(f"Charging register: new release {date} ({url})")
                register = {"url": url, "date": date}
                env["CHARGERS_URL"] = url
        except (OSError, ValueError) as error:
            log(f"WARNING: could not read the register download page ({error}); the current register is kept")
            unavailable.add(REFRESHED_OUTPUTS["ladesaeulen.json"])
            for name in REGISTER_OUTPUTS:
                to_delete.pop(name)

        delete(processed, to_delete, log, "new downloads")
        delete(processed, RESCORED + ["app/*.json"], log, "scored again with the new data")
        if retrain:
            delete(processed, RC.model_files(processed), log, "retraining")
        link_static_raw(store, processed)

        steps = SCORE_STEPS[:2] + (TRAIN_STEPS if retrain else []) + SCORE_STEPS[2:]
        timings = {step: run_step(step, partial, env, log) for step in steps}
        if record.is_file():
            unavailable |= {REFRESHED_OUTPUTS.get(name, name) for name in record.read_text(encoding="utf-8").split()}
            record.unlink()
        if unavailable:
            log(f"WARNING: sources that could not be updated: {', '.join(sorted(unavailable))}")
        # Byte-identical after a rebuild: the source was down and the file of the release online was kept
        kept = {name: source for name, source in to_delete.items()
                if (processed / name).is_file() and RC.sha256(processed / name) == RC.sha256(previous / "data" / "processed" / name)}
        if kept:
            log(f"WARNING: not refreshed, same as the current release: {', '.join(kept)}")
        processed_meta = json.loads((processed / "model" / "model_meta.json").read_text(encoding="utf-8"))
        manifest = {
            "release": release_id, "created": now.isoformat(timespec="seconds"), "kind": mode,
            "code": code, "based_on": previous.name, "register": register, "steps_minutes": timings,
            "unavailable_sources": sorted(unavailable),
            "model": {"trained": processed_meta.get("generated"), "variant": processed_meta.get("main_variant"),
                      "retrained_now": retrain},
            "refreshed_sources": sorted({s for n, s in to_delete.items() if n not in kept}),
            "kept_files": sorted(kept), "versions": package_versions(),
            "files": file_inventory(processed),
            "frozen_sha256": {name: RC.sha256(processed / name)
                              for name in RC.TRAINING_FILES + RC.model_files(processed) if (processed / name).is_file()},
        }
        return finish(store, partial, release_id, manifest, checks(partial, previous, mode), log, use_db)

    return guarded(store, mode, body)


def link_static_raw(store: Store, processed: Path) -> None:
    raw = processed.parent / "raw"
    raw.mkdir(parents=True)
    for entry in sorted(store.static_raw.iterdir()) if store.static_raw.is_dir() else []:
        if not is_downloaded_raw(entry.name):
            link_or_copy(entry, raw / entry.name)


def rebuild(store: Store, use_db: bool = True) -> Path:
    """New release with the data and the model that are online, computed again with the code that runs now."""
    previous = store.current()
    if previous is None:
        raise RefreshError("nothing is online yet; import the team's data first: python src/refresh.py import <folder>")

    def body(partial: Path, release_id: str, now: datetime, log: Log) -> Path:
        processed = partial / "data" / "processed"
        code, before = code_fingerprint(), store.manifest(previous)
        log(f"Copying release {previous.name}; its data stays, the results are computed with the new code")
        copy_tree(previous / "data" / "processed", processed)
        if (previous / "docs" / "results").is_dir():
            copy_tree(previous / "docs" / "results", partial / "docs" / "results")
        delete(processed, RESCORED + ["app/*.json"], log, "new code")
        link_static_raw(store, processed)
        env = {**os.environ, "PYTHONUNBUFFERED": "1", PREVIOUS_ENV: str(previous / "data" / "processed")}
        timings = {step: run_step(step, partial, env, log) for step in SCORE_STEPS}
        kept = ("register", "model", "refreshed_sources", "kept_files", "unavailable_sources", "frozen_sha256")
        manifest = {
            **{key: before[key] for key in kept if key in before},
            "release": release_id, "created": now.isoformat(timespec="seconds"), "data_created": data_date(before),
            "kind": "rebuild", "code": code, "based_on": previous.name, "steps_minutes": timings,
            "versions": package_versions(), "files": file_inventory(processed),
        }
        return finish(store, partial, release_id, manifest, checks(partial, previous, "rebuild"), log, use_db)

    return guarded(store, "rebuild", body)


def import_release(store: Store, folder: Path, retrain: bool = False, use_db: bool = True) -> Path:
    """First release (or a new one with new training data) from a team data folder: data/raw + data/processed."""
    folder = Path(folder)
    data = folder / "data" if (folder / "data" / "processed").is_dir() else folder
    if not (data / "processed").is_dir():
        raise RefreshError(f"{folder} has no processed/ (or data/processed/) folder")
    previous = store.current()

    def body(partial: Path, release_id: str, now: datetime, log: Log) -> Path:
        processed = partial / "data" / "processed"
        log(f"Importing {data / 'processed'} (without the weekly history)")
        copy_tree(data / "processed", processed)
        results = data.parent / "docs" / "results"
        copy_tree(results if results.is_dir() else PROJECT / "docs" / "results", partial / "docs" / "results")
        store.static_raw.mkdir(parents=True, exist_ok=True)
        if (data / "raw").is_dir():
            for entry in sorted((data / "raw").iterdir()):
                target = store.static_raw / entry.name
                if is_downloaded_raw(entry.name) or entry.name in NOT_IMPORTED:
                    continue
                if entry.is_dir():
                    copy_tree(entry, target)
                elif not target.exists() or target.stat().st_size != entry.stat().st_size:
                    shutil.copy2(entry, target)
            log(f"Static inputs in {store.static_raw}: {', '.join(sorted(p.name for p in store.static_raw.iterdir()))}")
        missing_training = [n for n in RC.TRAINING_FILES + RC.INPUT_FILES if not (processed / n).is_file()]
        if missing_training:
            raise RefreshError(f"the data folder is incomplete: {', '.join(missing_training)} missing. These are built "
                               f"on a team computer (src/extract_occupancy.py, src/extract_profile.py, "
                               f"src/build_future_factors.py) and shared in the team's data folder; copy them into {data / 'processed'} and import again")
        if retrain:
            delete(processed, RC.model_files(processed), log, "retraining")
            log("The model is trained now (~20-60 min)")
        else:  # never train because of an upload that is not complete: the page would show another model
            forest = f"model/model_{model_variant(processed)}.joblib"
            missing_model = [n for n in RC.MODEL_FILES + [forest] if not (processed / n).is_file()]
            if missing_model:
                raise RefreshError(f"the trained model is incomplete: {', '.join(missing_model)} missing. Is the upload "
                                   f"finished? To train a new model on purpose, add --retrain")
            log("Trained model found: kept, candidates and cells are scored with it")
        env = {**os.environ, "PYTHONUNBUFFERED": "1"}
        register = {}
        if not (processed / "ladesaeulen.json").is_file():
            try:
                url, date = discover_register()
                env["CHARGERS_URL"], register = url, {"url": url, "date": date}
            except (OSError, ValueError) as error:
                log(f"WARNING: register page not readable ({error}); extract.py tries again")
        else:
            match = re.search(r"(\d{4}-\d{2}-\d{2})", " ".join(p.name for p in (data / "raw").glob("Ladesaeulenregister_*")))
            register = {"url": None, "date": match.group(1) if match else None}
        raw = processed.parent / "raw"
        raw.mkdir(parents=True)
        for entry in sorted(store.static_raw.iterdir()):
            link_or_copy(entry, raw / entry.name)

        steps = SCORE_STEPS[:2] + (TRAIN_STEPS if retrain else []) + SCORE_STEPS[2:]
        timings = {step: run_step(step, partial, env, log) for step in steps}
        meta = json.loads((processed / "model" / "model_meta.json").read_text(encoding="utf-8"))
        manifest = {
            "release": release_id, "created": now.isoformat(timespec="seconds"), "kind": "import",
            "based_on": previous.name if previous else None, "imported_from": str(folder), "register": register,
            "steps_minutes": timings,
            "model": {"trained": meta.get("generated"), "variant": meta.get("main_variant"), "retrained_now": retrain},
            "versions": package_versions(), "files": file_inventory(processed),
            "frozen_sha256": {name: RC.sha256(processed / name)
                              for name in RC.TRAINING_FILES + RC.model_files(processed) if (processed / name).is_file()},
        }
        return finish(store, partial, release_id, manifest, checks(partial, previous, "import"), log, use_db)

    return guarded(store, "import", body)


def rollback(store: Store, use_db: bool = True) -> Path:
    with store.lock():
        current = store.current()
        older = [r for r in store.complete_releases()
                 if current is not None and r.name < current.name and not store.manifest(r).get("withdrawn")]
        if not older:
            raise RefreshError("there is no older release to go back to")
        target = older[-1]
        problems = RC.check_app_version(target / "data" / "processed", PROJECT / "app" / "app.js")
        if any(level == RC.ERROR for level, _ in problems):
            raise RefreshError(f"release {target.name} does not fit the page of the current code, so the page would not "
                               f"open; put the older code online first: {problems[0][1]}")
        log = Log(LOG_DIR / f"rollback-{target.name}.log")
        if use_db:
            load_database(target / "data" / "processed", target.name, log)
        store.publish(target)
        log(f"Rolled back: {target.name} is online again (was {current.name})")
        manifest = {**store.manifest(current), "withdrawn": datetime.now(TIMEZONE).isoformat(timespec="seconds")}
        write_whole(current / "release.json", json.dumps(manifest, indent=1, ensure_ascii=False))
        # Without the pause, the next check would build the same release again: the older data is due for a refresh
        store.write_status(state="ok", message=f"rolled back from {current.name}", paused=True)
        log("Automatic updates are paused. When the cause is fixed: python src/refresh.py resume")
        notify(f"EV charging app: rolled back to release {target.name}. Automatic updates are paused.")
        return target


def print_status(store: Store) -> None:
    current = store.current()
    print(f"Data folder: {store.root}")
    for release in store.complete_releases():
        info = store.manifest(release)
        mark = "* online" if release == current else ""
        print(f"  {release.name:<20} {info.get('kind', ''):<8} register {str((info.get('register') or {}).get('date')):<11}"
              f" model {str((info.get('model') or {}).get('trained')):<21} {mark}")
    status = store.read_status()
    print(f"Last run: {status.get('kind')} {status.get('release')} at {status.get('last_attempt')}: {status.get('state')}"
          + (f" ({status.get('message')})" if status.get("message") else ""))
    if status.get("paused"):
        print("Automatic updates are PAUSED after a rollback. Switch on again: python src/refresh.py resume")
    else:
        print(f"Next refresh: {next_refresh(store, datetime.now(TIMEZONE)) or 'after the first import'}")


def recover_interrupted(store: Store) -> bool:
    """A run killed from outside (out of memory, container restart, server reboot) cannot clean up after itself: its
    status stays "running" and its .partial folder stays on disk. When no run holds the lock, both are cleared here.
    The release online was never touched by such a run."""
    if store.read_status().get("state") != "running":
        return False
    try:
        with store.lock():
            for partial in sorted(store.releases.glob("*.partial")) if store.releases.is_dir() else []:
                shutil.rmtree(partial, ignore_errors=True)
            name, current = store.read_status().get("release"), store.current()
            if name and (store.releases / name).is_dir() and (current is None or current.name != name):
                shutil.rmtree(store.releases / name)  # complete, but killed before it went online
            message = ("the last run stopped without finishing (out of memory, container restart or reboot); "
                       "its unfinished release was deleted, the release online is unchanged")
            store.write_status(state="interrupted", message=message)
    except RefreshError:  # a run is going on right now
        return False
    error_log.log_error("backend:refresh.py", message)
    notify(f"EV charging app: {message}.")
    signal_healthcheck(False, "an update was interrupted; details: logs/error.log")
    print(f"Scheduler: {message}", flush=True)
    return True


def folder_state(folder: Path) -> tuple:
    """Changes while files are still being copied into the folder."""
    files = [p.stat() for p in folder.rglob("*") if p.is_file()]
    return len(files), sum(f.st_size for f in files), max((f.st_mtime for f in files), default=0)


def scheduler_check(store: Store, upload: tuple | None = None) -> tuple | None:
    """One look at the clock. Returns the state of a folder that waits for its import, for the next check."""
    recover_interrupted(store)
    now = datetime.now(TIMEZONE)
    if store.current() is None:
        seed = Path(AUTO_IMPORT_DIR) if AUTO_IMPORT_DIR else None
        if seed is None or not any((seed / sub).is_dir() for sub in ("processed", "data/processed")):
            print(f"Nothing online yet: put the team's data folder into {AUTO_IMPORT_DIR or 'AUTO_IMPORT_DIR'} "
                  f"or run: python src/refresh.py import <folder>", flush=True)
            return None
        if store.read_status().get("last_attempt", "")[:10] == now.date().isoformat():
            return None  # a failed import is tried again the next day, not every 15 min
        state = folder_state(seed)
        if state != upload:
            print(f"Nothing online yet: {seed} is imported at the next check if no file changes until then", flush=True)
            return state
        print(f"Nothing online yet: importing {seed}", flush=True)
        import_release(store, seed)
        return None
    add_missing_page_files(store)
    due, why = is_due(store, now)
    if due:
        print(f"Refresh due: {why}", flush=True)
        refresh(store)
    elif needs_rebuild(store):
        print("The code that computes the results changed: rebuilding the release that is online", flush=True)
        rebuild(store)
    store.write_status()  # keeps /status.json's next refresh current
    return None


def schedule(store: Store) -> None:
    """Loop of the scheduler container: at most one attempt per day, at REFRESH_HOUR, when a refresh is due."""
    print(f"Scheduler: refresh every {REFRESH_INTERVAL_DAYS} days at {REFRESH_HOUR:02d}:00 ({TIMEZONE}); "
          f"data in {store.root}", flush=True)
    store.root.mkdir(parents=True, exist_ok=True)
    upload = None
    while True:
        try:
            upload = scheduler_check(store, upload)
        except Exception as error:  # already logged and reported; try again on a later day
            print(f"Scheduler: {error}", flush=True)
        time.sleep(CHECK_EVERY_SECONDS)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Data refresh and releases of the hosted app (docs/deployment.md).")
    commands = parser.add_subparsers(dest="command", required=True)
    imp = commands.add_parser("import", help="new release from a team data folder")
    imp.add_argument("folder", type=Path)
    imp.add_argument("--retrain", action="store_true", help="train the model again instead of using the one in the folder")
    imp.add_argument("--no-db", action="store_true", help="do not load the database")
    run = commands.add_parser("run", help="refresh now")
    run.add_argument("--retrain", action="store_true", default=RETRAIN_MODEL, help="retrain the model (gated)")
    run.add_argument("--no-db", action="store_true", help="do not load the database")
    again = commands.add_parser("rebuild", help="compute the release that is online again with the current code")
    again.add_argument("--no-db", action="store_true", help="do not load the database")
    commands.add_parser("resume", help="switch automatic updates on again after a rollback")
    commands.add_parser("schedule", help="scheduler loop (the container's command)")
    commands.add_parser("status", help="releases and last result")
    back = commands.add_parser("rollback", help="put the previous release online again")
    back.add_argument("--no-db", action="store_true")
    commands.add_parser("load-db", help="copy the release that is online into the database again")
    commands.add_parser("test-signal", help="send a test signal to Healthchecks.io")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")

    store = Store(DATA_ROOT)
    try:
        if args.command == "import":
            import_release(store, args.folder, retrain=args.retrain, use_db=not args.no_db)
        elif args.command == "run":
            refresh(store, retrain=args.retrain, use_db=not args.no_db)
        elif args.command == "rebuild":
            rebuild(store, use_db=not args.no_db)
        elif args.command == "resume":
            store.write_status(paused=False)
            print_status(store)
        elif args.command == "schedule":
            schedule(store)
        elif args.command == "status":
            print_status(store)
        elif args.command == "rollback":
            rollback(store, use_db=not args.no_db)
        elif args.command == "load-db":
            current = store.current()
            if current is None:
                raise RefreshError("nothing is online")
            load_database(current / "data" / "processed", current.name, Log())
        elif args.command == "test-signal":
            if not HEALTHCHECK_URL:
                raise RefreshError("HEALTHCHECK_URL is not set in .env")
            if not signal_healthcheck(True, "test signal"):
                raise RefreshError("the signal did not arrive; check HEALTHCHECK_URL (reason in logs/error.log)")
            print("The signal arrived at Healthchecks.io.")
    except RefreshError as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
