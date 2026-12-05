# Reproduce the coherent depth pilot

Run from `ATLANTIS_Python` in WSL2 Ubuntu. Use the pinned `ra1076.bnet` and environments from the prior checkpoint. The validation used the RTX 4060 Laptop GPU and a 4 GiB program budget. Each command has an outer deadline. Run GPU jobs sequentially. [Model fingerprints and environments](../coherent-biological-search/REPRODUCTION.md)

```bash
export PYTHONPATH=. OPENBLAS_NUM_THREADS=2 CUDA_VISIBLE_DEVICES=0 PYTHONDONTWRITEBYTECODE=1
aer="$HOME/.venvs/atlantis-gpu-phase2a/bin/python"
tn="$HOME/.venvs/atlantis-tensornet/bin/python"
model="$HOME/atlantis-biological-scaling/ra1076.bnet"
out="$(mktemp -d)"
printf '%s  %s\n' 9880ebd5389094125c1612290283cfc6a9ba51f2bfb0fb18e6f096ecce232bb2 "$model" | sha256sum --check

bench() {
    local name=$1 duration=$2 engine=$3
    shift 3
    timeout "$duration" "$engine" tools/benchmark_coherent_depth.py "$model" "$out/$name.json" "$@" \
        >"$out/$name.log" 2>&1
    printf '%s %s\n' "$name" "$?" >>"$out/status.txt"
}

for rounds in 1 2 4 8 16 32; do
    for style in legacy kickback; do
        bench "apo8-$style-$rounds" 100s "$aer" --case apoptosis --bits 8 --rounds "$rounds" \
            --strategy "$style" --repeats 3
    done
    bench "infl12-blocked-$rounds" 100s "$tn" --case inflammation --bits 12 --rounds "$rounds" \
        --backend blocked --strategy product --repeats 3 --phase-check
done
for bits in 16 20; do
    bench "infl$bits-blocked-32" 100s "$tn" --case inflammation --bits "$bits" --rounds 32 \
        --backend blocked --strategy product --repeats 3 --phase-check
done
for rounds in 1 8 32; do
    bench "infl12-product-dense-$rounds" 100s "$aer" --case inflammation --bits 12 --rounds "$rounds" \
        --strategy product --repeats 3
done
for style in legacy kickback; do
    bench "apo8-$style-blocks" 100s "$aer" --case apoptosis --bits 8 --rounds 1 \
        --strategy "$style" --phase-check --profile-blocks
done
bench apo8-kickback-fusion 100s "$aer" --case apoptosis --bits 8 --rounds 8 --strategy kickback --level 3 --repeats 3
bench apo8-kickback-aer-fused 100s "$aer" --case apoptosis --bits 8 --rounds 8 --strategy kickback --repeats 3 --aer-fusion force

bench legacy-eight-round 170s "$tn" --case inflammation --bits 12 --rounds 8 --backend tensor --trace
for rounds in 1 2 4 8; do
    bench "infl12-path-$rounds" 100s "$tn" --case inflammation --bits 12 --rounds "$rounds" --backend path --repeats 2
done
bench infl12-path-4-traced 45s "$tn" --case inflammation --bits 12 --rounds 4 --backend path --trace
bench infl12-path-diagonal 100s "$tn" --case inflammation --bits 12 --rounds 2 --backend path --repeats 2 --diagonal
bench infl12-path-grouped 100s "$tn" --case inflammation --bits 12 --rounds 2 --backend path --repeats 2 --diagonal --order grouped
bench infl16-mps-guard 60s "$tn" --case inflammation --bits 16 --rounds 1 --backend mps
for rounds in 1 2 4 8 16 32; do
    bench "infl12-mpo-$rounds" 100s "$tn" --case inflammation --bits 12 --rounds "$rounds" \
        --backend mpo --strategy product --repeats 2
done
for rounds in 8 32; do
    bench "infl12-mpo-cap64-$rounds" 90s "$tn" --case inflammation --bits 12 --rounds "$rounds" \
        --backend mpo --strategy product --mpo-extent 64 --phase-check
done
bench infl16-mpo-32 120s "$tn" --case inflammation --bits 16 --rounds 32 \
    --strategy product --backend mpo --phase-check --trace
bench infl20-mpo-32 120s "$tn" --case inflammation --bits 20 --rounds 32 \
    --strategy product --backend mpo --phase-check --trace

timeout 140s "$aer" tools/benchmark_phenotype_amplitude.py "$model" "$out/amplitude-kickback.json" \
    --kickback --replicates 256 --seed 61362
timeout 140s "$aer" tools/resume_direct_gpu.py "$model" "$out/direct-smoke.json" \
    --case-safe-symbols --seed 11808 --chunk 2 --target 128 --batch 128 --pack-width 12
printf 'Results in %s\n' "$out"
```

Exit 124 records an outer deadline. A JSON status of `resource_rejected` is a pre-execution admission result. A status of `verification_failed` records GPU output outside the numerical tolerance. Historical failures that predate the JSON rejection status appear in the raw text logs. Timings and the winning cuTensorNet path can vary with host load and optimizer decisions. Reported CuPy memory is reserved allocator pool size. NVIDIA sampling measures the whole GPU, including other processes. The dense GPU experiment timings include statevector initialization and readback. Isolated stage timings execute individual blocks and include the same overhead, so they should not be summed to predict a composed circuit's time.

Run `python -m pytest -q` from `ATLANTIS_Python` in the existing Windows project environment with `PYTHONPATH=.`, `QT_QPA_PLATFORM=offscreen` and Graphviz on `PATH`.
