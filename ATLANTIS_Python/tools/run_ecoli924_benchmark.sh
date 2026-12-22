#!/usr/bin/env bash
# Run from ATLANTIS_Python. Supply the previously verified model folder and a new output folder.
set -u
if [ "$#" -ne 2 ]; then printf 'Usage: %s SOURCE NEW_OUTPUT\n' "$0" >&2; exit 2; fi
src=$1
out=$2
mkdir "$out" || exit 2
a=${AER_PY:-"$HOME/.venvs/atlantis-gpu-phase2a/bin/python"}
t=${TENSOR_PY:-"$HOME/.venvs/atlantis-tensornet/bin/python"}
: "${CUBEWALKERS:?Set CUBEWALKERS to the pinned CubeWalkers checkout}"
export PYTHONPATH=.:tools:"${BENCH_DEPS:-$HOME/.local/atlantis-benchmark-deps}":"$CUBEWALKERS"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 CUDA_VISIBLE_DEVICES=0 PYTHONDONTWRITEBYTECODE=1
cert=$out/certificate.json
"$a" tools/verify_ecoli924_certificate.py "$src" "$cert" --create || exit 1
run() {
    local key=$1
    shift
    timeout -k 5 225 "$@" >"$out/$key.log" 2>&1
    local status=$?
    if [ "$status" = 0 ] && [ "$(wc -l <"$out/$key.log")" -le 1 ]; then
        rm "$out/$key.log"
    elif [ "$status" != 0 ] && [ ! -s "$out/$key.json" ]; then
        printf '{"status":"worker_exit_or_timeout","exit_code":%s,"worker_cap_s":225}\n' "$status" >"$out/$key.json"
    fi
    printf '%s %s\n' "$key" "$status"
}
for method in certificate clingo sat feedback-sat feedback-enum aeon; do
    for repetition in 1 2 3; do
        if [ "$method" = aeon ] && [ "$repetition" != 1 ]; then break; fi
        key=exact-$method-$repetition
        run "$key" prlimit --as=3221225472 -- "$a" tools/benchmark_ecoli924.py \
            "$src" exact "$method" "$out/$key.json" --certificate "$cert" --seconds 18
    done
done
for rep in 1 2; do
    for method in vector cpu-tables cuda cubewalkers boolnet direct; do
        py=$a
        if [ "$method" = cuda ] || [ "$method" = cubewalkers ]; then py=$t; fi
        key=four-$method-$rep
        args=()
        if [ "$rep:$method" = 1:vector ]; then args=(--cohort-csv "$out/original-four-starts.csv"); fi
        run "$key" "$py" tools/benchmark_ecoli924.py "$src" trajectory "$method" "$out/$key.json" --seconds 155 "${args[@]}"
    done
done
for compiler in anf adaptive; do
    for pack in 0 12; do
        for condition in fold retain; do
            args=()
            if [ "$condition" = retain ]; then args=(--retain); fi
            key=ablation-$compiler-$pack-$condition
            run "$key" "$a" tools/benchmark_ecoli924.py "$src" trajectory direct "$out/$key.json" \
                --ticks 1 --passes 1 --compiler "$compiler" --pack "$pack" "${args[@]}"
        done
    done
done
run compiler-plans "$a" tools/benchmark_ecoli924.py "$src" compiler-plans direct "$out/compiler-plans.json"
for variant in fold0 fold12 keep0 keep12; do
    args=(--batch 128 --alternative-width 25)
    case "$variant" in keep*) args+=(--retain);; esac
    case "$variant" in *12) args+=(--pack 12);; esac
    key=layers-$variant
    run "$key" "$a" tools/benchmark_ecoli924.py "$src" layers direct "$out/$key.json" --certificate "$cert" "${args[@]}"
done
run structure "$t" -m tools.benchmark_ecoli924_structure "$src" "$out/structure.json"
for horizon in 1 2 4; do
    key=coherent-$horizon
    run "$key" "$t" -m tools.benchmark_ecoli924_structure "$src" "$out/$key.json" --structure "$out/structure.json" --horizon "$horizon"
done
for cohort in 4 16 64 256 1024 4096; do
    if [ "$cohort" -gt 4 ]; then
        for method in vector cpu-tables cuda cubewalkers boolnet; do
            if [ "$method:$cohort" = boolnet:4096 ]; then continue; fi
            py=$a
            if [ "$method" = cuda ] || [ "$method" = cubewalkers ]; then py=$t; fi
            key=scale-$cohort-$method
            run "$key" "$py" tools/benchmark_ecoli924.py "$src" trajectory "$method" "$out/$key.json" \
                --starts "$cohort" --seconds 120
        done
    fi
    key=scale-$cohort-direct
    run "$key" "$a" tools/benchmark_ecoli924.py "$src" trajectory direct "$out/$key.json" \
        --starts "$cohort" --pack 12 --batch 128 --seconds 170
done
for repetition in 2 3; do
    for method in vector cuda direct; do
        py=$a
        args=()
        if [ "$method" = cuda ]; then py=$t; fi
        if [ "$method" = direct ]; then args=(--pack 12 --batch 128); fi
        key=scale-4096-$method-$repetition
        run "$key" "$py" tools/benchmark_ecoli924.py "$src" trajectory "$method" "$out/$key.json" \
            --starts 4096 --seconds 140 "${args[@]}"
    done
done
for horizon in 1 3 2 4; do
    key=joint-$horizon
    run "$key" "$t" -m tools.benchmark_ecoli924_joint "$src" "$horizon" "$out/$key.json"
done
for horizon in 2 3; do
    for writer in checkpoint composed; do
        key=joint-$horizon-$writer
        run "$key" "$t" -m tools.benchmark_ecoli924_joint "$src" "$horizon" "$out/$key.json" --writer "$writer"
    done
done
"$a" tools/summarize_ecoli924.py --raw "$out" --output "$out/report"
