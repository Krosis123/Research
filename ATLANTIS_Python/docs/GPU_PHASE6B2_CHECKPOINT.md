# Phase 6B.2 | Coherent feedback-reduced fixed-point oracle

Base 6be5fbf. Oracle 7eb57ef and measured benchmark 5d169db. All 264 regression tests passed. This is an opt-in fixed-point prototype. The experiment reads the named feedback vertices from the Phase 6B.1 artifact and reconstructs the topological order needed for compilation. It performs no new FVS search. Classical feedback reduction is established prior art. [Feasibility checkpoint](GPU_PHASE6B1_CHECKPOINT.md) | [GPU and CPU result rows](GPU_FEEDBACK_ORACLE_RESULTS.jsonl)

## Predicate and reversible schedule

For a verified FVS, extend a feedback assignment z through the conditioned DAG to reconstruct R(z). The remaining equations are r_i(z) = z_i XOR F_i(z,R(z)). Consistency holds exactly when every r_i is zero. Bounded GF(2) substitution folds constants, reuses reconstructed node polynomials and simplifies cancelled terms. It consumes rules and feedback indices. Neither known fixed-point labels nor a satisfying-assignment table enters predicate construction.

The circuit evaluates up to four residuals into reusable scratch, computes an all-zero flag, and reverses the residual evaluation before moving to the next block. After the global phase it reverses the block computations to restore all flags and scratch. By linearity its action on the clean subspace is |z,0> -> (-1)^g(z)|z,0>. Search constructs an optional cancelling phase only for already verified labels. The same flag controls guard those exclusions, so supplying an inconsistent excluded label has no effect. Input variable i maps to qubit i and integer bit i. An optional schedule precomputes a nonlinear monomial used in at least three residuals in the same block, fans it into their scratch targets, and uncomputes it with one additional reusable wire. This isolates a trade-off between gate count and workspace.

The unknown-count controller retains its original randomized iteration windows, oracle-query budget, reset and exclusion logic. The optional verifier reconstructs each proposed assignment and compares its full state with one application of the canonical CPU update. Under the held input constraints this evaluates every original regulatory equation. The controller sees a verified reduced label or a failed proposal. The estimate and search both use the original high-fan-in BBM 242 rules. [Oracle implementation](../atlantis/quantum/ross/feedback_oracle.py) | [Symbolic reconstruction](../atlantis/feedback.py) | [Search controller](../atlantis/quantum/ross/unknown_search.py)

## Independent correctness checks

The CPU statevector tests used Rossini4, Giacomantonio5, a no-fixed-point model, an external-input/disconnected model and a shared-product model. Exhaustive original-network enumeration supplies each expected marked state. Both reduced and compact full-state oracles were tested using complex coherent input and control amplitudes. The tests check signed amplitudes, identity in the zero-control branch, absence of ancillary leakage, inverse action and exclusion semantics. Full-state reconstruction agrees with projecting the exhaustive fixed points. The shared-product fixture exercises the extra scratch and its cleanup.

After the live searches, each saved GPU proposal distribution was compared with the independent ideal Grover law from CPU feedback enumeration under the same exclusion set. The largest per-label error was 1.11e-15 and largest ancillary probability was 1.94e-28. The yeast reference also evaluated every one of the 32,768 full states directly. The BBM 242 reference exhausts the 64 reduced assignments, then checks the original 371-variable map. Its completeness statement is restricted to fixed points under the held input configuration, by the verified DAG reconstruction proof. [Regression tests](../tests/test_feedback_oracle.py)

## Compiled resources

These are unexcluded phase oracle measurements in the u,cx basis at optimization level zero. GPU search compiles the additional Grover circuit and may include exclusions. Gates below exclude measurement.

| Fixture | Feedback bits / ancillas / total | Residual ANF terms | Compiled CX / gates / depth | Python compile peak |
|---|---|---:|---|---:|
| Rossini4 | 3 / 4 / 7 | 6 | 106 / 285 / 195 | 0.67 MiB |
| Giacomantonio5 | 2 / 3 / 5 | 4 | 44 / 111 / 71 | 0.67 MiB |
| Taoma yeast | 5 / 6 / **11** | 41 | 1,660 / 4,338 / 3,428 | 0.83 MiB |
| BBM 242, all 85 externals zero | 6 / 6 / **12** | 30 | 1,146 / 2,953 / 2,412 | 0.76 MiB |

