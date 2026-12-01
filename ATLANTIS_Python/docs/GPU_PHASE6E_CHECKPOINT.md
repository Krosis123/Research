# Phase 6E | Final large-scale biological validation

Base 71f1f26. Measured validation and regression updates 3ab61ed. The final biological experiments independently replay the two saved BBM 242 period-four witnesses, compile their exact-period search predicate from regulatory rules, and compare fresh basin audits. Case Study 3 is a negative dense-scaling benchmark. The 400-500-variable objective closes as unmet in this research cycle. No new GPU execution was attempted. [Phase 6D claims and benchmarks](GPU_PHASE6D_CHECKPOINT.md) | [Phase 6E raw results](GPU_FINAL_BIOLOGY_RESULTS.jsonl)

## BBM 242 period-four verification and feasibility

The pinned catalog digest, synchronous rules and 85 external inputs held at zero match Phases 5C and 6B-6D. BBM 242 has 371 total variables and 286 regulated targets. This experiment reads all original rules, including the high-fan-in CPU fallback rules from the hybrid benchmark. The two SAT encodings and three seeds had returned the same two exact period-four cycles. Phase 6E separately verified four distinct states per cycle, compared all 371 bits at each original-rule transition, and replayed the four-step return. The 35.4 ms verification includes loading the saved witness rows. [Biological provenance](GPU_PHASE5C_CHECKPOINT.md) | [SAT raw rows](GPU_COMPETITIVE_SAT_RESULTS.jsonl)

The period-four oracle compiler ran before reading those witnesses. It substituted the six feedback functions through the periodic DAG, proved consistency through zero residuals, and excluded the proper-divisor case by comparing frames 0 and 2, and 1 and 3. The residual polynomials have 232 terms, maximum degree six, maximum individual support seven and 29,148 symbolic multiplication products. Substitution took 8.82 ms. This pilot raised the existing period-four trace guard to 24 bits for symbolic compilation. The phase construction remains the same and stores no materialized full model register. [Feedback implementation](../atlantis/quantum/ross/feedback_oracle.py)

| Compiled phase oracle | Trace / scratch / flags / total wires | CX / total gates / depth | Memory lower bound / 3x working estimate |
|---|---|---|---|
| Existing block scheduler | 24 / 4 / 9 / **37** | 12,644 / 31,871 / 26,681 | **2 TiB / 6 TiB** |
| Optional shared scheduling | 24 / 4 / 9 / **37** | 12,644 / 31,871 / 26,681 | **2 TiB / 6 TiB** |

The optional shared pass made no gate or width improvement. The cold direct compile took 5.92 s, with 31.5 MiB traced Python peak, including initialization. The second profile took 0.194 s, with 0.41 MiB traced peak. Order and initialization make those times unsuitable as an optimization comparison. Counts are for the phase oracle compiled to u,cx without assuming all inputs are initially zero. They exclude diffusion and controller costs. Ancillas comprise four reused scratch wires, six residual flags and three lag-two flags.

Dense execution exceeds 4 GiB before GPU launch. As a post hoc scale diagnostic, the two verified cycles have eight distinct trace rotations out of 2^24. Ideal known-count Grover would need about 1,137 iterations near its first maximum. At the recorded cost that is roughly 14.4 million oracle CX before diffusion, compilation and verification. No witness or marked count configured a circuit. The counts do not predict native-gate GPU timing.

The compiled oracle has 7,562 CX operations crossing its busiest linear cut. That metric supplies no rigorous bound on contraction workspace or MPS rank. Exact GPU contraction had previously handled selected low-output marginals on wider circuits. Those measurements do not admit this repeated-diffusion workload under the 4 GiB budget. Uncapped GPU MPS through the pinned wrapper requires support beyond its validated width gate, and a bond cap offers no exactness guarantee on this predicate. Adaptive truncation also lacks a certified finite-precision error budget for this rare label mass. With no validated bounded contraction or MPS profile for this circuit, GPU execution remained unattempted. This establishes a dense bottleneck and leaves tensor feasibility open. [Tensor and MPS scope](GPU_RESEARCH_CHECKPOINT.md) | [Adaptive error limitations](GPU_PHASE4D_CHECKPOINT.md)

