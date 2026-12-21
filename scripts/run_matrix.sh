#!/usr/bin/env bash
# Runs every chaos scenario in both configurations, then restores the git
# state and renders the plots. ~6-8 min per run.
#   ./scripts/run_matrix.sh                 # all scenarios
#   ./scripts/run_matrix.sh db-pod-failure  # only the given ones
set -uo pipefail
cd "$(dirname "$0")/.."
scenarios=("$@")
if [ ${#scenarios[@]} -eq 0 ]; then
  scenarios=(ingestion-pod-kill emqx-pod-kill db-pod-failure db-network-delay
             ingestion-mqtt-partition ingestion-cpu-stress)
fi
trap './scripts/chaos_experiment.py --restore' EXIT
for config in full baseline; do
  for s in "${scenarios[@]}"; do
    echo "=================== $s / $config ==================="
    ./scripts/chaos_experiment.py "$s" --config "$config" || echo "!!! run failed: $s / $config"
    sleep 30   # let the system settle between runs
  done
done
./scripts/plot_experiments.sh
