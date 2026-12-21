#!/usr/bin/env bash
# Recreates the whole system from this repository on any machine with Docker:
#
#   git clone https://gitlab.com/maxfediura/maksik_diplom.git && cd maksik_diplom
#   cp /path/to/your/saved/.env .env      # tokens and passwords (not in git)
#   ./scripts/bootstrap.sh
#
# The only imperative steps: the kind cluster, local images, the ArgoCD install,
# the Secrets from .env (scripts/apply-secrets.sh) and the root Application. Everything else (ingress-nginx, Prometheus/Grafana
# with the dashboards, KEDA, Chaos Mesh, EMQX, TimescaleDB, services, secrets,
# alerts) is synced by ArgoCD from git. At the end the experiment results from
# results/ are loaded into TimescaleDB for the "IoT Experiments" dashboard.
set -euo pipefail
cd "$(dirname "$0")/.."
CLUSTER=iot-sre-cluster
HOSTS="grafana.local prometheus.local alertmanager.local argocd.local emqx.local api.iot.local ngrok.local chaos.local"

# ------------------------------------------------------------------ prerequisites
missing=""
for cmd in docker kind kubectl python3; do
  command -v "$cmd" >/dev/null || missing="$missing $cmd"
done
[ -z "$missing" ] || { echo "Install first:$missing (see README.md)"; exit 1; }
python3 -c 'import yaml' 2>/dev/null || { echo "Install PyYAML: pip install pyyaml"; exit 1; }
[ -f "${ENV_FILE:-.env}" ] || { echo "No .env: put your saved .env here, or cp .env.example .env" \
  "and fill it in (see infra/secrets/README.md)"; exit 1; }

# ------------------------------------------------------------------ cluster + images
kind get clusters | grep -qx "$CLUSTER" || kind create cluster --config infra/kind/cluster.yaml
kubectl config use-context "kind-$CLUSTER" >/dev/null

# Images are built locally (manifests use imagePullPolicy: IfNotPresent).
tag() { grep -m1 -o "$1:v[0-9]*" "$2" | cut -d: -f2; }
INGESTION_TAG=$(tag ingestion-service infra/manifests/ingestion.yaml)
BOT_TAG=$(tag telegram-bot infra/manifests/telegram-bot.yml)
SIM_TAG=$(tag device-simulator infra/manifests/device-simulator.yaml)
docker build -t "ingestion-service:$INGESTION_TAG" services/ingestion-service
docker build -t "telegram-bot:$BOT_TAG" services/telegram-bot
docker build -t "device-simulator:$SIM_TAG" services/device-simulator
kind load docker-image "ingestion-service:$INGESTION_TAG" "telegram-bot:$BOT_TAG" \
  "device-simulator:$SIM_TAG" --name "$CLUSTER"

# ------------------------------------------------------------------ ArgoCD + root app
ARGOCD_VERSION=$(grep -o 'argo-cd/v[0-9.]*' infra/argocd-install/kustomization.yaml | cut -d/ -f2)
kubectl create namespace argocd --dry-run=client -o yaml | kubectl apply -f -
kubectl apply --server-side --force-conflicts -n argocd \
  -f "https://raw.githubusercontent.com/argoproj/argo-cd/${ARGOCD_VERSION}/manifests/install.yaml"
kubectl rollout status deploy/argocd-repo-server -n argocd --timeout=300s
RESTART=0 ./scripts/apply-secrets.sh      # .env -> Secrets (incl. GitLab access for ArgoCD)
kubectl apply -f infra/argocd/root.yaml

# ------------------------------------------------------------------ wait for the sync
echo "Waiting for ArgoCD to deploy everything (10-15 min on the first run)..."
for _ in $(seq 1 120); do
  apps=$(kubectl get applications -n argocd --no-headers \
    -o custom-columns=N:.metadata.name,S:.status.sync.status,H:.status.health.status 2>/dev/null || true)
  total=$(printf '%s\n' "$apps" | grep -c . || true)
  ready=$(printf '%s\n' "$apps" | grep -c 'Synced *Healthy' || true)
  echo "  applications Synced/Healthy: $ready/$total"
  [ "$total" -ge 8 ] && [ "$ready" -eq "$total" ] && break
  sleep 15
done
kubectl rollout status statefulset/timescaledb -n iot-infra --timeout=300s
kubectl rollout status deploy/ingestion-service -n iot-infra --timeout=300s  # creates the schema

# ------------------------------------------------------------------ experiment results
./scripts/experiments_db.py || echo "WARNING: results not imported, run ./scripts/experiments_db.py later"

# ------------------------------------------------------------------ access
if docker port "$CLUSTER-control-plane" 80 >/dev/null 2>&1; then
  IP=127.0.0.1   # ports published by infra/kind/cluster.yaml
else
  IP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$CLUSTER-control-plane")
fi
echo
echo "Done. Add once to /etc/hosts (Windows: C:\\Windows\\System32\\drivers\\etc\\hosts):"
echo "  $IP  $HOSTS"
grep -q "grafana.local" /etc/hosts 2>/dev/null && echo "(/etc/hosts already has *.local entries - check the IP)"
echo "Logins: admin; passwords are in your .env: Grafana GRAFANA_ADMIN_PASSWORD, ArgoCD" \
  "ARGOCD_ADMIN_PASSWORD, EMQX EMQX_DASHBOARD_PASSWORD, Prometheus/Alertmanager/Chaos Mesh/ngrok/API" \
  "WEB_USER + WEB_PASSWORD."
