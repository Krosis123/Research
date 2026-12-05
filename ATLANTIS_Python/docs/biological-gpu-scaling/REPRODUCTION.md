# Reproduce biological GPU scaling

Use the [audited WSL2 environments](../EXTERNAL_REVIEW.md). The direct runs used Aer GPU 0.18.2, Qiskit 2.6.2 and cuStateVec on an RTX 4060 Laptop GPU. Exact contraction and exact MPS used cuQuantum 26.11.0 in the separate tensor environment. Run GPU commands sequentially. From `ATLANTIS_Python`, set up a writable directory outside the repository and reuse the pinned input fingerprints in [provenance.json](provenance.json).

```bash
export PYTHONPATH=. CUDA_VISIBLE_DEVICES=0 OPENBLAS_NUM_THREADS=2
aer="$HOME/.venvs/atlantis-gpu-phase2a/bin/python"
tn="$HOME/.venvs/atlantis-tensornet/bin/python"
out="$HOME/atlantis-biological-scaling"
mkdir -p "$out"
repo=https://raw.githubusercontent.com/sybila/biodivine-boolean-models/314b2fed94689c38d3aaaf8101ed622b3501c7f7
source="$repo/sources/243_RHEUMATOID-ARTHRITIS-MULTI-CELLULAR"
curl -fLS "$repo/models/%5Bid-243%5D__%5Bvar-853%5D__%5Bin-223%5D__%5BRHEUMATOID-ARTHRITIS-MULTI-CELLULAR%5D/model.bnet" -o "$out/ra1076.bnet"
curl -fLS "$source/source.sbml" -o "$out/ra-source.sbml"
curl -fLS "$source/source.interaction.sbml" -o "$out/ra-source.interaction.sbml"
"$aer" tools/fetch_review_models.py "$out" --only bbm242.bnet metabolism.bnet
(cd "$out" && sha256sum ra1076.bnet ra-source.sbml ra-source.interaction.sbml bbm242.bnet metabolism.bnet)
```

Compare all printed hashes with the provenance ledger. The following commands check at 128 updates, then resume toward 256 from the last completed chunk. Use a fresh output filename to start from zero.

```bash
trajectory="$out/ra1076-trajectory.json"
for target in 128 128 128 256; do
  timeout 280s "$aer" tools/resume_direct_gpu.py "$out/ra1076.bnet" "$trajectory" \
    --case-safe-symbols --seed 11807 --target "$target" --chunk 48 --batch 64 --width 25 || break
done
"$aer" tools/verify_ra_sbml_trajectory.py "$out/ra-source.sbml" "$trajectory" "$out/ra-source-verification.json"
"$aer" tools/audit_ra_components.py "$out/ra-source.sbml" "$out/ra-source.interaction.sbml" "$out/ra-components.json"
fibro="$repo/sources/242_RHEUMATOID-ARTHRITIS-FIBROBLAST"
curl -fLS "$fibro/source.sbml" -o "$out/fibro-source.sbml"
curl -fLS "$fibro/source.interaction.sbml" -o "$out/fibro-source.interaction.sbml"
"$aer" tools/audit_ra_components.py "$out/fibro-source.sbml" "$out/fibro-source.interaction.sbml" "$out/fibro-components.json"
```

The checkpoints are all-zero-input stress experiments. They do not reuse the source study's calibrated input contexts. A fresh run will profile the first chunk too. Removing the checkpoint or changing the distribution or seed creates a different experiment. Use `--target 512` or `--target 1024` for unresolved runs with the same checkpoint; a verified recurrence exits without more GPU updates. All horizon arguments are cumulative caps across chunks.

```bash
for batch in 64 128; do
  timeout 275s "$aer" tools/resume_direct_gpu.py "$out/ra1076.bnet" "$out/ra-batch-$batch.json" \
    --case-safe-symbols --target 128 --chunk 8 --batch "$batch"
done
timeout 275s "$aer" tools/profile_wide_or.py "$out/ra1076.bnet" "$trajectory" "$out/wide-or.json"
for model in bbm242 metabolism; do
  timeout 275s "$aer" tools/benchmark_direct_scaling.py "$out/$model-direct.json" \
    --bnet "$out/$model.bnet" --fix-undeclared-inputs-zero --alternative-width 26 --horizon 48
done
for size in 2 4 6; do
  for backend in tensor mps; do
    timeout 220s "$tn" tools/probe_biological_modules.py "$out/ra1076.bnet" "$trajectory" \
      "$out/module-$size-$backend.json" --size "$size" --backend "$backend"
  done
done
for size in 4 6; do
  for backend in tensor mps; do
    timeout 210s "$tn" tools/probe_biological_modules.py "$out/ra1076.bnet" "$trajectory" \
      "$out/module-$size-$backend-strong.json" --size "$size" --backend "$backend" \
      --min-essential "$((size/2+1))" --boundary-index 25
  done
done
```

To regression test in the existing Windows environment, put Graphviz on `PATH`, set `QT_QPA_PLATFORM=offscreen` and `PYTHONPATH=.`, then run `python -m pytest -q` from `ATLANTIS_Python`. The GPU data in this checkpoint are from one machine. Compiled circuits, transition values, attractor IDs and recurrence indices are the correctness targets. Timing, memory samples and reserved bytes can vary.
