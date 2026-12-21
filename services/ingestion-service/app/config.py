"""Settings from environment variables (see infra/manifests/ingestion.yaml).

Other modules read them as ``config.NAME`` at call time, so tests can
monkeypatch them.
"""
import os
import socket


def _int(name, default):
    return int(os.getenv(name, str(default)))


def _float(name, default):
    return float(os.getenv(name, str(default)))


# --------------------------------------------------------------------------- MQTT
MQTT_BROKER = os.getenv("MQTT_BROKER", "emqx-service.iot-infra.svc.cluster.local")
MQTT_PORT = _int("MQTT_PORT", 1883)
MQTT_TOPIC = os.getenv("MQTT_TOPIC", "infra/+/telemetry")
MQTT_KEEPALIVE = _int("MQTT_KEEPALIVE", 60)
MQTT_SERVICE_USERNAME = os.getenv("MQTT_SERVICE_USERNAME", "ingestion-service")
MQTT_SERVICE_PASSWORD = os.getenv("MQTT_SERVICE_PASSWORD", "")
# Shared subscription: with N replicas every message goes to exactly one of them.
# Empty = plain subscription.
MQTT_SHARED_GROUP = os.getenv("MQTT_SHARED_GROUP", "ingestion")
# Must be unique per replica, otherwise EMQX keeps kicking the older session.
MQTT_CLIENT_ID = os.getenv("MQTT_CLIENT_ID", f"ingestion-{socket.gethostname()}")
# Cap of paho's reconnect backoff (default 120 s): in a chaos experiment most of
# a 70 s outage was spent waiting between reconnect attempts.
MQTT_RECONNECT_MAX_DELAY = _int("MQTT_RECONNECT_MAX_DELAY", 5)
# false = HTTP API only. The mqtt-auth Deployment runs this way and serves
# EMQX authentication independently of the telemetry consumer.
MQTT_CONSUMER_ENABLED = os.getenv("MQTT_CONSUMER_ENABLED", "true").lower() == "true"
SUBSCRIBE_RETRY_SECONDS = 5

# --------------------------------------------------------------------------- database
DB_HOST = os.getenv("DB_HOST", "timescaledb-service.iot-infra.svc.cluster.local")
DB_PORT = _int("DB_PORT", 5432)
DB_NAME = os.getenv("DB_NAME", "telemetry_db")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASS = os.getenv("DB_PASS", "")
DB_POOL_MAX = _int("DB_POOL_MAX", 10)
DB_POOL_WAIT_SECONDS = _float("DB_POOL_WAIT_SECONDS", 5)
DB_CONNECT_TIMEOUT = _int("DB_CONNECT_TIMEOUT", 5)
# Fail fast on a dead database instead of hanging on an open connection: in the
# "db-pod-failure" experiment a hanging handler made EMQX drop 34% of messages.
DB_TCP_USER_TIMEOUT_MS = _int("DB_TCP_USER_TIMEOUT_MS", 5000)
DB_STATEMENT_TIMEOUT_MS = _int("DB_STATEMENT_TIMEOUT_MS", 5000)

# --------------------------------------------------------------------------- degradation
# The device registry is cached and refreshed periodically, so MQTT auth and
# automation keep working while the database is unavailable.
REGISTRY_REFRESH_SECONDS = _float("REGISTRY_REFRESH_SECONDS", 15)
# Telemetry that cannot be written is kept in memory and written later.
WRITE_BUFFER_MAX = _int("WRITE_BUFFER_MAX", 100_000)
WRITE_BATCH_SIZE = _int("WRITE_BATCH_SIZE", 500)

# --------------------------------------------------------------------------- API
# Required in the X-Registration-Token header of every call that changes devices.
REGISTRATION_API_TOKEN = os.getenv("REGISTRATION_API_TOKEN", "")
LOCAL_TIMEZONE = os.getenv("LOCAL_TIMEZONE", "Europe/Kyiv")
