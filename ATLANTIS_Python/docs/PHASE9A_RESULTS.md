# Phase 9A | Bounded coherent search results

The opt-in research prototypes share the original synchronous regulatory equations. The stable desktop entry point remains on its Phase 8 compiler and period limits. GPU jobs used the RTX 4060 Laptop GPU in WSL2. Exact dense runs required Aer GPU and cuStateVec metadata. Device samples include allocations outside this process.

## Exact-period GPU validation

The matrix covers rotations with one feedback bit per phase, compact binary counters, feed-forward width, independent SCCs, nonlinear dense BNET rules, and three repository biological models. It uses one coherent Grover iterate per executed row. An independent original-rule verifier checks every candidate label for admitted runs, and the benchmark compares the simulated distribution with the exact amplitude-amplification law. This is an oracle and amplitude-law validation, separate from the unknown-count campaign below.

There were **36 GPU executions, 22 compile-only rows, and eight resource rejections** across the tested architecture and model combinations. The largest executed circuit had 22 wires. The longest executed target period was 10. Worst absolute probability error was about 3.4e-16 and worst observed dense workspace leakage was below 3e-31. Device-wide sampled dense use stayed below the 4 GiB working ceiling. [Matrix results](PHASE9A_MATRIX.jsonl)

| Model | Target period | Trace search/total | Checkpoint search/total | Full history total | Verified result |
|---|---:|---:|---:|---:|---|
| Six-variable rotation | 6 | 6 / 15 | 6 / 33 | 45 | Trace executed. 54 marked rotations represent nine cycles. |
| Ten-variable rotation | 10 | 10 / 21 | 10 / 63 | 113 | Trace executed. 990 marked rotations represent 99 cycles. |
| Twenty-variable rotation | 20 | 20 / 35 | 20 / 143 | 423 | Trace compiled to 2,884 u/CX gates. No dense run. |
| Three-bit counter | 6 | 18 / 32 | 3 / 18 | 24 | Checkpoint executed. Six marked states represent one cycle. |
| Three-bit counter | 8 | 24 / 38 | 3 / 17 | 29 | Checkpoint executed. Eight marked states represent one cycle. |
| Five-bit counter | 20 | 100 / rejected | 5 / 38 | 108 | Checkpoint compiled to 469,265 u/CX gates. SAT independently verified one cycle. |
| Rossini4 | 1 | 3 / 7 | 4 / 9 | 9 | All four oracle variants executed and agreed on five fixed points. |
| Giacomantonio5 | 2 | 4 / 11 | 5 / 17 | 17 | All variants executed and agreed the predicate was empty. SAT independently returned unsatisfiable. |
| Yeast15 | 3 | 15 / 27 | 15 / 62 | 62 | Compile-only. The trace working estimate is 6 GiB. |

The 18-variable ring with feed-forward nodes had the same 15-wire trace and nine cycles as the six-variable ring. This demonstrates the gain from a small cut while retaining all temporal trace inputs. The two independent SCCs with periods 2 and 3 compiled to a 23-wire feedback oracle and remained outside the tighter 22-wire pilot. On the held-out dense BNET shift, adaptive rule writers lowered the checkpoint's native oracle gates from 1,115 to 167 at the same 17-wire width. For legacy-supported periods, the existing trace oracle was often smaller. The generalized comparison bank earns its cost when several maximal-divisor predicates must be combined. The matrix distinguishes Aer-native profiles from generic u/CX profiles for circuits wider than the Aer target.

The 35- and 38-wire period-20 examples need estimated dense working allocations of 1.5 TiB and 12 TiB respectively. Some smaller compile-only rows fit the memory estimate and were excluded by the pilot envelope. An initial attempt sent a 32-wire compile-only circuit through the Aer target, whose coupling map has 28 wires. The runner now profiles wider circuits using its generic u/CX basis and records their execution status separately. For the 760-bit model, earlier dependency analysis already found a lower bound of 201 feedback vertices in the fixed-input context, so even the period-one feedback search falls far outside this pilot.

## Tensor contraction and MPS

All six tensor attempts completed using the cuTensorNet GPU executor. Exact contraction and uncapped MPS reproduced the exact probabilities within 4e-15. Dense GPU statevectors were also used to measure the post-oracle search-register Schmidt spectra. The maximum search-cut rank and entropy were 7 and 2.156 bits for the composite ring, and 3 and 0.738 bits for the rare shift. The GPU MPS representation retained dimensions up to 128 and 32 respectively. Retained dimensions are implementation diagnostics and can exceed the rank of the final search-register state. [Tensor measurements](PHASE9A_TENSOR.jsonl) · [Dense Schmidt spectra](PHASE9A_ENTANGLEMENT.jsonl)

