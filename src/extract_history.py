"""Download the MobiData BW charging-station history and convert it to one Parquet file per ISO week.

Source: https://mobidata-bw.de/en/dataset/e-ladesaulen (history of the live status feed, from 28 Jan 2026).
The platform publishes a gzip CSV per ISO week and one per day. Both cut at local midnight
(Europe/Berlin), so the seven daily files of a week hold the same rows as the weekly file.

Steps (each skips what already exists, so the script can be rerun at any time to add new weeks):

1. Weekly files -> data/raw/historie/{YYYYWW}_ladesaeulen_woche.csv.gz
2. A week missing from the weekly archive is rebuilt from its seven daily files
   (data/raw/historie/{YYYYMMDD}_ladesaeulen.csv.gz), if all seven exist. Otherwise the week stays a gap.
3. Each week is converted to data/processed/historie_parquet/{YYYYWW}.parquet. All columns are stored as
   strings (as in the first conversion; the readers cast what they need). The column set changes between
   weeks (24, 23, then 29 columns); each file keeps the columns of its own week.
4. data/raw/historie/manifest.json records per week: source (weekly / daily), remote size and date,
   row count, or why the week is missing.

Usage:
    python src/extract_history.py                         # all weeks from 2026-W05 to the last complete week
    python src/extract_history.py --start 2026-10-01      # only weeks from this date
    python src/extract_history.py --refresh               # also download again weeks the platform republished
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import argparse
import email.utils
import gzip
import json
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as pv
import pyarrow.parquet as pq

RESOURCE = "89fb3a0b-cc42-48a6-b17a-8f1b46abccf1"
WEEK_URL = "https://mobidata-bw.de/daten/historisierung/woche/{year}/{name}_" + RESOURCE + ".csv.gz"
DAY_URL = "https://mobidata-bw.de/daten/historisierung/tag/{year}/{name}_" + RESOURCE + ".csv.gz"

RAW_DIR = Path("data/raw/historie")
PARQUET_DIR = Path("data/processed/historie_parquet")
MANIFEST = RAW_DIR / "manifest.json"
FIRST_DAY = date(2026, 1, 26)  # Monday of ISO week 2026-W05, the first published week
SNAPSHOT_DAY = date(2026, 10, 18)  # single-day snapshot for the map layer (extract.save_historic_stations)


# ---------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------
def _remote_info(url):
    """(size in bytes, last-modified ISO string) of a remote file, or None if it does not exist."""
    request = urllib.request.Request(url, method="HEAD")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            modified = email.utils.parsedate_to_datetime(response.headers["Last-Modified"]).isoformat()
            return int(response.headers["Content-Length"]), modified
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def _download(url, path, info, entry, refresh):
    """Download url to path unless a complete copy exists. Returns True if the file is new or changed."""
    size, modified = info
    unchanged = path.exists() and path.stat().st_size == size
    if unchanged and not (refresh and entry.get("remote_modified") not in (None, modified)):
        return False
    part = path.with_name(path.name + ".part")
    for attempt in range(3):
        try:
            urllib.request.urlretrieve(url, part)
            break
        except (urllib.error.URLError, ConnectionError, TimeoutError) as error:
            if attempt == 2:
                raise
            print(f"  retry {path.name}: {error}")
    if part.stat().st_size != size:
        raise IOError(f"{path.name}: got {part.stat().st_size} bytes, expected {size}")
    part.replace(path)
    return True


def _weeks(start, end):
    """ISO weeks (year, week, monday) from the week of start to the week of end."""
    monday = start - timedelta(days=start.weekday())
    while monday <= end:
        year, week, _ = monday.isocalendar()
        yield year, week, monday
        monday += timedelta(days=7)


def _last_complete_day():
    # A week is published after it ends (Monday early morning); the current week is never complete
    today = date.today()
    return today - timedelta(days=today.weekday() + 1)


def fetch_week(year, week, monday, manifest, refresh=False):
    """Make sure the raw files of one week are on disk; update its manifest entry. Returns the entry."""
    name = f"{year}{week:02d}"
    entry = manifest.get(name, {})
    info = _remote_info(WEEK_URL.format(year=year, name=name))
    if info:
        path = RAW_DIR / f"{name}_ladesaeulen_woche.csv.gz"
        changed = _download(WEEK_URL.format(year=year, name=name), path, info, entry, refresh)
        # Keep the date of the copy on disk: a newer remote date is what --refresh looks for
        modified = info[1] if changed else entry.get("remote_modified", info[1])
        new = {"source": "weekly", "files": [path.name], "remote_bytes": info[0], "remote_modified": modified}
        if changed or entry.get("files") != new["files"]:
            print(f"week {name}: weekly file {'downloaded' if changed else 'present'} ({info[0] / 1e6:,.0f} MB)")
            entry = {"changed": True}
        entry.update(new)
    else:
        days = [monday + timedelta(days=i) for i in range(7)]
        infos = [_remote_info(DAY_URL.format(year=d.year, name=d.strftime("%Y%m%d"))) for d in days]
        missing = [d.isoformat() for d, i in zip(days, infos) if i is None]
        if missing:
            print(f"week {name}: no weekly file, daily files missing for {', '.join(missing)} -> gap")
            manifest[name] = {"source": "missing", "missing_days": missing,
                              "checked": datetime.now().astimezone().isoformat(timespec="seconds")}
            return manifest[name]
        files, changed, dates = [], False, dict(entry.get("file_dates", {}))
        for d, i in zip(days, infos):
            path = RAW_DIR / f"{d:%Y%m%d}_ladesaeulen.csv.gz"
            new_file = _download(DAY_URL.format(year=d.year, name=d.strftime("%Y%m%d")), path, i,
                                 {"remote_modified": dates.get(path.name)}, refresh)
            dates[path.name] = i[1] if new_file else dates.get(path.name, i[1])
            changed |= new_file
            files.append(path.name)
        if changed or entry.get("files") != files:
            print(f"week {name}: rebuilt from 7 daily files")
            entry = {"changed": True}
        entry.update({"source": "daily", "files": files, "remote_bytes": sum(i[0] for i in infos),
                      "remote_modified": max(dates[f] for f in files), "file_dates": {f: dates[f] for f in files}})
    manifest[name] = entry
    return entry


# ---------------------------------------------------------------------------
# Conversion
# ---------------------------------------------------------------------------
def _split_header(path):
    """Column names of a gzip CSV (first line, parsed with the CSV reader so quoted names work)."""
    with gzip.open(path, "rb") as file:
        first = file.readline()
    return pv.read_csv(pa.BufferReader(first)).column_names


def convert_week(name, entry):
    """Write data/processed/historie_parquet/{name}.parquet from the week's raw file(s); all columns as strings."""
    out = PARQUET_DIR / f"{name}.parquet"
    if out.exists() and not entry.get("changed"):
        return
    files = [RAW_DIR / f for f in entry["files"]]
    headers = [_split_header(f) for f in files]
    columns = list(dict.fromkeys(c for h in headers for c in h))  # union, in order of appearance
    schema = pa.schema([(c, pa.string()) for c in columns])
    PARQUET_DIR.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    rows = 0
    with pq.ParquetWriter(part, schema) as writer:
        for path, header in zip(files, headers):
            reader = pv.open_csv(
                path,
                read_options=pv.ReadOptions(block_size=64 << 20),
                parse_options=pv.ParseOptions(newlines_in_values=True),
                convert_options=pv.ConvertOptions(column_types={c: pa.string() for c in header}),
            )
            for batch in reader:
                # Daily files of one week could differ in columns: add the missing ones as empty
                arrays = [batch.column(c) if c in header else pa.nulls(batch.num_rows, pa.string()) for c in columns]
                writer.write_batch(pa.RecordBatch.from_arrays(arrays, schema=schema))
                rows += batch.num_rows
    part.replace(out)
    entry.update({"rows": rows, "columns": len(columns), "parquet_bytes": out.stat().st_size})
    entry.pop("changed", None)
    print(f"week {name}: {rows:,} rows, {len(columns)} columns -> {out}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def _load_manifest():
    return json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}


