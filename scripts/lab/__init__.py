"""Shared code of the experiment scripts.

    cluster   switching between the "full" and "baseline" configurations
    loadgen   the in-cluster MQTT load generator (load-tests/)
    measure   Prometheus and database measurements, run metrics (MTTR etc.)
    results   results/<run>/ files and results/summary.csv
    db        results -> TimescaleDB for the Grafana dashboard "IoT Experiments"

Needs kubectl access to the cluster and, through the ingress,
http://prometheus.local and http://api.iot.local (credentials from .env).
"""
import json
import os
import subprocess
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
NS = "iot-infra"
DEPLOY = "ingestion-service"
STEP = 5          # seconds, resolution of every time series
SLO = 0.995       # availability objective (docs/slo-sli.md)


def _load_env():
    """Values from the project .env (not in git); real environment wins."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() and not key.startswith("#") and value.strip():
            os.environ.setdefault(key.strip(), value.strip())


_load_env()
PROM = os.getenv("PROM_URL", "http://prometheus.local")
API = os.getenv("API_URL", "http://api.iot.local")

# Prometheus and the API are behind basic auth at the ingress.
if os.getenv("WEB_PASSWORD"):
    _passwords = urllib.request.HTTPPasswordMgrWithPriorAuth()
    for _url in (PROM, API):
        _passwords.add_password(None, _url, os.getenv("WEB_USER", "admin"),
                                os.environ["WEB_PASSWORD"], is_authenticated=True)
    urllib.request.install_opener(
        urllib.request.build_opener(urllib.request.HTTPBasicAuthHandler(_passwords)))


def log(message: str):
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def kubectl(*args, stdin=None, check=True) -> str:
    result = subprocess.run(["kubectl", *args], input=stdin, text=True, capture_output=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"kubectl {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout


def kubectl_json(*args) -> dict:
    return json.loads(kubectl(*args, "-o", "json"))
