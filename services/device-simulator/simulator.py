"""Virtual ESP32 climate controllers ("digital twins" of firmware/device-1).

Alternative to running the sketch in Wokwi: every device registered through
the Telegram bot whose device_id starts with SIM_PREFIX (default "sim-") is
simulated here. The registry is polled from the ingestion API, so adding or
deleting a sensor in the bot starts or stops its twin within POLL_SECONDS.

Behaviour mirrors the firmware:
  * MQTT username = device_id, Last Will "offline" (retained) on
    infra/<id>/availability, "online" after connecting;
  * telemetry every 4 s on infra/<id>/telemetry, same JSON fields;
  * the same simulated climate model (boiler +0.2 C / cooling -0.05 C down to
    18 C, humidifier +1 %, dehumidifier -1 %, drying -0.1 % down to 40 %);
  * commands from infra/<id>/control, with the same safety rule
    (humidifier and dehumidifier never together); actuators are switched off
    while the broker connection is lost.
Devices with other ids (real Wokwi devices) are never touched.
"""
import json
import logging
import os
import random
import threading
import time
import urllib.request

import paho.mqtt.client as mqtt
from prometheus_client import Counter, Gauge, start_http_server

MQTT_HOST = os.getenv("MQTT_HOST", "emqx-service")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
API_URL = os.getenv("API_URL", "http://ingestion-service:8000").rstrip("/")
SIM_PREFIX = os.getenv("SIM_PREFIX", "sim-")
POLL_SECONDS = float(os.getenv("POLL_SECONDS", "10"))
TELEMETRY_INTERVAL = float(os.getenv("TELEMETRY_INTERVAL", "4"))  # firmware: 4000 ms
METRICS_PORT = int(os.getenv("METRICS_PORT", "9100"))

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("device-simulator")

ACTIVE = Gauge("sim_devices_active", "Virtual devices currently simulated")
CONNECTED = Gauge("sim_device_connected", "1 if the virtual device is connected", ["device_id"])
PUBLISHED = Counter("sim_messages_published_total", "Telemetry messages published", ["device_id"])
COMMANDS = Counter("sim_commands_received_total", "Control commands received", ["device_id"])


def constrain(v, lo, hi):
    return max(lo, min(hi, v))


class Climate:
    """The firmware's updateSimulatedClimate(), step by step."""

    def __init__(self, temp=20.0, hum=40.0):
        self.temp, self.hum = temp, hum
        self.boiler = self.humidifier = self.dehumidifier = False

    def step(self):
        if self.boiler:
            self.temp += 0.2
        elif self.temp > 18.0:
            self.temp -= 0.05
        if self.humidifier:
            self.hum += 1.0
        elif self.dehumidifier:
            self.hum -= 1.0
        elif self.hum > 40.0:
            self.hum -= 0.1
        self.temp = constrain(self.temp, 5.0, 45.0)
        self.hum = constrain(self.hum, 10.0, 95.0)

    def apply_command(self, doc) -> bool:
        """The firmware's onControlMessage(): partial updates, safety interlock."""
        if not isinstance(doc, dict):
            return False
        keys = [k for k in ("boiler", "humidifier", "dehumidifier") if isinstance(doc.get(k), bool)]
        if not keys:
            return False
        new = {k: doc[k] if k in keys else getattr(self, k)
               for k in ("boiler", "humidifier", "dehumidifier")}
        if new["humidifier"] and new["dehumidifier"]:
            return False  # SAFETY: cannot operate simultaneously
        self.boiler, self.humidifier, self.dehumidifier = (
            new["boiler"], new["humidifier"], new["dehumidifier"])
        return True

    def disable_actuators(self):
        self.boiler = self.humidifier = self.dehumidifier = False

    def payload(self, device_id):
        return {"device_id": device_id,
                "temperature": round(self.temp, 2), "humidity": round(self.hum, 2),
                "boiler": self.boiler, "humidifier": self.humidifier,
                "dehumidifier": self.dehumidifier, "online": True}


