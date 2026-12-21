"""Unit tests that need neither a database nor a broker."""
import json
from contextlib import contextmanager
from types import SimpleNamespace

import psycopg2
import pytest
from fastapi.testclient import TestClient

import main
from app import config, db, telemetry, write_buffer
from app.api import mqtt_auth
from app.metrics import (DEVICE_INFO, DEVICE_TARGET_TEMPERATURE, DEVICE_TEMPERATURE_TOLERANCE,
                         MESSAGES_PROCESSED, MQTT_SUBSCRIBED)
from app.mqtt_consumer import MqttConsumer, subscription_topic
from app.registry import Device, DeviceRegistry, registry

INDOOR = Device("indoor", 22.0, 50.0)


def db_down(*_args, **_kwargs):
    raise psycopg2.OperationalError("db down")


@pytest.fixture
def registered(monkeypatch):
    """Only dev-a is registered (without a database)."""
    monkeypatch.setattr(registry, "get", lambda d: INDOOR if d == "dev-a" else None)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main.worker, "start", lambda: None)
    monkeypatch.setattr(main.worker, "stop", lambda: None)
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def empty_buffer():
    write_buffer.clear()
    yield
    write_buffer.clear()


def counter(status):
    return MESSAGES_PROCESSED.labels(status=status)._value.get()


def acl(client, username, topic, action):
    r = client.post("/api/mqtt/acl", json={"username": username, "topic": topic, "action": action})
    return r.json()["result"]


# --------------------------------------------------------------------------- validation
def test_number_in_range():
    assert telemetry.number_in_range({"t": "21.5"}, "t", -40, 85) == 21.5
    assert telemetry.number_in_range({}, "t", -40, 85) is None
    for bad in ("abc", float("nan"), 1000):
        with pytest.raises(ValueError):
            telemetry.number_in_range({"t": bad}, "t", -40, 85)


def test_climate_command():
    assert telemetry.climate_command(INDOOR, 20.0, 40.0) == \
        {"boiler": True, "humidifier": True, "dehumidifier": False}
    assert telemetry.climate_command(INDOOR, 22.0, 60.0) == \
        {"boiler": False, "humidifier": False, "dehumidifier": True}
    assert telemetry.climate_command(Device("outdoor", 22, 50), 0.0, 0.0) is None


def test_device_cannot_write_for_another(registered, empty_buffer, monkeypatch):
    monkeypatch.setattr(write_buffer, "insert_rows", lambda rows: None)
    assert telemetry.process("infra/dev-a/telemetry", {"device_id": "dev-b"})[0] == "invalid"
    assert telemetry.process("infra/dev-a/telemetry", {"device_id": "dev-a"})[0] == "success"
    assert telemetry.process("infra/dev-x/telemetry", {})[0] == "rejected_unregistered"


def test_invalid_payload_does_not_count_as_error(registered):
    consumer = MqttConsumer()
    errors = counter("error")
    for payload in (b"not json", json.dumps({"temperature": 999}).encode()):
        consumer.on_message(None, None, SimpleNamespace(topic="infra/dev-a/telemetry", payload=payload))
    assert counter("error") == errors
    assert counter("invalid") >= 2


# --------------------------------------------------------------------------- MQTT auth
def test_acl_device_only_own_topics(client, registered):
    assert acl(client, "dev-a", "infra/dev-a/telemetry", "publish") == "allow"
    assert acl(client, "dev-a", "infra/dev-a/control", "subscribe") == "allow"
    assert acl(client, "dev-a", "infra/dev-b/control", "publish") == "deny"
    assert acl(client, "dev-a", "infra/dev-b/telemetry", "publish") == "deny"
    assert acl(client, "stranger", "infra/stranger/telemetry", "publish") == "deny"


def test_acl_service_account(client, monkeypatch, registered):
    monkeypatch.setattr(config, "MQTT_SERVICE_PASSWORD", "x")
    svc = config.MQTT_SERVICE_USERNAME
    assert acl(client, svc, "$share/ingestion/infra/+/telemetry", "subscribe") == "allow"
    assert acl(client, svc, "infra/dev-a/control", "publish") == "allow"
    assert acl(client, svc, "infra/dev-a/telemetry", "publish") == "deny"


def test_auth_service_account_and_devices(client, monkeypatch, registered):
    monkeypatch.setattr(config, "MQTT_SERVICE_PASSWORD", "x")
    login = lambda u, p="": client.post("/api/mqtt/auth", json={"username": u, "password": p}).json()  # noqa: E731
    assert login(config.MQTT_SERVICE_USERNAME, "x") == mqtt_auth.ALLOW
    assert login(config.MQTT_SERVICE_USERNAME, "wrong") == mqtt_auth.DENY
    assert login("dev-a") == mqtt_auth.ALLOW
    assert login("stranger") == mqtt_auth.DENY


# --------------------------------------------------------------------------- API
def test_mutating_endpoints_require_token(client, monkeypatch):
    monkeypatch.setattr(config, "REGISTRATION_API_TOKEN", "secret")
    assert client.delete("/api/devices/x").status_code == 401
    assert client.put("/api/devices/x/temperature", json={"target_temperature": 22}).status_code == 401
    assert client.post("/api/devices", json={"device_id": "x", "name": "x", "type": "indoor"}).status_code == 401


