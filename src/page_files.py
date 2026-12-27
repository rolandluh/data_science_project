"""Smaller and ready-compressed copies of the files the pages download, so the website loads faster.

Usage: python src/page_files.py    ->  data/processed/app/borders.geojson (last step of src/run_pipeline.py)

1. borders.geojson: the outlines the recommender draws. It needs the 44 districts and Baden-Württemberg, not all 16
   states, and no more than 4 decimals (at most about 7 m off; the source is a map at 1:250,000). Without this file the
   page reads kreise_bw.geojson and laender.geojson instead.
2. <file>.gz next to every file the pages read, on the server only (called by src/refresh.py). The web server sends
   these (deploy/Caddyfile, "@compressed"); without them it compresses the same file again for every visitor.

Nothing here changes results. The file is therefore not part of refresh.RESULT_CODE: a change does not make the server
compute the release again.
"""
from __future__ import annotations

import gzip
import json
import os
import shutil
from pathlib import Path

import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import params as P
import release_checks as RC

BORDERS = "app/borders.geojson"
DECIMALS = 4  # degrees
STATE_AGS = "08"  # Baden-Württemberg
COMPRESSED = RC.APP_FILES + RC.LAYER_FILES + [BORDERS]


def round_ring(ring: list) -> list:
    """Rounded points without repetitions. Neighbours share their border points, so both sides stay identical."""
    points = []
    for lon, lat, *_ in ring:
        point = [round(lon, DECIMALS), round(lat, DECIMALS)]
        if not points or point != points[-1]:
            points.append(point)
    return points


def round_geometry(geometry: dict) -> dict:
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    rounded = [[ring for ring in map(round_ring, polygon) if len(ring) >= 4] for polygon in polygons]
    return {"type": "MultiPolygon", "coordinates": [polygon for polygon in rounded if polygon]}


def write_borders(processed: Path) -> Path:
    districts = json.loads((processed / "kreise_bw.geojson").read_text(encoding="utf-8"))["features"]
    states = json.loads((processed / "laender.geojson").read_text(encoding="utf-8"))["features"]
    state = next(f for f in states if f["properties"].get("AGS") == STATE_AGS)
    payload = {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "properties": {"AGS": f["properties"]["AGS"]},
                      "geometry": round_geometry(f["geometry"])} for f in districts],
        "state": round_geometry(state["geometry"]),
    }
    out = processed / BORDERS
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".new")
    part.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    os.replace(part, out)
    return out


def compressed(path: Path) -> Path:
    return path.with_name(path.name + ".gz")


def compress(path: Path) -> None:
    target = compressed(path)
    part = target.with_name(target.name + ".new")  # visitors never get half a file
    with open(path, "rb") as source, gzip.open(part, "wb", compresslevel=6) as out:
        shutil.copyfileobj(source, out, 1 << 20)
    os.replace(part, target)


def write_release(processed: Path) -> int:
    """Everything for one release. Old .gz files go first: a copy that does not fit its file must never be sent."""
    for name in COMPRESSED:
        compressed(processed / name).unlink(missing_ok=True)
    write_borders(processed)
    files = [processed / name for name in COMPRESSED if (processed / name).is_file()]
    for path in files:
        compress(path)
    return len(files)


def complete(processed: Path) -> bool:
    """False for a release from before this file existed, or when writing the files was interrupted."""
    return (processed / BORDERS).is_file() and all(
        compressed(processed / name).is_file() for name in COMPRESSED if (processed / name).is_file())


def main():
    out = P.PROCESSED / BORDERS
    sources = [P.PROCESSED / "kreise_bw.geojson", P.PROCESSED / "laender.geojson"]
    missing = [path.as_posix() for path in sources if not path.is_file()]
    if missing:
        raise SystemExit(f"{', '.join(missing)} missing: run python src/extract.py first")
    if out.is_file():
        print(f"{out} exists, skipping")
        return
    write_borders(P.PROCESSED)
    print(f"Saved {out} ({out.stat().st_size / 1e6:.1f} MB; "
          f"the two source files have {sum(p.stat().st_size for p in sources) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
