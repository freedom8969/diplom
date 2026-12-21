#!/usr/bin/env bash
# .env -> Kubernetes Secrets. Secrets are NOT in git: the single .env file
# (kept outside the repository) is the source of all tokens and passwords.
#
#   ./scripts/apply-secrets.sh            # uses ./.env
#   ENV_FILE=~/safe/iot.env ./scripts/apply-secrets.sh
#
# Idempotent: run it again after changing .env. bootstrap.sh calls it before
# ArgoCD starts. Values are never printed.
set -euo pipefail
cd "$(dirname "$0")/.."
ENV_FILE=${ENV_FILE:-.env}
[ -f "$ENV_FILE" ] || { echo "No $ENV_FILE: cp .env.example .env and fill it in"; exit 1; }
# Read KEY=VALUE literally (no shell expansion: passwords may contain $, spaces, quotes).
while IFS= read -r line || [ -n "$line" ]; do
  line=${line%$'\r'}
  [[ $line =~ ^[[:space:]]*(#|$) ]] && continue
  [[ $line =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
  key=${BASH_REMATCH[1]} val=${BASH_REMATCH[2]}
  if [[ $val =~ ^\"(.*)\"$ || $val =~ ^\'(.*)\'$ ]]; then val=${BASH_REMATCH[1]}; fi
  export "$key=$val"
done < "$ENV_FILE"

missing=""
# GITHUB_USERNAME / GITHUB_TOKEN are optional: a public repository needs no credentials.
for v in GITHUB_REPO_URL TELEGRAM_BOT_TOKEN NGROK_AUTHTOKEN POSTGRES_PASSWORD \
         MQTT_SERVICE_PASSWORD REGISTRATION_API_TOKEN GRAFANA_ADMIN_PASSWORD \
         EMQX_DASHBOARD_PASSWORD ARGOCD_ADMIN_PASSWORD WEB_PASSWORD; do
  [ -n "${!v:-}" ] || missing="$missing $v"
done
[ -z "$missing" ] || { echo "Fill in $ENV_FILE:$missing"; exit 1; }

for ns in argocd iot-infra monitoring chaos-mesh; do
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
done

# secret <namespace> <name> KEY=value... (empty values are skipped)
secret() {
  local ns=$1 name=$2 args=()
  shift 2
  for kv in "$@"; do
    [ -n "${kv#*=}" ] && args+=("--from-literal=$kv")
  done
  kubectl create secret generic "$name" -n "$ns" "${args[@]}" --dry-run=client -o yaml \
    | kubectl apply -f - >/dev/null
  # Not managed by ArgoCD: drop the tracking id left from the time the secret
  # was in git, and never let a sync prune it.
  kubectl annotate secret "$name" -n "$ns" --overwrite >/dev/null \
    argocd.argoproj.io/tracking-id- argocd.argoproj.io/sync-options=Prune=false
  kubectl label secret "$name" -n "$ns" --overwrite app.kubernetes.io/managed-by=apply-secrets >/dev/null
  echo "  $ns/$name"
}

echo "Applying secrets from $ENV_FILE:"
# The repository moved from GitLab to GitHub: drop the old credentials.
kubectl delete secret gitlab-maksik-diplom-repo -n argocd --ignore-not-found >/dev/null
secret argocd github-diplom-repo type=git url="$GITHUB_REPO_URL" \
  username="$GITHUB_USERNAME" password="$GITHUB_TOKEN"
kubectl label secret github-diplom-repo -n argocd --overwrite \
  argocd.argoproj.io/secret-type=repository >/dev/null

secret iot-infra telegram-secret TELEGRAM_BOT_TOKEN="$TELEGRAM_BOT_TOKEN" \
  ALLOWED_USER_IDS="${TELEGRAM_ALLOWED_USER_IDS:-}"
secret iot-infra timescaledb-secret POSTGRES_DB="${POSTGRES_DB:-telemetry_db}" \
  POSTGRES_USER="${POSTGRES_USER:-postgres}" POSTGRES_PASSWORD="$POSTGRES_PASSWORD"
secret iot-infra ingestion-mqtt-credentials \
  MQTT_SERVICE_USERNAME="${MQTT_SERVICE_USERNAME:-ingestion-service}" \
  MQTT_SERVICE_PASSWORD="$MQTT_SERVICE_PASSWORD"
secret iot-infra ngrok-authtoken NGROK_AUTHTOKEN="$NGROK_AUTHTOKEN"
secret iot-infra emqx-dashboard EMQX_DASHBOARD__DEFAULT_PASSWORD="$EMQX_DASHBOARD_PASSWORD"
secret iot-infra api-token REGISTRATION_API_TOKEN="$REGISTRATION_API_TOKEN"

secret monitoring grafana-admin admin-user="${GRAFANA_ADMIN_USER:-admin}" \
  admin-password="$GRAFANA_ADMIN_PASSWORD"
# Telegram notifications of Alertmanager (prometheus-values.yaml): the same
# bot, chat = TELEGRAM_ALERT_CHAT_ID or the first allowed user.
alert_chat=${TELEGRAM_ALERT_CHAT_ID:-${TELEGRAM_ALLOWED_USER_IDS%%,*}}
alert_chat=${alert_chat// /}
[ -n "$alert_chat" ] || echo "  WARNING: TELEGRAM_ALERT_CHAT_ID is empty, alerts will not reach Telegram"
secret monitoring alertmanager-telegram bot-token="$TELEGRAM_BOT_TOKEN" chat-id="${alert_chat:-0}"
# TimescaleDB data source of Grafana ($TIMESCALEDB_PASSWORD in the provisioning file)
secret monitoring grafana-timescaledb TIMESCALEDB_USER="${POSTGRES_USER:-postgres}" \
  TIMESCALEDB_PASSWORD="$POSTGRES_PASSWORD"

# Basic auth of the web UIs without their own login (Prometheus, Alertmanager,
# Chaos Mesh, ngrok inspector, API): htpasswd line in every ingress namespace.
docker pull -q httpd:2.4-alpine >/dev/null
web_sha=$(printf '%s:%s' "${WEB_USER:-admin}" "$WEB_PASSWORD" | sha256sum | cut -c1-16)
for ns in monitoring chaos-mesh iot-infra; do
  have=$(kubectl get secret web-basic-auth -n "$ns" \
    -o jsonpath='{.metadata.annotations.iot/credentials-sha}' 2>/dev/null || true)
  if [ "$web_sha" != "$have" ]; then
    htline=$(docker run --rm httpd:2.4-alpine htpasswd -nbm "${WEB_USER:-admin}" "$WEB_PASSWORD" | head -1)
    secret "$ns" web-basic-auth auth="$htline" >/dev/null
    kubectl annotate secret web-basic-auth -n "$ns" --overwrite "iot/credentials-sha=$web_sha" >/dev/null
  fi
  echo "  $ns/web-basic-auth"
done

# ArgoCD admin password: bcrypt hash in argocd-secret (only once ArgoCD is installed)
if [ -n "${ARGOCD_ADMIN_PASSWORD:-}" ] && kubectl get secret argocd-secret -n argocd >/dev/null 2>&1; then
  want=$(printf '%s' "$ARGOCD_ADMIN_PASSWORD" | sha256sum | cut -c1-16)
  have=$(kubectl get secret argocd-secret -n argocd \
    -o jsonpath='{.metadata.annotations.iot/admin-password-sha}' 2>/dev/null || true)
  if [ "$want" != "$have" ]; then
    hash=$(docker run --rm httpd:2.4-alpine htpasswd -nbBC 10 "" "$ARGOCD_ADMIN_PASSWORD" \
      | tr -d ':\n' | sed 's/^\$2y/$2a/')
    kubectl patch secret argocd-secret -n argocd --type merge -p "{\"stringData\": {
      \"admin.password\": \"$hash\", \"admin.passwordMtime\": \"$(date -u +%FT%TZ)\"}}" >/dev/null
    kubectl annotate secret argocd-secret -n argocd --overwrite "iot/admin-password-sha=$want" >/dev/null
  fi
  echo "  argocd/argocd-secret (admin password)"
fi

# Pods read secrets at start: restart the ones whose secrets may have changed.
if [ "${RESTART:-1}" = 1 ]; then
  for d in ingestion-service mqtt-auth telegram-bot ngrok emqx; do
    kubectl rollout restart deploy/"$d" -n iot-infra >/dev/null 2>&1 || true
  done
  kubectl rollout restart deploy/prometheus-stack-grafana -n monitoring >/dev/null 2>&1 || true
fi
echo "Done."
