#!/usr/bin/env bash
# Renders the experiment plots in a throwaway container (no local matplotlib needed).
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD":/w -w /w python:3.12-slim \
  sh -c "pip install -q --user matplotlib==3.10.* 2>/dev/null; python scripts/plot_experiments.py"
