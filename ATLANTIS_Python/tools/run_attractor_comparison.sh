#!/usr/bin/env bash
# Sequential, restarted workers. Both interpreters and model inputs are pinned in REPRODUCE.md.
set -u
if [ "$#" -ne 1 ]; then
    printf 'Usage: %s NEW_OUTPUT_DIRECTORY\n' "$0" >&2
    exit 2
fi
: "${AER_PY:?Set AER_PY}"
: "${TENSOR_PY:?Set TENSOR_PY}"
: "${BBM:?Set BBM}"
: "${CUBEWALKERS:?Set CUBEWALKERS}"
out=$1
mkdir "$out" || exit 2
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES=0
export PYTHONPATH=.:tools:"$CUBEWALKERS":"${BENCH_DEPS:-}"
export CUPY_CACHE_DIR="$out/cupy-kernels"
failure() {
    printf '%s\t%s\n' "$1" "$2" >> "$out/failed-workers.tsv"
}
run() {
    key=$1
    shift
    if timeout -k 5 285 "$@" >"$out/$key.log" 2>&1; then
        printf '%s\n' "$key"
    else
        status=$?
        failure "$key" "$status"
    fi
}
for width in 6 8 10 12; do
    for seed in 104 219 503; do
        key=sampling-$width-$seed
        run "$key" "$AER_PY" tools/benchmark_attractor_sampling.py "$width" "$seed" "$out/$key.json"
    done
done
for case in rossini4 bbm-010 bbm-006; do
    for seed in 9517 9518 9519; do
        for arm in scalar vector cpu-tables cuda cubewalkers direct-anf direct-adaptive direct-packed quantum-tables; do
            interpreter=$AER_PY
            if [ "$arm" = cuda ] || [ "$arm" = cubewalkers ]; then interpreter=$TENSOR_PY; fi
            key=trajectory-$case-$arm-$seed
            run "$key" "$interpreter" tools/benchmark_attractor_trajectories.py "$case" "$arm" "$out/$key.json" --bbm "$BBM" --seed "$seed"
        done
    done
done
for case in bbm-006 bbm-004 feedforward-1000-41 small-world-4000-41; do
    for arm in vector cuda cubewalkers; do
        interpreter=$AER_PY
        if [ "$arm" != vector ]; then interpreter=$TENSOR_PY; fi
        key=trajectory-$case-$arm-batch128
        run "$key" "$interpreter" tools/benchmark_attractor_trajectories.py "$case" "$arm" "$out/$key.json" --bbm "$BBM" --starts 128 --horizon 32
    done
done
for method in shared checkpoint; do
    key=coherent-yeast-dense-$method
    run "$key" "$AER_PY" -m tools.benchmark_coherent_evolution "$out/$key.json" --backend dense --method "$method" --horizon 1
done
for backend in tensor mps; do
    key=coherent-yeast-$backend
    run "$key" "$TENSOR_PY" -m tools.benchmark_coherent_evolution "$out/$key.json" --backend "$backend" --horizon 1
done
for case in rossini4 giacomantonio5 budding-yeast-taoma15 bbm-010; do
    for period in 1 2; do
        for oracle in trace adaptive; do
            key=oracle-$case-$period-$oracle
            run "$key" "$AER_PY" tools/benchmark_attractor_oracles.py "$case" "$period" "$oracle" "$out/$key.json" --bbm "$BBM"
        done
    done
done
for horizon in 1 4 16; do
    key=coherent-yeast-sparse-$horizon
    run "$key" "$TENSOR_PY" -m tools.benchmark_final_quantum sparse "$out/$key.json" --horizon "$horizon"
done
for horizon in 1 2 4; do
    for backend in dense tensor mps; do
        interpreter=$TENSOR_PY
        if [ "$backend" = dense ]; then interpreter=$AER_PY; fi
        key=coherent-giacomantonio5-$horizon-$backend-bnet
        run "$key" "$interpreter" -m tools.benchmark_coherent_evolution "$out/$key.json" --fixture giacomantonio5 --horizon "$horizon" --backend "$backend"
    done
done
for case in bbm-004 small-world-4000-41; do
    key=trajectory-$case-cubewalkers-batch128-block16
    run "$key" "$TENSOR_PY" tools/benchmark_attractor_trajectories.py "$case" cubewalkers "$out/$key.json" --bbm "$BBM" --starts 128 --horizon 32 --cube-block 16
done
printf 'All bounded workers finished.\n'
