"""Experiment results -> TimescaleDB, the source of the Grafana dashboard
"IoT Experiments". results/ (in git) stays the source of truth; the tables
are its mirror:

    experiment_runs     one row per run: description of the test and its metrics
    experiment_series   the 5-second rows of every run (independent of the
                        Prometheus retention)
    experiment_latest   view: latest valid chaos run per (scenario, config) of
                        the newest software version - the full vs baseline comparison
"""
import csv
import json
import math
import re
import subprocess
from pathlib import Path

import yaml

from lab import NS, RESULTS, ROOT

EXPERIMENTS = ROOT / "infra" / "chaos" / "experiments"
PROFILES = ROOT / "load-tests" / "profiles.yaml"
DB_POD, DB = "timescaledb-0", "telemetry_db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiment_runs (
    run_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,                 -- chaos | load
    scenario TEXT NOT NULL,
    config TEXT NOT NULL,               -- full | baseline
    version TEXT, version_num INT,
    valid BOOLEAN,
    title TEXT, fault TEXT, checks TEXT, hypothesis TEXT, profile TEXT,
    devices INT, msg_per_s_target DOUBLE PRECISION,
    sent BIGINT, stored BIGINT, lost BIGINT, processing_errors BIGINT,
    delivery_ratio DOUBLE PRECISION, mttr_s DOUBLE PRECISION,
    impact_detected_at_s DOUBLE PRECISION,
    p95_before_ms DOUBLE PRECISION, p95_max_during_ms DOUBLE PRECISION,
    max_replicas DOUBLE PRECISION, pod_restarts DOUBLE PRECISION,
    budget_burn_rate DOUBLE PRECISION, weekly_budget_used_pct DOUBLE PRECISION,
    max_throughput_msg_s DOUBLE PRECISION,
    alerts JSONB,
    t_start TIMESTAMPTZ, t_inject TIMESTAMPTZ, t_chaos_end TIMESTAMPTZ, t_end TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS experiment_series (
    run_id TEXT NOT NULL REFERENCES experiment_runs (run_id) ON DELETE CASCADE,
    time TIMESTAMPTZ NOT NULL,
    t_rel INT NOT NULL,                 -- seconds from the fault (chaos) / start (load)
    target_per_s DOUBLE PRECISION,      -- what the load generator sends
    stored_per_s DOUBLE PRECISION,      -- rows written to the DB (ground truth)
    success_rate DOUBLE PRECISION, error_rate DOUBLE PRECISION,
    p95_ms DOUBLE PRECISION, replicas_ready DOUBLE PRECISION,
    mqtt_connected DOUBLE PRECISION, restarts DOUBLE PRECISION,
    PRIMARY KEY (run_id, time)
);
DROP VIEW IF EXISTS experiment_latest;
CREATE VIEW experiment_latest AS
SELECT DISTINCT ON (r.scenario, r.config) r.*
FROM experiment_runs r
WHERE r.kind = 'chaos' AND r.valid
  AND r.version_num = (SELECT max(version_num) FROM experiment_runs
                       WHERE kind = 'chaos' AND valid)
