"""Checks a data release must pass before src/refresh.py publishes it (website and database).

A release is one complete data/processed folder. It is published only when every check passes; otherwise the
current release stays online and the problem is reported. Every check returns (level, message) with level "error"
(blocks publishing) or "warning" (reported only). Thresholds are in the settings block of src/refresh.py.

Checks:
1. every file the pages and the model need (also the future demand workbook) is there, the page uses the demand
   factors of all districts, and every JSON / GeoJSON file can be read;
2. the page files have the data version app/app.js expects (otherwise the page refuses them);
3. no refreshed file lost more than MAX_ROW_DROP of its rows against the current release (a broken download);
4. the charging stations of the new register lie in Baden-Württemberg;
5. predicted occupancy is a number between 0 and 1;
6. the training data and, unless the model was retrained on purpose, the trained model are byte-identical to the
   current release (the refresh must never change them by accident);
7. the installed scikit-learn is the version the model was trained with (a saved forest may load differently);
8. after a retraining: the new model ranks sites at least as well as the current one, within a tolerance.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

ERROR, WARNING = "error", "warning"

# Files the recommender page (app/app.js FILES) reads
APP_FILES = [f"app/{name}.json" for name in
             ("candidates", "cells", "stations", "overused", "sizing", "scenarios", "defaults", "places")]
# Layers the data explorer (explorer/) and the page outlines read
LAYER_FILES = [
    "kreise_bw.geojson", "laender.geojson", "ladesaeulen.json", "historie_bw.geojson", "bevoelkerung_500m.json",
    "einkommen_500m_bw.json", "ev_anteil_5km_bw.geojson", "ev_bevoelkerung_500m_bw.json",
    "nachfrage_luecke_500m_bw.json", "parkplaetze_kombiniert_bw.geojson", "poi_osm_bw.geojson",
    "strassen_osm_bw.geojson", "strassenpunkte_osm_bw.geojson", "umspannwerke_osm_bw.geojson",
    "verkehr_svz_bw.geojson",
]
# Training data: built from the ~44 GB weekly history on a team computer, never on the server (docs/deployment.md)
TRAINING_FILES = [
    "auslastung_taeglich_bw.parquet", "auslastung_stationen_bw.parquet", "historie_bw.geojson",
    "auslastung_stundenprofil_bw.json", "virtuelle_standorte_bw.parquet",
]
# Added by hand: demand factors per district (src/build_future_factors.py). Without it the optimizer only warns and
# falls back to a flat growth rate, which changes the recommendations, so a release must have it.
INPUT_FILES = ["future_demand_now_bw.xlsx"]
DISTRICTS = 44  # city and rural districts of Baden-Württemberg
# The trained model and the tables it was trained and validated on (src/analyze.py, src/validate.py)
MODEL_FILES = [
    "model/model_meta.json", "model/sites.parquet", "model/site_features.parquet", "model/cv_predictions.parquet",
    "model/cv_tuning.json", "model/validation.json",
]
FINAL_TEST_FILES = ["model/newsite.parquet", "model/newsite_tuning.json"]  # only after python src/analyze.py --final-test
BW_LAT, BW_LON = (47.4, 49.9), (7.4, 10.6)  # generous box around Baden-Württemberg
MAX_OUTSIDE_BW = 0.01  # share of register rows allowed outside the box


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def model_files(processed: Path) -> list[str]:
    """MODEL_FILES plus every saved model (model_<variant>.joblib) and the new-site test, if it was run."""
    models = sorted(f"model/{p.name}" for p in (processed / "model").glob("model_*.joblib"))
    return MODEL_FILES + models + [name for name in FINAL_TEST_FILES if (processed / name).is_file()]


def row_count(path: Path) -> int | None:
    """Rows of a data file: GeoJSON features, {"rows": [...]}, a JSON list, or Parquet rows. None if not a table."""
    if path.suffix == ".parquet":
        import pyarrow.parquet as pq

        return pq.ParquetFile(path).metadata.num_rows
    if path.suffix not in (".json", ".geojson"):
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        for key in ("features", "rows"):
            if isinstance(data.get(key), list):
                return len(data[key])
    return None


def app_data_version(app_js: Path) -> int | None:
    match = re.search(r"const\s+DATA_VERSION\s*=\s*(\d+)", app_js.read_text(encoding="utf-8"))
    return int(match.group(1)) if match else None


def check_files(processed: Path) -> list[tuple[str, str]]:
    results = []
    needed = APP_FILES + LAYER_FILES + TRAINING_FILES + INPUT_FILES + MODEL_FILES
    missing = [name for name in needed if not (processed / name).is_file()]
    if missing:
        results.append((ERROR, f"missing files: {', '.join(missing)}"))
    if not list((processed / "model").glob("model_*.joblib")):
        results.append((ERROR, "no trained model (model/model_*.joblib)"))
    for path in sorted(processed.glob("*.json")) + sorted(processed.glob("*.geojson")) + \
            sorted(processed.glob("app/*.json")) + sorted(processed.glob("model/*.json")):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as error:
            results.append((ERROR, f"{path.relative_to(processed).as_posix()} is not valid JSON: {error}"))
    return results


def check_app_version(processed: Path, app_js: Path) -> list[tuple[str, str]]:
    expected = app_data_version(app_js)
    if expected is None:
        return [(WARNING, f"no DATA_VERSION found in {app_js}, page file versions not checked")]
    wrong = []
    for name in APP_FILES:
        path = processed / name
        if path.is_file():
            version = json.loads(path.read_text(encoding="utf-8")).get("meta", {}).get("version")
            if version != expected:
                wrong.append(f"{name} (version {version})")
    if wrong:
        return [(ERROR, f"page files with a data version other than {expected} (app/app.js): {', '.join(wrong)}")]
    return []


def check_future_demand(processed: Path) -> list[tuple[str, str]]:
    """The page must use the demand factors of every district, not the flat growth rate."""
    path = processed / "app" / "scenarios.json"
    if not path.is_file():
        return []
    factors = json.loads(path.read_text(encoding="utf-8")).get("factors") or {}
    if len(factors) != DISTRICTS:
        return [(ERROR, f"app/scenarios.json has future demand factors for {len(factors)} of {DISTRICTS} districts; "
                        f"check {INPUT_FILES[0]}")]
    return []


def check_row_counts(processed: Path, previous: Path | None, names: list[str], max_drop: float) -> list[tuple[str, str]]:
    if previous is None:
        return []
    results = []
    for name in names:
        new_path, old_path = processed / name, previous / name
        if not (new_path.is_file() and old_path.is_file()):
            continue
        new, old = row_count(new_path), row_count(old_path)
        if not old or new is None:
            continue
        if new < (1 - max_drop) * old:
            results.append((ERROR, f"{name}: {new:,} rows, {1 - new / old:.0%} fewer than the current release "
                                   f"({old:,}); more than {max_drop:.0%} looks like a broken download"))
        elif new > 1.5 * old:
            results.append((WARNING, f"{name}: {new:,} rows, {new / old - 1:.0%} more than the current release ({old:,})"))
    return results


def check_register_in_bw(processed: Path) -> list[tuple[str, str]]:
    path = processed / "ladesaeulen.json"
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    columns = data.get("columns", [])
    if "Breitengrad" not in columns or "Längengrad" not in columns:
        return [(ERROR, "ladesaeulen.json has no Breitengrad / Längengrad columns (register format changed?)")]
    lat_i, lon_i = columns.index("Breitengrad"), columns.index("Längengrad")
    rows = data.get("rows", [])
    if not rows:
        return [(ERROR, "ladesaeulen.json has no rows")]
    outside = sum(1 for row in rows if not (isinstance(row[lat_i], (int, float)) and isinstance(row[lon_i], (int, float))
                                            and BW_LAT[0] <= row[lat_i] <= BW_LAT[1] and BW_LON[0] <= row[lon_i] <= BW_LON[1]))
    if outside > MAX_OUTSIDE_BW * len(rows):
        return [(ERROR, f"ladesaeulen.json: {outside:,} of {len(rows):,} stations lie outside Baden-Württemberg")]
    return []


def check_predictions(processed: Path) -> list[tuple[str, str]]:
    path = processed / "model" / "candidate_predictions.parquet"
    if not path.is_file():
        return [(ERROR, "model/candidate_predictions.parquet is missing")]
    import pyarrow.parquet as pq

    occ = pq.read_table(path, columns=["occ"]).column("occ").to_pylist()
    bad = sum(1 for v in occ if v is None or not math.isfinite(v) or not 0 <= v <= 1)
    if not occ:
        return [(ERROR, "model/candidate_predictions.parquet has no rows")]
    if bad:
        return [(ERROR, f"{bad:,} of {len(occ):,} predicted occupancies are missing or outside 0..1")]
    return []


def check_unchanged(processed: Path, previous: Path | None, names: list[str], what: str) -> list[tuple[str, str]]:
    """The listed files must be byte-identical to the current release."""
    if previous is None:
        return []
    changed = [name for name in names
               if (processed / name).is_file() and (previous / name).is_file()
               and sha256(processed / name) != sha256(previous / name)]
    if changed:
        return [(ERROR, f"{what} changed during the refresh, which must not happen: {', '.join(changed)}")]
    return []


def check_sklearn(processed: Path) -> list[tuple[str, str]]:
    path = processed / "model" / "model_meta.json"
    if not path.is_file():
        return []
    import sklearn

    trained = json.loads(path.read_text(encoding="utf-8")).get("sklearn")
    if trained and trained != sklearn.__version__:
        return [(ERROR, f"the model was trained with scikit-learn {trained}, but {sklearn.__version__} is installed; "
                        f"pin {trained} in requirements.txt or retrain")]
    return []


def cv_spearman(metrics_json: Path, variant: str) -> dict[str, float]:
    metrics = json.loads(metrics_json.read_text(encoding="utf-8"))
    return {cls: metrics["cv"][cls][variant]["spearman"]["mean"] for cls in ("AC", "DC")
            if cls in metrics.get("cv", {}) and variant in metrics["cv"][cls]}


def check_retrained(results_new: Path, results_old: Path | None, variant: str, max_drop: float,
                    old_variant: str | None = None) -> list[tuple[str, str]]:
    """Retrained model: the rank correlation of the spatial cross-validation must not fall by more than max_drop.
    old_variant: main variant of the current model, if it has another name."""
    new_file = results_new / "metrics.json"
    if not new_file.is_file():
        return [(ERROR, "retrained, but docs/results/metrics.json was not written (src/evaluate.py)")]
    if results_old is None or not (results_old / "metrics.json").is_file():
        return [(WARNING, "no metrics of the current model to compare the retrained model with")]
    new, old = cv_spearman(new_file, variant), cv_spearman(results_old / "metrics.json", old_variant or variant)
    if set(new) != {"AC", "DC"}:
        return [(ERROR, f"docs/results/metrics.json has no cross-validation result for {variant}")]
    if set(old) != {"AC", "DC"}:
        return [(WARNING, f"the current metrics.json has no result for {old_variant or variant}: retrained model not compared")]
    results = []
    for cls in sorted(set(new) & set(old)):
        if new[cls] < old[cls] - max_drop:
            results.append((ERROR, f"retrained model ranks {cls} sites worse: Spearman {new[cls]:.3f} against "
                                   f"{old[cls]:.3f} now (allowed drop {max_drop})"))
    return results
