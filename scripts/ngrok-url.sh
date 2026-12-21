#!/usr/bin/env bash
# Prints the current public MQTT address of the in-cluster ngrok agent,
# ready to paste into the Wokwi sketch (mqtt_server / mqtt_port).
set -euo pipefail
cd "$(dirname "$0")/.."
# basic auth of the ingress: WEB_USER / WEB_PASSWORD from .env
user=$(sed -n 's/^WEB_USER=//p' .env 2>/dev/null); pass=$(sed -n 's/^WEB_PASSWORD=//p' .env 2>/dev/null)
url=$(curl -s -u "${user:-admin}:$pass" http://ngrok.local/api/tunnels |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["tunnels"][0]["public_url"])')
host=${url#tcp://}
echo "$url"
echo "const char* mqtt_server = \"${host%:*}\";"
echo "const int mqtt_port = ${host##*:};"
