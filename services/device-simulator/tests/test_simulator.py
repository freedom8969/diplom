"""The virtual device must behave like firmware/device-1/sketch.ino."""
import simulator
from simulator import Climate


def test_boiler_heats_and_room_cools_down_to_18():
    c = Climate(20.0, 40.0)
    c.boiler = True
    c.step()
    assert round(c.temp, 2) == 20.2
    c.boiler = False
    for _ in range(100):
        c.step()
    assert 17.95 <= c.temp <= 18.0      # stops cooling at 18 C (firmware rule)


def test_humidity_model_and_limits():
    c = Climate(20.0, 94.5)
    c.humidifier = True
    c.step()
    assert c.hum == 95.0                 # constrain(…, 10, 95)
    c.humidifier, c.dehumidifier = False, True
    c.step()
    assert c.hum == 94.0
    c.dehumidifier = False
    c.step()
    assert round(c.hum, 1) == 93.9       # drying -0.1 above 40 %


def test_control_command_partial_update_and_safety_interlock():
    c = Climate()
    assert c.apply_command({"boiler": True})
    assert (c.boiler, c.humidifier, c.dehumidifier) == (True, False, False)
    assert not c.apply_command({"humidifier": True, "dehumidifier": True})  # rejected
    assert (c.humidifier, c.dehumidifier) == (False, False)
    assert not c.apply_command({"unknown": 1})
    assert not c.apply_command(["not", "an", "object"])


def test_payload_matches_firmware_fields():
    p = Climate(21.234, 45.678).payload("sim-a")
    assert p == {"device_id": "sim-a", "temperature": 21.23, "humidity": 45.68,
                 "boiler": False, "humidifier": False, "dehumidifier": False, "online": True}


def test_only_prefixed_devices_are_simulated(monkeypatch):
    import io
    import json
    body = json.dumps([{"device_id": "sim-kitchen"}, {"device_id": "device-outdoor-edq23"},
                       {"device_id": "load-0001"}]).encode()
    monkeypatch.setattr(simulator.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(body))
    assert simulator.registered_sim_devices() == {"sim-kitchen"}
