"""Device registry and settings (used by the Telegram bot and the simulators)."""
import hmac
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import config, db
from app.metrics import DEVICE_LAST_SEEN
from app.registry import registry


def require_api_token(x_registration_token: Optional[str] = Header(default=None)):
    """Calls that change devices must carry REGISTRATION_API_TOKEN (if configured)."""
    expected = config.REGISTRATION_API_TOKEN
    if expected and not hmac.compare_digest(x_registration_token or "", expected):
        raise HTTPException(status_code=401, detail="Invalid registration token")


router = APIRouter(prefix="/api/devices", tags=["devices"])
protected = [Depends(require_api_token)]

TEMPERATURE_RANGE = dict(ge=5, le=40)           # indoor target, the boiler keeps it
OUTDOOR_TEMPERATURE_RANGE = dict(ge=-40, le=50)  # outdoor norm: target +/- tolerance
TOLERANCE_RANGE = dict(ge=0.5, le=30)
HUMIDITY_RANGE = dict(ge=10, le=90)


class DeviceRegister(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    device_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=128)
    type: str = Field(pattern=r"^(indoor|outdoor)$")
    room: Optional[str] = Field(default=None, max_length=128)
    sunny_side: Optional[bool] = None
    target_temperature: float = Field(default=22.0, **OUTDOOR_TEMPERATURE_RANGE)
    target_humidity: float = Field(default=50.0, **HUMIDITY_RANGE)
    temperature_tolerance: Optional[float] = Field(default=None, **TOLERANCE_RANGE)

    @model_validator(mode="after")
    def indoor_target_in_range(self):
        low, high = TEMPERATURE_RANGE["ge"], TEMPERATURE_RANGE["le"]
        if self.type == "indoor" and not low <= self.target_temperature <= high:
            raise ValueError(f"indoor target_temperature must be between {low} and {high}")
        return self


class DeviceRename(BaseModel):
    name: str = Field(min_length=1, max_length=128)


class TemperatureSetting(BaseModel):
    target_temperature: float = Field(**TEMPERATURE_RANGE)


class HumiditySetting(BaseModel):
    target_humidity: float = Field(**HUMIDITY_RANGE)


class TemperatureNorm(BaseModel):
    target_temperature: float = Field(**OUTDOOR_TEMPERATURE_RANGE)
    temperature_tolerance: float = Field(**TOLERANCE_RANGE)


def _update(device_id: str, **values) -> None:
    """UPDATE columns of a device; 404 if it does not exist."""
    # column names come from this module only, never from the request
    assignments = ", ".join(f"{column} = %s" for column in values)
    with db.cursor(commit=True) as cur:
        cur.execute(f"UPDATE devices SET {assignments} WHERE device_id = %s RETURNING 1",
                    (*values.values(), device_id))
        found = cur.fetchone()
    if not found:
        raise HTTPException(status_code=404, detail="Device not found")
    registry.sync(device_id)


