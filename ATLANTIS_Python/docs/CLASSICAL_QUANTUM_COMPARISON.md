# Phase 8B | Matched classical and quantum BNET comparison

## Protocol

The primary panel uses one shared start per model and state law, a 64-update horizon, seed 8317, all missing inputs fixed at zero and a 4 GiB GPU working budget. Boolean runs sample independent bits for the unheld nodes. Threshold runs sample admissible levels independently for numbered threshold groups and check validity throughout the trajectory. Methods within a case receive identical rows in identical variable order. The merger rejects mismatched fingerprints, starts, clamps, horizon, seed, resolved cycle identities, transient lengths, censoring or audit outcomes across the two WSL environments.

The host was WSL2 on the RTX 4060 Laptop GPU with 8,188 MiB total memory and driver 616.56. The Aer environment used Python 3.14.4, NumPy 2.5.5, Qiskit 2.6.2 and Aer 0.18.2. The CUDA Boolean kernel used CuPy 14.2.0 in the cuTensorNet environment. The first panel attempt established that its Aer build does not expose the GPU device. The paired Aer partition therefore uses the separate verified Aer GPU environment.

Each method has one first trajectory pass and one reuse pass. Cold end-to-end time includes method preparation and the first trajectory pass. Preparation includes method-specific imports, table generation, circuit transpilation or CUDA JIT initialization as applicable. It excludes the shared interpreter startup, BNET import and construction of the common draw. Warm timing reuses exactly the same prepared resources and repeats the same rows. The direct simulator still executes new circuits in the warm pass. GPU tables produce circuits in preparation and make classical lookups during both trajectory passes. A persistent CuPy kernel cache can reduce JIT preparation across processes. The measurements are single observations, with device memory and process RSS sampled at approximately 50 ms. GPU memory readings include other use of the device. Snapshot gate totals describe compiled circuit templates.

The original scalar evaluator processes one trajectory row at a time. Vectorized CPU evaluates the same BNET rules on batches. CPU tables use the same group decomposition and enumerate each local lookup table with the original Boolean rule interpreter, so the generation method is the controlled variable between CPU and quantum table paths. Both table paths can use explicitly reported original-rule evaluation where bounded grouping cannot synthesize a rule. The native CUDA comparator is a batched Boolean bytecode kernel with host/device transfers and classical assembly. It performs no circuit simulation. Direct and table quantum paths use the existing Aer cuStateVec executor.

The independent audit uses 256 separate random draws with the same law and the discovery set frozen at the end of the first cohort. Verified methods reuse the audit of their common frozen set. Reports include cycle identities, update counts, throughput, terminal censoring, transient lengths, and sampled memory. A finite cohort leaves attractors outside the observed set possible.

## Matched trajectory results

All six methods agreed on the discovered cycle, transient length and censoring in all 12 single-start cases, including the two held-out biological models and three new synthetic instances. These 72 method-case results represent 12 matched starts. The quantum methods executed 50,069 circuits across preparation and both trajectory passes. The largest local circuit had 16 wires. The primary panel peak was 2,066 MiB device-wide and approximately 658 MiB process RSS.

Cold end-to-end seconds for the four unrestricted Boolean runs follow. The complete data record includes the separate threshold-valid runs.

| Model variables | Scalar CPU | CPU tables | Vectorized CPU | Native CUDA Boolean | GPU quantum tables | Direct GPU quantum |
|---:|---:|---:|---:|---:|---:|---:|
| 183 | 0.016 | 0.386 | 0.016 | 0.787 | 3.967 | 36.584 |
| 300 | 0.016 | 0.282 | 0.016 | 0.476 | 2.571 | 8.991 |
| 355 | 0.095 | 0.527 | 0.098 | 0.842 | 5.227 | 38.202 |
| 760 | 0.098 | 0.591 | 0.109 | 0.707 | 5.542 | 52.599 |

CPU table generation beat GPU quantum table generation end-to-end in every matched case. Both warm paths used local CPU lookups and explicit rule fallback where needed. The 760-variable unrestricted run took 0.068 s warm with CPU-generated tables and 0.080 s with quantum-generated tables. Native CUDA took 0.006 s warm versus 0.110 s for vectorized CPU on this run. At this workload size the CUDA initialization cost outweighed that warm speedup. The one-start experiments measure latency rather than batch throughput.

Coverage varies with the discovered set and state law. The 355-variable Boolean start reached a verified period-two cycle, and its independent lower coverage bound was 0.535%. The threshold-valid start reached a fixed point with a 66.476% lower bound under the threshold law. All methods gave the same result for a specified start and law.

