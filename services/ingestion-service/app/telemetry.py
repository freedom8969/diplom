"""Processing of one telemetry message: validation, storage, climate automation.

Independent of MQTT: returns the result and the control command, the MQTT
consumer publishes it.
"""
import logging
import math
from datetime import datetime, timezone
from typing import Optional

from app import db, write_buffer
from app.metrics import DEVICE_HUMIDITY, DEVICE_LAST_SEEN, DEVICE_TEMPERATURE
from app.registry import Device, registry

log = logging.getLogger(__name__)

# Hysteresis of the automation around the targets set in the bot.
TEMPERATURE_TOLERANCE = 0.5
HUMIDITY_TOLERANCE = 3.0


def number_in_range(payload: dict, field: str, minimum: float, maximum: float) -> Optional[float]:
    """Optional numeric field; raises ValueError if present but not valid."""
    value = payload.get(field)
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be numeric") from None
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum}")
    return number


def climate_command(device: Device, temperature: float, humidity: float) -> Optional[dict]:
    """Actuator states for an indoor device; None for outdoor sensors."""
    if device.type != "indoor":
        return None
    humidifier = humidity < device.target_humidity - HUMIDITY_TOLERANCE
    dehumidifier = humidity > device.target_humidity + HUMIDITY_TOLERANCE
    return {
        "boiler": temperature < device.target_temperature - TEMPERATURE_TOLERANCE,
        "humidifier": humidifier,
        "dehumidifier": dehumidifier,
    }


def device_id_from_topic(topic: str) -> str:
    """infra/<device_id>/telemetry -> device_id ("" for any other topic)."""
    parts = topic.split("/")
    return parts[1] if len(parts) == 3 and parts[0] == "infra" else ""


def _export_reading(device_id: str, seen_at: float, temperature, humidity):
    DEVICE_LAST_SEEN.labels(device_id=device_id).set(seen_at)
    if temperature is not None:
        DEVICE_TEMPERATURE.labels(device_id=device_id).set(temperature)
    if humidity is not None:
        DEVICE_HUMIDITY.labels(device_id=device_id).set(humidity)


def restore_last_readings():
    """Export the last stored reading of every device at startup.

    Without it a restarted replica knows nothing about devices that are
    offline, and the user would get a false "device is back online".
    """
    with db.cursor() as cur:
        cur.execute("""
            SELECT d.device_id, t.time, t.temperature, t.humidity FROM devices d
            CROSS JOIN LATERAL (SELECT time, temperature, humidity FROM telemetry
                                WHERE device_id = d.device_id ORDER BY time DESC LIMIT 1) t
        """)
        for device_id, seen_at, temperature, humidity in cur.fetchall():
            _export_reading(device_id, seen_at.timestamp(), temperature, humidity)


def process(topic: str, payload) -> tuple[str, Optional[dict]]:
    """Validate and store one message.

    The device is identified by the topic: the broker ACL lets a device publish
    only to its own topic, so a device cannot write data on behalf of another.

    Returns (status, command): status is a value of the
    iot_messages_processed_total "status" label; command is the control message
    for the device or None. Raises ValueError for malformed payloads.
    """
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    device_id = device_id_from_topic(topic)
    if not device_id or payload.get("device_id", device_id) != device_id:
        return "invalid", None
    device = registry.get(device_id)
    if device is None:
        log.warning("Rejected telemetry from unregistered device_id=%s", device_id)
        return "rejected_unregistered", None

    temperature = number_in_range(payload, "temperature", -40, 85)
    humidity = number_in_range(payload, "humidity", 0, 100)
    cpu_load = number_in_range(payload, "cpu_load", 0, 100)
    motion_alert = payload.get("motion_alert", False)
    if not isinstance(motion_alert, bool):
        raise ValueError("motion_alert must be a boolean")

    received_at = datetime.now(timezone.utc)  # kept even if the row is buffered
    status = write_buffer.store((received_at, device_id, temperature, humidity, cpu_load, motion_alert))
    if status == "error":
        return status, None
    _export_reading(device_id, received_at.timestamp(), temperature, humidity)
    command = None
    if temperature is not None and humidity is not None:
        command = climate_command(device, temperature, humidity)
    return status, command
