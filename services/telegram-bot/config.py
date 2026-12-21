import os
import re
from zoneinfo import ZoneInfo

API_URL = os.getenv("INGESTION_API_URL", "http://ingestion-service.iot-infra.svc.cluster.local:8000")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
# X-Registration-Token for API calls that change devices
API_TOKEN = os.getenv("REGISTRATION_API_TOKEN", "")
# Comma-separated Telegram user ids allowed to use the bot; empty = everyone.
ALLOWED_USER_IDS = {int(x) for x in os.getenv("ALLOWED_USER_IDS", "").replace(" ", "").split(",") if x}

LOCAL_TZ = ZoneInfo("Europe/Kyiv")
DEVICE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")

# Same limits as the API (services/ingestion-service/app/api/devices.py)
TEMP_MIN, TEMP_MAX = 5.0, 40.0
# Temperature norm of outdoor sensors: target +/- tolerance (alert outside it)
NORM_MIN, NORM_MAX = -40.0, 50.0
TOLERANCE_MIN, TOLERANCE_MAX = 0.5, 30.0
DEFAULT_TOLERANCE = 5.0
HUM_MIN, HUM_MAX = 10.0, 90.0
INDOOR_DEFAULT_TEMP = 22.0
INDOOR_DEFAULT_HUM = 50.0
