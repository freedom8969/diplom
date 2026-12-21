"""Client of the ingestion-service device API.

Every function raises requests.RequestException on network errors and on
non-2xx answers; handlers turn that into a message for the user.
"""
from typing import Optional

import requests

from config import API_TOKEN, API_URL

TIMEOUT = 5
_session = requests.Session()
if API_TOKEN:
    _session.headers["X-Registration-Token"] = API_TOKEN


def _request(method: str, path: str, **kwargs):
    response = _session.request(method, f"{API_URL}/api/devices{path}", timeout=TIMEOUT, **kwargs)
    response.raise_for_status()
    return response.json()


def fetch_devices() -> list[dict]:
    return _request("GET", "")


def find_device(device_id: str) -> Optional[dict]:
    return next((d for d in fetch_devices() if d["device_id"] == device_id), None)


def create_device(payload: dict):
    _request("POST", "", json=payload)


def rename_device(device_id: str, name: str):
    _request("PATCH", f"/{device_id}", json={"name": name})


def delete_device(device_id: str):
    _request("DELETE", f"/{device_id}")


def set_target(device_id: str, setting: str, value: float):
    """setting: "temperature" or "humidity"."""
    _request("PUT", f"/{device_id}/{setting}", json={f"target_{setting}": value})


def set_temperature_norm(device_id: str, target: float, tolerance: float):
    """Outdoor norm: an alert fires outside target +/- tolerance."""
    _request("PUT", f"/{device_id}/temperature-norm",
             json={"target_temperature": target, "temperature_tolerance": tolerance})


def clear_temperature_norm(device_id: str):
    _request("DELETE", f"/{device_id}/temperature-norm")


def fetch_temperature_history(device_id: str, period: str) -> list[dict]:
    """period: "24h" (hourly) or "7d" (daily); items {label, avg_temperature}."""
    return _request("GET", f"/{device_id}/telemetry", params={"period": period})["items"]
