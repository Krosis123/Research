#!/usr/bin/env bash
# Reproduce all v1.01 model variants and input conditions through desktop discovery.
set -u
models=${1:?v1.01 manifest directory}
records=${2:?Results directory}
python=${3:?Native runner Python}
export PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
for manifest in "$models"/v101-*.json; do
    key=$(basename "$manifest" .json)
    case "$key" in *-provenance) continue;; esac
    target="$records/check-$key.json"
    if test -s "$target"; then continue; fi
    timeout -k 2s 295s "$python" tools/time_final_desktop.py "$manifest" "$target" \
        --verify-source --seconds 260 >"$records/check-$key.log" 2>&1
    printf '%s\t%s\n' "$key" "$?" >>"$records/v101-native-status.tsv"
done
touch "$records/v101-native.done"
