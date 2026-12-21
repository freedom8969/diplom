"""Control of the in-cluster load generator (load-tests/mqtt_load.py as a Job).

Virtual devices are named "<prefix>-NNNN" with prefix "exp<time>", which the
Grafana device panels and alerts ignore.
"""
import json
import os
import re
import time
import urllib.request

import yaml

from lab import API, NS, ROOT, kubectl, log

JOB = "mqtt-load"
TEST_DEVICE = re.compile(r"^exp\d+-")


def start(prefix: str, stages: str, interval: float) -> float:
    """Start the Job. stages: "devices:seconds,...". Returns the start time
    (devices registered, publishing begins)."""
    kubectl("delete", "job", JOB, "-n", NS, "--ignore-not-found", "--wait=true")
    script = kubectl("create", "configmap", "mqtt-load-script", "-n", NS,
                     f"--from-file={ROOT / 'load-tests' / 'mqtt_load.py'}",
                     "--dry-run=client", "-o", "yaml")
    kubectl("apply", "-f", "-", stdin=script)

    job = yaml.safe_load((ROOT / "load-tests" / "job.yaml").read_text())
    env = job["spec"]["template"]["spec"]["containers"][0]["env"]
    settings = {"STAGES": stages, "INTERVAL": str(interval), "PREFIX": prefix, "CLEANUP": "1"}
    env[:] = [e for e in env if e["name"] not in settings]
    env += [{"name": k, "value": v} for k, v in settings.items()]
    kubectl("apply", "-f", "-", stdin=json.dumps(job))

    for _ in range(120):
        output = kubectl("logs", f"job/{JOB}", "-n", NS, check=False)
        started = re.search(r"START (\d+)", output)
        if started:
            return float(started.group(1))
        if "Registration failed" in output:
            raise RuntimeError(output)
        time.sleep(2)
    raise RuntimeError("load generator did not start")


def wait_end() -> tuple[float, dict]:
    """Returns (end time, {"sent", "failed", "connect_failed"})."""
    for _ in range(600):
        output = kubectl("logs", f"job/{JOB}", "-n", NS, check=False)
        finished = re.search(r"END (\d+) .*totals=(\{.*\})", output)
        if finished and "virtual devices deleted" in output:
            return float(finished.group(1)), json.loads(finished.group(2))
        time.sleep(3)
    raise RuntimeError("load generator did not finish")


def cleanup_test_devices():
    """Delete virtual devices left by interrupted runs (they slow down the
    device list of the bot)."""
    with urllib.request.urlopen(f"{API}/api/devices", timeout=30) as response:
        leftovers = [d["device_id"] for d in json.load(response) if TEST_DEVICE.match(d["device_id"])]
    headers = {"X-Registration-Token": os.getenv("REGISTRATION_API_TOKEN", "")}
    for device_id in leftovers:
        request = urllib.request.Request(f"{API}/api/devices/{device_id}", method="DELETE", headers=headers)
        urllib.request.urlopen(request, timeout=10).close()
    if leftovers:
        log(f"removed {len(leftovers)} leftover test devices")
