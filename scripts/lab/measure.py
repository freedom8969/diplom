"""Measurements of a run and the metrics computed from them.

A run is a list of 5-second rows: t, t_rel, stored_per_s (rows written to the
database - the ground truth) and the Prometheus series of PROM_SERIES.
"""
import json
import statistics
import urllib.parse
import urllib.request

from lab import DEPLOY, NS, PROM, SLO, STEP, kubectl

PROM_SERIES = {
    "success_rate": 'sum(rate(iot_messages_processed_total{status="success"}[30s]))',
    "error_rate": 'sum(rate(iot_messages_processed_total{status="error"}[30s]))',
    "p95_latency_s": "histogram_quantile(0.95, sum by (le) (rate(iot_message_processing_seconds_bucket[30s])))",
    "replicas_ready": f'sum(kube_deployment_status_replicas_available{{namespace="{NS}",deployment="{DEPLOY}"}})',
    "mqtt_connected": "sum(iot_mqtt_connected)",
    "restarts": f'sum(kube_pod_container_status_restarts_total{{namespace="{NS}",container="{DEPLOY}"}})',
}
COLUMNS = ["t", "t_rel", "stored_per_s", *PROM_SERIES]
RECOVERED = 0.9       # throughput level counted as recovered (of the pre-fault level)
RECOVERY_HOLD_S = 30  # ... held for this long


# --------------------------------------------------------------------------- sources
def _prom(path: str, **params):
    query = urllib.parse.urlencode(params)
    with urllib.request.urlopen(f"{PROM}/api/v1/{path}?{query}", timeout=30) as response:
        return json.load(response)["data"]["result"]


def prom_range(query: str, start: float, end: float) -> dict[int, float]:
    """Series aligned to the STEP grid of the rows; several series are summed."""
    start, end = int(start) // STEP * STEP, (int(end) // STEP + 1) * STEP
    values: dict[int, float] = {}
    for series in _prom("query_range", query=query, start=start, end=end, step=STEP):
        for timestamp, value in series["values"]:
            t = int(float(timestamp))
            values[t] = values.get(t, 0.0) + float(value)
    return values


def error_count(start: float, end: float) -> int:
    result = _prom("query", time=end, query=(
        f'sum(increase(iot_messages_processed_total{{status="error"}}[{int(end - start)}s]))'))
    return round(float(result[0]["value"][1])) if result else 0


def alerts_fired_after(t_inject: float, start: float, end: float) -> dict[str, int]:
    """Alerts that started firing after the fault: seconds to detection (MTTD)."""
    first_fired = {}
    for series in _prom("query", time=end, query=f'ALERTS{{alertstate="firing"}}[{int(end - start)}s]'):
        name = series["metric"]["alertname"]
        first = min(float(ts) for ts, _ in series["values"])
        if name not in ("Watchdog", "InfoInhibitor") and first >= t_inject:
            first_fired[name] = min(first_fired.get(name, 10**9), round(first - t_inject))
    return first_fired


def _psql(sql: str) -> str:
    return kubectl("exec", "-n", NS, "timescaledb-0", "--", "psql", "-U", "postgres",
                   "-d", "telemetry_db", "-At", "-F", ",", "-c", sql)


def stored_rows(prefix: str, start: float, end: float) -> tuple[dict[int, int], int]:
    """Rows of the run's devices written per STEP bucket, and in total."""
    devices = f"device_id LIKE '{prefix}-%'"
    per_bucket = _psql(
        f"SELECT floor(extract(epoch FROM time) / {STEP})::bigint * {STEP}, count(*) FROM telemetry "
        f"WHERE {devices} AND time >= to_timestamp({start}) AND time < to_timestamp({end + 60}) "
        f"GROUP BY 1 ORDER BY 1")
    buckets = {int(t): int(n) for t, n in (line.split(",") for line in per_bucket.split())}
    total = int(_psql(f"SELECT count(*) FROM telemetry WHERE {devices}").strip())
    return buckets, total


