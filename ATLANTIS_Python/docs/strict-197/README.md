# Strict quantum evaluation of the 197-variable network

Date: 25 December 2026. Model: `case study networks/CaseStudy1/Network-corrected.bnet` with `Network-inputs.json`. Neither file was modified. Case Study 2b was not used.

## Status

| Requirement | Status |
|---|---|
| All 184 dynamic rules compile to exact quantum circuits | Done |
| Classical regulatory fallback | None (`cpu_rules` and `classical_rules` are empty) |
| Rules checked against complete truth tables | Done, 184 of 184 |
| Complete strict trajectories matched to an independent reference | Done **on a CPU circuit simulator** |
| Run and timings on the NVIDIA GPU | **Pending.** The development shell had no GPU. Run `benchmark_strict_197.bat` |

## Root cause

The rejection was a compiler limitation. It was not caused by fan-in, ancillas, circuit width, fixed inputs or GPU memory.

The model writes its rules as expanded truth tables (`src` has 312 KB of text and 8,561 instructions). The ANF compiler multiplies these out from left to right and stops after 150,000 cumulative products. The decision-diagram compiler counts every node it ever creates, including discarded ones, and stops at 12,000. The final functions are small, but the intermediate work is not.

| Compiler | Rejected rules | Reason |
|---|---:|---|
| `anf` (former desktop default) | 18 | Symbolic ANF product budget exceeded |
| `adaptive`, width 21 | 2 (`rac`, `src`) | Above, plus node, workspace and recomputation budgets |
| `adaptive`, width 26 | 2 (`rac`, `src`) | Identical, so more width does not help |
| `auto` (new) | 0 | |

| Rule | Listed fan-in | Real inputs | Wires needed | Gates, new | Controlled gates, new | Gates, adaptive |
|---|---:|---:|---:|---:|---:|---:|
| src | 12 | 11 | 12 | 30 | 9 | rejected |
| rac | 14 | 12 | 13 | 33 | 11 | rejected |
| mkkthree | 11 | 11 | 12 | 22 | 2 | 25 |
| sekone | 10 | 10 | 11 | 20 | 2 | 23 |
| mdmtwo | 10 | 10 | 11 | 251 | 105 | 737 |
| grk | 10 | 9 | 10 | 18 | 4 | 67 |
| pak | 10 | 9 | 10 | 22 | 8 | 56 |
| mekkone | 9 | 9 | 10 | 22 | 3 | 45 |
| raf | 9 | 9 | 10 | 14 | 4 | 37 |
| ralgds | 9 | 9 | 10 | 14 | 4 | 47 |
| mkkseven | 8 | 8 | 9 | 16 | 2 | 19 |
| pld | 9 | 8 | 9 | 22 | 5 | 37 |
| tiam | 8 | 8 | 9 | 24 | 7 | 83 |
| ponetwozerorasgap | 8 | 8 | 9 | 17 | 3 | 46 |
| cdcfourtwo | 10 | 7 | 8 | 9 | 3 | 13 |
| ipthreerone | 8 | 7 | 8 | 25 | 7 | 61 |
| mek | 8 | 7 | 8 | 16 | 5 | 63 |
| pifivek | 9 | 7 | 8 | 14 | 3 | 32 |

**A second blocker was hidden behind the first.** The default eight starts need 28,704 local circuit evaluations. The former budget was 12,000 and the desktop had no control for it, so a compiler fix alone would have failed partway through.

**GUI and WSL.** Both use the same source tree. The desktop sends every setting explicitly. The former desktop default was `anf`, the policy with 18 rejections.

## What changed

| Technique | Effect |
|---|---|
| Fixed-input substitution and balanced chains | Combines thousands of products pairwise, which keeps intermediates small |
| Decision diagram with a live-node budget | Discarded intermediates no longer count against the limit |
| Pseudo-Kronecker ESOP synthesis | Picks the smallest exclusive sum of products for each of three variable orders. Zero scratch qubits |
| Multi-stage decomposition | Splits a rule that cannot fit one circuit. This model does not need it. Tests cover 40-input rules, and 200-input rules compile |
| Memory-derived width | Existing rule kept: width is capped by free GPU memory at 48 bytes per amplitude |
| Circuit packing | Existing 12-wire packing exposed: 28,704 evaluations in 21,211 circuits |

In a multi-stage rule, each intermediate bit is measured and prepared again for the next circuit. Every Boolean operation still runs in a circuit, but the rule is not one coherent unitary.

First-fit bin packing was measured and left out because it saved only 8% more circuits.

| File | Change |
|---|---|
| `atlantis/quantum/staged.py` | New compiler |
| `atlantis/quantum/bnet_engine.py` | `auto` policy, stage scheduling, diagnostics, final strict-coverage check |
| `atlantis/bnet_cli.py`, `atlantis/bnet_ui.py` | New defaults, circuit-budget control, readable rejections |
| `tests/test_staged_compiler.py` | 16 new tests |
| `tools/bnet_reference.py`, `tools/benchmark_strict_bnet.py` | Independent reference, GPU verification and benchmark |
| `tools/run_strict_benchmark.sh`, `benchmark_strict_197.bat` | One-click GPU run |
| `docs/BNET_EXECUTION.md` | Compiler policies and replay flags |

