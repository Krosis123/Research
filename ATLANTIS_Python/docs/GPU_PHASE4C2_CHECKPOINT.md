# Phase 4C.2 factored and shared reversible synthesis

**30 November 2026 · Base `505e1c5`**

## Gate audit and implementation

Yeast horizon 2 contained 654 terminal ANF term occurrences, including 516 of degree three or higher. There were 487 distinct monomials, so exact duplicates across outputs accounted for at least 167 repeated occurrences before accounting for shared partial products. After Qiskit decomposition, the terminal ANF search emitted 10,859 CX gates and depth 24,187. The layered history circuit emitted 1,408 CX gates at the same horizon. This comparison identifies expansion of the composed Boolean representation and decomposition of its controls as major sources of gate cost. It does not isolate each term's cost after transpiler simplifications.

- **Factored ANF** ranks pairs by a degree-weighted savings proxy and replaces repeated pairs with reusable AND nodes in an acyclic DAG. Later nodes may use earlier nodes. The oracle computes the nodes in order, XORs factored terms into the output, and uncomputes in reverse. It caps shared pairs at 16, defaults to eight, and uses the existing dependency-cone work and table limits. There is no BDD or external synthesis dependency.
- **Shared-layer synthesis** currently targets horizon 2. It substitutes constant first-layer functions, aliases identity wires, merges identical normalized first-layer ANFs, and materializes only referenced nontrivial functions. It computes that layer once, evaluates all second-layer outputs, and reverses the layer. It caps the network, terms, and scratch. Scratch is live through the output computation. The baseline history retains the intermediate, while pebbling recomputes or uncomputes a full midpoint. This gives an explicit storage and cleanup comparison.
- **Measured selector** compares compiled CX, depth, logical and workspace width, and peak number of CX crossings over a linear wire cut. It records compilation time and returns the nondominated candidates. The crossing metric is an interaction proxy. Tensor-memory feasibility still requires measurement. Dense mode enforces the 3× double-precision estimate, optional QPE width and 4 GiB ceiling. Compilation has a bounded input size, CX admission cap and a cooperative deadline between candidates, with the benchmark process protected by an outer timeout. Production selection is unchanged.

Independent checks evaluated all initial states with `Network.step` and compared the emitted reversible permutation, including clean scratch. Each yeast compiler audit verified all 32,768 inputs. Regression tests also checked complex superposition, relative phase, dirty output targets, inverse, controlled behavior, suppression and QPE. Nontrivial shared scratch was tested under a quantum control. The full regression suite passed **221 tests** with 24 Qt/Matplotlib deprecation warnings.

## Yeast horizon 2 measurements

The table counts search circuits after transpilation to `u,cx`. Oracle-only metrics and compile time are retained separately. GPU timings are medians of three four-output marginal runs, including the first call. All checks used the same exact independent reference marginal.

| Compiler | Logical qubits | Workspace above input/output | CX | Depth | GPU seconds | CuPy pool |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full history | 45 | 15 retained history | 1,408 | 2,313 | 2.47 | 70.4 MiB |
| Local terminal ANF | 30 | 0 | 10,859 | 24,187 | Prior 100 s deadline expired | — |
| Recursive pebbling | 45 | 15 clean scratch | 2,172 | 3,202 | — | — |
| Factored terminal ANF | 38 | 8 clean scratch | 7,034 | 13,777 | 9.25 | 809.5 MiB |
| Shared layer | 44 | 14 clean scratch | 2,170 | 3,607 | 3.18 | 37.0 MiB |

Global direct synthesis remains outside its eight-gene limit. Sharing reduced CX by 80% relative to local terminal ANF and both optimized paths completed validated GPU contractions. Full history was fastest for this measured terminal marginal and retained its history. Sharing consumed about half the measured pool reservation of full history while cleaning scratch. The narrow ANF circuit remains on the width frontier. A smaller circuit width or crossing count alone does not predict GPU time. Pool reservation is an allocator metric and excludes other device activity. Total device peaks and exact contraction FLOPs were unavailable. Runs used the existing 1 GiB per-job tensor budget, under the 4 GiB session ceiling.

At yeast horizon 1, factoring reduced CX from 704 to 469 while increasing width from 30 to 36. On Rossini4 horizon 2, factoring used 10 wires and 62 CX, between local ANF at 8/92 and full history at 12/48. On Giacomantonio5 horizon 2, factoring reduced 42 to 39 CX with one additional wire, while horizon 1 increased 54 to 100 CX. The small exact MPS runs reported largest final bonds of 32 for both factored fixtures, and 64/128 for the shared Rossini4/Giacomantonio5 fixtures. These are final allocated extents. Yeast MPS and horizon 3 were left outside this benchmark because the current evidence favors improving the verified horizon-2 path first.

## Biological validation

Exact four-output yeast marginals agreed with enumeration to at most `1.67e-16`. The optimized paths had rare-marginal absolute errors below `9e-17` for nonzero probabilities at or below `1/16`. The shared circuit also produced **1,024 full 15-bit terminal samples** in 50.26 seconds with a 515.3 MiB pool reservation. All 283 distinct sampled labels occurred in the independent 499-label exact support. Finite-shot joint total variation was 0.2314 and maximum absolute per-label error was 0.00818. This validates full-register sampling support and quantifies finite-shot error. Exact full-joint GPU probabilities remain unmeasured.

Sampled labels included on-cycle members of all three independently enumerated yeast attractors, one fixed point and two period-two cycles. Independent trajectory replay gave basin counts of 674, 213 and 137, compared with exact counts of 21,626, 6,787 and 4,355 out of 32,768. Maximum absolute basin probability error was 0.00177. This is a single search-and-classical-verification experiment with known ground truth. Adaptive suppression and QPE were regression-tested on small networks. On Rossini4 and Giacomantonio5, 1,024-shot factored runs observed all five and both exact attractors respectively, with maximum basin probability errors 0.01270 and 0.00879.

## Reproduce and stop

Run from `ATLANTIS_Python` in WSL2 with `PYTHONPATH=.` and `CUDA_VISIBLE_DEVICES=0`, using the existing tensor venv. A compile audit is `tools/benchmark_factored.py budding-yeast-taoma15 2 audit`. Replace `audit` with `history`, `factored` or `shared` for three exact marginal repetitions. Use `shared --samples-only` for the full-register run. The original timeouts were 30 seconds for audits, 60 seconds for optimized marginal runs and 70 seconds for the full-register run.

Next, compare dependency-aware scratch lifetime and uncomputation schedules using the yeast horizon-2 shared circuit and retain full history as the terminal-only comparator. Select using measured depth, workspace and probability accuracy. Phase 4D remains pending. The historical oversized ZIP blocker still applies.

[Compilation audit](GPU_FACTORED_SEARCH_AUDIT.jsonl) · [Repeated tensor runs](GPU_FACTORED_TENSOR.jsonl) · [Full-register validation](GPU_FACTORED_VALIDATION.jsonl)
