"""MQTT client: consumes telemetry, publishes climate commands."""
import json
import logging
import threading
import time

import paho.mqtt.client as mqtt

from app import config, telemetry
from app.metrics import (MESSAGES_BUFFERED, MESSAGES_PROCESSED, MQTT_CONNECTED,
                         MQTT_SUBSCRIBED, PROCESSING_LATENCY)

log = logging.getLogger(__name__)
SUBACK_FAILURE = 0x80


def subscription_topic() -> str:
    if config.MQTT_SHARED_GROUP:
        return f"$share/{config.MQTT_SHARED_GROUP}/{config.MQTT_TOPIC}"
    return config.MQTT_TOPIC


class MqttConsumer:
    def __init__(self):
        self.client = None
        self.stop = threading.Event()

    # ------------------------------------------------------------------ callbacks
    def on_connect(self, client, userdata, flags, rc):
        if rc != 0:
            log.error("MQTT connection failed, rc=%s", rc)
            MQTT_CONNECTED.set(0)
            return
        log.info("MQTT connected as %s, subscribing to %s", config.MQTT_CLIENT_ID, subscription_topic())
        MQTT_CONNECTED.set(1)
        MQTT_SUBSCRIBED.set(0)
        client.subscribe(subscription_topic(), qos=1)

    def on_subscribe(self, client, userdata, mid, granted_qos):
        # The broker can reject the subscription (e.g. while its auth backend
        # restarts); the client then stays connected but receives nothing.
        if SUBACK_FAILURE in granted_qos:
            MQTT_SUBSCRIBED.set(0)
            log.error("Broker rejected the subscription to %s, retrying in %ss",
                      subscription_topic(), config.SUBSCRIBE_RETRY_SECONDS)

            def retry():
                if client.is_connected() and not self.stop.is_set():
                    client.subscribe(subscription_topic(), qos=1)
            threading.Timer(config.SUBSCRIBE_RETRY_SECONDS, retry).start()
        else:
            MQTT_SUBSCRIBED.set(1)
            log.info("Subscription granted (qos=%s)", granted_qos)

    def on_disconnect(self, client, userdata, rc):
        MQTT_CONNECTED.set(0)
        MQTT_SUBSCRIBED.set(0)
        if rc != 0:
            log.warning("MQTT disconnected unexpectedly, rc=%s", rc)

    def on_message(self, client, userdata, msg):
        started = time.monotonic()
        try:
            status, command = telemetry.process(msg.topic, json.loads(msg.payload.decode("utf-8")))
            if status == "buffered":
                MESSAGES_BUFFERED.inc()  # counted as success once written
            else:
                MESSAGES_PROCESSED.labels(status=status).inc()
            if command is not None:
                self.publish_command(telemetry.device_id_from_topic(msg.topic), command)
        except ValueError as exc:  # bad JSON/encoding, out-of-range values
            log.warning("Invalid message on %s: %s", msg.topic, exc)
            MESSAGES_PROCESSED.labels(status="invalid").inc()
        except Exception:
            log.exception("Error processing message on %s", msg.topic)
            MESSAGES_PROCESSED.labels(status="error").inc()
        finally:
            PROCESSING_LATENCY.observe(time.monotonic() - started)

    # ------------------------------------------------------------------ lifecycle
    def publish_command(self, device_id: str, command: dict):
        client = self.client
        if client and client.is_connected():
            client.publish(f"infra/{device_id}/control", json.dumps(command), qos=1)

    def run(self):
        """Blocking: connect and reconnect until stop is set."""
        client = mqtt.Client(client_id=config.MQTT_CLIENT_ID, clean_session=True)
        if config.MQTT_SERVICE_PASSWORD:
            client.username_pw_set(config.MQTT_SERVICE_USERNAME, config.MQTT_SERVICE_PASSWORD)
        client.on_connect = self.on_connect
        client.on_subscribe = self.on_subscribe
        client.on_disconnect = self.on_disconnect
        client.on_message = self.on_message
        client.reconnect_delay_set(min_delay=1, max_delay=config.MQTT_RECONNECT_MAX_DELAY)
        self.client = client
        while not self.stop.is_set():
            try:
                client.connect(config.MQTT_BROKER, config.MQTT_PORT, config.MQTT_KEEPALIVE)
                client.loop_forever(retry_first_connection=True)
            except Exception as exc:
                log.error("MQTT connection lost, retrying in 5 s: %s", exc)
                self.stop.wait(5)

    def shutdown(self):
        self.stop.set()
        if self.client:
            self.client.disconnect()


consumer = MqttConsumer()
