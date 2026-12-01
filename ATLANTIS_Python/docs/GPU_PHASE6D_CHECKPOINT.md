# Phase 6D | Competitive scientific evaluation

Base 4902f82. SAT implementation 2280233 and measured comparisons 49e209a. All 284 regression tests passed. This pilot measures a synchronous SAT baseline, compares equivalent feedback predicates and audits period-limited discovery across classical and historical quantum runs. Quantum profiles are reused from saved work. [Handover](RESEARCH_HANDOVER.md) | [Prior evaluation](GPU_PHASE5D_CHECKPOINT.md) | [Fixed-point search](GPU_PHASE6B2_CHECKPOINT.md) | [Periodic search](GPU_PHASE6B3_CHECKPOINT.md) | [Independent audit](GPU_PHASE6C_CHECKPOINT.md)

## Independent synchronous SAT

The baseline translates original expression ASTs to Boolean connectives and imported truth tables to Boolean decision expressions. It holds external and assumed identity inputs at zero on the two large models. For phase t, assert x(t)=F(x(t-1 mod p)). For each proper divisor d of p, require an inequality between frames 0 and d. For a consistent deterministic trajectory, this excludes precisely periods smaller than p. Canonicalize returned cycles and block every rotation of each witness. All returned full trajectories are replayed against the canonical CPU update. The second encoding eliminates nonfeedback variables in topological order using shared Boolean expressions, leaving pk variables before CNF translation. Its equivalent periodicity check uses the uniqueness of the extension from a feedback trace.