@router.post("", dependencies=protected)
def register_device(device: DeviceRegister):
    """Create a device, or update it if the device_id already exists."""
    with db.cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO devices (device_id, name, type, room, sunny_side,
                                 target_temperature, target_humidity, temperature_tolerance)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (device_id) DO UPDATE SET
                name = EXCLUDED.name, type = EXCLUDED.type, room = EXCLUDED.room,
                sunny_side = EXCLUDED.sunny_side,
                target_temperature = EXCLUDED.target_temperature,
                target_humidity = EXCLUDED.target_humidity,
                temperature_tolerance = EXCLUDED.temperature_tolerance
            RETURNING (xmax = 0) AS created
            """,
            (device.device_id, device.name, device.type, device.room, device.sunny_side,
             device.target_temperature, device.target_humidity, device.temperature_tolerance),
        )
        created = cur.fetchone()[0]
    registry.sync(device.device_id)
    return {"status": "success", "device_id": device.device_id, "created": created}


@router.get("")
def list_devices():
    """All devices with their latest reading and the 24-hour average temperature."""
    with db.cursor() as cur:
        cur.execute(
            """
            SELECT d.device_id, d.name, d.type, d.room, d.sunny_side,
                   d.target_temperature, d.target_humidity, d.temperature_tolerance,
                   t.temperature, t.humidity, t.time, a.avg_temperature
            FROM devices d
            LEFT JOIN LATERAL (
                SELECT temperature, humidity, time FROM telemetry
                WHERE telemetry.device_id = d.device_id
                ORDER BY time DESC LIMIT 1
            ) t ON TRUE
            LEFT JOIN LATERAL (
                SELECT ROUND(AVG(temperature)::numeric, 2)::float AS avg_temperature
                FROM telemetry
                WHERE telemetry.device_id = d.device_id
                  AND time >= NOW() - INTERVAL '24 hours'
            ) a ON TRUE
            ORDER BY d.created_at, d.device_id
            """
        )
        rows = cur.fetchall()
    return [
        {
            "device_id": r[0], "name": r[1], "type": r[2], "room": r[3], "sunny_side": r[4],
            "target_temperature": r[5], "target_humidity": r[6], "temperature_tolerance": r[7],
            "current_temperature": r[8], "current_humidity": r[9],
            "last_seen": r[10].isoformat() if r[10] else None,
            "avg_temperature": r[11],
        }
        for r in rows
    ]


@router.patch("/{device_id}", dependencies=protected)
def rename_device(device_id: str, body: DeviceRename):
    _update(device_id, name=body.name)
    return {"status": "success", "device_id": device_id, "name": body.name}


@router.put("/{device_id}/temperature", dependencies=protected)
def set_target_temperature(device_id: str, body: TemperatureSetting):
    _update(device_id, target_temperature=body.target_temperature)
    return {"status": "success", "device_id": device_id,
            "target_temperature": body.target_temperature}


@router.put("/{device_id}/humidity", dependencies=protected)
def set_target_humidity(device_id: str, body: HumiditySetting):
    _update(device_id, target_humidity=body.target_humidity)
    return {"status": "success", "device_id": device_id, "target_humidity": body.target_humidity}


@router.put("/{device_id}/temperature-norm", dependencies=protected)
def set_temperature_norm(device_id: str, body: TemperatureNorm):
    """Norm of an outdoor sensor: an alert fires when the temperature leaves
    target_temperature +/- temperature_tolerance."""
    _update(device_id, target_temperature=body.target_temperature,
            temperature_tolerance=body.temperature_tolerance)
    return {"status": "success", "device_id": device_id, **body.model_dump()}


@router.delete("/{device_id}/temperature-norm", dependencies=protected)
def clear_temperature_norm(device_id: str):
    _update(device_id, temperature_tolerance=None)
    return {"status": "success", "device_id": device_id, "temperature_tolerance": None}


@router.delete("/{device_id}", dependencies=protected)
def delete_device(device_id: str):
    with db.cursor(commit=True) as cur:
        cur.execute("DELETE FROM devices WHERE device_id = %s RETURNING 1", (device_id,))
        found = cur.fetchone()
    if not found:
        raise HTTPException(status_code=404, detail="Device not found")
    registry.sync(device_id)
    try:  # otherwise the IoTDeviceOffline alert fires for a deleted device
        DEVICE_LAST_SEEN.remove(device_id)
    except KeyError:
        pass
    return {"status": "deleted", "device_id": device_id}


@router.get("/{device_id}/telemetry")
def temperature_history(device_id: str, period: str = Query(default="24h", pattern="^(24h|7d)$")):
    """Average temperature per hour (24h) or per day (7d), in local time."""
    window, bucket, label = ("24 hours", "1 hour", "HH24:MI") if period == "24h" \
        else ("7 days", "1 day", "DD.MM")
    with db.cursor() as cur:
        cur.execute(
            """
            SELECT to_char(time_bucket(%(bucket)s::interval, time) AT TIME ZONE %(tz)s, %(label)s),
                   ROUND(AVG(temperature)::numeric, 2)::float
            FROM telemetry
            WHERE device_id = %(device_id)s AND time >= NOW() - %(window)s::interval
              AND temperature IS NOT NULL
            GROUP BY time_bucket(%(bucket)s::interval, time)
            ORDER BY time_bucket(%(bucket)s::interval, time)
            """,
            {"bucket": bucket, "tz": config.LOCAL_TIMEZONE, "label": label,
             "device_id": device_id, "window": window},
        )
        rows = cur.fetchall()
    return {"device_id": device_id, "period": period,
            "items": [{"label": r[0], "avg_temperature": r[1]} for r in rows]}
