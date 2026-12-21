#!/usr/bin/env bash
# Usage: ./run.sh [STAGES] [INTERVAL]
#   ./run.sh "10:60,50:120,100:120,10:60" 1
set -euo pipefail
cd "$(dirname "$0")"
STAGES="${1:-10:60,50:120,100:120,10:60}"
INTERVAL="${2:-1}"

kubectl delete job mqtt-load -n iot-infra --ignore-not-found --wait=true
kubectl create configmap mqtt-load-script -n iot-infra \
  --from-file=mqtt_load.py --dry-run=client -o yaml | kubectl apply -f -
sed -e "s|value: \"10:60,50:120,100:120,10:60\"|value: \"${STAGES}\"|" \
    -e "s|value: \"1\"$|value: \"${INTERVAL}\"|" job.yaml | kubectl apply -f -
kubectl wait --for=condition=Ready pod -l app=mqtt-load -n iot-infra --timeout=120s
kubectl logs -f job/mqtt-load -n iot-infra