def collect(prefix: str, start: float, end: float, t_zero: float) -> tuple[list[dict], int]:
    """Rows of the run (t_rel relative to t_zero) and the total of stored rows."""
    buckets, total = stored_rows(prefix, start, end)
    series = {name: prom_range(query, start, end) for name, query in PROM_SERIES.items()}
    rows = []
    for t in range(int(start) // STEP * STEP, int(end) + STEP, STEP):
        row = {"t": t, "t_rel": t - int(t_zero), "stored_per_s": buckets.get(t, 0) / STEP}
        row.update({name: series[name].get(t) for name in PROM_SERIES})
        rows.append(row)
    return rows, total


# --------------------------------------------------------------------------- metrics
def values(rows, column: str, start: float, end: float) -> list[float]:
    return [r[column] for r in rows if start <= r["t"] <= end and r[column] is not None]


def mttr(counts: dict[int, float], t_inject: int, base: float):
    """Seconds from the fault until throughput is back to RECOVERED x the
    pre-fault level for RECOVERY_HOLD_S. Returns (mttr, impact time):
    (0, None) if throughput never dropped, (None, t) if it never recovered."""
    times = sorted(t for t in counts if t >= t_inject)
    low = RECOVERED * base
    impact = next((t for t in times if counts[t] < low), None)
    if impact is None:
        return 0.0, None
    hold = RECOVERY_HOLD_S // STEP
    for i, t in enumerate(times):
        window = times[i:i + hold]
        if t > impact and len(window) == hold and all(counts[x] >= low for x in window):
            return float(t - t_inject), impact
    return None, impact


def chaos_metrics(rows: list[dict], run: dict) -> dict:
    """Metrics of a chaos run from its rows; run has t_start, t_inject,
    t_chaos_end, t_end, warmup_s, msg_per_s_target."""
    t_inject, steady_from = run["t_inject"], run["t_start"] + run["warmup_s"] / 2
    # only complete buckets: the tail after the load generator stopped would
    # look like an outage that never recovers
    last_full = int(run["t_end"]) // STEP * STEP - STEP
    counts = {r["t"]: r["stored_per_s"] * STEP for r in rows if r["t"] < last_full}
    before = [n for t, n in counts.items() if steady_from <= t < int(t_inject) // STEP * STEP]
    base = statistics.mean(before) if before else 0
    recovery, impact = mttr(counts, int(t_inject), base)
    p95_before = values(rows, "p95_latency_s", steady_from, t_inject)
    p95_during = values(rows, "p95_latency_s", t_inject, run["t_chaos_end"] + 60)
    restarts = values(rows, "restarts", run["t_start"], run["t_end"])
    return {
        # a run only counts if the system worked before the fault
        "valid": base / STEP >= 0.5 * run["msg_per_s_target"],
        "throughput_before_msg_s": round(base / STEP, 2),
        "mttr_s": recovery,
        "impact_detected_at_s": impact - int(t_inject) if impact else None,
        "p95_before_ms": round(1000 * statistics.median(p95_before), 1) if p95_before else None,
        "p95_max_during_ms": round(1000 * max(p95_during), 1) if p95_during else None,
        "max_replicas": max(values(rows, "replicas_ready", t_inject - 30, run["t_end"]), default=None),
        "pod_restarts": max(restarts) - min(restarts) if restarts else 0,
    }


def load_metrics(rows: list[dict], start: float, end: float) -> dict:
    p95 = values(rows, "p95_latency_s", start, end)
    restarts = values(rows, "restarts", start, end)
    last_full = int(end) // STEP * STEP - STEP
    return {
        "max_throughput_msg_s": round(max((r["stored_per_s"] for r in rows if r["t"] < last_full),
                                          default=0), 2),
        "p95_before_ms": round(1000 * statistics.median(p95), 1) if p95 else None,
        "p95_max_during_ms": round(1000 * max(p95), 1) if p95 else None,
        "max_replicas": max(values(rows, "replicas_ready", start, end), default=None),
        "pod_restarts": max(restarts) - min(restarts) if restarts else 0,
    }


def delivery(sent: int, stored: int, errors: int, base_msg_s: float = 0) -> dict:
    """Delivery and the share of the error budget burned by the run."""
    lost = max(0, sent - stored)
    bad = lost + errors
    weekly_messages = base_msg_s * 7 * 86400
    return {
        "sent": sent, "stored": stored, "lost": lost, "processing_errors": errors,
        "delivery_ratio": round(stored / sent, 5) if sent else None,
        "budget_burn_rate": round(bad / sent / (1 - SLO), 2) if sent else None,
        "weekly_budget_used_pct": round(100 * bad / ((1 - SLO) * weekly_messages), 3)
        if weekly_messages else None,
    }
