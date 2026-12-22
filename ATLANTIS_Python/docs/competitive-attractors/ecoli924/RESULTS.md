# Flagship E. coli attractor benchmark

## Model and scope

The model contains **924 distinct RefSeq protein-coding targets**, **935 regulatory equations** and **152 fixed inputs**, for **1,087 Boolean variables**. Of the coding targets, 572 come from the inherited iMC1010 rule layer and 352 from the authors' inferred extension. Under the pinned aerobic-glucose inputs, 567 coding targets have nonconstant one-update Boolean functions. The source computes conditional gene activity. The synchronous update map here defines a settling benchmark for that same set of equations. Update counts are in model steps. [Model and identity audit](../../expanded-gene-gpu/README.md) · [Source study, §2.2](https://doi.org/10.1371/journal.pcbi.1014469) · [Reproduction and exact input fingerprints](REPRODUCE.md)

## Independent completeness certificate

**Exactly one period-one attractor exists under the 152 fixed inputs.** The witness has 389 active rule outputs. The standalone verifier parses the pinned BNET with the standard library, checks all 935 original equations and verifies that each dynamic dependency precedes its target in the certificate's order. It accepted the archived witness and rejected a copy with one flipped output. Every Boolean initial assignment to the dynamic variables reaches this witness within four updates. The bound is tight because trajectories in the matched cohorts first reached the witness at update four. This also excludes every nontrivial synchronous cycle. The conclusions apply to the specified clamped map. [Certificate](raw/certificate.json) · [Independent verifier](../../../tools/verify_ecoli924_certificate.py)

To see why the certificate proves convergence, assign constant inputs level zero and each target level one plus the maximum level of its dynamic parents, with an empty parent set contributing zero. For every target at level $d$, synchronous iteration sets its fixed value by tick $d$ because all parent values are already fixed at tick $d-1$. Induction over the levels gives the global bound. For uniqueness, evaluate any proposed fixed point in the same topological order. Every coordinate must equal the certified value.

| Same-host method | Fresh runs | Median complete method time | Result |
|---|---:|---:|---|
| Independent topological verifier | 3 | 20.3 ms | One witness verified, completeness proved |
| Feedback-reduced enumeration | 3 | 31.0 ms | One witness, zero feedback bits |
| Clingo 5.8.0 using the synchronous ASP adapter | 3 | 67.2 ms | One witness, enumeration complete |
| Feedback-reduced Z3 | 3 | 86.6 ms | One witness, solver exhausted |
| Full-state Z3 4.16 | 3 | 115.5 ms | One witness, solver exhausted |
| AEON.py 1.3 BDD with dependency repair | 1 | 8.354 s | One witness, enumeration complete |

All exact solvers returned the same bit vector. The exact-solver timings include method construction and verification where applicable. The first verified Clingo witness took 56.3 ms median. The certificate verifier checks a supplied witness. Feedback enumeration constructs its witness from the model. [Per-run timings, construction and witness hashes](summary.json)

## Matched trajectory execution

BoolNet 2.1.9, ATLANTIS NumPy vector evaluation, CPU transition tables, native CUDA Boolean evaluation, CubeWalkers and direct Qiskit Aer GPU all agreed on every original four-start coordinate after every update. The original four starts are the prefix of the larger cohorts, reconstructed from the discovery child of seed 2501. Every larger admitted run matched the independently replayed synchronous trajectory. Values below measure one five-update pass including the initial state and host-accessible output frames. Cold adds method preparation. Warm repeats identical starts with the prepared evaluator or circuits and fresh execution. Process startup and independent replay are recorded separately. The original four have two fresh runs per unpacked method. Packed direct, native CUDA and vector CPU have three fresh runs at 4,096. The remaining scaling points are single cold/warm pairs. [Frozen four starts](raw/original-four-starts.csv) · [All cold, warm and memory measurements](trajectory-summary.csv) · [Scaling figure](trajectory-scaling.pdf)

