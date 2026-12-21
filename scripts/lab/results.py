"""Files of a run: results/<run_id>-<name>/{timeseries.csv,summary.json}, plus
results/summary.csv (one row per run) and the copy in the database."""
import csv
import json
import math
from datetime import datetime
from pathlib import Path

from lab import RESULTS, ROOT, db, log
from lab.measure import COLUMNS


def new_run(name: str) -> tuple[str, Path]:
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = RESULTS / f"{run_id}-{name}"
    run_dir.mkdir(parents=True)
    return run_id, run_dir


def device_prefix(run_id: str) -> str:
    return f"exp{run_id[-6:]}"


def write_timeseries(run_dir: Path, rows: list[dict]):
    with open(run_dir / "timeseries.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow(["" if row.get(c) is None else round(row[c], 5) for c in COLUMNS])


def _number(text: str):
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def read_timeseries(run_dir: Path) -> list[dict]:
    with open(run_dir / "timeseries.csv") as f:
        rows = [{k: _number(v) for k, v in row.items()} for row in csv.DictReader(f)]
    for row in rows:
        row["t"] = int(row["t"])
    return rows


def summaries():
    """(run_dir, summary) of every run, oldest first."""
    for run_dir in sorted(p for p in RESULTS.iterdir() if (p / "summary.json").exists()):
        yield run_dir, json.loads((run_dir / "summary.json").read_text())


def write_summary(run_dir: Path, summary: dict):
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))


def rebuild_summary_csv():
    runs = [s for _, s in summaries()]
    columns = list(dict.fromkeys(k for s in runs for k in s))
    with open(RESULTS / "summary.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for s in runs:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v
                             for k, v in s.items()})


def save(run_dir: Path, summary: dict):
    """summary.json, summary.csv and the database (Grafana)."""
    write_summary(run_dir, summary)
    rebuild_summary_csv()
    try:
        db.publish_run(run_dir)
    except Exception as exc:  # the files are written anyway
        log(f"!!! not published to the database ({exc}); run ./scripts/experiments_db.py later")
    log(f"results: {run_dir.relative_to(ROOT)}")