### 64-start throughput

| Workload | Warm vector CPU | Warm CPU tables | Warm native CUDA | Warm quantum tables | Cold vector CPU / native CUDA / quantum tables |
|---|---:|---:|---:|---:|---:|
| 183 Boolean | 104,150 updates/s | 71,059 | 248,552 | 77,221 | 0.024 / 0.848 / 3.798 s |
| 760 threshold-valid | 8,638 updates/s | 11,198 | 28,613 | 9,080 | 0.149 / 0.873 / 5.124 s |

All five methods agreed across both 64-start cohorts. Native CUDA delivered 2.4× and 3.3× the warm vectorized CPU update rates. Vectorized CPU remained faster end-to-end on both cohorts. Native CUDA also beat the scalar baseline end-to-end, whose times were 0.937 and 6.364 seconds. These speedups occurred in Boolean GPU code, which isolates a conventional GPU benefit. The quantum table runs did not show an end-to-end advantage over the optimized classical paths.

## Structural limits

| Model variables | Largest SCC | Candidate feedback cut | Maximum fan-in | Maximum two-step cone | CPU fallback rules |
|---:|---:|---:|---:|---:|---:|
| 183 | 176 | 36 | 12 | 51 | 0 |
| 300 | 92 | 104 | 10 | 28 | 0 |
| 355 | 140 | 138 | 22 | 55 | 22 |
| 760 | 155 | 215 | 18 | 51 | 7 |

Candidate cuts are verified sufficient cuts. Their counts are upper bounds on the minimum feedback size. The cancer model's largest SCC is larger than the other three SCC maxima, yet every regulated output fits the local GPU plan. Local support width and symbolic term growth govern admission to grouped circuits. Feedback width and target period instead constrain the existing global coherent construction. The table supports those distinctions and does not estimate performance on unmeasured networks.

## Coherent rare-attractor search

The ten-variable rare-shift control has a fixed-point basin of mass 1/1,024. Each of 32 trials capped verification proposals at 16. BBHT additionally had a 60-phase-query budget and averaged 26.625 phase calls per trial. Its GPU probability cache was shared across trials. The coherent search hit the rare fixed point in 15 of 32 trials, compared with one each for uniform and without-replacement proposals and zero for SCC-stratified proposals. The advantage is per proposal under these caps.

The coherent campaign took 21.13 seconds with shared caching. Uniform and without-replacement each took about 0.016 seconds. Exhaustive CPU verification of all 1,024 labels fit in roughly 2 ms and recovered both fixed points. Even 32 independently repeated exhaustive CPU checks would fit far inside the measured coherent campaign budget. Thus the proposal advantage did not carry over to this fixed-point task under equal wall time. Proposal success and independent basin coverage answer different questions. The [coherent result](PHASE8_COHERENT.json) contains per-trial audits using a fresh 256-start stream separate from measurement proposals.

## Reproduce

From `ATLANTIS_Python` in WSL2, use the existing cuTensorNet environment for `cuda_boolean` and the existing Aer GPU environment for `tables` and `direct`. The CPU methods can run in either environment. The files below refer to the fingerprinted model downloads used in Phase 8A and the Phase 7 panel. The runner generates the separate held-out synthetic panel from seed 8203 and runs each case in its own process with a 290-second outer limit.

```bash
export PYTHONPATH=. OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
models=(cancer183.bnet metabolism.bnet model2.bnet.txt big_model.bnet 058.bnet 060.bnet)
~/.venvs/atlantis-tensornet/bin/python tools/run_phase8_panel.py "${models[@]}" \
  --output-dir cpu-cuda --methods scalar cpu_tables cpu_vector cuda_boolean
~/.venvs/atlantis-gpu-phase2a/bin/python tools/run_phase8_panel.py "${models[@]}" \
  --output-dir aer --methods tables direct
python tools/merge_phase8_results.py cpu-cuda aer phase8-match.jsonl
```

For the 64-start workloads, pass `--starts 64 --case cancer-boolean --case epidermis_2d-threshold` to both commands, use new output directories, and restrict the Aer methods to `tables`. The end-to-end outcomes and work measurements are in the [primary machine-readable results](PHASE8_COMPARISON.jsonl) and [64-start results](PHASE8_BATCH_COMPARISON.jsonl).

Fixed-point amplification runs separately because its measurement law cannot share a prescribed vector of initial trajectory states. Reproduce the coherent rare-shift trial using `timeout 285s ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_unknown_search.py rare-shift10`. See [Phase 5B](GPU_PHASE5B_CHECKPOINT.md) for its circuit, reference model and proposal rules.