## BBM 242 discovery versus independent coverage

A fresh CPU discovery cohort used 4,096 starts, seed 61241, horizon 128 and uniform starts on the 286 dynamic variables. It resolved every path and found nine cycles of exact periods 1, 4 and 12. The audit used 6,000 fresh starts under the same law at seed 61242. All five arms shared those audit starts for a paired comparison. Discovery is independent of the audit seed. Each arm spends 0.01 of the error budget, giving simultaneous 95% confidence by the union bound. Unknown and unresolved paths count as failures. Unresolved count was zero in every audit. The recorded time includes independent reverification before freezing each set. Prior GPU and SAT discovery costs are from their saved experiments. The latest CPU discovery is measured in this phase.

| Discovery set | Verified cycles | Unknown draws / 6,000 | Coverage lower bound | Discovery / audit / sum (s) |
|---|---:|---:|---:|---|
| Quantum fixed point | 1 | 4,315 | 26.740% | 2.679 / 4.386 / 7.066 |
| Quantum fixed points and period two | 1 | 4,315 | 26.740% | 5.995 / 4.616 / 10.611 |
| SAT through period four | 3 | 4,148 | 29.484% | 0.433 / 4.399 / 4.832 |
| Fresh CPU trajectories | 9 | 0 | **99.9233%** | 3.059 / 4.655 / 7.714 |
| Combined | 9 | 0 | **99.9233%** | 9.486 / 4.778 / 14.265 |

SAT adds the two verified period-four cycles and recognizes 167 additional audit starts. The paired observed difference is 2.783 percentage points. The simultaneous lower bounds differ by 2.744 points. These are descriptive differences, with no separate confidence interval on the difference. Only the trajectory and combined arms passed 99.9%. The same nine verified cycles were already in the fresh trajectory arm, so the quantum contribution added no cycles or coverage to that set. The upper undiscovered mass bound is 0.07672% for the two successful arms. This is conditional basin-mass coverage with the stated initial law. It does not cover unrestricted inputs or certify that every attractor was found. [Coverage API](../atlantis/coverage.py) | [Prior CPU and quantum costs](GPU_PHASE6D_CHECKPOINT.md)

## Case Study 3 | Negative dense-scaling benchmark

The archived 201-variable input uses 184 supplied regulatory rules and 17 explicit identity assumptions. The same identities were held at zero as in prior basin experiments. The audit reproduced the Phase 5D discovery seeds 17, 31, 53 and 71 and all 106 unresolved-at-64 outcomes. At H=256 it resolved every one of them. Their exact periods were 30 for one start, 42 for 64 starts, 60 for 17 starts and 84 for 24 starts. The latest recurrence among the 384 original starts was at tick 114. This replay was required to distinguish long recurrence from missing or changed model semantics.

A separate discovery cohort used 2,048 starts, seed 61301 and H=256. It observed 82 distinct cycles with periods 10, 14, 15, 20, 28, 30, 42, 60 and 84. All paths resolved. Time to first cycle entry had median 20, 95th percentile about 30 and maximum 42 ticks. First repeat could take 115 ticks because it includes an entire orbit. Hence a path can reach a cycle well before the experiment can establish its period. Observations are compatible with SAT's proof of no periods one through four under this context. They leave periods beyond the observed set open.

The fresh held-zero audit used 4,000 starts at seed 61302 with H=256 and delta .05. It found 32 unknown outcomes and no unresolved paths. The 95% lower coverage bound was **98.9269%**. Discovery and audit took 6.141 and 16.722 s respectively, including 0.522 s for audit reverification. The longer horizon fixed censoring in the sampled cohorts. Unknown cycles still prevented a 99% result.

