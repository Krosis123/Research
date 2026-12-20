# Biological GPU scalability and attractor discovery

## Largest verified model

The multicellular rheumatoid arthritis CaSQ export reached a **period-130 attractor after a 25-update transient**. The first repeated state was `x[155] = x[25]`, with every earlier full state unique. One seed (`11807`) was tested under 223 explicitly zero-clamped inputs. The run was unresolved after 128 updates. Continuation toward 256 found the cycle at 155, so the 512 and 1,024 horizons were unnecessary for this initial state. The earlier 60-update run stopped partway through the first lap of the cycle.

Each synchronous transition evaluated all **853 dynamic rules** with Qiskit Aer cuStateVec on the RTX 4060 Laptop GPU. Classical code assembled the successor, detected repeated full states and checked the outputs after they were obtained from the GPU. There was zero classical regulatory-rule fallback, no transition table and no rule-output cache. This establishes verified attractor discovery using GPU-simulated local quantum circuits. It does not establish whole-network coherent evolution, basin coverage or a biological interpretation of this attractor. The all-zero input context and exact CaSQ export differ from the published study's input calibration and 1,104-node simulation. [Primary biological study](https://pmc.ncbi.nlm.nih.gov/articles/PMC11668869/) · [Source-verification record](results/ra-source-verification.json)

The original model metadata links each of the 1,076 Boolean species to one distinct CellDesigner map component. The count includes 705 protein-labelled contextual species, 280 complexes, 66 RNA species, 15 phenotypes, eight simple molecules and two gene-class species. There are 384 distinct `proteinReference` values, 56 distinct `rnaReference` values and two distinct `geneReference` values across mapped entries. The reference classes cannot be added to produce a unique gene-locus count. Different modifications, compartments and cell types can share the same protein reference. The study's abstract model count and the Boolean export count refer to different artifacts. [Component crosswalk](results/ra-components.json) · [Pinned model provenance](provenance.json)

## Direct execution results

| Biological model | Source components / Boolean variables | Dynamic / fixed bits | GPU circuits | Max wires | Compiled gates / depth | Peak device VRAM (MiB) | Time / updates per second | Verified outcome |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Multicellular RA | 1,076 / 1,076 | 853 / 223 | 123,845 | 25 | 2,560 / 69 | 2,644 | 341.81 s / 0.45 | 25 transient, period 130 |
| RA fibroblast | 371 / 371 | 286 / 85 | 6,006 | 23 | 926 / 69 | 2,182 | 17.01 s / 1.29 | 21 transient, period 1 |
| Skin2D, previous checkpoint | 198 source, 190 encoded / 760 | 695 / 65 | 9,386 | 19 | 25,963 / 527 | 1,575 | 41.99 s / 0.45 | 18 transient, period 1 |
| Metabolism tutorial, planning only | Multilevel source / 355 Boolean bits | 313 / 42 | 0 | — | — | — | — | Four rules failed compiler admission |

Each executed row has one verified attractor for one initial state and no unresolved trajectory. The gates and maximum depth describe one collection of reusable circuit bodies. They exclude state preparation and final probability extraction. The multicellular RA collection has 418 explicit CX, 248 CCX and 350 MCX; the fibroblast collection has 163 CX and 120 MCX. These are logical Aer instructions. Peak VRAM is the sampled device-wide value, including the desktop, driver and CUDA context. The simulator working limit remained 4,096 MiB. Wall time for the multicellular run is summed across the four chunks; model loading, process startup and checkpoints between chunks are separate. The width-26 cap did not admit the metabolism export's PPP and TCA threshold rules. No attractor or transition claim is made for that multilevel export. [Skin2D evidence](../local-gpu-scaling/results/epidermis-2d.json) · [New raw data](results)

The fibroblast source model has 371 distinct linked map components, including one gene-class species, and 225 distinct protein references and 30 distinct RNA references. These are source identifiers for different entity classes. The source tables therefore support comparisons of contextual biological components and Boolean variables, with a distinct-gene count unavailable. [Fibroblast crosswalk](results/fibro-components.json)

## Exact resumption and independent checks

The history stores all ordered bit-packed states, including the repeated final state. The checkpoint fixes the original source SHA-256, the relabelled executable SHA-256, exact bit order, initial distribution, random seed and fixed inputs. At each restart, the runner validates those fields, regenerates the initial draw and replays every saved transition with the original expression evaluator. It reconstructs the full recurrence index from the saved history. Each new update is committed to the history only after GPU metadata and independent output comparison pass. The checkpoint is atomically replaced after the chunk. A forced interruption can lose work from the in-progress chunk; the last completed checkpoint remains usable.

| Chunk | State indices | Target horizon | GPU circuits | Wall time | Outcome |
|---|---|---:|---:|---:|---|
| 1 | 0–48 | 128 | 38,352 | 110.01 s | Unresolved at boundary |
| 2 | 48–96 | 128 | 38,352 | 104.19 s | Unresolved at boundary |
| 3 | 96–128 | 128 | 25,568 | 69.79 s | Unresolved at target |
| 4 | 128–155 | 256 | 21,573 | 57.82 s | First recurrence |

