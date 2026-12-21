"""Prometheus metrics. The SLO rules (infra/monitoring/slo-rules.yaml) and the
Grafana dashboards are built on these names."""
from prometheus_client import Counter, Gauge, Histogram

# status: success | buffered | error (our fault, burns the error budget) |
#         invalid | rejected_unregistered (client's fault, like HTTP 4xx)
MESSAGES_PROCESSED = Counter(
    "iot_messages_processed_total", "MQTT telemetry messages processed", ["status"])
MESSAGES_BUFFERED = Counter(
    "iot_messages_buffered_total", "Messages buffered because the database was unavailable")
# The latency SLO threshold (200 ms) must be a bucket boundary.
PROCESSING_LATENCY = Histogram(
    "iot_message_processing_seconds", "MQTT message processing latency",
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.5, 5.0))

MQTT_CONNECTED = Gauge("iot_mqtt_connected", "1 if connected to the broker")
MQTT_SUBSCRIBED = Gauge("iot_mqtt_subscribed", "1 if the broker granted the telemetry subscription")
DEVICE_LAST_SEEN = Gauge(
    "iot_device_last_seen_timestamp_seconds",
    "Unix time of the last accepted telemetry message", ["device_id"])
DEVICE_TEMPERATURE = Gauge(
    "iot_device_temperature_celsius", "Last temperature reported by the device", ["device_id"])
DEVICE_HUMIDITY = Gauge(
    "iot_device_humidity_percent", "Last humidity reported by the device", ["device_id"])

# Registered devices, exported from the registry cache for the user-facing
# alerts (device name instead of id, climate targets). The value of
# iot_device_info is the time this replica loaded the device: replicas may
# briefly disagree after a rename, and the alerts take the freshest name.
DEVICE_INFO = Gauge(
    "iot_device_info", "Registered device; value = when this replica loaded it",
    ["device_id", "name", "type"])
DEVICE_TARGET_TEMPERATURE = Gauge(
    "iot_device_target_temperature_celsius", "Target temperature set in the bot", ["device_id"])
DEVICE_TEMPERATURE_TOLERANCE = Gauge(
    "iot_device_temperature_tolerance_celsius",
    "Allowed deviation from the target temperature (outdoor norm); absent = no norm",
    ["device_id"])
DEVICE_TARGET_HUMIDITY = Gauge(
    "iot_device_target_humidity_percent", "Target humidity set in the bot", ["device_id"])

WRITE_BUFFER_SIZE = Gauge("iot_write_buffer_size", "Telemetry rows waiting for the database")
REGISTRY_AGE = Gauge(
    "iot_device_registry_age_seconds", "Seconds since the device registry cache was refreshed")
