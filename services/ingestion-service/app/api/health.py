"""Kubernetes probes and Prometheus metrics."""
import time

from fastapi import APIRouter, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app import worker, write_buffer
from app.registry import registry

router = APIRouter(tags=["health"])


@router.get("/healthz")
def liveness():
    # Not tied to the broker or the database: restarting the pod would not fix
    # their outage and would only cause a restart storm.
    if not worker.is_alive():
        raise HTTPException(status_code=503, detail="Worker thread is dead")
    return {"status": "ok"}


@router.get("/ready")
def readiness():
    # Not tied to MQTT: EMQX authenticates this service's own MQTT login
    # through this very Service (circular dependency). Not tied to the live
    # database: authentication works from the cached registry, and removing
    # mqtt-auth from the Service during a DB outage would deny every device.
    if not worker.schema_ready.is_set():
        raise HTTPException(status_code=503, detail="Database schema not initialised")
    return {"status": "ready", "write_buffer": write_buffer.size(),
            "registry_age_s": round(time.time() - registry.refreshed_at, 1)}


@router.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