An independent SBML-qual verifier consumes the pinned source MathML directly, without the BNET expression parser or Qiskit. It matched every one of the **132,215 dynamic output bits** across 155 updates and checked all fixed inputs. The unique-history check gives the cycle's minimal period. The canonical orbit SHA-256 is `32cf98bbac7e3b823fab020136a391f4dbba66d802b5f4107f6ed6f6a47b9fe7`. The saved GPU trajectory includes the full orbit and all transient states. [Trajectory and metadata](results/ra1076-trajectory.json) · [MathML verification](results/ra-source-verification.json)

## Direct-path profiling

Simulator jobs took 328.75 s of the 341.81 s in the four chunk timers. Total compile time was 0.65 s; plan construction was 1.90 s. In the three instrumented chunks the host prepared circuits in 4.44 s and decoded and assigned outputs in 1.53 s. Classical per-update verification took 0.67 s across the four chunks. Aer experiment timing is available by active width. For the eight-update batch-64 profile the 25-wire runs contributed 1.61 s of circuit-reported time, and 6,384 smaller circuits still ran. The wide circuit reports a 512 MiB raw statevector. The job timings combine Aer host work, buffer allocation, kernel execution and result transfer. No kernel-level or device-allocation trace was collected, so those portions cannot be separated reliably. Compiler changes alone cannot eliminate the volume of narrow circuits.

With the same eight-state-transition prefix, batch 64 used 104 submissions and 18.50 s. Batch 128 used 56 submissions and 17.61 s. Both executed 6,392 circuits, returned the same verified trajectory prefix and had sampled device-wide peaks of 2,382 MiB. The two GPU job clocks were 16.31 s and 16.28 s. Batch sizing clearly reduced submission count in this case; the elapsed timing has no across-run variance estimate. GPU memory limits and serial simulation were retained. [Batch 64](results/ra-batch-64.json) · [Batch 128](results/ra-batch-128.json)

The one 24-input inflammation phenotype disjunction is a case where adaptive circuit partitioning helps. Three reversible 8-input OR circuits produce three measured bits, which the host forwards to a reversible 3-input OR on the GPU. The host only routes bits between stages. All 12 trajectory cases and 26 basis controls matched the original rule, including the all-zero and each one-hot input. The split used 152 circuits instead of 38, reduced maximum width from 25 to 9, and took 0.37 s instead of 7.57 s in this isolated comparison. Aer reported at most a 1 MiB rounded statevector estimate for the split. Compiled gates were reused within each experiment. The split remains a benchmark prototype, and no end-to-end trajectory speedup or pinned GPU buffer reuse was measured. Intermediate measurement also limits this rule split to direct basis-state updates. [Wide rule profile](results/wide-or.json)

## Boundary-conditioned coherent modules

For the published-source multicellular RA export, the probe selects connected regulatory scopes and fixes their external boundary bits at an observed trajectory state. It applies one or two synchronous ticks to the in-scope dependency cone, marks the resulting output phase and uncomputes the intermediate register. Cross-block influence is checked with exhaustive Boolean values for the in-scope labels. Both exact GPU cuTensorNet and uncapped exact GPU MPS checked the entire complex state and an explicit Hadamard interference circuit against an independently evaluated reference. The larger probes involve cross-partition phase entanglement. All probes measure local, boundary-conditioned dynamics. They do not carry coherence through the rest of the 1,076-variable model.

| Scope | Ticks | Essential phase inputs | Wires | Decomposed CX | Reference cross-partition Schmidt rank | Exact GPU backends |
|---|---:|---:|---:|---:|---:|---|
| 2 components, state 0 | 1 | 1 | 3 | 2 | 1 | TN and MPS |
| 4 components, state 0 | 2 | 2 | 6 | 14 | 2 | TN and MPS |
| 6 components, state 0 | 2 | 2 | 8 | 14 | 2 | TN and MPS |
| 6 components, state 25 | 2 | 4 | 9 | 36 | 2 | TN and MPS |

The two-wire input scope demonstrates cross-boundary influence, with phase separable across the tested split. The 4- and 6-component baseline scopes demonstrate coherent phase coupling with two essential phase inputs each. The stricter 6-component probe found four essential phase inputs in a 9-wire circuit. Its maximum phase-aligned amplitude error was `2.14e-15` and its maximum scratch leakage was `3.11e-29`. The corresponding stricter four-component search found no circuit meeting its dependency and resource guards. Larger declared scope alone is not evidence of a larger active phase cone. Reserved GPU pool bytes, numerical errors, reference ranks and MPS stored bond extents are recorded per run. [Coherence records](results)

## Model search and scope

The pinned Biodivine snapshot and curated Boolean GRN compendium were reused. The comparative catalog audit found no 500–700-bit entry in the pinned 285-model snapshot. Genome-wide papers report larger inferred Boolean systems, but an explicit, readily executable, source-verified 500–1,000-distinct-gene candidate was not validated in this bounded search. The 1,076-component RA result is the largest verified contextual component count and Boolean variable count in this pilot. A 1,000-distinct-gene biological result remains open. [Biodivine model catalog](https://bbm.sybila.fi.muni.cz/models) · [Curated GRN meta-analysis](https://pmc.ncbi.nlm.nih.gov/articles/PMC10786419/) · [Search and licensing ledger](provenance.json)

All 356 regression tests passed, including two new tests for cross-chunk recurrence and rejection of mismatched or tampered checkpoint histories. Reopening the finished checkpoint with limits of 512 and 1,024 independently validated the saved history, stopped at update 155, and left the checkpoint unchanged.

[Reproduction commands](REPRODUCTION.md) · [Prior scaling checkpoint](../local-gpu-scaling/README.md)