class VirtualDevice(threading.Thread):
    def __init__(self, device_id):
        super().__init__(name=device_id, daemon=True)
        self.device_id = device_id
        self.stop = threading.Event()
        # slightly different starting point per device, like separate rooms
        self.climate = Climate(20.0 + random.uniform(-1.5, 1.5), 40.0 + random.uniform(0, 8))
        self.lock = threading.Lock()
        self.topics = {k: f"infra/{device_id}/{k}" for k in ("telemetry", "control", "availability")}

        cid = f"SIM-{device_id}-{random.getrandbits(32):08x}"
        self.client = mqtt.Client(client_id=cid, clean_session=True)
        self.client.username_pw_set(device_id, "")
        self.client.will_set(self.topics["availability"], "offline", qos=1, retain=True)
        self.client.reconnect_delay_set(min_delay=1, max_delay=5)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

    def on_connect(self, client, userdata, flags, rc):
        if rc != 0:
            # 5 = not authorized: the device was deleted in the bot, or the
            # registry has not reached mqtt-auth yet
            log.warning("[%s] connection refused rc=%s", self.device_id, rc)
            return
        client.subscribe(self.topics["control"], qos=1)
        client.publish(self.topics["availability"], "online", qos=1, retain=True)
        CONNECTED.labels(self.device_id).set(1)
        log.info("[%s] connected", self.device_id)

    def on_disconnect(self, client, userdata, rc):
        CONNECTED.labels(self.device_id).set(0)
        with self.lock:
            self.climate.disable_actuators()  # firmware: [SAFETY] disable on link loss

    def on_message(self, client, userdata, msg):
        if msg.topic != self.topics["control"]:
            return
        try:
            doc = json.loads(msg.payload.decode())
        except ValueError:
            return
        with self.lock:
            changed = self.climate.apply_command(doc)
            state = (self.climate.boiler, self.climate.humidifier, self.climate.dehumidifier)
        COMMANDS.labels(self.device_id).inc()
        if changed:
            log.debug("[%s] control boiler=%s humidifier=%s dehumidifier=%s", self.device_id, *state)

    def run(self):
        self.client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=30)
        self.client.loop_start()
        next_at = time.monotonic() + random.uniform(0, TELEMETRY_INTERVAL)
        while not self.stop.wait(max(0.0, next_at - time.monotonic())):
            next_at += TELEMETRY_INTERVAL
            if not self.client.is_connected():
                continue
            with self.lock:
                self.climate.step()
                payload = self.climate.payload(self.device_id)
            if self.client.publish(self.topics["telemetry"], json.dumps(payload), qos=1).rc == 0:
                PUBLISHED.labels(self.device_id).inc()
        # graceful stop (device deleted in the bot): mark it offline
        if self.client.is_connected():
            self.client.publish(self.topics["availability"], "offline", qos=1, retain=True).wait_for_publish(2)
        self.client.disconnect()
        self.client.loop_stop()
        try:
            CONNECTED.remove(self.device_id)
        except KeyError:
            pass
        log.info("[%s] stopped", self.device_id)


def registered_sim_devices():
    with urllib.request.urlopen(f"{API_URL}/api/devices", timeout=10) as r:
        devices = json.load(r)
    return {d["device_id"] for d in devices if str(d.get("device_id", "")).startswith(SIM_PREFIX)}


def main():
    start_http_server(METRICS_PORT)
    log.info("Simulating devices with prefix %r from %s, broker %s:%s",
             SIM_PREFIX, API_URL, MQTT_HOST, MQTT_PORT)
    running: dict[str, VirtualDevice] = {}
    while True:
        try:
            wanted = registered_sim_devices()
        except Exception as exc:
            # API unavailable: keep the current devices running (like real
            # sensors, they do not depend on the backend being up)
            log.warning("Device registry unavailable, keeping %s devices: %s", len(running), exc)
            wanted = set(running)
        for device_id in sorted(wanted - running.keys()):
            log.info("[%s] registered in the bot -> starting virtual device", device_id)
            running[device_id] = VirtualDevice(device_id)
            running[device_id].start()
        for device_id in sorted(running.keys() - wanted):
            log.info("[%s] deleted in the bot -> stopping virtual device", device_id)
            running.pop(device_id).stop.set()
        ACTIVE.set(len(running))
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
