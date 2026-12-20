# Coherent biological intervention search

## Result

Amplitude amplification improved success over unstructured sampling at matched predicate-call budgets. The four-bit fibroblast apoptosis experiment had an 18.75% uniform hit rate. One executed Grover round produced a verified 94.92% hit probability, compared with 46.36% from three independent classical draws or 48.93% from three distinct draws. Exact classical evaluation needed just 16 labels, and the structure-aware classical baseline directly found a verified witness. The pilot establishes conditional query and estimation improvements against sampling baselines. It provides no credible end-to-end advantage over methods that can inspect the regulatory equations. [Measured four-bit circuit](results/apoptosis-4-dense.json) · [Amplitude amplification and estimation](https://arxiv.org/abs/quant-ph/0005055)

## Biological predicates and constraints

Both objectives use the pinned 1,076-variable multicellular rheumatoid arthritis CaSQ export from the [previous checkpoint](../large-biological-validation/README.md). Sites refer to exact model components, which include proteins and complexes as well as gene-related variables. A candidate bit flips its chosen component only in the initial state. Thereafter every evaluated component follows its synchronous update equation. Unselected initial components are explicitly zero, except for the declared external input conditions. These controlled model contexts give a reproducible computational task. The source study used its own calibrated conditions and interpreted Boolean readouts in a different experimental design. [Zerrouk, Augé and Niarakis](https://doi.org/10.1038/s41746-024-01396-y)

| Objective | Predicate | Candidate initialization | External context |
|---|---|---|---|
| Fibroblast apoptosis | `F²(x(z))[v_apoptosis_fibroblast_phenotype] = 1` | Four, six, or eight pulses on a declared set. AKT2 phosphorylation and active CFLAR are initially one when included. The other candidate sites start zero. | `MIR192_rna = 1`, all other external inputs zero. This explicit context permits the modeled CAV1 branch to release the readout. |
| Inflammation signal suppression | `F(x(z))[v_inflammation_signal_phenotype] = 0` | Activate the first selected inputs in the pinned source order and use the search bits to inhibit them independently. All other sources start zero. | All external inputs zero. |

The target flag is a model output, and the pulses are candidate state assignments. No clinical efficacy or patient dynamics is inferred. The inflammation lane deliberately uses a transparent one-mark case from the original phenotype disjunction to isolate circuit scaling. The apoptosis lane uses two actual update steps through the interacting regulatory cone. The [case and independent source verification records](results/source-verification.json) preserve candidate names and original SBML target identifiers. For all labels in the apoptosis 4/6/8 and inflammation 4/8 cases, the independent MathML replay matched 805,232 full-network dynamic outputs, and the reference reduced predicate agreed with the full network.

## Oracle construction

The compiler substitutes a declared initial background XOR the pulse bits into the original time-indexed dependencies. Fixed-input substitution, constant folding and shared expression nodes preserve the conditioned equations. It synthesizes a reversible XOR of the target predicate into a flag, uses a `Z` for the success phase, and reverses the flag computation. A Hadamard on each search qubit prepares the uniform state. Reflections about that state and the clean marking oracle implement the Grover rounds. There are no tables, precomputed solutions, or classical rule replacements within the quantum circuit. Each searched bit is checked for influence in the original predicate.

The Boolean DAG, ANF control gates and optional clean OR ladder provide exact synthesis alternatives. The ladder's work wires are erased and reused for the diffuser. The two-tick checkpoint variant holds the live first-tick parents explicitly, computes the target, then erases this checkpoint. Both time steps can share clean workspace. The tested Grover operators exchange information across their search register. Packing independent direct-path circuits remains supported in the unchanged direct backend. It supplies no shortcut for these interacting reflections.

Independent verification compares GPU amplitudes against the signed uniform phase state and the full predicted good/bad amplitudes after every tested round count. The tensor backend checks all search amplitudes on the scratch-zero slice and measures the full norm to bound residual amplitude outside the slice. Dense statevector checks use the full vector. Search outcomes and exact classical scores are computed after the GPU circuits are constructed and run. The small dense runs also record 256 measured candidate labels and verify the observed hits against the original equations.

## Search resources and scaling

Sixteen coherent GPU configurations passed, including alternate compilers and backends. For a uniform marked fraction `p` and `r` Grover rounds, the ideal success probability is `sin²((2r+1) asin(√p))`. The matched sampling comparison charges one forward and one inverse predicate per round plus terminal verification. For `m = 2r + 1` independent draws, the classical hit probability is `1 − (1 − p)^m`. The raw records also give exact without-replacement success. Compiled costs are reported separately from predicate-call counts.

| Task | Search bits | Total wires | Grover rounds | Uniform hit probability | Verified amplified hit probability |
|---|---:|---:|---:|---:|---:|
| Apoptosis | 4 | 5 | 1 | 0.1875 | 0.949219 |
| Apoptosis | 6 | 7 | 1 | 0.203125 | 0.971985 |
| Apoptosis | 8 | 9 | 1 | 0.339844 | 0.914741 |
| Inflammation | 4 | 7 | 3 | 0.0625 | 0.961319 |
| Inflammation | 8 | 15 | 3 | 0.00390625 | 0.179721 |
| Inflammation | 12 | 23 | 1 | 0.000244141 | 0.00219584 |
| Inflammation | 16 | 31 | 1 | 0.0000152588 | 0.000137324 |
| Inflammation | 18 | 35 | 1 | 0.0000038147 | 0.0000343319 |
| Inflammation | 20 | 39 | 1 | 0.000000953674 | 0.00000858305 |

These conditioned searches use nonzero interference across each candidate register. The circuit width refers to the compiled predicate and its workspace. The 39-wire tensor run compared all 1,048,576 search amplitudes, including the rare one-mark outcome, with maximum amplitude error `1.67e-17` after amplification. The clean oracle used 432 CX gates at depth 616 in the `u,cx` basis. The search circuit used 642 CX gates at depth 917, with 20 Hadamards in state preparation. The simulator reported about 107 MiB of reserved CuPy pool for search and 0.682 s for its execution and readback. The separate phase check took 1.955 s. Device-wide sampled memory was 1,847 MiB inclusive of runtime and other processes. The memory pool and telemetry measure different quantities. [39-wire record](results/inflammation-20-tensor.json)

An efficient full search of this last instance would need roughly 804 Grover rounds under the ideal known-count model. The tested one-round circuit yields only an 8.58-in-a-million success probability. A longer coherent circuit changes both runtime and contraction complexity. The dense admission limit is also decisive for the ladder at 23 or more wires in this pilot. The 39-wire full statevector alone would require 8 TiB in double precision. The separate strict direct GPU path still matched both updates of the archived 1,076-variable trajectory at seed `11808`. It reproduced the first three saved states using 380 cuStateVec circuits and all 853 dynamic rules, with zero regulatory-rule fallback. These updates use packed local circuits. [Direct execution check](results/direct-smoke.json)

## Reversible compilation and backend limits

| Workload and synthesis | Total wires | Oracle CX | Search CX | Search depth | GPU search and readback |
|---|---:|---:|---:|---:|---:|
| Apoptosis 8, native ANF | 9 | 2,978 | 3,178 | 5,332 | 0.177 s |
| Apoptosis 8, adaptive | 9 | 1,156 | 1,222 | 1,737 | 0.066 s |
| Apoptosis 8, two-tick checkpoint | 14 | 180 | 246 | 330 | 0.025 s |
| Inflammation 12, native dense | 13 | 1,060 | 1,174 | 769 | 0.064 s |
| Inflammation 12, adaptive tensor | 23 | 240 | 354 | 509 | 0.320 s |
| Inflammation 12, adaptive exact MPS | 23 | 240 | 354 | 509 | 2.590 s |

All rows execute one Grover round. The eight-bit checkpoint stores five live first-tick intermediates. It reproduces the adaptive and native search probability while exchanging five wires for roughly fivefold fewer search CX gates than the adaptive circuit. The original reversible compiler is still available. Three small adaptive dense experiments also measured candidate labels. The original dynamics verified 238/256 hits for four pulses, 246/256 for six and 239/256 for eight. [Checkpoint circuit](results/apoptosis-8-checkpoint.json) · [Eight-bit adaptive circuit](results/apoptosis-8-dense.json) · [Native comparison](results/apoptosis-8-native.json)

The dense verifier admitted the 13-wire inflammation circuit and rejected the wider 23-wire version under its 22-wire verification guard. Exact MPS passed at 23 wires with a maximum final stored bond dimension of 128, a reserved GPU pool of about 557 MiB and maximum amplitude error `9.93e-16`. The conservative MPS workspace estimate rejected 31 wires before launch. The tensor backend passed that width and larger widths for shallow search. Raising the contraction hyper-sample setting from four to sixteen on the 31-wire case preserved the verified amplitudes and reserved pool size, with 0.434 s and 0.451 s single measurements respectively. These are floating-point exact paths with no intentional truncation. The preserved eight-round, 23-wire attempt reached its 170 s deadline. Its separately compiled plan contains 2,832 CX gates at depth 4,065. The timeout bounds the tested stack's total execution time. The final contraction workspace and exact bottleneck within that attempt remain undetermined. [Dense admission](results/inflammation-12-dense.json) · [MPS pass](results/inflammation-12-mps.json) · [MPS rejection](results/inflammation-16-mps.json) · [Contraction sweep](results/inflammation-16-hyper16.json) · [Timeout](results/inflammation-12-deep.json) · [Eight-round plan](results/inflammation-12-deep-plan.json)

Offline routing of the nine-wire adaptive apoptosis circuit in the `rz,sx,x,cx` basis produced 1,222 CX gates at depth 2,229 with all-to-all connectivity and 4,114 CX gates at depth 4,246 on a line. Routing the 31-wire adaptive inflammation circuit yielded 498 versus 984 CX gates at depths 879 versus 1,370. These are connectivity-sensitive logical gate resources. [Apoptosis routing](results/apoptosis-8-layout.json) · [Inflammation routing](results/inflammation-16-layout.json)

The structure-aware classical baseline explores partial assignments on the same simplified regulatory expression, checks its witness against the original equations and records the search time separately from shared expression construction. Its measured witness searches took approximately 26–244 microseconds after construction. For the one-mark disjunction at 20 bits it found the witness in 41 partial evaluations. The favorable tensor result therefore demonstrates coherent simulator scaling for this structure. As the amplified circuit gets deeper, the measured timeout and increasing oracle costs limit its usefulness for rare targets. The structured witness and exact classical baselines remain decisive at the tested sizes. [20-bit matched comparisons](results/inflammation-20-tensor.json)

## Likelihood amplitude estimation

Use the same apoptosis four-bit predicate and uniform pulse law. The fixed Grover schedule `(0, 1, 2, 4)` prepares quantum circuits that measure the actual success flag through Aer GPU execution. A grid likelihood fits the shared amplitude, while exact binomial intervals on the amplified probabilities are inverted over all branches and intersected under a Bonferroni allocation. The estimator itself is a finite-grid maximum-likelihood fit. The nominal 95% confidence set comes from the binomial construction under ideal independent shots. [Suzuki et al., likelihood-based estimation](https://arxiv.org/abs/1904.10246) · [Grinko et al., iterative interval approach](https://arxiv.org/abs/1912.05559)

Count one computation and one inverse per amplification round and one terminal predicate readout. With 32 shots per depth this gives 576 comparable predicate calls per replicate. The matched classical estimator independently draws and evaluates 576 uniformly sampled pulse sets. Thirty-two repeated blocks gave the results below for the true probability of 0.1875 and a target additive error of 0.04.

| Calls per block | Quantum median error / span | Classical median error / span | Covered truth, Q / C | Covered truth and span ≤ 0.08, Q / C |
|---:|---:|---:|---:|---:|
| 144 | 0.00927 / 0.34821 | 0.02431 / 0.13535 | 32/32 · 29/32 | 0/32 · 0/32 |
| 288 | 0.00763 / 0.05639 | 0.01736 / 0.09334 | 32/32 · 30/32 | 28/32 · 0/32 |
| 576 | 0.00381 / 0.03990 | 0.01389 / 0.06628 | 32/32 · 30/32 | 32/32 · 30/32 |

The smaller budgets reuse prefixes of the 576-call blocks and provide correlated comparisons across budgets. Multiple inverse branches kept the quantum confidence sets wide at 144 calls. At 288 calls the quantum point error and confidence-set span improved on the 576-call classical medians, while the combined coverage-and-width target was met in 28/32 quantum blocks and 30/32 classical blocks. These repetitions support greater median precision under this schedule. They leave a strict lower-call conclusion at matched empirical reliability open. The recorded 576-call quantum experiment grouped 4,096 shots from four circuits and took 0.265 s before fitting. Matched vectorized CPU draws and predicate evaluations took 0.00185 s across all blocks. Exact classical evaluation of all 16 labels took about 1.7 ms and gives the exact probability. [Shot blocks and classical comparisons](results/amplitude-budget.json)

The full regression suite passed 363 tests on Windows. Checks added in this checkpoint cover signed amplitudes, relative phase, clean workspace, inverse behavior and a conditioned predicate reconstructed against its original Boolean evolution. GPU execution confirmations and thresholds are recorded separately in the raw runs. The first tensor sweep stopped while assembling the amplified circuit and produced no verified search result. Its logs remain archived alongside the corrected runs.

## Reproduction

[Commands, environments and admission limits](REPRODUCTION.md) · [Raw GPU records](results) · [Strict direct GPU checkpoint](../large-biological-validation/README.md)
