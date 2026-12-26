#!/usr/bin/env bash
# Runs inside WSL from the ATLANTIS_Python folder. Uses the existing Aer GPU environment.
set -u
cd "$(dirname "$0")/.."
export PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
"$HOME/.venvs/atlantis-gpu-phase2a/bin/python" tools/benchmark_strict_bnet.py \
  "case study networks/CaseStudy1/Network-corrected.bnet" "case study networks/CaseStudy1/Network-inputs.json" \
  --output docs/strict-197/results/gpu-benchmark.json "$@" 2>&1 | tee docs/strict-197/results/gpu-benchmark.log