def _save_manifest(manifest):
    MANIFEST.write_text(json.dumps(dict(sorted(manifest.items())), indent=1), encoding="utf-8")


def download_snapshot_day(day=SNAPSHOT_DAY):
    """Single-day file used for the historic station map layer (extract.save_historic_stations)."""
    path = RAW_DIR / f"{day:%Y%m%d}_ladesaeulen.csv.gz"
    url = DAY_URL.format(year=day.year, name=day.strftime("%Y%m%d"))
    info = _remote_info(url)
    if info is None:
        print(f"daily snapshot {day} is not published (any more); {path.name} must be copied from a teammate")
        return
    if _download(url, path, info, {}, refresh=False):
        print(f"daily snapshot {day} downloaded")


def update_history(start=FIRST_DAY, end=None, refresh=False):
    """Download, gap-fill and convert every week from start to end (default: last complete week)."""
    end = end or _last_complete_day()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    manifest = _load_manifest()
    for year, week, monday in _weeks(start, end):
        entry = fetch_week(year, week, monday, manifest, refresh)
        _save_manifest(manifest)  # after every week, so an interrupted run loses nothing
        if entry["source"] != "missing":
            convert_week(f"{year}{week:02d}", entry)
            _save_manifest(manifest)
    download_snapshot_day()
    gaps = [k for k, v in manifest.items() if v["source"] == "missing"]
    filled = [k for k, v in manifest.items() if v["source"] == "daily"]
    print(f"{len(manifest) - len(gaps)} weeks available ({len(filled)} rebuilt from daily files: {filled}); "
          f"gaps: {gaps or 'none'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--start", type=date.fromisoformat, default=FIRST_DAY)
    parser.add_argument("--end", type=date.fromisoformat, default=None)
    parser.add_argument("--refresh", action="store_true", help="download again weeks republished by the platform")
    args = parser.parse_args()
    update_history(args.start, args.end, args.refresh)


if __name__ == "__main__":
    main()
