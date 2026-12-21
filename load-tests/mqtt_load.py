"""MQTT load generator: emulates a fleet of IoT climate sensors.

Each virtual device is registered through the ingestion API, then connects to
EMQX with username = device_id (the same path a real Wokwi device takes) and
publishes telemetry at a fixed interval.

The load profile is a list of stages "devices:seconds", e.g.
    STAGES="10:60,50:120,100:120,10:60"
ramps 10 -> 50 -> 100 -> 10 devices. With INTERVAL=1 each device sends one
message per second, so 100 devices = 100 msg/s.

Environment:
    MQTT_HOST, MQTT_PORT       broker (default: emqx-service:1883)
    API_URL                    ingestion API (default: http://ingestion-service:8000)
    REGISTRATION_API_TOKEN     sent as X-Registration-Token if set
    STAGES                     load profile (see above)
    INTERVAL                   seconds between messages of one device
    PREFIX                     device_id prefix (default: load)
    CLEANUP                    "1" = delete virtual devices at the end
"""
import json
import os
import random
import signal
import sys
import threading
import time
import urllib.error
import urllib.request

import paho.mqtt.client as mqtt

MQTT_HOST = os.getenv("MQTT_HOST", "emqx-service")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
API_URL = os.getenv("API_URL", "http://ingestion-service:8000").rstrip("/")
TOKEN = os.getenv("REGISTRATION_API_TOKEN", "")
STAGES = [tuple(int(v) for v in s.split(":"))
          for s in os.getenv("STAGES", "10:60,50:120,10:60").split(",")]
INTERVAL = float(os.getenv("INTERVAL", "1"))
PREFIX = os.getenv("PREFIX", "load")
CLEANUP = os.getenv("CLEANUP", "1") == "1"

stats_lock = threading.Lock()
stats = {"sent": 0, "failed": 0, "connect_failed": 0}
stop_all = threading.Event()


def api(method, path, body=None):
    headers = {"content-type": "application/json"}
    if TOKEN:
        headers["X-Registration-Token"] = TOKEN
    req = urllib.request.Request(
        API_URL + path, method=method, headers=headers,
        data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


class VirtualDevice(threading.Thread):
    def __init__(self, index):
        super().__init__(daemon=True)
        self.device_id = f"{PREFIX}-{index:04d}"
        self.stop = threading.Event()
        self.temp = random.uniform(18, 24)
        self.hum = random.uniform(35, 60)

    def run(self):
        client = mqtt.Client(client_id=f"{self.device_id}-{random.getrandbits(32):08x}")
        client.username_pw_set(self.device_id, "")
        client.on_message = lambda *a: None  # control commands are ignored
        try:
            client.connect(MQTT_HOST, MQTT_PORT, keepalive=30)
        except Exception:
            with stats_lock:
                stats["connect_failed"] += 1
            return
        client.loop_start()
        client.subscribe(f"infra/{self.device_id}/control", qos=0)
        topic = f"infra/{self.device_id}/telemetry"
        # Spread devices over the interval instead of sending in bursts.
        next_at = time.monotonic() + random.uniform(0, INTERVAL)
        while not (self.stop.is_set() or stop_all.is_set()):
            delay = next_at - time.monotonic()
            if delay > 0 and self.stop.wait(delay):
                break
            next_at += INTERVAL
            self.temp += random.uniform(-0.1, 0.1)
            self.hum += random.uniform(-0.3, 0.3)
            payload = json.dumps({"device_id": self.device_id,
                                  "temperature": round(self.temp, 2),
                                  "humidity": round(min(max(self.hum, 0), 100), 2)})
            info = client.publish(topic, payload, qos=1)
            with stats_lock:
                stats["sent" if info.rc == mqtt.MQTT_ERR_SUCCESS else "failed"] += 1
        client.loop_stop()
        client.disconnect()


def reporter():
    last, t0 = 0, time.monotonic()
    while not stop_all.wait(10):
        with stats_lock:
            s = dict(stats)
        print(f"[{time.monotonic() - t0:6.0f}s] devices={len(active)} "
              f"rate={(s['sent'] - last) / 10:.1f} msg/s sent={s['sent']} "
              f"failed={s['failed']} connect_failed={s['connect_failed']}", flush=True)
        last = s["sent"]


active: list[VirtualDevice] = []


def main():
    signal.signal(signal.SIGTERM, lambda *a: stop_all.set())
    total = max(n for n, _ in STAGES)
    print(f"Registering {total} virtual devices via {API_URL} ...", flush=True)
    for i in range(total):
        status = api("POST", "/api/devices", {
            "device_id": f"{PREFIX}-{i:04d}", "name": f"Load test {i}",
            "type": "outdoor", "sunny_side": False})
        if status not in (200, 201):
            sys.exit(f"Registration failed with HTTP {status} (token required?)")

    threading.Thread(target=reporter, daemon=True).start()
    start = time.time()
    print(f"START {start:.0f} profile={STAGES} interval={INTERVAL}s", flush=True)
    for devices, seconds in STAGES:
        while len(active) < devices:
            d = VirtualDevice(len(active))
            d.start()
            active.append(d)
        while len(active) > devices:
            active.pop().stop.set()
        print(f"stage: {devices} devices (~{devices / INTERVAL:.0f} msg/s) for {seconds}s", flush=True)
        if stop_all.wait(seconds):
            break
    stop_all.set()
    end = time.time()
    time.sleep(2)
    print(f"END {end:.0f} duration={end - start:.0f}s totals={json.dumps(stats)}", flush=True)

    if CLEANUP:
        for i in range(total):
            api("DELETE", f"/api/devices/{PREFIX}-{i:04d}")
        print("virtual devices deleted", flush=True)


if __name__ == "__main__":
    main()
