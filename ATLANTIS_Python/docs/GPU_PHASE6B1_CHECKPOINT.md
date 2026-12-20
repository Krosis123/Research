# Phase 6B.1 | Feedback-reduced coherent search feasibility

Base b31044a. Implementation and measured CPU audit 6cf0349. All 259 regression tests passed, including 11 new feedback reconstruction cases. This milestone tested CPU reconstruction and estimated coherent resources. It did not emit or execute a quantum oracle. Classical feedback vertex set (FVS) attractor reduction is established prior art. [Research handover](RESEARCH_HANDOVER.md) | [FVS determining-node literature](https://pubmed.ncbi.nlm.nih.gov/23774067/) | [Raw profiles, named FVS lists and witness cycles](GPU_FEEDBACK_STRUCTURE_RESULTS.jsonl)

## Structural feasibility

An edge u -> v means the update of v can depend on u. The graph excludes conditioned inputs and clamps, and substitutes their values before support analysis. Exact Boolean flip tests resolve all dependencies of a rule with at most 12 remaining declared inputs. Above that cap the graph keeps all remaining declared edges. Seeded flip witnesses may prove edges in the lower-bound graph but cannot erase unobserved edges. SCCs refer to the resulting conservative graph. Self-loops must be cut. Bounded subset search applies to SCCs of at most 15 vertices after forced self-loop removals. Larger SCCs use greedy degree products with repeated SCC decomposition. Each selected set is validated by topological sorting of the residual graph. Vertex-disjoint cycles with witnessed edges give a model lower bound. Exact minima are reported only with exhaustive graph search and exact graph support or a matching witnessed lower bound.

| Model and input policy | Total / regulated dynamic / graph vertices | Largest SCC | Verified FVS | Proven minimum or lower bound | DAG nodes / edges / depth in edges | Trace bits p = 1,2,3,4 |
|---|---:|---:|---:|---|---|---|
| Rossini4 | 4 / 4 / 4 | 4 | 3 | minimum 3 | 1 / 0 / 0 | 3, 6, 9, 12 |
| Giacomantonio5 | 5 / 5 / 5 | 5 | 2 | minimum 2 | 3 / 3 / 2 | 2, 4, 6, 8 |
| Taoma yeast, repository inputs-off fixture | 15 / 15 / 15 | 15 | 5 | minimum 5 | 10 / 10 / 3 | 5, 10, 15, 20 |
| Case Study 3, 17 identities held 0 | 201 / 184 / 184 | 151 | 69 | at least 61 | 115 / 147 / 9 | 69, 138, 207, 276 |
| Case Study 3, 17 identities held 1 | 201 / 184 / 184 | 147 | 68 | at least 64 | 116 / 150 / 12 | 68, 136, 204, 272 |
| Case Study 3, identities free | 201 / 184 / 201 | 154 | 86 | at least 79 | 115 / 148 / 9 | 86, 172, 258, 344 |
| BBM 242, 85 externals held 0 | 371 / 286 / 286 | 64 | 6 | at least 3 | 280 / 405 / 23 | 6, 12, 18, 24 |
| BBM 242, 85 externals held 1 | 371 / 286 / 286 | 12 | 2 | minimum 2 | 284 / 399 / 22 | 2, 4, 6, 8 |
| BBM 242, externals free | 371 / 286 / 371 | 106 | 94 | at least 89 | 277 / 427 / 35 | 94, 188, 282, 376 |

Rossini4 cut A, B and C. Giacomantonio5 cut Fgf8 and Emx2. Yeast cut SBF, MBF, Clb2M, Cdh1 and Sic1. BBM 242 at zero cut v_GNAI3, v_JAK1, v_MAPK1_phosphorylated, v_RAC1_2, v_STAT1_Fibroblast___Cytoplasm and v_TAB1_TAB2_TAK1_complex. At one it cut v_CREB1_phosphorylated and v_GAB2_phosphorylated. The complete sets and identity or external names for the large graphs are in the raw profiles. Case Study 3 uses the 17 archived identity defaults, not inferred regulatory rules. BBM 242 uses its 286 published-catalog expressions and 85 free inputs. All original internal rules, including the four high-fan-in expressions previously run on CPU, are included. The pinned model download is checked against its saved SHA-256. All-one and all-zero contexts are computational probes. Free identity inputs remain constant on each trajectory and can be encoded once instead of once per tick in a future layout. They still contribute at least 85 bits to an unrestricted BBM 242 fixed-point search. [Biological provenance](GPU_PHASE5D_CHECKPOINT.md)

## Exact periodic reconstruction and classical comparison

Given feedback vertices S and a trace z indexed modulo p, assign x_S(t) = z(t). For each vertex v outside S in topological order of the remaining graph, evaluate x_v(t) = F_v(x(t-1)) at every time index t. All effective dependencies of v are held inputs, trace variables, or earlier vertices in this order. Induction gives a unique extension. It is a p-periodic trajectory precisely when every omitted equation z_v(t) = F_v(x(t-1)) holds. Conversely every periodic trajectory under the chosen inputs restricts to such a trace. A time shift preserves equations and the extension is unique, so the least period of a valid trace equals the least period of the trajectory. The CPU reference tests first return and canonicalizes full-cycle rotations. A reconstructed period can divide p without being exactly p.

| Fixture | Full-state reference | Traces for p = 1,2,3,4 | Consistent traces | Exact cycles |
|---|---:|---|---|---|
| Rossini4 | 16 states, independent successor enumeration | 8, 64, 512, 4,096 | 5, 5, 5, 5 | 5, 0, 0, 0 |
| Giacomantonio5 | 32 states, independent successor enumeration | 4, 16, 64, 256 | 2, 2, 2, 2 | 2, 0, 0, 0 |
| Yeast | Saved exact reference over 32,768 starts | 32, 1,024, 32,768, 1,048,576 | 1, 5, 1, 5 | 1, 2, 0, 0 |
| BBM 242, held 0 | Direct CPU step verification of returned cycles | 64, 4,096, skipped, skipped | 1, 1, skipped, skipped | 1, 0, skipped, skipped |
| BBM 242, held 1 | Direct CPU step verification of returned cycles | 4, 16, skipped, skipped | 1, 1, skipped, skipped | 1, 0, skipped, skipped |

Classical FVS enumeration here is the same reduced predicate evaluated directly on every trace. It took about 0.28 ms at p=1 and 0.56 ms at p=2 for yeast, versus 0.66 s at p=4. The reduced search space grows as 2^(p*|S|), whereas exhaustive full-state cycle analysis needs 2^n starting states regardless of the requested p. The reduction helps at short periods and can reverse at longer periods. BBM 242's zero-input period-one and period-two enumerations took about 2.7 and 19.5 ms. Under those fixed inputs this exact reduction covers the tested periods. It neither estimates basin weights nor rules out longer periods. The earlier CPU pilot recorded periods 4 and 12 for the same held-zero context. Synchronous SAT can encode x(t+1)=F(x(t)) with wraparound and explicit constraints against smaller periods. The existing environment supplied no synchronous SAT tool for a measured comparison. [Synchronous SAT literature](https://pubmed.ncbi.nlm.nih.gov/21778527/)

## Estimated coherent resource trade-offs

The audit substitutes conditioned constants and feedback trace symbols through the DAG to derive GF(2) residual expressions r_v,t = z_v(t) XOR F_v(x(t-1)). Its bounded polynomial substitution follows the existing dependency-cone approach. This uses local regulatory formulae and truth tables, with no enumeration of satisfying assignments for marking. For each successful symbolic job, 128 random traces were checked against residuals computed by the canonical full Boolean step. Intermediate term and product caps can reject a cone. The reference implementation remains independent of the symbolic path. [CPU reconstruction](../atlantis/feedback.py) | [Resource estimator](../tools/feedback_resources.py) | [Existing cone compiler](../atlantis/quantum/ross/dependency.py)

Let W=p*|S|. A direct layout proposes blocks of up to four residual bits. Compute each block into shared scratch, retain its zero-test flag, and uncompute the block. After the global phase, reverse preparation of the flags. For exact periods 2, 3 and 4, include another flag bank for equality with the shifted trace at lag 1, 1 and 2 respectively. Those lags cover all proper period divisors in this range. The estimate uses W search wires, min(4,W) scratch, and ceil(W/4) flags per bank. A separate shared reconstruction layout budgets one wire per DAG vertex per time slice before uncomputing the DAG. Aliasing, constant propagation and reversible pebbling could reduce that workspace. The flat layout estimates their cost absent such savings.

| Case | p | Trace / direct ancillary / direct total | Materialized DAG value wires / total | Max residual support | ANF terms / residual parity toggles | Dense working estimate |
|---|---:|---|---|---:|---|---|
| Rossini4 | 1 | 3 / 4 / 7 | 1 / 8 | 3 | 6 / 24 | 6 KiB |
| Giacomantonio5 | 1 | 2 / 3 / 5 | 3 / 8 | 2 | 4 / 16 | 1.5 KiB |
| Yeast | 1 | 5 / 6 / 11 | 10 / 21 | 5 | 41 / 164 | 96 KiB |
| Yeast | 2 | 10 / 10 / 20 | 20 / 40 | 10 | 590 / 2,360 | 48 MiB |
| Yeast | 3 | 15 / 12 / 27 | 30 / 57 | 11 | 4,407 / 17,628 | 6 GiB |
| BBM 242 held 0 | 1 | 6 / 6 / 12 | 280 / 292 | 5 | 30 / 120 | 192 KiB |
| BBM 242 held 0 | 2 | 12 / 10 / 22 | 560 / 582 | 6 | 108 / 432 | 192 MiB |
| BBM 242 held 0 | 3 | 18 / 14 / 32 | 840 / 872 | 6 | 180 / 720 | 192 GiB |
| BBM 242 held 1 | 4 | 8 / 8 / 16 | 1,136 / 1,152 | 1 | 16 / 64 | 3 MiB |
| Case Study 3 held 0 | 1 | 69 / 22 / 91 | 115 / 206 | skipped | skipped | exceeds budget before ancillas |

The parity toggle proxy charges each ANF term four times across compute/uncompute and flag cleanup. By degree a term is an X, CX or multi-controlled X. The logs retain degree histograms. Exact-period shift checks add eight CX per trace bit in the proposed layout. Controlled block tests, X masks, final phase controls, routing, suppression, diffusion and transpiler-added workspace are outside the toggle proxy. Compiled CX, actual ancillas, execution time and tensor workspace are unmeasured for this design. The dense estimate uses 48 bytes per amplitude including a 3x complex128 allowance and a 4 GiB cap. Yeast period four was over both the direct width budget and the intermediate ANF term budget. A small maximum residual support can coexist with many repeated terms or many block flags, as shown at p=3.

The existing compact yeast fixed-point circuit actually compiled to 23 wires with 3,222 CX and was simulated in Phase 5C. The feedback estimate is 11 wires and a native-toggle proxy. These are different evidence levels. At p=2 the direct yeast feedback estimate is 20 wires, but term count grows from 41 to 590 with degree up to ten. The existing compact implementation also depends on bounded F^2 cone synthesis for this predicate. Neither layout has a measured yeast period-two circuit comparison. [Existing compact benchmarks](GPU_PHASE5C_CHECKPOINT.md)

## Decision

**Go for a narrowly scoped fixed-point oracle prototype only after separate authorization.** The strongest test is yeast against the existing compiled compact predicate and the exact classical 32-trace baseline. The zero-input BBM 242 fixed-point case is a second, conditional test of whether symbolic substitution can avoid a large materialized DAG in practice. Report actual workspace, compiled gate counts, controlled phase and cleanup, and include construction and reconstruction in both comparisons. The millisecond-scale classical feedback baseline is a demanding comparator.

**No-go for broad coherent scaling or unrestricted large-network search under the current dense budget.** Case Study 3's witnessed feedback lower bound exceeds the dense limit even at p=1. Unrestricted BBM 242 also exceeds it. The small conditioned BBM 242 result does not transfer across arbitrary external inputs, and its held-zero design exceeds the budget at p>=3. Narrow register estimates alone do not establish lower work, feasible tensor contraction, or quantum advantage. The milestone stops at feasibility.

## Reproduction

From ATLANTIS_Python in the existing WSL Aer environment, run PYTHONPATH=. OPENBLAS_NUM_THREADS=1 timeout 75 ~/.venvs/atlantis-gpu-phase2a/bin/python tools/audit_feedback.py FIXTURE. Fixtures are rossini4, giacomantonio5, budding-yeast-taoma15, case3 and bbm242. Use --held 1 for the all-one context, and --unconditioned --structure-only for free-input graph profiles. The standard case conditions selected inputs at zero. Tests use tests/test_feedback_reconstruction.py. No GPU run is needed to reproduce these results.
