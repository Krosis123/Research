# Reproduce the scalable intervention pilot

Run from `ATLANTIS_Python` in WSL2 with the isolated Aer GPU 0.18.2 and cuQuantum 26.11.0 environments. The pilot used driver 616.56 on an RTX 4060 Laptop GPU. Fetch the two pinned Boolean model files and verify both hashes. Use an output directory outside the repository. The commands run sequentially and cap the working GPU allocator and cuTensorNet workspace at 4 GiB. [Original model download commands](../coherent-biological-search/REPRODUCTION.md)

```bash
export PYTHONPATH=. OPENBLAS_NUM_THREADS=2 CUDA_VISIBLE_DEVICES=0 PYTHONDONTWRITEBYTECODE=1
tn="$HOME/.venvs/atlantis-tensornet/bin/python"
aer="$HOME/.venvs/atlantis-gpu-phase2a/bin/python"
model="$HOME/atlantis-biological-scaling/ra1076.bnet"
source="$HOME/atlantis-biological-scaling/ra-source.sbml"
out="$(mktemp -d)"
printf '%s  %s\n' \
    9880ebd5389094125c1612290283cfc6a9ba51f2bfb0fb18e6f096ecce232bb2 "$model" \
    2e61c294daedbd8a6aba30e20ca55c2352b31bac67f598d4e10c586ebb0ea8ff "$source" |
    sha256sum --check

bench() {
    local mode=$1 name=$2 duration=$3 engine=$4
    shift 4
    timeout "$duration" "$engine" tools/benchmark_scalable_intervention.py \
        "$model" "$name" "$out/$mode-$name.json" --mode "$mode" "$@" \
        >"$out/$mode-$name.log" 2>&1
    printf '%s-%s %s\n' "$mode" "$name" "$?" >>"$out/status.txt"
}
bench search fibroblast8 100s "$tn"
for name in fibroblast12 macrophage16 synovial18 persistent20 synovial20; do
    bench search "$name" 235s "$tn" --rounds 1 8 16 32 64 128 256
done
for name in fibroblast12 persistent20; do
    bench estimate "$name" 220s "$tn"
done
for name in fibroblast12 persistent20 synovial20; do
    bench entanglement "$name" 150s "$tn" --rounds 1 32 256
done
for name in fibroblast8 fibroblast12 macrophage16 synovial18 persistent20 synovial20; do
    bench plan "$name" 120s "$aer"
    bench source "$name" 90s "$aer" --sbml "$source"
done
for name in fibroblast8 fibroblast12 persistent20 synovial20; do
    bench aer "$name" 235s "$aer"
done
timeout 140s "$aer" tools/resume_direct_gpu.py "$model" "$out/direct-smoke.json" \
    --case-safe-symbols --seed 11808 --chunk 2 --target 128 --batch 128 --pack-width 12
printf 'Results in %s\n' "$out"
```

The search executes one continuous coherent state for each sweep and starts two additional warm sweeps from the same uniform preparation. The saved cold checkpoints include all signed amplitudes in the verifier, and the raw file preserves errors, probabilities, runtimes and candidate shots. Estimates use 256 ideal shot blocks. The separate SBML check validates whole-network transitions independently. The entanglement calculation uses CPU SVD on states read back from genuine GPU circuits. Timings can vary with process startup, CUDA kernel caching and competing device use.

The isolated provenance audit uses `xlrd==2.0.2`, which is unnecessary for any simulation. The original workbook stays outside the repository. Download the version whose SHA-256 is recorded in the provenance result. [Author rule workbook](https://systemsbiology.ucsd.edu/sites/systemsbiology.ucsd.edu/files/Attachments/Images/downloads/Ecoli_core/iMC1010v1.xls) · [Pinned count](results/provenance-imc1010.json)

```bash
curl -fsSL --max-time 45 --max-filesize 6000000 \
    'https://systemsbiology.ucsd.edu/sites/systemsbiology.ucsd.edu/files/Attachments/Images/downloads/Ecoli_core/iMC1010v1.xls' \
    -o "$out/iMC1010v1.xls"
audit_env="$(mktemp -d)"
python3 -m venv "$audit_env"
"$audit_env/bin/python" -m pip install xlrd==2.0.2
"$audit_env/bin/python" tools/audit_regulatory_gene_count.py "$out/iMC1010v1.xls" "$out/provenance-imc1010.json"
```

Run `python -m pytest -q` in the existing Windows project environment with `PYTHONPATH=.`, `QT_QPA_PLATFORM=offscreen` and Graphviz on `PATH`.