| Coherent circuit | Exact / cap-4 marked probability | Exact contraction workspace / planner cost | Contraction / exact MPS / cap-4 seconds |
|---|---:|---:|---:|
| Six-phase feedback trace | 0.118652 / 0.912818 | 161 MiB / 14.24 GFLOP | 1.94 / 26.91 / 4.29 |
| Five-variable rare-shift checkpoint | 0.472656 / 0.070708 | 32.32 MiB / 0.043 GFLOP | 0.48 / 5.47 / 2.40 |

On the rare shift, the rare fixed-point label alone fell from **0.236328 to 0.000791** under cap four after normalization. The retained squared norm was around 0.0337. On the ring, the cap instead greatly inflated aggregate marked mass. These measurements rule out using this truncation setting for probability claims in either workload. The largest device-wide tensor sample was 2,349 MiB. Tensor results cover these small circuits only.

## Unknown-count discovery and classical time budget

The seven-variable rare shift has a rare basin of mass 1/128 under uniform original states. The checkpoint register marks 2/128 basis labels. Conditioning on the feedback representation leaves two candidate labels, both marked. This difference is structural and leaves the original basin probability unchanged.

| Search space and policy | Rare hits out of eight | Phase calls | GPU circuits | Campaign seconds |
|---|---:|---:|---:|---:|
| Full state, cached BBHT-style | 6 | 66 | 10 | 0.615 |
| Full state, uncached BBHT-style | 6 | 66 | 96 | 4.711 |
| Full state, uniform | 2 | 0 | 0 | 0.0047 |
| Full state, without replacement | 0 | 0 | 0 | 0.0076 |
| Feedback space, cached BBHT-style | 7 | 0 | 1 | 0.223 |
| Feedback space, uniform | 6 | 0 | 0 | 0.0013 |
| Feedback space, without replacement | 8 | 0 | 0 | 0.0018 |

Caps were 12 proposals or the domain size, whichever was smaller, and 32 oracle calls per trial. The two-label campaigns exhausted their proposal budget before any amplification round. The full-state comparison showed more rare hits per limited proposal, and the repeated cached and uncached trials gave the same hits. Their oracle constructions took another 0.010 s for trace and 0.012 s for checkpoint. Circuit records separate construction, transpilation, initial Hadamards, diffusion calls, GPU execution, classical sampling from simulated probabilities and candidate verification. Both cache policies simulate genuine circuits for uncached distributions. The cache amortizes repeated distributions and does not charge a new GPU execution for every logical proposal. [Search trials](PHASE9A_SEARCH.jsonl)

Under the measured quantum wall budget, exhaustive original-state verification was the stronger comparator. It found both fixed points among all 128 labels in 0.00235 s in WSL. The separate Windows SAT reference also recovered both, and feedback enumeration completed in approximately 0.00048 s after cut selection. These timings answer different questions from the fixed proposal cap. They provide no observed end-to-end advantage for the quantum paths on this workload. [Classical baselines](PHASE9A_CLASSICAL.jsonl)

The separate period-six unknown-count campaign found four to seven distinct cycles per trial with the trace oracle, averaging 5.625. Its 22 oracle calls across eight trials suppressed all rotations once a cycle was verified. The cached campaign took 1.02 s and the uncached campaign took 4.87 s. Uniform proposals averaged 6.5 cycles in an 0.0084 s campaign, and sampling without replacement averaged 6.25. The exact predicate marked 54 of 64 labels, so uniform sampling was already effective. SAT and exhaustive feedback enumeration both found all nine cycles. [Period-six search](PHASE9A_PERIODIC_SEARCH.jsonl)

## Reproduce

Run from `ATLANTIS_Python` with `PYTHONPATH=.` and `OPENBLAS_NUM_THREADS=1`. Use the existing Aer GPU environment for `matrix`, `search` and `entanglement` and the cuTensorNet environment for `tensor`. Use the existing Windows research environment with Z3 for `classical`. Run GPU experiments sequentially.

```bash
timeout 285s ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_general_period.py matrix matrix.jsonl
timeout 285s ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_general_period.py search search.jsonl
timeout 170s ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_general_period.py periodic_search periodic-search.jsonl
timeout 100s ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_general_period.py entanglement entropy.jsonl
timeout 285s ~/.venvs/atlantis-tensornet/bin/python tools/benchmark_general_period.py tensor tensor.jsonl
```

On Windows the reference command is `python tools/benchmark_general_period.py classical classical.jsonl`. See [the architecture ranking](COHERENT_ARCHITECTURE_ANALYSIS.md) and the [period oracle proof](GENERAL_PERIOD_ORACLE.md). This phase stops at the bounded prototypes and leaves wider coherent experiments for review.
