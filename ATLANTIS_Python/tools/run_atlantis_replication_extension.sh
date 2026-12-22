#!/usr/bin/env bash
set -u
out=${1:?Specify existing output directory}
sources=${2:?Specify prepared source directory}
bbm=${3:?Specify pinned BBM root}
ecoli=${4:?Specify pinned 924-gene export directory}
skin=${5:?Specify pinned 760-variable BNET}
a=${AER_PY:-$HOME/.venvs/atlantis-gpu-phase2a/bin/python}
t=${TENSOR_PY:-$HOME/.venvs/atlantis-tensornet/bin/python}
export PYTHONPATH=.:tools:"${BENCH_DEPS:-$HOME/.local/atlantis-benchmark-deps}" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 CUDA_VISIBLE_DEVICES=0 PYTHONDONTWRITEBYTECODE=1
run() {
    local key=$1
    shift
    if [ -s "$out/$key.json" ]; then return; fi
    timeout -k 5 125 "$@" "$out/$key.json" >"$out/$key.log" 2>&1
    local code=$?
    if [ "$code" != 0 ]; then
        printf '{"status":"worker_exit_or_timeout","exit_code":%s,"timeout_s":125}\n' "$code" >"$out/$key.json"
    fi
    printf '%s %s\n' "$key" "$code"
}
case_run() {
    local key=$1 py=$2 n=$3 cond=$4 mode=$5
    shift 5
    if [ -s "$out/$key.json" ]; then return; fi
    run "$key" "$py" tools/replicate_atlantis_cases.py "$n" "$cond" "$mode" "$@"
}
case_run yeast-trajectory "$a" 1 0 prob-archived
case_run case2-stochastic-five-points "$a" 2 7 prob-prune
for i in 0 1; do
    case_run case2-saved-$i "$a" 2 "$i" prob-saved-subset
done
run coherent-yeast "$t" -m tools.replicate_atlantis_coherent 1 0 16
run coherent-mcf7 "$t" -m tools.replicate_atlantis_coherent 2 7 16
for row in 3:0:128 3:1:128 3:4:10000 4:0:128 4:3:10000; do
    n=${row%%:*}
    rest=${row#*:}
    i=${rest%%:*}
    starts=${rest#*:}
    for method in cuda direct-packed; do
        py=$a
        if [ "$method" = cuda ]; then py=$t; fi
        case_run "retry-$n-$i-$starts-$method" "$py" "$n" "$i" "$method" --starts "$starts"
    done
done
for row in yeast mcf7 crc mapk tcr imc1010 epi300 skin2d ecoli924 ra1076; do
    options=()
    case "$row" in
        yeast) model="$sources/yeast.bnet" ;;
        mcf7) model="$sources/mcf7.bnet" ;;
        crc) model="$sources/crc.bnet"; options=(--config "$sources/crc.json" --declared-constants) ;;
        mapk) models=("$bbm"/models/\[id-070\]*/model.bnet); model=${models[0]}; options=(--case-safe --zero-external) ;;
        tcr) models=("$bbm"/models/\[id-012\]*/model.bnet); model=${models[0]}; options=(--case-safe --zero-external) ;;
        epi300) models=("$bbm"/models/\[id-247\]*/model.bnet); model=${models[0]}; options=(--case-safe --zero-external) ;;
        imc1010) model="$sources/imc1010/imc1010v1.bnet"
                 options=(--config docs/distinct-gene-gpu/results/glucose-aerobic-config.json) ;;
        skin2d) model="$skin"; options=(--config docs/EPIDERMIS2D_THRESHOLD_INPUTS.json) ;;
        ecoli924) model="$ecoli/ecoli-924-aerobic-glucose.bnet"
                  options=(--config "$ecoli/ecoli-924-aerobic-glucose.inputs.json") ;;
        ra1076) model="$sources/ra1076.bnet"; options=(--case-safe --zero-external) ;;
    esac
    if [ ! -f "$model" ]; then printf '%s missing source file\n' "$row"; continue; fi
    for method in vector cuda direct; do
        py=$a
        if [ "$method" = cuda ]; then py=$t; fi
        run "scale-$row-$method" "$py" tools/benchmark_atlantis_replication_scaling.py "$model" "$method" "${options[@]}"
    done
done
