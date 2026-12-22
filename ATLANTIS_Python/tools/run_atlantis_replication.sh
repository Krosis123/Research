#!/usr/bin/env bash
set -u
out=${1:?Specify an output directory}
mkdir -p "$out"
a=$HOME/.venvs/atlantis-gpu-phase2a/bin/python
t=$HOME/.venvs/atlantis-tensornet/bin/python
export PYTHONPATH=.:tools:$HOME/.local/atlantis-benchmark-deps OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 CUDA_VISIBLE_DEVICES=0 PYTHONDONTWRITEBYTECODE=1
run() {
    key=$1
    py=$2
    shift 2
    if [ -s "$out/$key.json" ]; then return; fi
    number=$1; condition=$2; mode=$3
    shift 3
    timeout -k 5 125 "$py" tools/replicate_atlantis_cases.py "$number" "$condition" "$mode" "$out/$key.json" "$@" >"$out/$key.log" 2>&1
    code=$?
    if [ "$code" != 0 ]; then
        printf '{"status":"worker_exit_or_timeout","exit_code":%s,"case":%s,"condition_index":%s,"mode":"%s"}\n' "$code" "$number" "$condition" "$mode" >"$out/$key.json"
    fi
    printf '%s %s\n' "$key" "$code"
}
run case1-wsl-cpu "$a" 1 0 cpu --repeat 2
run case1-wsl-prob-prune "$a" 1 0 prob-prune
run case1-wsl-prob-full "$a" 1 0 prob-full
run case1-wsl-prob-archived "$a" 1 0 prob-archived
for i in {0..7}; do
    run case2-cpu-$i "$a" 2 "$i" cpu
    run case2-prune-$i "$a" 2 "$i" prob-prune
    run case2-archived-$i "$a" 2 "$i" prob-archived
done
run case2-full-0 "$a" 2 0 prob-full
run case1-cuda "$t" 1 0 cuda --repeat 2
run case1-direct "$a" 1 0 direct-packed --repeat 2
run case2-cuda-0 "$t" 2 0 cuda --repeat 2
run case2-cuda-7 "$t" 2 7 cuda --repeat 2
run case2-direct-0 "$a" 2 0 direct-packed
run case2-direct-7 "$a" 2 7 direct-packed
for pair in 3:0 3:4 4:0 4:3; do
    c=${pair%:*}; i=${pair#*:}
    run case$c-cpu-$i-pilot "$a" "$c" "$i" cpu --starts 128
    run case$c-cuda-$i-pilot "$t" "$c" "$i" cuda --starts 128
    run case$c-direct-$i-pilot "$a" "$c" "$i" direct-packed --starts 128
done
for rep in 2 1 3; do
    for i in {0..4}; do
        run case3-cpu-$i-rep$rep "$a" 3 "$i" cpu --replicate "$rep"
    done
    for i in {0..16}; do
        run case4-cpu-$i-rep$rep "$a" 4 "$i" cpu --replicate "$rep"
    done
done
run case3-cuda-4-full "$t" 3 4 cuda
run case4-cuda-0-full "$t" 4 0 cuda