| Same-host method | Four starts cold | Four starts warm | 4,096 starts cold | 4,096 starts warm | Warm updates/s at 4,096 |
|---|---:|---:|---:|---:|---:|
| Vectorized CPU | 0.0168 s | 0.0159 s | 0.141 s | 0.124 s | 164,717 |
| CPU transition tables | 0.463 s | 0.0283 s | 0.493 s | 0.186 s | 110,128 |
| Native CUDA Boolean | 0.920 s | 0.00083 s | 1.064 s | 0.0364 s | 563,144 |
| CubeWalkers | 3.066 s | 0.00104 s | 2.380 s | 0.131 s | 156,234 |
| BoolNet | 0.442 s | 0.134 s | — | — | — |
| Strict direct GPU, unpacked | 16.193 s | 15.980 s | — | — | — |
| Strict direct GPU, packed | 5.001 s | 4.019 s | 9.840 s | 9.590 s | 2,136 |

BoolNet was measured through 1,024 starts, taking 35.469 s cold and 36.378 s warm at that size. The table reports host-accessible trajectory throughput, so native CUDA includes the measured state transfers. At 4,096 starts, median peak single-process RSS was 345 MiB for vector CPU, 675 MiB for native CUDA, 682 MiB for CubeWalkers and 782 MiB for packed direct. Maximum sampled device-wide usage across these GPU workers was 1,828, 1,825 and 2,023 MiB, respectively for CUDA, CubeWalkers and packed direct. Those readings include the desktop and other GPU activity. All GPU runs were sequential with a 4 GiB working cap. Native CUDA led warm throughput. Vector CPU led cold runtime. At 4,096 starts, the fastest warm classical method was about 264 times faster than the quantum-circuit simulator. [Run-level times and resource counters](summary.json)

| Starts | Packed GPU cold / warm | GPU circuits per pass | Resolved starts and attractors |
|---:|---:|---:|---|
| 4 | 5.001 / 4.019 s | 1,018 | 4 of 4, one |
| 16 | 5.837 / 5.168 s | 1,292 | 16 of 16, one |
| 64 | 6.699 / 5.710 s | 1,493 | 64 of 64, one |
| 256 | 6.940 / 6.188 s | 1,578 | 256 of 256, one |
| 1,024 | 7.303 / 7.055 s | 1,580 | 1,024 of 1,024, one |
| 4,096 | 9.840 / 9.590 s | 1,580 | 4,096 of 4,096, one |

The 4,096-start cohort contains four transients of length two, 1,049 of length three and 3,043 of length four. The certificate establishes exact unit basin coverage for this map. The matched cohorts test the implementations. The strict arms executed reversible circuits on the RTX 4060 for all 935 rule outputs, with classical scheduling and synchronous state assembly, zero regulatory-rule fallback and no transition tables or cross-update cached outputs. Aer reported GPU statevector execution with cuStateVec, and the largest submitted packed circuit used 12 qubits. [GPU metadata and binary trajectory hash](raw/scale-4096-direct.json)

## Why the local width fell from 15 qubits to seven

The early author-layer lookups retained known conditions and upstream rule results on basis-state control wires. Replaying that schedule reproduced 259 packed circuit submissions and a largest 15-qubit circuit. In a matched synchronous update on the same four states, keeping the 152 declared controls produced a widest template of 14 input wires plus one output target, at `b4069`. Substituting known bits into the algebraic normal form drops monomials containing a zero factor, deletes factors equal to one and cancels duplicate monomials over GF(2). The largest remaining template has six input wires and one output at `b2903`. This algebraic simplification accounts for the measured 15-to-7 change. The resource planner's conservative estimate is eight for the folded ANF case because it adds one to the ANF module width. The compiled and submitted unpacked circuits measured seven. [Matched ablations](width-ablation.pdf) · [Static compiler plans and rejected alternatives](raw/compiler-plans.json)