The backend is Z3 5.4.1, using simplification, Tseitin CNF and its SAT tactic. No solver installation was required. BoolNet documents a synchronous SAT mode, but Rscript was unavailable. The first smoke attempt with the raw SAT tactic left Boolean expressions outside its accepted fragment. Tseitin lowering fixed that before recorded benchmarks. An optional Z3 dependency leaves the production simulator unchanged. The six SAT tests include independent exhaustive checks for all four periods on synthetic controls and verify that reaching a cap or deadline does not report UNSAT. [SAT code](../atlantis/synchronous_sat.py) | [Synchronous SAT method](https://pubmed.ncbi.nlm.nih.gov/21778527/) | [BoolNet modes](https://cloud.r-project.org/web/packages/BoolNet/refman/BoolNet.html)

| Model, input policy | Free variables / feedback bits | Exact p=1,2,3,4 cycle counts | Full SAT median wall at p=1,2,3,4 (ms) | Feedback SAT median (ms), excluding shared plan |
|---|---|---|---|---|
| Rossini4 | 4 / 3 | 5, 0, 0, 0 | 24.70, 5.87, 3.63, 6.12 | 20.97, 5.09, 3.70, 4.14 |
| Giacomantonio5 | 5 / 2 | 2, 0, 0, 0 | 9.72, 3.78, 4.11, 4.62 | 9.73, 3.54, 4.29, 4.64 |
| Taoma yeast | 15 / 5 | 1, 2, 0, 0 | 10.32, 22.35, 12.59, 15.12 | 11.83, 18.90, 12.15, 15.16 |
| Case Study 3, 17 identity inputs held zero | 184 / 69 | 0, 0, 0, 0 | 160.46, 302.55, 464.62, 660.21 | 149.00, 302.16, 456.99, 643.53 |
| BBM 242, 85 external inputs held zero | 286 / 6 | 1, 0, 0, 2 | 33.58, 38.44, 53.70, 303.58 | 26.03, 29.97, 37.17, 87.65 |

The 120 SAT runs used three solver seeds, a 2.5 s search deadline per encoding and period, and a cap of 16 witnesses. No recorded run timed out or hit the witness cap. Zero counts are solver-reported UNSAT. Positive counts ended with UNSAT after blocking every verified rotation. Both encodings agreed, and small models matched independent exhaustive references. Case Study 3 absence applies through period four only. Earlier trajectory results observed longer cycles. The two BBM 242 period-four cycles were independently replayed. These conditioned results have no implication for free external inputs. Proof certificates from an independent checker were outside the pilot.

Timing includes formula construction, solver checks, witness replay and blocking. Those phases are recorded separately where instrumented. Shared feedback plan preparation took 0.8 to 22.5 ms across models and can be amortized across periods. Windows process peak working sets were 167 to 179 MiB, separate from solver-reported memory. CPU host was an Intel i7-13650HX, Windows 11 and Python 3.12.10. Solver calls were repeated in the same process, with fixed method order and fresh solver instances. Timing comparisons are local measurements, not replicated across machines. [SAT results](GPU_COMPETITIVE_SAT_RESULTS.jsonl)

## Classical feedback and quantum-inspired comparator

Direct vectorized evaluation uses the same exact residual polynomials as the feedback oracle, including the exact-period condition and original-rule witness verification. It evaluates the Boolean predicate on bounded trace arrays using bit masks, then reconstructs hits only. This solves the transparent reduced predicate without simulating repeated Grover iterations. It enumerates its input domain up to a 16-bit cap, so its cost is still exponential. The independent reduced SAT route shares the Boolean reconstruction DAG and avoids ANF expansion. It resolved yeast p=4 despite the polynomial trace cap. At yeast p=3, the polynomial route took 86.69 ms and reduced SAT took 12.15 ms before shared plan cost. At BBM 242 p=2 the polynomial route took 8.09 ms and reduced SAT took 29.97 ms before plan cost. Direct reconstruction and symbolic elimination are competing classical implementations.

The PRX paper examines a classical tensor-network approach that opens the oracle, using structure and tensor cross interpolation to represent a solution indicator and sample satisfying assignments. Its black-box query comparison excludes access to such structure. The SAT and vectorized Boolean comparisons here use explicit predicates. They test whether Grover simulation is necessary on these GRNs. They neither implement tensor cross interpolation nor measure oracle MPO ranks, interpolation convergence, tensor sampling guarantees or the published oracle-call comparison. [Opening the Black Box inside Grover's Algorithm](https://doi.org/10.1103/PhysRevX.14.041029)

## Quantum comparison and ablations

The prior reproduction of Rossini et al. uses a full reversible evolution history and terminal-image phase suppression. It reproduced the Rossini4 fixed points and the published cyclic example, with finite-horizon and exact-count assumptions documented in the existing correctness audit. Terminal-image suppression operates over starts whose evolved terminal labels are marked. Periodic coherence here instead checks equality and exact return constraints on feedback traces. Their probabilities, iteration counts and objectives require separate interpretation. [Rossini et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC12485557/) | [Reproduction audit](QUANTUM_CORRECTNESS.md)

| Component or previous profile | Observed effect | Evidence boundary |
|---|---|---|
| Full-state Rossini search | Five Rossini4 fixed points recovered using five 16-wire GPU circuits, with exact count and audit using classical enumeration. The 16-wire terminal marginal and sampling timings are separately logged. | Literature reproduction on a particular finite-horizon terminal-image task. QPE stopping remains heuristic. |
| Compact reversible predicate | Yeast fixed-point oracle used 23 wires, 8 ancillas, 3,222 CX and depth 5,679. The full-state exact-period-two compact profile used 27 wires, 12 ancillas, 53,486 CX and depth 119,946. | The latter needed a 6 GiB dense working estimate and was compile-only. Compact compilation lowered width relative to full history in measured controls, with varying gate costs. |
| Classical feedback reduction | Yeast fixed p uses 5 trace bits. At p=2 it uses 10. BBM 242 held zero uses 6 and 12. Exact reconstruction gives the same cycles under the same conditioned map. | The reduction belongs to the classical structure. It benefits SAT and the coherent oracle. Case Study 3's lower bound of 61 feedback bits still precludes dense coherent execution at p=1. |
| Feedback-reduced coherent search | Yeast fixed point used 11 wires, 6 ancillas, 1,660 CX and depth 3,428. BBM 242 fixed point used 12, 6, 1,146 and 2,412. Yeast p=2 used 19 wires, 9 ancillas, 64,264 CX and depth 149,877. | Native Aer GPU iteration basis differs from CX profiles. This is coherent reduced computation. It does not execute a full 371-wire state. |
| Unknown-count Grover | Yeast p=2 recovered both cycles in one seed with 62 logical phase queries and 13 cached or 36 uncached GPU executions. Campaigns took 6.85 and 11.38 s, with GPU execution and retrieval taking 5.72 and 8.20 s. | Smaller width and proposal amplification did not yield a total-cost win. Physical advantage is unmeasured. |
| Adaptive tensor simulation | Yeast horizon-one projected marginals ran at 30 wires, cap 128 and rank 106. Smaller caps rejected or erased rare outcomes on controls. | Observable-specific simulation feasibility. A projected marginal, adaptive approximation and exact full-state circuit search are different endpoints. No measured advantage over SAT or machine-level certified numerical error follows. |
| Independent audit | The same fresh-trajectory certificate applies to each verified discovery set. | It establishes conditional basin-mass coverage and keeps discovery bias out of the audit. It adds a measured CPU tracing cost. |

GPU profiles were measured previously in WSL2 Aer on the RTX 4060 with a provisional 4 GiB working budget. Yeast p=2 sampled 2,430 MiB device-wide from a 2,299 MiB baseline with native instructions. Peak sampling, preprocessing, compilation and gate-level execution records are in the raw Phase 6B profiles. The present CPU benchmarks reused those GPU measurements. This is a cross-session comparison on the same host with Windows SAT and WSL GPU environments. It is neither a randomized warm crossover nor a tight GPU throughput benchmark. [GPU integration](GPU_RESEARCH_CHECKPOINT.md) | [Adaptive compression](GPU_PHASE4D_CHECKPOINT.md) | [Fixed-point measurements](GPU_FEEDBACK_ORACLE_RESULTS.jsonl) | [Periodic measurements](GPU_PERIODIC_FEEDBACK_RESULTS.jsonl)

## Structural scaling controls

Controlled synthetic families varied feedback count, delay-chain length and nonlinear fan-in. All chain vertices contribute to the actual synchronous recurrence. The efficient representation depends on the projected functions, so two chain lengths can compile to the same circuit when their delays coincide modulo p. These are synthetic comparisons and are separate from biological counts.

| Control at period p | n / k / p | Trace bits / ancillas / total wires | Residual terms / CX / depth |
|---|---|---|---|
| Linear short and long chains, p=2 | 6 or 18 / 2 / 2 | 4 / 6 / 10 | 6 / 94 / 140 |
| Linear fan-in two, p=2 | 7 / 3 / 2 | 6 / 7 / 13 | 10 / 152 / 202 |
| Nonlinear fan-in four, p=2 | 7 / 3 / 2 | 6 / 7 / 13 | 42 / 1,888 / 3,762 |
| Same nonlinear control, p=3 | 7 / 3 / 3 | 9 / 9 / 18 | 243 / 22,696 / 50,659 |
| Larger feedback core, nonlinear p=3 | 9 / 5 / 3 | 15 / 11 / 26 | 255 / 22,894 / 50,661 |

Increasing n with the same k and an equivalent projected polynomial produced no compiled width change. With n, k and p fixed, higher fan-in and a different nonlinear rule family raised CX by 12.4x at p=2. This experiment isolates the combined family change, rather than fan-in alone. In the biological models, higher p increased both trace width and symbolic and reversible complexity. Yeast p=3 was compile-only at 26 wires and 526,294 CX. The 19-wire reduced yeast p=2 profile also has more CX than its 27-wire compact comparator. The Phase 6B shared nonlinear schedule saved CX for yeast fixed-point search at the cost of another scratch wire and gave no p=2 savings. Search width alone cannot forecast elapsed time or total memory. [Compile-only controls](GPU_COMPETITIVE_SCALING_RESULTS.jsonl) | [Verified structural profiles](GPU_FEEDBACK_STRUCTURE_RESULTS.jsonl)

## Discovery cost and independent certification

For yeast and conditioned BBM 242 the matched endpoint allows fixed points and exact period two. All methods freeze the returned cycle identities, then use the same independent uniform initial-state law and 1,200 audit draws per seed with horizon 96. Each of the 15 arm-seed comparisons per model spends .05/15. The same audit seed across methods permits a paired comparison and does not affect the union bound. Three fresh trajectory seeds use 96 starts each. SAT uses three seeds. The quantum arm replays one previously measured discovery set across all audit seeds, so these are repeated audits, not independent quantum discovery trials. The combined arm records quantum and trajectory costs and deduplicates the verified union. Historical quantum verification occurs inside recorded discovery time. The independent audit times reverification separately.

| Method | Yeast median discovery / audit (s) | BBM 242 median discovery / audit (s) |
|---|---:|---:|
| Classical trajectories filtered by exact period | .00205 / .02416 | .03387 / .30454 |
| Classical feedback reconstruction | .00191 / .02452 | .04757 / .28536 |
| Full SAT | .03209 / .02473 | .07859 / .35139 |
| Historical cached quantum | 10.57632 / .02611 | 5.99468 / .33910 |
| Quantum and classical trajectory union | 10.57837 / .02445 | 6.02855 / .35171 |

Yeast returned three independently verified attractors and a 99.526% lower basin-coverage bound for every arm and seed. Median total time is about .026 s for direct trajectories or FVS and 10.60 s for the replayed quantum route. BBM 242 returned one eligible fixed point for every method, and all audits failed 99%. Lower bounds ranged from 24.47% to 27.99%. Finding the complete small-period target set does not imply broad basin coverage. Phase 6C reached 99.78% with eight cycles including longer CPU-discovered orbits under the same held-input law. The additional cycles and associated coverage are classical contributions. The present combined arm adds no verified identities beyond each restricted method alone. All unresolved and unknown outcomes remain in the logs. [Coverage comparison](GPU_COMPETITIVE_COVERAGE_RESULTS.jsonl)

## Claims inventory

| Claim | Evidence classification | Supported scope |
|---|---|---|
| Feedback projection and exact periodic reconstruction | Formally established under a verified acyclic remainder and exact synchronous rules. Independently reproduced on the tested fixtures. | The trace register has kp bits. Total logical wires include flags and scratch. |
| Feedback-parameterized circuit scalability | Experimentally verified for controlled compile cases. General runtime scaling is preliminary. | Small feedback support can remove an n dependence from search width. Fan-in and symbolic expansion can dominate gates. |
| Reversible oracle resource reduction | Experimentally verified for yeast and the conditioned benchmarks. | Width reductions can coexist with increased CX. Three-period or broader coherent speed claims remain unsupported. |
| Coherent fixed-point discovery | Experimentally verified through GPU simulation of a 12-wire predicate for held-zero BBM 242. | The verified result satisfies the original 371-variable model. Unconditioned search and 371-wire simulation remain unsupported. |
| Coherent periodic-attractor discovery | Experimentally verified for the two yeast p=2 cycles. | The seeded pilot verified suppression of the first cycle and subsequent recovery. Larger coherent periodic recovery remains open. |
| Synchronous SAT absence and positive witnesses | Independently verified by agreement of two encodings and small exhaustive references, with original-rule replay for every positive witness. | Absence and exhaustion apply only to recorded p and input constraints. |
| Independent basin-mass certification | Formally established when fixed-sample and spending assumptions hold. Empirically validated in Phase 6C and reused competitively here. | Confidence bounds concern mass. Coverage of every attractor is a separate claim. |
| Practical quantum computational advantage | Contradicted as a claim about these measured competitive workloads. Unsupported for the general problem. | Classical paths reached the same verified sets and bounds faster. Protocol and host timing scopes limit extrapolation. |
| Physical quantum advantage | Unsupported. | The GPU executes numerical quantum circuit simulation. No physical comparison was performed. |

## Reproduction

Run from ATLANTIS_Python on the existing Windows Python environment with PYTHONPATH=. and OPENBLAS_NUM_THREADS=1. Z3 5.4.1 and psutil were already available. Run tools/benchmark_competitive.py sat FIXTURE for rossini4, giacomantonio5, budding-yeast-taoma15, case3 or bbm242. The coverage mode reads the saved SAT rows and prior GPU discovery artifacts. Use coverage with budding-yeast-taoma15 or bbm242. The scaling mode is compile-only. Redirect output to a new JSONL file when repeating runs. The source, counts and raw measurements are versioned. Phase 6D stops here.
