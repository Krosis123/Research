# Reproduce the biological validation

Start from `ATLANTIS_Python` under WSL2 with the [existing Aer GPU and cuTensorNet environments](../EXTERNAL_REVIEW.md). Reuse the [pinned source download commands](../biological-gpu-scaling/REPRODUCTION.md) for `ra1076.bnet`, `ra-source.sbml`, `ra-source.interaction.sbml` and the fibroblast SBML inputs. Verify each fingerprint against [provenance.json](provenance.json). Installations and GPU drivers were reused as provided.

```bash
export PYTHONPATH=. CUDA_VISIBLE_DEVICES=0 OPENBLAS_NUM_THREADS=2 MPLBACKEND=Agg
aer="$HOME/.venvs/atlantis-gpu-phase2a/bin/python"
tn="$HOME/.venvs/atlantis-tensornet/bin/python"
models="$HOME/atlantis-biological-scaling"
out="$HOME/atlantis-large-validation"
mkdir -p "$out"
curl -fLS 'https://storage.googleapis.com/public-download-files/hgnc/archive/archive/monthly/tsv/hgnc_complete_set_2026-12-01.txt' \
  -o "$out/hgnc_complete_set_2026-12-01.txt"
sha256sum "$out/hgnc_complete_set_2026-12-01.txt"
for m in ra fibro; do
  "$aer" tools/annotate_biological_species.py "$models/$m-source.sbml" "$models/$m-source.interaction.sbml" \
    "$out/hgnc_complete_set_2026-12-01.txt" "$out/$m-annotation.json"
done
```

The seeds were fixed before the independent CPU feasibility estimate. The GPU runner advances each seed using its own saved trajectory; the CPU lookahead does not supply initial states other than the declared seeded draws or substitute any output. Seed `11808` first completed without packing. The following reproduces its chunking and the matched eight-update comparison. Use distinct checkpoint paths for timing reruns.

```bash
for chunk in 1 2 3 4; do
  timeout 280s "$aer" tools/resume_direct_gpu.py "$models/ra1076.bnet" "$out/ra-11808.json" \
    --case-safe-symbols --seed 11808 --chunk 48 --target 256 --batch 128 || break
done
for width in 0 8 12; do
  timeout 275s "$aer" tools/resume_direct_gpu.py "$models/ra1076.bnet" "$out/profile-pack-$width.json" \
    --case-safe-symbols --seed 11808 --chunk 8 --target 128 --batch 128 --pack-width "$width"
done
for count in 4 8 16; do
  "$aer" tools/run_biological_validation_panel.py "$models/ra1076.bnet" "$out" \
    --starts "$count" --pack-width 12 --batch 128 --chunk 48 || break
done
```

Each subprocess has a 280-second outer deadline and verifies actual GPU execution and every synchronous transition. The runner keeps all initial and successor states, exact conditions, split intervals and simulator metadata. Resume against the same output paths. An interrupted in-flight chunk restarts at the last saved checkpoint. The staged panel includes the old unpacked first run in its timing total.

```bash
for n in 6 8 10 12 14 16; do
  for backend in dense tensor mps; do
    python="$tn"
    if [ "$backend" = dense ]; then python="$aer"; fi
    timeout 175s "$python" tools/probe_wide_biological_coherence.py "$models/ra1076.bnet" \
      "$out/coherent-$n-$backend.json" --inputs "$n" --backend "$backend"
  done
done
for n in 12 14 16; do
  timeout 175s "$tn" tools/probe_wide_biological_coherence.py "$models/ra1076.bnet" \
    "$out/coherent-$n-mps-explicit.json" --inputs "$n" --backend mps --exact-mps-extent
done
timeout 120s "$aer" tools/probe_wide_biological_coherence.py "$models/ra1076.bnet" \
  "$out/hardware-layout.json" --backend layout
```

Record nonzero exits and timeouts together with the successful results. The dense verifier has a 22-wire full-vector cap. Larger exact tensor circuits compare all open input amplitudes with scratch projected onto zero. A separate reported full-state norm gives the scratch leakage check, and a Bell state verifies the distinction between the full norm and the projected probability. Explicit MPS admission uses the mathematical maximum cut extent and reserves a factor of three over the worst-case tensor payload. Cap-aware rejections are part of the result. The offline layout translates to `rz`, `sx`, `x`, and `cx` on all-to-all and generic nearest-neighbor-line connectivity. These are logical gate estimates.

To regenerate the strict SBML verification of all saved cycles and derive the figures, use a Python environment that has the project dependencies and Matplotlib. The committed JSON hashes assume the archived raw bytes are used. `nvidia-smi dmon -s t -d 1 -c 12 -o DT --format csv` gives a separate device-wide PCIe sample during a running chunk. GPU work runs sequentially.

```bash
python tools/summarize_biological_validation.py "$models/ra-source.sbml" "$out" \
  "$out/summary.json" "$out/throughput.svg" --packing-figure "$out/packing.svg"
python -m pytest -q
```