ORDER BY r.scenario, r.config, r.t_start DESC;
"""

RUN_COLUMNS = [
    "run_id", "kind", "scenario", "config", "version", "version_num", "valid",
    "title", "fault", "checks", "hypothesis", "profile", "devices", "msg_per_s_target",
    "sent", "stored", "lost", "processing_errors", "delivery_ratio", "mttr_s",
    "impact_detected_at_s", "p95_before_ms", "p95_max_during_ms", "max_replicas",
    "pod_restarts", "budget_burn_rate", "weekly_budget_used_pct", "max_throughput_msg_s",
    "alerts", "t_start", "t_inject", "t_chaos_end", "t_end",
]
SERIES_COLUMNS = ["run_id", "time", "t_rel", "target_per_s", "stored_per_s", "success_rate",
                  "error_rate", "p95_ms", "replicas_ready", "mqtt_connected", "restarts"]


def lit(v):
    """Python value -> SQL literal."""
    if v is None or v == "":
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return "NULL" if isinstance(v, float) and not math.isfinite(v) else repr(v)
    if isinstance(v, dict):
        v = json.dumps(v, ensure_ascii=False)
    return "'" + str(v).replace("'", "''") + "'"


def num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def ts(epoch):
    return "NULL" if epoch is None else f"to_timestamp({float(epoch)})"


def psql(sql):
    res = subprocess.run(
        ["kubectl", "exec", "-i", "-n", NS, DB_POD, "--", "psql", "-U", "postgres", "-d", DB,
         "-v", "ON_ERROR_STOP=1", "-q", "-At", "-f", "-"],
        input=sql, text=True, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(f"psql: {res.stderr.strip()}")
    return res.stdout


def describe(summary):
    """Description of the test from its definition (single source of truth)."""
    if summary.get("kind") == "load":
        p = yaml.safe_load(PROFILES.read_text()).get(summary.get("profile_name"), {})
        return {"title": p.get("title"), "fault": None, "checks": p.get("checks"),
                "hypothesis": p.get("hypothesis")}
    f = EXPERIMENTS / f"{summary['scenario']}.yaml"
    a = yaml.safe_load(f.read_text())["metadata"].get("annotations", {}) if f.exists() else {}
    return {k: a.get(f"experiment.iot/{k}") for k in ("title", "fault", "checks", "hypothesis")}


def target_per_s(summary, t):
    """Messages/s the load generator was asked to send at time t."""
    if not summary["t_start"] <= t < summary["t_end"]:
        return 0.0
    stages = summary.get("profile")
    if not stages:
        return summary.get("msg_per_s_target")
    elapsed, interval = t - summary["t_start"], summary.get("interval", 1.0)
    for stage in stages.split(","):
        devices, seconds = (int(x) for x in stage.split(":"))
        if elapsed < seconds:
            return devices / interval
        elapsed -= seconds
    return 0.0


def run_sql(run_dir):
    s = json.loads((run_dir / "summary.json").read_text())
    s.setdefault("kind", "chaos")
    run_id = run_dir.name
    m = re.search(r"\d+", s.get("version") or "")
    values = dict(s, run_id=run_id, version_num=int(m.group()) if m else None,
                  alerts=s.get("alerts_first_firing_s"), **describe(s))
    if s["kind"] == "chaos" and values.get("max_throughput_msg_s") is None:
        values["max_throughput_msg_s"] = s.get("throughput_before_msg_s")
    row = []
    for c in RUN_COLUMNS:
        row.append(ts(values.get(c)) if c.startswith("t_") else lit(values.get(c)))
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in RUN_COLUMNS[1:])
    sql = [f"INSERT INTO experiment_runs ({', '.join(RUN_COLUMNS)}) VALUES ({', '.join(row)}) "
           f"ON CONFLICT (run_id) DO UPDATE SET {updates};",
           f"DELETE FROM experiment_series WHERE run_id = {lit(run_id)};"]

    t0 = int(s.get("t_inject") or s["t_start"])
    rows = []
    for r in csv.DictReader(open(run_dir / "timeseries.csv")):
        t = int(r["t"])
        p95 = num(r.get("p95_latency_s"))
        rows.append("(" + ", ".join([
            lit(run_id), ts(t), str(t - t0), lit(num(target_per_s(s, t))),
            lit(num(r.get("stored_per_s"))), lit(num(r.get("success_rate"))),
            lit(num(r.get("error_rate"))), lit(None if p95 is None else round(p95 * 1000, 2)),
            lit(num(r.get("replicas_ready"))), lit(num(r.get("mqtt_connected"))),
            lit(num(r.get("restarts")))]) + ")")
    if rows:
        sql.append(f"INSERT INTO experiment_series ({', '.join(SERIES_COLUMNS)}) VALUES\n"
                   + ",\n".join(rows) + ";")
    return "\n".join(sql)


def publish_run(run_dir):
    psql(SCHEMA + "BEGIN;\n" + run_sql(Path(run_dir)) + "\nCOMMIT;\n")


def sync_all():
    dirs = sorted(p for p in RESULTS.iterdir() if (p / "summary.json").exists())
    keep = ", ".join(lit(d.name) for d in dirs) or "''"
    sql = [SCHEMA, "BEGIN;", f"DELETE FROM experiment_runs WHERE run_id NOT IN ({keep});"]
    sql += [run_sql(d) for d in dirs]
    sql.append("COMMIT;")
    psql("\n".join(sql))
    print(psql("SELECT kind, count(*), (SELECT count(*) FROM experiment_series) "
               "FROM experiment_runs GROUP BY kind").strip() or "no runs")
    print(f"synced {len(dirs)} runs")