The conditioned graph has a largest SCC of 151 with a verified 69-vertex feedback cut. The certified lower bound of 61 includes 49 witnessed singleton self-loops and 12 additional disjoint cycles. Breaking a large SCC alone is insufficient because these disjoint cycles require distinct removed vertices. Dense feedback simulation had no feasible register even before adding workspace at p=1. This phase performed only classical trajectories and used the existing SAT evidence. [Structural details](GPU_PHASE6B1_CHECKPOINT.md) | [Earlier horizon comparison](GPU_PHASE6C_CHECKPOINT.md)

## Final model search and verified scale

The bounded December 2 review checked the Biodivine catalog, GINsim index and Cell Collective published interface. A fresh filter of the 285-row pinned Biodivine summary at revision 314b2fed94689c38d3aaaf8101ed622b3501c7f7 kept total variable counts from 395 through 520, including declared inputs. The sole result was BBM 261 with 342 listed variables and 58 inputs. Its primary publication specifies a multivalued source model. A faithful Boolean recoding with an independently validated synchronous reference was unavailable for this pilot. The larger BBM 243 RA derivative lies above the requested range. Other reviewed catalogs did not supply a qualified candidate with public complete rules and documented Boolean update and input semantics. This is a bounded catalog finding. The **400-500-variable objective is closed as unmet for this cycle**. No synthetic inflation or curation assumptions were added. [Pinned Biodivine summary](https://github.com/sybila/biodivine-boolean-models/blob/314b2fed94689c38d3aaaf8101ed622b3501c7f7/models/summary.csv) | [GINsim](https://ginsim.github.io/models/) | [Cell Collective](https://research.cellcollective.org/?x-route=dashboard) | [Multivalued primary source](https://doi.org/10.1038/s41746-022-00561-5)

| Evidence category | Largest or strongest verified result | Boundary |
|---|---|---|
| Hybrid GPU transition evaluation | **371 biological-model variables**, 512 tested transitions, 282 regulatory targets evaluated across 243 GPU circuits, maximum 16 wires | CPU held 85 external inputs, evaluated four high-fan-in expressions and assembled synchronous states. |
| Coherent fixed-point discovery | **12-wire** reduced GPU oracle and independently verified 371-variable fixed point | All 85 external inputs held zero. Classical reconstruction recovers the 371-bit state. |
| Coherent cyclic discovery | **19-wire** reduced GPU search recovered both 15-gene yeast period-two cycles with verified rotation suppression | BBM 242's 21-wire p=2 experiment verified an empty target endpoint. BBM 242's 37-wire p=4 and yeast's 26-wire p=3 are compile-only. |
| Classical biological reconstruction | SAT through period four on both larger models and exact replay of two BBM 242 p=4 cycles. CPU sampling observed periods up to 84 in Case Study 3. | SAT exhaustion covers the queried exact periods and fixed contexts. Sampled longer cycles do not imply exhaustive enumeration. |
| Statistical basin coverage | **99.9233%** lower bound for BBM 242 at simultaneous 95% confidence, with the classical trajectory and combined discovery arms | Specific initial law and context. Absolute attractor completeness remains open. |
| Dense and tensor simulation scale | 26-wire dense and 32-wire tensor/MPS synthetic chains. A 45-wire selected exact yeast marginal and a 23-wire coherent yeast proposal check also executed. | Distinct workloads and observables. The 23-wire yeast check did not discover a fixed point. |
| Practical and physical advantage | Classical methods ran faster in the matched Phase 6D workloads. The independent Phase 6E trajectory arm reached the same coverage as the combined arm at lower recorded cost. | There is no measured practical quantum win in these cases. Physical quantum advantage remains unsupported. |

### Where reduced width helps and where it fails

The search register scales as kp. Compute workspace depends on the compiled predicate and flags. With small k and shallow or simplifying reconstruction, feedback reduction enabled fixed-point search on the 371-variable model and p=2 search on yeast. For yeast p=2, reducing the full compact width from 27 to 19 wires raised compiled CX from 53,486 to 64,264. Feasible width can buy simulator access while gate work increases. Case Study 3 shows failure at large k even for p=1. BBM 242 shows failure from p increasing memory demand even though predicate complexity remains modest. Yeast p=3 and controlled nonlinear tests illustrate gate growth at bounded width. They do not isolate a universal fan-in effect or establish a timing law. [Structural controls](GPU_COMPETITIVE_SCALING_RESULTS.jsonl) | [Prior ablation and competing baselines](GPU_PHASE6D_CHECKPOINT.md)

## Reproducibility audit

Validated JSONL integrity, named model provenance, round and trial counts, final audit count balance, equality of successful discovery sets, p=4 compile admission, and all 106 replay recoveries. Hash prefixes below use SHA-256 after canonical LF line endings. They identify the audited files without embedding copies.

| Artifact | Rows | SHA-256 prefix | Primary entry point |
|---|---:|---|---|
| [Hybrid larger-model runs](GPU_EXTERNAL_GRN_RESULTS.jsonl) | 2 | eb8a358c1c6f7cf8 | tools/benchmark_external_grn.py |
| [Feedback structure](GPU_FEEDBACK_STRUCTURE_RESULTS.jsonl) | 9 | e780bb402ea66f4d | tools/audit_feedback.py |
| [Fixed-point GPU runs](GPU_FEEDBACK_ORACLE_RESULTS.jsonl) | 4 | 26713e4594ae824a | tools/benchmark_feedback_oracle.py |
| [Periodic GPU runs](GPU_PERIODIC_FEEDBACK_RESULTS.jsonl) | 7 | 1755d79cbd185ace | tools/benchmark_periodic_feedback.py |
| [Independent audit](GPU_BASIN_COVERAGE_RESULTS.jsonl) | 7 | fdf7fa11b1c6adbe | tools/benchmark_coverage.py |
| [Competitive SAT](GPU_COMPETITIVE_SAT_RESULTS.jsonl) | 5 | 0a43f6f0c8493c6c | tools/benchmark_competitive.py sat |
| [Competitive coverage](GPU_COMPETITIVE_COVERAGE_RESULTS.jsonl) | 2 | b58f020621720036 | tools/benchmark_competitive.py coverage |
| [Final biological results](GPU_FINAL_BIOLOGY_RESULTS.jsonl) | 2 | 5eb35f12cce88f9a | tools/benchmark_final_biology.py |

The final CPU host was Windows 11 on an Intel i7-13650HX. The verified Windows environment was Python 3.12.10, Qiskit 2.6.2, NumPy 2.5.4, SciPy 1.18.1 and Z3 5.4.1. The GPU host inventory reports an RTX 4060 Laptop, 8,188 MiB VRAM and driver 616.56. The existing WSL Aer environment checked as Python 3.14.4, Qiskit 2.6.2 and Aer 0.18.2. The tensor environment checked as CuPy 14.2.0 and cuQuantum 26.11.0. These are current environment checks. Historical timing conditions remain in the originating checkpoints and lock files. The audit did not repeat prior GPU runs. [Aer environment lock](../requirements-gpu-phase2a.txt) | [Tensor environment lock](../requirements-gpu-tensornet.txt)

From ATLANTIS_Python, set PYTHONPATH=. and OPENBLAS_NUM_THREADS=1 in the existing Windows environment. Run python tools/benchmark_final_biology.py bbm242 and python tools/benchmark_final_biology.py case3 as separate bounded commands. The first includes CPU-only compilation. Both reproduce their sample seeds, held-input constraints, horizon, counts and CPU costs. The saved SAT and GPU files must be present for comparison. The main offline evaluator rebuilt successfully, and help commands for the final, competitive and WSL periodic runners were checked. The full Windows test suite passed **286 tests**. Phase 6E ends the experimental cycle.
