# Reproduce coherent biological search

Run from `ATLANTIS_Python` under WSL2. The audited runs used an NVIDIA GeForce RTX 4060 Laptop GPU with 8,188 MiB reported on the host and driver 616.56. The dense and sampling runs used Aer GPU 0.18.2, Qiskit 2.6.2 and cuStateVec. The tensor and exact MPS runs used cuQuantum 26.11.0 with a CuPy allocator, in the separate tensor environment. [Environment setup](../EXTERNAL_REVIEW.md)

Retrieve the original files with the pinned BBM 243 download commands. Check both fingerprints before running. The coherent apoptosis context sets the declared MIR192 input to one. The inflammation experiment and strict direct regression set all external inputs to zero. The case-safe symbol mapping preserves original update equations. [Model download and source metadata](../biological-gpu-scaling/REPRODUCTION.md) · [Biological validation](../large-biological-validation/README.md)

```bash
set -eu
export PYTHONPATH=. CUDA_VISIBLE_DEVICES=0 OPENBLAS_NUM_THREADS=2 PYTHONDONTWRITEBYTECODE=1
aer="$HOME/.venvs/atlantis-gpu-phase2a/bin/python"
tn="$HOME/.venvs/atlantis-tensornet/bin/python"
models="$HOME/atlantis-biological-scaling"
out="$(mktemp -d)"
model="$models/ra1076.bnet"
source="$models/ra-source.sbml"
driver=tools/benchmark_coherent_intervention.py
printf '%s  %s\n' \
  9880ebd5389094125c1612290283cfc6a9ba51f2bfb0fb18e6f096ecce232bb2 "$model" \
  2e61c294daedbd8a6aba30e20ca55c2352b31bac67f598d4e10c586ebb0ea8ff "$source" |
  sha256sum --check

timeout 270s "$aer" tools/verify_intervention_source.py "$model" "$source" "$out/source-verification.json"

for n in 4 6 8; do
  timeout 270s "$aer" "$driver" "$model" "$out/apoptosis-$n-dense.json" \
    --case apoptosis --bits "$n" --shots 256
done
for strategy in native checkpoint; do
  timeout 270s "$aer" "$driver" "$model" "$out/apoptosis-8-$strategy.json" \
    --case apoptosis --bits 8 --strategy "$strategy"
done
timeout 270s "$aer" tools/benchmark_phenotype_amplitude.py "$model" "$out/amplitude-budget.json"

for n in 4 8 12 16 18 20; do
  rounds=1
  if [[ "$n" -le 8 ]]; then rounds=3; fi
  timeout 270s "$tn" "$driver" "$model" "$out/inflammation-$n-tensor.json" \
    --case inflammation --bits "$n" --rounds "$rounds" --backend tensor --hyper 4
done
timeout 270s "$tn" "$driver" "$model" "$out/inflammation-8-native.json" \
  --case inflammation --bits 8 --rounds 3 --strategy native --backend tensor --hyper 4
timeout 270s "$tn" "$driver" "$model" "$out/inflammation-16-hyper16.json" \
  --case inflammation --bits 16 --backend tensor --hyper 16
for n in 8 12 16; do
  rounds=1
  if [[ "$n" = 8 ]]; then rounds=3; fi
  timeout 270s "$tn" "$driver" "$model" "$out/inflammation-$n-mps.json" \
    --case inflammation --bits "$n" --rounds "$rounds" --backend mps
done
timeout 270s "$aer" "$driver" "$model" "$out/inflammation-12-dense.json" \
  --case inflammation --bits 12
timeout 270s "$aer" "$driver" "$model" "$out/inflammation-12-dense-native.json" \
  --case inflammation --bits 12 --strategy native
timeout 270s "$aer" "$driver" "$model" "$out/apoptosis-8-layout.json" \
  --case apoptosis --bits 8 --layout
timeout 270s "$aer" "$driver" "$model" "$out/inflammation-16-layout.json" \
  --case inflammation --bits 16 --backend tensor --layout
timeout 270s "$tn" "$driver" "$model" "$out/inflammation-12-deep-plan.json" \
  --case inflammation --bits 12 --backend tensor --hyper 4 --rounds 8 --plan

timeout 270s "$aer" tools/resume_direct_gpu.py "$model" "$out/direct-smoke.json" \
  --case-safe-symbols --seed 11808 --chunk 2 --target 128 --batch 128 --pack-width 12
printf 'Output directory %s\n' "$out"
```

The experiment caps the available-memory budget at 4,096 MiB, compiles at most eight search rounds and uses exact double-precision contractions. The dense reference guard admits at most 22 wires and charges three complex vectors against the memory budget. The MPS guard bounds tensors and workspace using the worst allowed exact ranks. A resource rejection is a recorded outcome. To reproduce the optional eight-round GPU attempt, rerun its command with `--plan` removed and the outer deadline lowered to `170s`. Exit code `124` records the observed deadline. The initial assembly-error logs are historical records from the first attempted sweep.

The verification tolerance is `1e-9` for maximum aligned amplitude and norm errors and `1e-10` for probability leakage into scratch. Signed amplitudes are checked up to one global phase. Dense runs confirm GPU device and cuStateVec through Aer metadata. Tensor and MPS runs confirm CUDA-resident output on device 0. Device-wide memory and utilization are measured with NVIDIA telemetry, so peaks can include concurrent processes and can miss allocations shorter than the polling interval. Repeated wall-time measurements can vary with host load and GPU allocator state.

Run the regressions in the existing Windows project environment. Graphviz and Qt offscreen support are needed for the desktop tests.

```powershell
$env:PYTHONPATH = '.'
$env:QT_QPA_PLATFORM = 'offscreen'
python -m pytest -q
```
