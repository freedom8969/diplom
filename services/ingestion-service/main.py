"""Ingestion service: MQTT telemetry -> TimescaleDB, climate automation,
device API for the Telegram bot and the MQTT auth backend of EMQX.

    uvicorn main:app

Modules (app/):
    config         settings from environment variables
    db             connection pool and schema
    registry       cached device registry (works while the DB is down)
    write_buffer   telemetry writes, buffered during DB outages
    telemetry      validation, storage and climate automation of one message
    mqtt_consumer  MQTT client
    worker         background start-up (schema, registry, consumer)
    api/           HTTP routes: devices, mqtt_auth, health
"""
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import worker
from app.api import devices, health, mqtt_auth
from app.metrics import MQTT_CONNECTED

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    MQTT_CONNECTED.set(0)
    worker.start()  # in the background: probes and /metrics answer immediately
    yield
    worker.stop()


app = FastAPI(title="IoT ingestion & climate automation", lifespan=lifespan)
app.include_router(devices.router)
app.include_router(mqtt_auth.router)
app.include_router(health.router)