The strict validation is still in place, and a final check now fails any strict run that does not cover every dynamic rule. `changes.patch` contains the edits to existing files.

## Correctness evidence

| Check | Result |
|---|---|
| Compiled circuits simulated on all local inputs, against the independent reference | 184 rules, 195,087 rule-input cases, 0 mismatches |
| All rules forced through 6-wire and 3-wire multi-stage circuits | 0 mismatches |
| Complete trajectories, 8 starts, seed 42 | 577 of 577 transitions match |
| Transients, periods and attractor states against the independent reference | All 8 starts match |
| Old hybrid ANF, old hybrid adaptive, strict packed, strict unpacked, strict tables | Every run matches the reference. The four direct runs are identical |
| Test suite | 415 passed, 3 failed. The original code gives 399 passed and the same 3 failures (two dark-mode colour tests, one missing IBM package) |

The reference in `tools/bnet_reference.py` has its own parser, evaluator and cycle detector.

## Results for 8 starts, seed 42, horizon 256

| Quantity | Value |
|---|---|
| Quantum regulatory coverage | 184 of 184 |
| Distinct attractors | 7: periods 40 (five), 42 (one), 48 (one) |
| Transient lengths | 39, 26, 16, 25, 15, 16, 62, 48 |
| Unresolved trajectories | 0 |
| Compiled circuits | 116 |
| Maximum width / depth | 16 wires / 143 |
| Compiled gates | 1,958 (914 multi-controlled, 152 CX) |
| Submitted circuits / jobs, packed | 21,211 / 272 |
| Submitted circuits / jobs, unpacked | 28,704 / 272 |

This is a sample. With 256 starts the classical simulation finds well over 100 distinct attractors, so these 7 are not a complete list.

## Timing

**There are no GPU timings yet.** The CPU check took 83 s packed and 37 s unpacked on a noisy virtual machine, so do not cite either number. Packing was slower on the CPU. Archived GPU profiles of another model on an RTX 4060 showed it about 2.5 times faster (6.7 s against 17.5 s of GPU time). The benchmark measures both on this model.

The benchmark records wall time, planning, compilation, GPU time, host preparation, decoding and sampled peak memory.

| Comparison | Is it valid? |
|---|---|
| New strict against old strict | No. The old strict run never started |
| New strict against old hybrid ANF | Same trajectories, different work: the old run evaluates 18 rules on the CPU and uses batches of 16 without packing |
| New strict against old hybrid adaptive, same batching | Closest match. Only the compiler differs, and two rules run on the CPU in the old run |
| Any run against real quantum hardware | No. These are quantum circuits simulated on a classical GPU, which shows no quantum advantage |

## Audit of earlier benchmarks

All four scripts permit fallback. It occurred only on the 760-variable and 355-variable models. Where it occurred, the archive names the rules. No historical result needs to be withdrawn.

| Script and archive | Runs | CPU rules used | Classification |
|---|---|---:|---|
| `benchmark_bnet_engine.py`, `BNET_GENERALIZATION.md` | 7 of 9 models | 0 | Full quantum coverage |
| | Metabolism, 355 variables | 22 | Hybrid |
| | Epidermis 2D, 760 variables | 7 | Hybrid |
| `benchmark_bnet_competitive.py`, `PHASE8_COMPARISON.jsonl` | 8 of 12 cases, `direct` and `tables` | 0 | Full quantum coverage |
| | 355 variables, 2 cases | 22 | Hybrid |
| | 760 variables, 2 cases | 7 | Hybrid |
| | `scalar`, `cpu_vector`, `cpu_tables`, `cuda_boolean` | n/a | Classical |
| Same script, `PHASE8_BATCH_COMPARISON.jsonl` | 183 variables, `tables` | 0 | Full quantum coverage |
| | 760 variables, `tables` | 7 | Hybrid |
| `benchmark_reversible_bnet.py`, `PHASE8C_RULE_BENCHMARK.json` | Both models, both compilers | 0 | Full quantum coverage |
| Same script, `PHASE8C_TRANSFER.json` | Cancer, 183 variables | 0 | Full quantum coverage |
| | Metabolism, `anf` / `adaptive` | 22 / 6 | Hybrid |
| `audit_bnet_reproducibility.py`, `PHASE8_REPRODUCIBILITY.json` | 760 variables | 7 | Hybrid |

- **Tables mode.** "Full quantum coverage" there means that simulated circuits generated every local map. The trajectories then reuse those maps through classical lookups. Only `direct` runs circuits at every update.
- **Limited evidence.** The raw JSONL from `benchmark_bnet_engine.py` is not in the repository, so that row relies on the published table.
- **Later direct runs.** The archived 572-, 1,000- and 1,076-variable direct records that save their settings set `allow_classical_rules` to false.

## Limitations

- GPU execution of this model has not been confirmed.
- Unpacked runs with 32 or more starts exceed the 50,000-circuit ceiling on this model. The error now names the settings to change.
- Five defaults changed on the command line and desktop (compiler, circuit budget, batch size, packing and time limit). `BNET_EXECUTION.md` gives the flags that restore the old ones.
- ESOP circuits are minimal only for the variable orders tried.
- Measured intermediate bits are not available to the coherent `dense`, `tensor` and `mps` modes, which keep their own compiler.