| Same first synchronous update | Maximum template qubits | Maximum submitted qubits | GPU circuit submissions |
|---|---:|---:|---:|
| Adaptive, retain controls, unpacked | 15 | 15 | 1,749 |
| Adaptive, fold controls, unpacked | 7 | 7 | 1,589 |
| Adaptive, retain controls, pack to 12 | 15 | 15 | 583 |
| Adaptive, fold controls, pack to 12 | 7 | 12 | 380 |
| ANF, fold controls, unpacked | 7 | 7 | 1,589 |
| ANF, fold controls, pack to 12 | 7 | 12 | 380 |

With retained controls the adaptive compiler selected 18 decision-rule alternatives. Plain ANF exceeded its symbolic term budget at `b4069`, so both strict retained-control ANF arms were rejected. The unpacked adaptive maximum native gate depth fell from 62 to 25 with folding. Packing changes circuit submissions by combining independent instances and admits a wider standalone template when necessary. In the distinct topological-layer ablation, folding both fixed controls and values already determined by earlier layers yielded one-qubit templates because **all** current-layer inputs were known during compilation. That ablation is a boundary case of the layer scheduler. [Retained layer replay](raw/layers-keep12.json) · [Folded layer replay](raw/layers-fold12.json)

## Why the circuit workload saturates

The conditioned syntactic graph contains 1,194 dynamic edges. Boolean support tests reduce it to 876 essential edges, 935 singleton strongly connected components and no self-loops. The exact minimum feedback vertex set is empty. The longest effective path is three edges. The essential fan-in histogram for 0 through 6 inputs is 361, 383, 122, 40, 19, 7 and 3 rules. All 574 nonconstant rules have a canalizing literal, meaning one value of a regulatory input fixes the output irrespective of the other inputs. [Graph, per-rule witnesses and cone data](raw/structure.json)

| Synchronous horizon | Initial variables affecting any output | Nonconstant outputs | Largest per-output cone |
|---:|---:|---:|---:|
| 1 | 97 | 574 | 6 |
| 2 | 18 | 153 | 6 |
| 3 | 2 | 46 | 1 |
| 4 | 0 | 0 | 0 |

Let $X$ be a batch of $B$ starts, $F$ the conditioned update, $I_m$ the input support of local module $m$, and $\Pi_{I_m}$ the projection onto that support. With deduplication within each update and before packing, the number of local circuit instances is

$$
C(X)=\sum_{t=0}^{4}\sum_m \left|\Pi_{I_m} F^t(X)\right|
\le \sum_{t=0}^{4}\sum_m \min\!\left(B,\left|\operatorname{im}(\Pi_{I_m} F^t)\right|\right).
$$

This follows because each distinct local basis pattern is executed once per update. Images of the small temporal cones were enumerated for analysis only. The per-update ceilings were 2,655, 1,155, 991, 935 and 935, for **6,671 instances per five-update pass**. Both the 1,024- and 4,096-start cohorts reached exactly 6,671 per pass, packed into 1,580 submissions. Host indexing, data movement and assembly still grow with the number of starts. [Pattern ceiling records](raw/structure.json) · [Measured instance counts](raw/scale-1024-direct.json)

## Joint coherent simulation and search feasibility

For the exact terminal map, the benchmark composed the original Boolean functions symbolically and retained every nonconstant output. It executed the reversible writer $\lvert x\rangle\lvert y\rangle\mapsto\lvert x\rangle\lvert y\oplus F_{\mathrm{active}}^t(x)\rangle$ on a phase-bearing superposition using the RTX 4060 exact sparse statevector backend. The input register is preserved. Outputs proved constant are independent factors and were checked with separate replay of the original equations. All occupied basis labels, phases and magnitudes were verified against the reference. This is joint coherent simulation of the specified input and projection. The trajectories above use a separate basis-state method with host assembly. [Joint simulator records](summary.json) · [Joint experiment](../../../tools/benchmark_ecoli924_joint.py)

