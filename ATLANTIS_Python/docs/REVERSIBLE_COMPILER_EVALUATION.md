# Phase 8C | Reversible compiler evaluation

## Compiler and selection policy

The existing grouped ANF compiler remains the default. Enable `--compiler adaptive` or select **adaptive** in the desktop. Adaptive retains grouped ANF for small rules and compares exact strategies when ANF has at least 64 terms or rejects a rule. Selected alternatives are emitted as single-output circuits. Classical evaluation remains opt-in.

- **Factored DAG.** The normalized instruction DAG folds constants and interns equivalent nodes. AND uses Toffoli, XOR uses CNOTs, OR uses two CNOTs and Toffoli, and NOT uses X and CNOT. The schedule computes shared nodes, XORs the result into the target, and reverses the compute block.
- **Bounded reversible pebbling.** The recursive schedule computes children, writes the parent, and uncomputes the children. It recycles scratch wires at the cost of recomputation.
- **Reduced ordered decision diagram.** Bounded symbolic apply shares identical subfunctions and removes irrelevant variables. The compiler emits the smaller of the disjoint positive or negative terminal covers using multi-controlled X gates with balanced flips for negative controls. The complement cover requires a target X. This path uses zero scratch qubits.

The selector weights native gate count by operand count and state dimension, `2^width`. It caps alternatives at a memory-derived width of at most 21 and bounds pebbling at 4,096 gates. The decision compiler allows 12,000 nodes, 60,000 apply entries and 2,048 terminal paths. Forward, reverse and expression orders follow a fixed retry policy for expensive or rejected ANF fallbacks. Candidate rejections and symbolic work are recorded. Measured compilation time, depth, CX and native multi-controlled gate counts are separate from the structural selection estimate. Hardware-specific gate decomposition and GPU scheduling time are outside this estimate. The policy was committed at `16b69c8` before the held-out trials.

## Paired 760-variable experiment

Eight identical Boolean starts, seed 40, synchronous update, horizon 256, 65 fixed-zero inputs and the 4 GiB working budget. Both policies found the same fixed point and all eight transient lengths matched. The baseline had explicit permission to evaluate seven rules classically. Adaptive ran in strict mode.

| Result | Grouped ANF | Adaptive |
|---|---:|---:|
| GPU / CPU regulatory rules | 688 / 7 | **695 / 0** |
| Circuits / max wires | 373 / 16 | 494 / 19 |
| Compiled gates / CX / native MCX | 43,462 / 577 / 39,135 | 28,361 / 312 / 6,872 |
| Maximum compiled depth | 4,623 | 528 |
| Transpilation / GPU job / total seconds | 1.337 / 2.552 / 6.293 | 0.398 / 2.841 / 4.398 |
| Device-wide sampled peak | 1,698 MiB | 1,698 MiB |

Adaptive improved admission and whole-run time in this pair. GPU-job time increased slightly. This pair compares compilers, while the optimized classical reference remains in the Phase 8B benchmark. [Paired network record](PHASE8C_NETWORK_BENCHMARK.json)

All seven rejected ANF rules have admitted decision maps of 15–19 wires. The GPU checks covered **720,896 local basis assignments** by comparing complex amplitudes on the uniform input superposition against the original expressions. Worst absolute error was **1.22e-17**. The largest-width decision maps used 29, 67 and 65 reachable nonterminal nodes. The last rule exceeded the forward-order path cap and passed with an alternate generic order. Both factored schedules exceeded admission limits on these rules. Cumulative ANF failure can coexist with a small alternative representation. [Rule and expression benchmarks](PHASE8C_RULE_BENCHMARK.json)

## Generalization and coherence

The sparse, dense, modular, nonlinear and seeded random expressions had different winners. For an eight-input OR, native gate counts were 262 for ANF, 46 for the DAG, 388 for pebbling and 25 for decision synthesis. For the nonlinear case, ANF used 15 gates while pebbling used 75 and decision used 97. In the modular case, pebbling used 11 wires versus 12 for the DAG, at 52 versus 28 gates. The nonlinear DAG exceeded 16 wires and the pebble schedule fit at 14. All admitted expression circuits passed the complex-amplitude check. Regression tests cover inverse replay, arbitrary complex amplitudes on both target values, clean scratch, and phase kickback.

The frozen policy matched discovery and transient lengths in the two new plant models, BBM 084 and 133. Both stayed on grouped ANF under the frozen thresholds. On the 183-variable cancer transfer model, 18 rules switched to decision synthesis and both policies evaluated all 183 on the GPU. On the 355-variable metabolism transfer model, adaptive raised the GPU rule count from 291 to 307 and reduced CPU fallbacks from 22 to six. The largest circuit grew from 16 to 20 wires. The unresolved rules exceeded the local support guard for both factored schedules. Their decision diagrams rejected in all three orders, two on support width and four on the symbolic node cap. Both transfers matched attractors and per-start transient lengths. Their single-run end-to-end times were 2.55 versus 0.53 seconds for cancer and 3.30 versus 2.24 seconds for metabolism. ANF ran first in each transfer process, so these timings include order and initialization effects. [Transfer results](PHASE8C_TRANSFER.json)

The compiled XOR primitives support coherent compute and phase kickback. The public global coherent search keeps its existing oracle compiler. The strict 760-rule experiment evaluates local circuits on the GPU and assembles their synchronous transitions classically.

## Reproduce

Use the existing Aer GPU WSL environment from `ATLANTIS_Python` with `PYTHONPATH=.` and `OPENBLAS_NUM_THREADS=1`.

```bash
timeout 285s ~/.venvs/atlantis-gpu-phase2a/bin/python -m atlantis.bnet_cli \
  big_model.bnet --config epidermis_2d_zero_inputs.json --mode tables \
  --compiler adaptive --starts 8 --seed 40 --output adaptive.json
timeout 285s ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_reversible_bnet.py \
  big_model.bnet epidermis_2d_zero_inputs.json --heldout 084.bnet 133.bnet \
  --output rule-benchmark.json
```

For the paired ANF run replace `--compiler adaptive` with `--compiler anf --allow-classical-rules`. For transfer use the benchmark script with `--transfer-only --heldout cancer183.bnet metabolism.bnet`. The new hold-outs are catalog exports. [BBM 084](https://github.com/sybila/biodivine-boolean-models/tree/314b2fed94689c38d3aaaf8101ed622b3501c7f7/models/%5Bid-084%5D__%5Bvar-58%5D__%5Bin-23%5D__%5BABA-INDUCED-STOMATAL-CLOSURE%5D) · [BBM 133](https://github.com/sybila/biodivine-boolean-models/tree/314b2fed94689c38d3aaaf8101ed622b3501c7f7/models/%5Bid-133%5D__%5Bvar-8%5D__%5Bin-2%5D__%5BROOT-STEM-CELL-2010%5D)

## Phase 9 proposal

1. Introduce the clean XOR lowerings into a small opt-in coherent predicate prototype. Compare CX, ancillary wires and depth with the existing compact fixed-point and feedback-trace oracles. Require complex-amplitude equality and scratch cleanup against exhaustive references before measuring search.
2. Prepare a uniform superposition over admissible threshold levels and clean any encoding workspace. Test the preparation and inverse on small groups and clamped level intervals. Build the diffusion step around that preparation and compare performance under the declared threshold law and the separate unrestricted Boolean law.
3. Freeze rare-basin fixtures and match wall-time budgets against vectorized trajectories and exact structural solvers. Measure oracle construction, compiler time, simulator time and candidate verification separately. Audit the verified set with fresh biological-law draws before considering larger circuits.
