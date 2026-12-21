"""Background work started with the HTTP server.

Waits for the database instead of crash-looping while TimescaleDB starts, then
runs the registry refresher, and (unless MQTT_CONSUMER_ENABLED=false, as in
the mqtt-auth Deployment) the write-buffer flusher and the MQTT consumer.
"""
import logging
import threading

from app import config, db, telemetry, write_buffer
from app.mqtt_consumer import consumer
from app.registry import registry

log = logging.getLogger(__name__)

schema_ready = threading.Event()
_thread = None


def _run():
    delay = 2
    while not consumer.stop.is_set():
        try:
            db.ensure_schema()
            registry.refresh()
            if config.MQTT_CONSUMER_ENABLED:
                telemetry.restore_last_readings()
            schema_ready.set()
            log.info("Database ready, %s devices registered", len(registry))
            break
        except Exception as exc:
            log.warning("Database not ready (%s), retrying in %ss", exc, delay)
            consumer.stop.wait(delay)
            delay = min(delay * 2, 30)

    threading.Thread(target=registry.run_refresher, args=(consumer.stop,),
                     name="registry-refresher", daemon=True).start()
    if config.MQTT_CONSUMER_ENABLED and not consumer.stop.is_set():
        threading.Thread(target=write_buffer.run_flusher, args=(consumer.stop,),
                         name="buffer-flusher", daemon=True).start()
        consumer.run()


def start():
    global _thread
    _thread = threading.Thread(target=_run, name="worker", daemon=True)
    _thread.start()


def stop():
    consumer.shutdown()


def is_alive() -> bool:
    """False only if the worker thread has crashed."""
    return _thread is None or _thread.is_alive() or not config.MQTT_CONSUMER_ENABLED
