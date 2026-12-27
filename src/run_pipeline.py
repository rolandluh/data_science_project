"""Run the whole pipeline, from raw data to the recommender page, with one command.

Usage (from the project root):
    python src/run_pipeline.py                     all steps (each skips outputs that already exist)
    python src/run_pipeline.py --from analyze      start at a step (after fixing an error, for example)
    python src/run_pipeline.py --only evaluate validate
    python src/run_pipeline.py --skip extract      e.g. when the raw data is not on this computer
    python src/run_pipeline.py --rebuild --from analyze
                                                   delete the generated outputs of the selected steps first, so they
                                                   and everything after them are computed again (asks to confirm)
    python src/run_pipeline.py --tests             run the test suite after the last step
    python src/run_pipeline.py --list              show the steps

Then: python src/serve.py -> http://localhost:8000/app/

Every step is its own script and can still be run alone. Steps run in their own Python process, in order; the run
stops at the first failing step and says how to resume. Uncaught errors are also written to logs/error.log.
--rebuild only deletes files the pipeline generates in data/processed/model/ and data/processed/app/; it never
touches data/raw/ or the extract outputs (delete those by hand to download or extract again, see docs/pipeline.md).
"""
import error_log  # noqa: F401 (logs uncaught errors to logs/error.log)
import argparse
import subprocess
import sys
import time
from pathlib import Path

import params as P

ROOT = Path(__file__).resolve().parents[1]
M, A = P.MODEL_DIR, P.APP_DATA_DIR

# (name, script, what it does, generated outputs that --rebuild deletes; steps that always overwrite list none)
STEPS = [
    ("extract", "extract.py", "download raw data and build the processed files (incl. occupancy, hourly profile, traffic)", []),
    ("prepare", "prepare.py", "site table, candidates, cells and their features",
     [M / f"{n}.parquet" for n in ("sites", "site_features", "candidates", "candidate_features", "cells", "cell_features")]),
    ("analyze", "analyze.py", "demand model: block cross-validation, final models (~11 min); the new-site test only with --final-test",
     [M / "cv_predictions.parquet", M / "cv_tuning.json", M / "newsite.parquet", M / "newsite_tuning.json",
      M / "model_meta.json", M / "model_*.joblib", M / "rf_*.joblib"]),  # every model file, also of older variants
    ("evaluate", "evaluate.py", "baselines, metrics and backtest of the pick rule -> docs/results/metrics.md, backtest.md", []),
    ("validate", "validate.py", "diagnostics, low-confidence distance, Erlang calibration -> docs/results/validation.md (~4 min)", []),
    ("robustness", "robustness.py", "error pattern, block size, feed coverage, parking features -> docs/results/robustness.md",
     [M / "robustness_cv.parquet"]),
    ("predict", "predict.py", "predictions for all candidates and cells",
     [M / "candidate_predictions.parquet", M / "cell_predictions.parquet"]),
    ("optimize", "optimize.py", "Erlang sizing and sensitivity of the picks -> docs/results/economic_sensitivity.md", []),
    ("app_data", "app_data.py", "browser data for the page -> data/processed/app/", [A / "*.json"]),
    ("page_files", "page_files.py", "small border file for the page -> data/processed/app/borders.geojson", [A / "borders.geojson"]),
]
NAMES = [s[0] for s in STEPS]


def select(args):
    names = NAMES
    if args.only:
        names = [n for n in NAMES if n in args.only]
    elif args.start:
        names = NAMES[NAMES.index(args.start):]
    return [s for s in STEPS if s[0] in names and s[0] not in (args.skip or [])]


def generated_files(steps):
    files = []
    for _, _, _, patterns in steps:
        for p in patterns:
            files += sorted(p.parent.glob(p.name)) if "*" in p.name else ([p] if p.exists() else [])
    return files


def rebuild(steps, assume_yes):
    files = generated_files(steps)
    if not files:
        print("Nothing to delete for the selected steps.")
        return
    print("These generated files will be deleted so the selected steps compute them again:")
    for f in files:
        print(f"  {f.as_posix()}")
    if not assume_yes and input("Delete them? [y/N] ").strip().lower() != "y":
        sys.exit("Stopped, nothing deleted.")
    for f in files:
        f.unlink()
    print(f"Deleted {len(files)} files.")


def run_step(name, script, *options):
    start = time.time()
    code = subprocess.call([sys.executable, str(ROOT / "src" / script), *options], cwd=ROOT)
    return code, time.time() - start


def main():
    parser = argparse.ArgumentParser(description="Run the pipeline from raw data to the recommender page.")
    parser.add_argument("--from", dest="start", choices=NAMES, help="start at this step")
    parser.add_argument("--only", nargs="+", choices=NAMES, help="run only these steps (in pipeline order)")
    parser.add_argument("--skip", nargs="+", choices=NAMES, help="leave out these steps")
    parser.add_argument("--rebuild", action="store_true", help="delete the generated outputs of the selected steps first")
    parser.add_argument("--yes", action="store_true", help="do not ask before --rebuild deletes files")
    parser.add_argument("--tests", action="store_true", help="run python -m pytest tests after the last step")
    parser.add_argument("--final-test", action="store_true", help="also score the new-site test (once, for the final model)")
    parser.add_argument("--list", action="store_true", help="list the steps and exit")
    args = parser.parse_args()

    if args.list:
        for i, (name, script, what, _) in enumerate(STEPS, 1):
            print(f"{i}. {name:<9} src/{script:<15} {what}")
        return
    steps = select(args)
    if not steps:
        sys.exit("No step selected; see --list.")
    if args.rebuild:
        rebuild(steps, args.yes)

    timings = []
    total = time.time()
    for i, (name, script, what, _) in enumerate(steps, 1):
        print(f"\n=== [{i}/{len(steps)}] {name}: {what}", flush=True)
        code, seconds = run_step(name, script, *(["--final-test"] if args.final_test and name == "analyze" else []))
        timings.append((name, seconds))
        if code != 0:
            print(f"\nStep '{name}' failed (exit code {code}). Fix the error above (also in logs/error.log), then resume with:\n"
                  f"    python src/run_pipeline.py --from {name}")
            sys.exit(code)
    print("\n=== Done")
    for name, seconds in timings:
        print(f"  {name:<9} {seconds / 60:5.1f} min")
    print(f"  {'total':<9} {(time.time() - total) / 60:5.1f} min")

    if args.tests:
        print("\n=== Tests", flush=True)
        code = subprocess.call([sys.executable, "-m", "pytest", "tests", "-q"], cwd=ROOT)
        if code != 0:
            sys.exit(f"Tests failed (exit code {code}).")
    print("\nStart the page: python src/serve.py  ->  http://localhost:8000/app/")


if __name__ == "__main__":
    main()
