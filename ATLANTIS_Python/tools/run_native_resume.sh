#!/usr/bin/env bash
# Additional matched sizes, component ablations, and public native-path smoke checks.
set -u
bundle=$1
records=$2
native_python=$3
aer_python=$4
export PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
mkdir -p "$records"

benchmark() {
    local output=$1
    shift
    if test -f "$output"; then return; fi
    timeout -k 2s 135s "$@" >>"$records/native-resume.log" 2>&1
    local status=$?
    printf '%s\t%s\n' "$(basename "$output")" "$status" >>"$records/native-resume.tsv"
}

if test "${5:-}" = --crossover; then
    for model in case3-04-r2 case4-03-r2; do
        for replicate in 2 3; do
            target="$records/matched-$model-64-$replicate.json"
            benchmark "$target" "$native_python" tools/benchmark_native_cases.py "$bundle/$model.json" "$target" \
                --starts 64 --seconds 54 --passes 2
        done
    done
    touch "$records/native-crossover.done"
    exit
fi

if ! test -f "$records/native-cohort-audit.json"; then
    "$native_python" tools/audit_native_case_results.py "$bundle" "$records" "$records/native-cohort-audit.json" || exit
fi

for model in case3-04-r2 case4-03-r2; do
    for replicate in 1 2; do
        target="$records/matched-$model-512-$replicate.json"
        benchmark "$target" "$native_python" tools/benchmark_native_cases.py "$bundle/$model.json" "$target" \
            --starts 512 --seconds 58 --passes 2
    done
    target="$records/matched-$model-256.json"
    benchmark "$target" "$native_python" tools/benchmark_native_cases.py "$bundle/$model.json" "$target" \
        --starts 256 --seconds 54 --passes 2
    target="$records/aer-$model-4.json"
    benchmark "$target" "$aer_python" tools/benchmark_previous_aer_cases.py "$bundle/$model.json" "$target" \
        --starts 4 --seconds 110
    target="$records/matched-$model-256-2.json"
    benchmark "$target" "$native_python" tools/benchmark_native_cases.py "$bundle/$model.json" "$target" \
        --starts 256 --seconds 54 --passes 2
    target="$records/matched-$model-1024.json"
    benchmark "$target" "$native_python" tools/benchmark_native_cases.py "$bundle/$model.json" "$target" \
        --starts 1024 --seconds 65 --passes 2
done

for replicate in 2 3; do
    target="$records/matched-case4-03-r2-128-$replicate.json"
    benchmark "$target" "$native_python" tools/benchmark_native_cases.py "$bundle/case4-03-r2.json" "$target" \
        --starts 128 --seconds 54 --passes 2
done

for arm in packed serial fresh-buffer gate-sync; do
    target="$records/ablation-case3-04-r2-16-native-$arm-1.json"
    case "$arm" in
        packed) args=(--force-pack);;
        serial) args=(--batch-limit 1);;
        fresh-buffer) args=(--fresh-buffer);;
        gate-sync) args=(--sync-each-gate);;
    esac
    benchmark "$target" "$native_python" tools/benchmark_native_cases.py "$bundle/case3-04-r2.json" "$target" \
        --policy grouped --starts 16 --seconds 54 --passes 2 "${args[@]}"
done

printf 'targets, factors\nA, !A\nB, A\n' >"$records/native-smoke.bnet"
"$native_python" -m atlantis.bnet_cli "$records/native-smoke.bnet" --mode native --starts 4 --horizon 8 --timeout 30 \
    --compact --output "$records/public-native-smoke.json" || exit
"$native_python" -m atlantis.bnet_cli --archive "$bundle/case3-04-r2.json" --mode native --plan \
    --output "$records/public-native-10000-plan.json" || exit
touch "$records/native-resume.done"
