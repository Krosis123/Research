# Reproduce the coherent evolution panel

Run from `ATLANTIS_Python` under WSL2 with the existing isolated Aer and cuQuantum environments. Get the pinned `ra1076.bnet` from the existing model setup. The runner checks its source and imported fingerprints against the archived trajectory. All GPU configurations run sequentially. [Pinned model and environment setup](../biological-gpu-scaling/REPRODUCTION.md)

```bash
export PYTHONPATH=. CUDA_VISIBLE_DEVICES=0 OPENBLAS_NUM_THREADS=2 PYTHONDONTWRITEBYTECODE=1
aer="$HOME/.venvs/atlantis-gpu-phase2a/bin/python"
tn="$HOME/.venvs/atlantis-tensornet/bin/python"
ra="$HOME/atlantis-biological-scaling/ra1076.bnet"
out="$(mktemp -d)"

run() {
    local env="$1" name="$2" seconds="$3"
    shift 3
    timeout -k 5 "$seconds" "$env" -m tools.benchmark_coherent_evolution "$out/$name.json" "$@"
}

run "$aer" ra8-interference 70 --model "$ra" --width 8 --horizon 2 --task interference
for method in shared history checkpoint; do
    run "$tn" "ra8-h8-$method" 95 --model "$ra" --width 8 --horizon 8 --backend tensor --method "$method"
done
run "$aer" ra12-dense 90 --model "$ra" --width 12 --boundary 2 --horizon 2
for layout in paired registers; do
    run "$tn" "ra12-mps-$layout" 110 --model "$ra" --width 12 --boundary 2 --horizon 2 --backend mps --layout "$layout"
done
run "$tn" ra12-h16 120 --model "$ra" --width 12 --boundary 2 --horizon 16 --backend tensor
run "$tn" ra16-h16 120 --model "$ra" --width 16 --boundary 12 --horizon 16 --backend tensor
for horizon in 1 2 4 8 16; do
    run "$tn" "ra20-h$horizon" 140 --model "$ra" --width 20 --boundary 6 --horizon "$horizon" --backend tensor
    run "$tn" "ra32-h$horizon" 135 --model "$ra" --width 32 --scope-strategy feedback \
        --boundary 16 --horizon "$horizon" --backend tensor --trace
done
run "$tn" ra32-trim 135 --model "$ra" --width 32 --scope-strategy feedback --boundary 16 \
    --horizon 16 --backend tensor --trim-initial

run "$tn" yeast-h1 80 --horizon 1 --backend tensor
run "$tn" yeast-h2 130 --horizon 2 --backend tensor
run "$tn" yeast-h4-registers 65 --horizon 4 --backend tensor --layout registers --trace --repeats 1
run "$tn" ra20-checkpoint 60 --model "$ra" --width 20 --boundary 6 \
    --horizon 16 --method checkpoint --backend tensor --trace --repeats 1

for rounds in 0 1 4 16 32 64 128; do
    run "$aer" "sbf-$rounds" 95 --horizon 2 --task grover --target SBF \
        --compact --kickback --rounds "$rounds" --fusion
done
run "$aer" sbf-256 100 --horizon 2 --task grover --target SBF --compact --kickback \
    --aer-native --rounds 256 --fusion
run "$aer" cdc14-256 95 --horizon 2 --task grover --target Cdc14 \
    --compact --kickback --rounds 256 --fusion
```

When a process reaches its deadline, GNU `timeout` returns 124. The JSON checkpoint records the admitted resources before execution. Keep the trace to distinguish a contraction timeout from memory or gate admission. In the archived panel the timed-out rows include the shell-measured timeout and selected planner messages. Timing and path selection may vary by host.

The direct path was checked with a fresh one-update RA checkpoint using `--target 128 --chunk 1 --seed 11808 --case-safe-symbols --batch 128 --pack-width 12`, an aerobic 572-gene workbook replay using `--horizon 1 --chunk 1 --seed 2501`, and the 924-gene activity command with the archived boundary manifest. [RA command](../biological-gpu-scaling/REPRODUCTION.md) · [572-gene command](../distinct-gene-gpu/REPRODUCTION.md) · [924-gene command](../expanded-gene-gpu/README.md)
