"""In-memory copy of the devices table.

MQTT authentication/authorization and the climate automation read devices on
every message. Serving them from memory keeps both working while the database
is unavailable (the "db-pod-failure" chaos experiment lost 34% of telemetry
before this cache existed).
"""
import logging
import threading
import time
from dataclasses import dataclass
from typing import Optional

from app import config, db
from app.metrics import (DEVICE_INFO, DEVICE_TARGET_HUMIDITY, DEVICE_TARGET_TEMPERATURE,
                         DEVICE_TEMPERATURE_TOLERANCE, REGISTRY_AGE)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Device:
    type: str  # indoor | outdoor
    target_temperature: float
    target_humidity: float
    name: str = ""
    temperature_tolerance: Optional[float] = None  # norm target +/- tolerance


COLUMNS = "type, target_temperature, target_humidity, name, temperature_tolerance"


def _device(row) -> Device:
    return Device(row[0], float(row[1]), float(row[2]), row[3], row[4])


def _export(device_id: str, device: Device, loaded_at: float):
    DEVICE_INFO.labels(device_id, device.name, device.type).set(loaded_at)
    DEVICE_TARGET_TEMPERATURE.labels(device_id).set(device.target_temperature)
    DEVICE_TARGET_HUMIDITY.labels(device_id).set(device.target_humidity)
    if device.temperature_tolerance is not None:
        DEVICE_TEMPERATURE_TOLERANCE.labels(device_id).set(device.temperature_tolerance)


def _unexport(device_id: str, device: Device):
    for gauge, labels in ((DEVICE_INFO, (device_id, device.name, device.type)),
                          (DEVICE_TARGET_TEMPERATURE, (device_id,)),
                          (DEVICE_TARGET_HUMIDITY, (device_id,)),
                          (DEVICE_TEMPERATURE_TOLERANCE, (device_id,))):
        try:
            gauge.remove(*labels)
        except KeyError:
            pass


class DeviceRegistry:
    def __init__(self):
        self._devices: dict[str, Device] = {}
        self._lock = threading.Lock()
        self.refreshed_at = 0.0

    def __len__(self):
        return len(self._devices)

    def refresh(self):
        """Reload all devices."""
        with db.cursor() as cur:
            cur.execute(f"SELECT device_id, {COLUMNS} FROM devices")
            rows = cur.fetchall()
        devices = {r[0]: _device(r[1:]) for r in rows}
        now = time.time()
        with self._lock:
            old, self._devices = self._devices, devices
            for device_id, device in old.items():
                if devices.get(device_id) != device:
                    _unexport(device_id, device)
            for device_id, device in devices.items():
                if old.get(device_id) != device:
                    _export(device_id, device, now)
        self.refreshed_at = now

    def sync(self, device_id: str) -> Optional[Device]:
        """Reload one device, e.g. after it was changed through the API."""
        with db.cursor() as cur:
            cur.execute(f"SELECT {COLUMNS} FROM devices WHERE device_id = %s", (device_id,))
            row = cur.fetchone()
        device = _device(row) if row else None
        with self._lock:
            old = self._devices.pop(device_id, None)
            if old is not None and old != device:
                _unexport(device_id, old)
            if device is not None:
                self._devices[device_id] = device
                if old != device:
                    _export(device_id, device, time.time())
        return device

    def get(self, device_id: str) -> Optional[Device]:
        with self._lock:
            device = self._devices.get(device_id)
        if device is not None:
            return device
        # Not cached: it may have been registered through another replica since
        # the last refresh. Ask the database; deny if it is unreachable.
        try:
            return self.sync(device_id)
        except db.UNAVAILABLE_ERRORS:
            return None

    def run_refresher(self, stop: threading.Event):
        while not stop.wait(config.REGISTRY_REFRESH_SECONDS):
            try:
                self.refresh()
            except Exception as exc:
                log.warning("Device registry refresh failed, serving the cached copy: %s", exc)
            REGISTRY_AGE.set(time.time() - self.refreshed_at)


registry = DeviceRegistry()
