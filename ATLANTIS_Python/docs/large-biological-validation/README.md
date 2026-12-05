# Large biological network validation

## Scope of the source model

The largest model in this validation remains the pinned 1,076-variable multicellular rheumatoid arthritis CaSQ export. Each Boolean variable maps to one CellDesigner source species. Across the 1,076 contextual components there are 705 protein states, 280 complex states, 66 RNA states, 15 phenotype outputs, eight simple-molecule states and two gene-class states. Of these, 853 have dynamic update rules and 223 are fixed inputs. This fingerprinted export and its all-zero input configuration differ from the larger 1,104-node model and calibrated inputs described in the publication. [Zerrouk, Augé and Niarakis](https://doi.org/10.1038/s41746-024-01396-y) · [Export and initial checkpoint](../biological-gpu-scaling/provenance.json)

Stable annotations resolve **165 distinct approved HGNC loci among modeled species**, rising to **190 when explicitly linked molecular complex subunits are included**. These are verified counts of the annotated subset. The full locus count is unresolved. The resolver cross-checks HGNC, NCBI Gene, Ensembl and UniProt accessions against a pinned HGNC release. Unanimous evidence on the same typed CellDesigner reference can extend a mapping to an otherwise unannotated copy. Component and protein names were excluded from gene identity resolution. Of the 773 protein, RNA and gene-class species, 175 have direct resolved IDs, 125 inherit a resolved typed reference, 472 are unmapped, and one has conflicting locus annotations. The excluded ambiguous protein species `s_id_sa1505` carries conflicting `HGNC:21354` and `HGNC:33945` evidence. The 303 complex, phenotype and small-molecule states are tracked separately. All 1,076 logical variables map to a source species and none are missing from the structural crosswalk. [HGNC archive](https://www.genenames.org/download/archive/) · [Full component and accession audit](results/ra-annotation.json)

The source compartments place 370 states in fibroblasts, 292 in M1 macrophages, 243 in M2 macrophages, 167 in Th1 cells and four in shared or generic phenotype space. There are 35 represented SBML compartments across those contexts. The 705 protein states use 384 typed protein references. Of these, 156 references recur across two or more cell types and account for 458 protein states. There are 619 distinct protein-reference and cell-type pairs, including 235 repeated representations beyond one cell type per reference. Source annotations carry 131 distinct UniProt accessions on protein states. Different positions, modification states and complex associations can share a registry reference. The 66 RNA states use 56 RNA references. Grouping by cell type follows SBML compartment IDs and their declared labels. The fibroblast comparison model resolves 153 directly represented gene loci and 182 when its complex subunits are included. [Fibroblast annotation audit](results/fibro-annotation.json)

## Independent GPU trajectories

The validation panel uses the fixed seed prefix `11808`–`11823` under the same 223 zero clamps as the original `11807` run. Each seed independently generates a uniform binary initial state over the free bits. The driver uses 4-, 8- and 16-start prefixes, a 256-update cap per start, and chunks of at most 48 updates in the recorded suite. Each chunk stops before the five-minute bound and checkpoints complete history. This supports exact recurrence detection across process restarts. The earlier discovery seed is kept separate from the new denominators.

Per-update strict execution passed every dynamic function through a simulated reversible circuit with device and cuStateVec confirmation. The host prepares circuits, reads deterministic marginals, assembles the synchronous successor and records full states. It uses zero CPU regulatory fallback, zero transition-table substitution and zero cached rule outputs. Group packing combines disjoint circuits in a product state during a single transition. It preserves each output marginal and uses a fresh GPU execution on every tick. Compiled circuit bodies are reused. This is direct local quantum-circuit execution with classical state assembly.

The independent verifier applies the pinned source SBML MathML to every state pair. It verifies fixed inputs, first recurrence indices, minimal periods and cycle hashes canonicalized across rotations. Counts use all attempted seeds, including unresolved runs when present. Observed frequencies describe only these starts. No independent basin-coverage audit was conducted. [Per-seed checkpoints and canonical cycles](results) · [Verified machine summary](summary.json)

| Cumulative independent starts | Distinct cycles | Period-10 visits | Period-130 visits | Unresolved | Verified updates |
|---:|---:|---:|---:|---:|---:|
| 4 | 3 | 2 | 2 | 0 | 367 |
| 8 | 7 | 6 | 2 | 0 | 484 |
| 16 | 14 | 13 | 3 | 0 | 841 |

Across the 16 new starts, two period-10 cycles were each visited twice and the other twelve cycles once. These sampled frequencies are `2/16` and `1/16`, respectively. All three new period-130 cycles are distinct from one another and from the earlier seed's period-130 cycle. Transient lengths ranged from 13 to 29 updates with median 20. All **717,373 dynamic outputs** agreed with the original SBML equations. Under this fixed context the longest observed period remains 130. The first-seen cycle hashes and exact transients can be looked up by seed in the machine summary.

## Runtime and communication

| Packing ceiling for small independent circuit factors | GPU circuits in matched eight updates | Aer jobs | Wall time | GPU job time | Host-visible probability output |
|---|---:|---:|---:|---:|---:|
| Unpacked | 6,392 | 56 | 19.19 s | 17.53 s | 115,072 B |
| 8 wires | 2,264 | 56 | 9.63 s | 8.19 s | 115,072 B |
| 12 wires | 1,520 | 56 | 7.95 s | 6.71 s | 115,072 B |

All rows have the same seed, fixed inputs, batch cap and complete eight-update trajectory. The isolated wider rule remained a 25-wire singleton. Packing cut the number of simulated experiments while preserving the returned probability payload and the number of host submissions. The fastest observed ceiling was carried into the remaining panel. These trials were sequential and unreplicated as a timing comparison. [Matched profiles](results) · [Packing figure](packing.svg)

The 16-start panel used 256,621 actual circuits in **923.87 s** of summed in-process chunk wall time, with 851.20 s in simulator jobs and 3.65 s in circuit compilation. It averaged 305.14 circuits per update, 0.91 updates/s and 776.48 verified outputs/s. The 15 packed runs submitted 190 circuits per update, alongside an unpacked replication of 799 per update. The underlying circuit-body collection has 2,560 native gates and depth up to 69, including 418 explicit CX, 248 CCX and 350 MCX. Peak sampled device-wide memory was 2,441 MiB and peak GPU utilization was 82%. The wall time excludes inter-process gaps and model file loading.

The host read 11,406,512 bytes of floating-point marginal arrays across 793 instrumented updates. Twelve device-wide PCIe samples during the 11812 run ranged from 1 to 308 MB/s RX and 0 to 51 MB/s TX. They include concurrent device activity, so the trace cannot assign a byte count to ATLANTIS or distinguish gate setup, statevector allocation and output transfers. The job timer includes GPU operations, allocation, simulator orchestration and readback. Compilation, host circuit preparation, decoding and independent verification are recorded separately where instrumented. [PCIe samples](results/pcie-active.csv) · [NVIDIA cuStateVec API](https://docs.nvidia.com/cuda/cuquantum/latest/custatevec/api-reference/custatevec/index.html)

The three fixed-complexity synthetic cases maintained 9-wire local circuits and delivered roughly 782–809 verified outputs/s across 500–1,000 nodes. The 371-variable fibroblast and 760-variable Skin2D cases delivered roughly 370 and 314 outputs/s respectively with circuit widths of 23 and 19. The smaller fibroblast case ran fewer circuits per update than Skin2D but required a wider rare local circuit. This panel illustrates why support width, number of groups and their gate decompositions are needed to interpret throughput. The timings are one-host observations, with no fitted causal effect of node count. [Comparison figure](throughput.svg) · [Benchmark settings and aggregate times](summary.json)

## Coherent biological dependency cones

The earlier exact two-tick probes verified conditional coupled regulatory dynamics in circuits of up to nine wires. The new width sweep checks a complementary case from the same published-source model. It takes an original 24-input phenotype rule with pure positive disjunction, keeps a growing subset of its regulators in superposition, and clamps the remaining sources at zero. Every selected input is essential for the original conditioned function. Each participating branch is connected through the same original biological sink. The coherent circuit computes a clean prefix predicate, applies the phase and uncomputes all intermediate wires. It tests both the resulting phase state and the Hadamard interference state against all independent Boolean labels. These are measurements of a conditioned biological dependency cone. [Earlier two-tick evidence](../biological-gpu-scaling/README.md) · [New per-backend records](results)

| Essential regulators | Circuit wires | Dense GPU | Exact tensor GPU | Exact MPS GPU |
|---:|---:|---|---|---|
| 6 | 10 | Full-vector pass | Full-vector pass | Full-vector pass |
| 8 | 14 | Full-vector pass | Full-vector pass | Full-vector pass |
| 10 | 18 | Full-vector pass | Full-vector pass | Full-vector pass |
| 12 | 22 | Full-vector pass | Full-vector pass | Full-vector pass with explicit 2,048 extent limit |
| 14 | 26 | Full-vector verification guard | Projected pass | Exact workspace admission rejected |
| 16 | 30 | Exceeds dense memory estimate | Projected pass | Exact workspace admission rejected |

The **30-wire exact tensor** run checked all 65,536 amplitudes on the clean-scratch subspace plus the full norm for both phase and interference circuits. A separate Bell control distinguished projected probability from full norm. Maximum phase-aligned amplitude error was `2.29e-16`. The scratch probability residual was at most `4.45e-16` and the largest CuPy pool reservation was about 66.5 MiB. The 30-wire circuit had 169 CX gates and depth up to 259 in its `u,cx` decomposition. Dense and MPS execution both passed independent full-vector checks up to **22 wires**. [30-wire tensor record](results/coherent-16-tensor.json) · [22-wire MPS record](results/coherent-12-mps-explicit.json)

The initial projected attempts encountered a complex-typed norm value and stopped at the Bell control. The corrected probe verifies the imaginary part and reads the real norm. The default MPS path rejected widths 22, 26 and 30 because its implicit extent ceiling is 1,024. An explicit untruncated bound admitted width 22. At that size the largest observed stored bond extent was eight and the CuPy pool reserved about 440 MiB. The larger explicit paths exceeded the probe's worst-case allocation admission estimates, so those entries report resource rejections. These conservative library and probe limits are distinct from observed Schmidt ranks and leave larger exact MPS feasibility open. At 26 wires, the dense verifier reached its independent full-vector readback cap. At 30 wires, the conservative dense estimate was 48 GiB. [Rejected runs and retries](results)

## Physical circuit implications

The widest direct local circuit used the original phenotype rule, with a 25-wire reversible decision-diagram lowering. In an offline `{rz, sx, x, cx}` decomposition this single rule used 2,210 CX gates and depth 644 with all-to-all interactions. A generic nearest-neighbor line, with one seeded routing pass, used 5,657 CX gates and depth 2,109. The 18-wire coherent cone with ten free regulators used 97 CX gates at depth 175 all-to-all and 169 CX gates at depth 271 on the line. These estimates exclude the host protocol and physical state preparation, measurement, scheduling and error correction. They also depend on the synthesis, layout and connectivity assumptions. Transition throughput would depend on the large number of repeated local circuits, control latency, readout and resets as well as available logical wires and gate error. No IBM hardware job was submitted. [Offline routing data](results/hardware-layout.json)

## Engineering assessment

The validated ceiling in this phase was the 1,076-component RA export, with 165 verified modeled gene loci and 190 including annotated complex subunits. The largest per-update circuit used 25 wires and the longest cycle observed across seeds had period 130. Exact coherence was demonstrated on a 30-wire conditioned cone involving 16 essential biological regulators. Overall direct runtime remains dominated by simulator jobs, particularly the large number of narrow experiment instances and the repeated wide singleton. The software can pack product-state groups and checkpoint long runs. Large connected coherent circuits still depend on contraction structure, workspace, exact MPS extent behavior and a model-level treatment of boundary conditions.

**357 regression tests passed.** The extra regression compares labelled output marginals from packed and separate Aer circuits. Numerical figure inputs were regenerated twice and matched byte for byte.

[Reproduction commands](REPRODUCTION.md) · [Machine-readable provenance](provenance.json)