def test_temperature_norm_validation(client):
    """Outdoor norms may be below zero, indoor targets may not; tolerance is bounded."""
    base = {"device_id": "d1", "name": "n"}
    assert client.post("/api/devices", json={**base, "type": "indoor",
                                             "target_temperature": -5}).status_code == 422
    assert client.post("/api/devices", json={**base, "type": "outdoor", "target_temperature": -5,
                                             "temperature_tolerance": 0}).status_code == 422
    assert client.put("/api/devices/d1/temperature-norm",
                      json={"target_temperature": 60, "temperature_tolerance": 5}).status_code == 422


def test_ready_before_schema(client):
    main.worker.schema_ready.clear()
    assert client.get("/ready").status_code == 503


# --------------------------------------------------------------------------- degradation
def test_db_outage_buffers_and_flushes(monkeypatch, empty_buffer):
    """DB down -> rows are buffered (not lost); DB back -> written and counted as success."""
    db = {"up": False}
    written = []

    def insert(rows):
        if not db["up"]:
            db_down()
        written.extend(rows)

    monkeypatch.setattr(write_buffer, "insert_rows", insert)
    success = counter("success")
    assert write_buffer.store(("t1", "dev-a", 20.0, 40.0, None, False)) == "buffered"
    # circuit open: the next row goes to the buffer without touching the DB
    assert write_buffer.store(("t2", "dev-a", 20.0, 40.0, None, False)) == "buffered"
    assert write_buffer.size() == 2 and written == []

    db["up"] = True
    assert write_buffer.flush() == 2
    assert write_buffer.size() == 0 and [r[0] for r in written] == ["t1", "t2"]
    assert counter("success") == success + 2
    assert write_buffer.store(("t3", "dev-a", 20.0, 40.0, None, False)) == "success"


def test_buffer_full_counts_as_error(monkeypatch, empty_buffer):
    monkeypatch.setattr(write_buffer, "insert_rows", db_down)
    monkeypatch.setattr(config, "WRITE_BUFFER_MAX", 1)
    assert write_buffer.store(("t1", "d", 1.0, 1.0, None, False)) == "buffered"
    assert write_buffer.store(("t2", "d", 1.0, 1.0, None, False)) == "error"


def test_registry_serves_cache_when_db_down(monkeypatch):
    reg = DeviceRegistry()
    reg._devices = {"dev-a": INDOOR}
    monkeypatch.setattr(reg, "sync", db_down)
    assert reg.get("dev-a") == INDOOR       # known device keeps working
    assert reg.get("stranger") is None      # unknown device is denied


def test_registry_exports_device_metrics(monkeypatch):
    """iot_device_info follows renames and deletions (user-facing alerts use the name)."""
    rows = {"dev-m": ("indoor", 21.0, 45.0, "Kitchen", None),
            "out-m": ("outdoor", 10.0, 50.0, "Yard", 5.0)}

    class FakeCursor:
        def execute(self, sql, params=None):
            self.params = params

        def fetchall(self):
            return [(device_id, *row) for device_id, row in rows.items()]

        def fetchone(self):
            return rows.get(self.params[0])

    @contextmanager
    def fake_cursor(commit=False):
        yield FakeCursor()

    monkeypatch.setattr(db, "cursor", fake_cursor)

    def info(device_id):
        return {tuple(s.labels.values()) for m in DEVICE_INFO.collect() for s in m.samples
                if s.labels["device_id"] == device_id}

    def tolerance(device_id):
        return [s.value for m in DEVICE_TEMPERATURE_TOLERANCE.collect() for s in m.samples
                if s.labels["device_id"] == device_id]

    reg = DeviceRegistry()
    reg.refresh()
    assert info("dev-m") == {("dev-m", "Kitchen", "indoor")}
    assert DEVICE_TARGET_TEMPERATURE.labels("dev-m")._value.get() == 21.0
    assert tolerance("out-m") == [5.0] and tolerance("dev-m") == []

    rows["out-m"] = ("outdoor", 10.0, 50.0, "Yard", None)  # norm switched off
    reg.sync("out-m")
    assert tolerance("out-m") == []

    rows["dev-m"] = ("indoor", 23.0, 45.0, "Living room", None)
    reg.sync("dev-m")
    assert info("dev-m") == {("dev-m", "Living room", "indoor")}
    assert DEVICE_TARGET_TEMPERATURE.labels("dev-m")._value.get() == 23.0

    del rows["dev-m"]
    reg.refresh()
    assert info("dev-m") == set()


def test_rejected_subscription_is_retried(monkeypatch):
    subscribed, timers = [], []

    class FakeClient:
        def is_connected(self):
            return True

        def subscribe(self, topic, qos):
            subscribed.append(topic)

    class FakeTimer:
        def __init__(self, _delay, fn):
            timers.append(fn)

        def start(self):
            pass

    monkeypatch.setattr("app.mqtt_consumer.threading.Timer", FakeTimer)
    consumer = MqttConsumer()
    consumer.on_subscribe(FakeClient(), None, 1, (0x80,))
    assert MQTT_SUBSCRIBED._value.get() == 0
    timers[0]()  # the retry fires
    assert subscribed == [subscription_topic()]
    consumer.on_subscribe(FakeClient(), None, 2, (1,))
    assert MQTT_SUBSCRIBED._value.get() == 1
