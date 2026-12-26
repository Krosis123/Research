#!/usr/bin/env bash
# Run the Windows desktop's archive backend in bounded, sequential WSL workers.
set -u
original=${1:?Original cohort directory}
models=${2:?Sourced-model cohort directory}
records=${3:?Results directory}
python=${4:?Native runner Python}
phase=${5:-all}
export PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
mkdir -p "$records"

measure() {
    local source=$1 key=$2 passes=$3 seconds=$4
    local target="$records/$key.json"
    if test -s "$target"; then return; fi
    timeout -k 2s 295s "$python" tools/time_final_desktop.py "$source" "$target" \
        --passes "$passes" --seconds "$seconds" >"$records/$key.log" 2>&1
    printf '%s\t%s\n' "$key" "$?" >>"$records/final-native-status.tsv"
}

if test "$phase" = all || test "$phase" = original; then
    for path in "$original"/case?-??-r?.json; do
        key=$(basename "$path" .json)
        if test -s "$records/gpu-$key.json"; then continue; fi
        measure "$path" "gui-$key-1" 1 283
    done
fi

if test "$phase" = all || test "$phase" = scale; then
    for size in 8 128 1024 10000; do
        for model in cancer183 epi300 metabolism355 imc720 skin760 ra1076 ecoli1087; do
            manifest="$models/$model-$size.json"
            if test -s "$manifest"; then measure "$manifest" "large-$model-$size" 1 283; fi
        done
    done
    touch "$records/native-scale.done"
fi

if test "$phase" = all || test "$phase" = repeats; then
    for path in "$original"/case[12]-??-r2.json; do
        key=$(basename "$path" .json)
        for trial in 1 2 3; do measure "$path" "repeat-$key-$trial" 2 125; done
    done
    for key in case3-04-r2 case4-03-r2; do
        for trial in 1 2 3; do measure "$original/$key.json" "repeat-$key-$trial" 1 283; done
    done
    touch "$records/native-repeats.done"
fi
