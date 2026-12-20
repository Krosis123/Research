# BNET GPU generalization results

The same policy ran every model on a WSL2 RTX 4060 Laptop GPU. Auto selected GPU-generated grouped tables for eight starts. The policy used seed 42, horizon 256, a 4 GiB ceiling, and explicitly permitted CPU evaluation of rules that exceeded the bounded symbolic compiler. The benchmark fixed missing inputs at zero and explicitly interpreted numbered `_bN` suffixes as ordered thresholds. Those are experimental settings. The public importer does not infer them.

All 72 sampled trajectories resolved and every reported cycle passed replay against the original synchronous rules. Execution required Aer GPU and cuStateVec metadata for every circuit. Sampled device-wide peaks ranged from 3,194 to 3,230 MiB, including the display baseline. Times are single observations including preparation and verification. They do not compare GPU computational advantage.

| Model | SHA-256 prefix | Boolean variables | GPU / CPU rules | GPU circuits | Max wires | Verified distinct periods | Total seconds |
|---|---|---:|---:|---:|---:|---|---:|
| Epithelial-derived cancer | 525f0d1d5429 | 183 | 183 / 0 | 72 | 16 | 20 | 2.83 |
| Metabolism | edfd81476c40 | 355 | 291 / 22 | 130 | 16 | 1, 2 | 3.32 |
| Mammalian epidermis | 41f20d625d02 | 300 | 280 / 0 | 122 | 16 | 1 | 1.08 |
| Mammalian epidermis 2D | 9daed797b204 | 760 | 688 / 7 | 373 | 16 | 1 | 4.51 |
| Arabidopsis cell cycle, held out | f6d453bdd5cc | 14 | 14 / 0 | 5 | 14 | 11 | 0.12 |
| Stomatal opening, held out | 6edaef32b8e8 | 49 | 44 / 0 | 39 | 16 | 1, 1 | 0.25 |
| Synthetic, disjoint blocks and fan-in 2 | 7bb63c22b6d6 | 8 | 8 / 0 | 3 | 8 | 1, 7, 7 | 0.09 |
| Synthetic, fan-in 3 | a32037583fc1 | 12 | 12 / 0 | 3 | 11 | 1, 6 | 0.09 |
| Synthetic, fan-in 6 | 3d2e9f715426 | 16 | 16 / 0 | 4 | 16 | 1, 7, 7 | 0.10 |

The 355- and 760-variable runs require explicit permission for the listed CPU rules. The 760-variable compiler uses a per-rule cumulative symbolic multiplication budget, which exposed four additional fallback rules compared with the earlier standalone script. Sampling uses a different seed stream from that script. The set of observed attractors can therefore differ. Each result is evidence about the sampled states, without an overall completeness claim.

The last two biological fixtures were selected from the Biodivine catalog after the execution policy was set. SHA-256 prefixes identify the exact files tested. Source files and attribution are available in the catalog. [Arabidopsis cell cycle](https://github.com/sybila/biodivine-boolean-models/tree/main/models/%5Bid-058%5D__%5Bvar-14%5D__%5Bin-0%5D__%5BARABIDOPSIS-THALIANA-CELL-CYCLE%5D) · [Stomatal opening](https://github.com/sybila/biodivine-boolean-models/tree/main/models/%5Bid-060%5D__%5Bvar-44%5D__%5Bin-5%5D__%5BSTOMATAL-OPENING%5D).

## End-to-end smoke test

Use these two rules in a file named `demo.bnet`.

```text
targets,factors
X,X
Y,X
```

From `ATLANTIS_Python` in WSL2, use the Aer environment for `direct`, `tables`, and `dense`, and the existing cuTensorNet environment for `tensor` and `mps`.

```bash
export PYTHONPATH=.
timeout 50s ~/.venvs/atlantis-gpu-phase2a/bin/python -m atlantis.bnet_cli \
  demo.bnet --mode direct --starts 8 --audit-samples 16 --output demo-result.json
```

All five modes recovered the two fixed points. GPU circuit counts were eight for direct, two for tables, and eight each for dense, tensor, and MPS. The MPS run recorded maximum final bond dimension two. Each audit covered all 16 fresh draws, giving an 82.925% one-sided 95% lower confidence bound. This trial verifies backend routing and correctness on a small search. The larger-model rows are hybrid trajectories.

The first tensor smoke trial failed in cuTensorNet because an unsigned proposal seed exceeded the sampler's signed 32-bit range. Confining the coherent simulator seeds to the supported range allowed both tensor modes to pass the same trial.

## Benchmark command

The harness runs experiments sequentially and writes a JSONL row for each case. Pass the original model paths in the order shown. Add `--synthetic` to generate all three controls with seed 741.

```bash
export PYTHONPATH=. OPENBLAS_NUM_THREADS=1
timeout 290s ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_bnet_engine.py \
  cancer.bnet metabolism.bnet epidermis.bnet epidermis-2d.bnet 058.bnet 060.bnet \
  --synthetic --hold-missing 0 --threshold-suffix --output benchmark-results.jsonl
```

Regression tests exercise explicit input settings, parser errors, long expressions, threshold consistency, invariance under renaming and reordering, forbidden fallback, and rejection of CPU result metadata. Exact comparison of local circuit results against the Boolean step includes a disconnected component. See the [public interface](BNET_EXECUTION.md).