The 11- and 12-wire estimates survived compilation without extra wires. Both residual sets have maximum degree five. Symbolic composition processed 1,958 products for yeast and 877 for BBM 242. Plan preparation, including model load and the required dependency order, took 8.01 ms and 706 ms respectively. BBM 242 preparation includes fetching the pinned model. Symbolic composition took 0.433 and 0.598 ms. The independently profiled oracle compile took 26.0 and 31.0 ms with tracemalloc enabled. Those peak allocations cover tracked Python allocations. Whole-process RSS was about 552 MiB for yeast and 513 MiB for BBM 242. Native compilation-only peak was unavailable.

The saved yeast compact full-state oracle used 23 wires, 8 ancillas, 3,222 CX and depth 5,679. The feedback oracle used five search bits, six ancillas, and 48.5% fewer CX. This comparison reuses the prior compiled compact profile. A paired wall-time speedup against the full-state circuit was not measured. In the optional yeast sharing schedule, CX dropped from 1,660 to 1,620 and depth from 3,428 to 3,289 while total width increased from 11 to 12. No qualifying shared term occurred in the BBM 242 block partition. The search runs use the smaller direct circuits. [Prior compact profile](GPU_PHASE5C_CHECKPOINT.md)

## Unknown-count execution and classical comparison

All measured executions reported the GPU statevector method and cuStateVec. Three seeds each used a 12-proposal cap and 40 phase queries per trial, without counts or identities supplied. The campaign samples one proposal from the GPU probability vector per logical attempt. The cached campaign reuses exact GPU vectors across iterations with identical rounds and exclusions. The uncached campaign builds, compiles and simulates every proposal. The same seeds reproduced the same discovery histories in both modes. The cached campaign ran first and includes cold initialization. Times therefore describe these campaigns and are not a controlled warm-cache speedup estimate.

| Model and mode | Successful trials | GPU circuit executions | Logical phase queries, total | Construction / compile / simulation+retrieval / verification | Campaign wall |
|---|---:|---:|---:|---|---:|
| Yeast cached | 3/3 | 6 | 24 | 0.025 / 0.064 / 1.413 / 0.007 s | 1.510 s |
| Yeast uncached | 3/3 | 36 | 24 | 0.127 / 0.211 / 3.133 / 0.009 s | 3.485 s |
| BBM 242 cached | 3/3 | 7 | 26 | 0.023 / 0.058 / 1.749 / 0.108 s | 1.942 s |
| BBM 242 uncached | 3/3 | 36 | 26 | 0.099 / 0.143 / 2.959 / 0.121 s | 3.327 s |

Campaign wall includes proposal handling and excludes the one-time plan, residual compilation, isolated oracle profile and post-search reference enumeration described separately above. Device-wide 100 ms samples peaked at 2,663 MiB from a 2,540 MiB baseline in both biological jobs. These include background allocations and may miss short peaks. The largest circuit was 12 wires. The job was within the provisional 4 GiB budget. Initial benchmark serialization on yeast shadowed its result record while loading the saved compact comparator. That record was discarded and the corrected yeast job rerun. No failed proposal was omitted from the corrected campaign.

Yeast first discovered reduced label 24 in proposals 4, 9 and 6. BBM 242 discovered label 57 in proposals 5, 3 and 9. The reconstructed full states are in the results. Each passed every original fixed-point equation. Both models had one fixed point in their tested input contexts. The GPU search stopped at the preset budgets. Completeness comes from the independent CPU reference, not from the absence of further GPU hits. Rossini4 and Giacomantonio5 also each returned a fixed point in all three bounded trials per mode.

Matched classical feedback enumeration using the same plan and exact verification took 0.243 ms for yeast and 2.52 ms for BBM 242 after preparation. Direct full-state yeast enumeration took 36.3 ms. The existing environment lacked a synchronous SAT comparator. Classical feedback enumeration dominated the GPU search on measured runtime even when the GPU reused cached probability vectors. The result demonstrates coherent search of a reduced predicate for a 371-variable model with its 85 external inputs fixed at zero. The 12-wire circuit encodes feedback consistency. No cyclic attractor, basin probability, unrestricted-input result, or practical quantum advantage follows.

## Reproduction and stop

From ATLANTIS_Python in WSL Ubuntu, use CUDA_VISIBLE_DEVICES=0 PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 timeout 130 ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_feedback_oracle.py FIXTURE. Fixtures are rossini4, giacomantonio5, budding-yeast-taoma15 and bbm242. The last fetches the pinned model and validates its saved hash. The pilot stops after fixed-point search.
