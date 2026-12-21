"""HTTP authentication and authorization backend of EMQX (served by the
mqtt-auth Deployment, see infra/manifests/emqx.yaml).

Devices log in with their registered device_id as the username and may only:
  publish   infra/<device_id>/telemetry, infra/<device_id>/availability
  subscribe infra/<device_id>/control
The ingestion service account subscribes to the telemetry of all devices and
publishes control commands.
"""
import hmac
import logging

from fastapi import APIRouter
from pydantic import BaseModel

from app import config
from app.mqtt_consumer import subscription_topic
from app.registry import registry

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/mqtt", tags=["mqtt"])

ALLOW = {"result": "allow"}
DENY = {"result": "deny"}


class AuthRequest(BaseModel):
    username: str = ""
    password: str = ""


class AclRequest(BaseModel):
    username: str = ""
    topic: str = ""
    action: str = ""


def is_service_account(username: str, password: str) -> bool:
    return bool(config.MQTT_SERVICE_PASSWORD) \
        and hmac.compare_digest(username, config.MQTT_SERVICE_USERNAME) \
        and hmac.compare_digest(password, config.MQTT_SERVICE_PASSWORD)


def service_may(topic: str, action: str) -> bool:
    if action == "subscribe":
        return topic in {config.MQTT_TOPIC, subscription_topic()}
    return topic.startswith("infra/") and topic.endswith("/control")


def device_may(device_id: str, topic: str, action: str) -> bool:
    if action == "publish":
        return topic in {f"infra/{device_id}/telemetry", f"infra/{device_id}/availability"}
    return topic == f"infra/{device_id}/control"


@router.post("/auth")
def authenticate(req: AuthRequest):
    username = req.username.strip()
    if not username:
        return DENY
    if is_service_account(username, req.password):
        return ALLOW
    allowed = registry.get(username) is not None
    log.info("MQTT login %s for %s", "allowed" if allowed else "denied", username)
    return ALLOW if allowed else DENY


@router.post("/acl")
def authorize(req: AclRequest):
    username, topic, action = req.username.strip(), req.topic.strip(), req.action.lower()
    if not username or not topic or action not in {"publish", "subscribe"}:
        return DENY
    # The broker only asks about authenticated clients, so a username equal to
    # the service account has already passed the password check.
    if username == config.MQTT_SERVICE_USERNAME and config.MQTT_SERVICE_PASSWORD:
        if service_may(topic, action):
            return ALLOW
    elif registry.get(username) is not None and device_may(username, topic, action):
        return ALLOW
    log.info("MQTT ACL denied %s %s %s", username, action, topic)
    return DENY