| Horizon | Active initial wires / varying outputs | Checkpointed wires / native gates | Composed wires / native gates | Complex amplitudes verified |
|---:|---:|---:|---:|---:|
| 2 | 18 / 153 | 194 / 350 | 171 / 350 | 262,144 |
| 3 | 2 / 46 | 63 / 126 | 48 / 78 | 4 |

At horizon two, maximum error was $1.08\times 10^{-18}$, with an estimated sparse working set of 40.0 MiB for the composed writer versus 48.0 MiB for the previous checkpoint construction. The warm gate pass was about 1.75 ms for the composed writer and 2.12 ms for the checkpointed writer in one matched run. These timings are gate-pass observations and omit startup, readback, symbolic synthesis and verification, which are recorded separately. At horizon three the maximum error was $3.07\times 10^{-17}$. A selected output also passed GPU interference and uncomputation checks at horizons one, two and four. The full first-update projection was rejected before execution. Its 97 independently superposed input bits would already create $2^{97}$ occupied strings in this sparse representation. Other representations could behave differently. At horizon four the terminal projection is constant by certificate. [Horizon-two record](raw/joint-2-composed.json) · [Previous checkpoint writer](raw/joint-2-checkpoint.json) · [First-update rejection](raw/joint-1.json)

The feedback-reduced periodic consistency predicate has zero search bits under this clamp context. Its domain is a singleton and the exhaustive certificate already gives the only attractor. Amplitude amplification cannot reduce this search cost. The resource improvement demonstrated here concerns reversible simulation of transient outputs, especially where algebraic composition removes intermediate registers before gate emission. The observation is consistent with established Boolean simplification and reversible pebbling. It provides a model-specific resource result and a falsifiable workload bound. It establishes neither general algorithmic novelty nor practical or physical quantum advantage. [Reversible circuit synthesis and pebbling](https://arxiv.org/abs/1510.00377) · [Existing theorem-level prior-art audit](../../THEOREM_LEVEL_PRIOR_ART.md)

## Published comparison and next checkpoint

Samal and Jain studied an earlier model with 583 regulatory genes and 96 environmental inputs. In their acyclic system 1A, they already derived a unique fixed point, a full basin and a four-step convergence bound from the hierarchy. Their other formulations and conditions also produced short cycles. The present certificate independently establishes the same structural conclusion for the expanded rule set under one recorded boundary. Thus the four-step result is precedent for the approach and cannot support a novelty claim. Barrett et al. compared model predictions for 629 regulated genes with expression data across oxygen conditions using a regulatory matrix. Their analysis addresses a different validation task. [Samal and Jain, 2008, “Architecture of the E. coli TRN”](https://link.springer.com/article/10.1186/1752-0509-2-21) · [Barrett et al., 2009](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1000403)

Park et al. analyzed 72 experimentally supported discrete models with the tool that became CubeWalkers. The timings above use the same host, update semantics, starts and output requirements for CubeWalkers and ATLANTIS. The earlier same-host panel includes recurrent biological controls on which a single exact witness can be a small fraction of the witness set. The size and recurrence differences explain why comparing the absolute timings or attractor counts across papers or workloads would be misleading. [Park et al., 2023](https://doi.org/10.1103/PRXLife.1.023009) · [Same-host biological panel](../RESULTS.md)

Use this model as a reproducible biological control for strict execution, convergence certificates and coherent transient compression. The next discriminating test for a broader contribution is a held-out set of recurrent networks with finite nonempty feedback sets. Compare exact projected support, total circuit cost and matched classical symbolic methods, including cases where composition expands rather than shrinks the oracle. The reported timings come from one machine, with modest replication at the endpoints. No software change to the desktop or production compiler was needed. [Reproduction](REPRODUCE.md)
