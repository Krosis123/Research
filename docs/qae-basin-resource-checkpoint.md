# QAE resource comparison for one MCF-7 attractor basin

2026-12-27 | **Decision.** The reduced oracle beats ordinary trajectory sampling in transition queries at two of the three precisions. Neither reduced circuit beats the matched classical alternatives in this resource comparison. The exact early basin marker is the research result worth pursuing.

## Target and horizon

Use the deterministic 16-variable ATLANTIS MCF-7 model under **Etoposide + Nutlin + Wip KD**, with independent fair bits on all 16 initial coordinates and the archived weighted update and tie rule. The target is the single apoptotic fixed point `1110010110010011` in source node order. The original-rule replay verifies the fixed point. The exact basin contains **35,271/65,536 starts (0.5381927490)**. The archived exhaustive and coherent records agree that all starts reach one of the five verified fixed points by step 10. Thus `[F¹⁰(x)=target]` gives the eventual basin here, with zero horizon bias. [Independent and exact references](https://github.com/Krosis123/Research/blob/quantum-case-benchmarks/ATLANTIS_Python/docs/atlantis-tison-replication/raw/case2-cpu-7.json) · [Archived coherent reference](https://github.com/Krosis123/Research/blob/quantum-case-benchmarks/ATLANTIS_Python/docs/atlantis-tison-replication/raw/coherent-mcf7-h10.json)

**Exact reduction.** Symbolically substitute the archived local truth rules into reduced ordered decision diagrams, using the original 16-node order. The reduced roots for `[F¹⁰(x)=target]` and **`[p21(F⁵(x))=1 AND BCL-2(F⁵(x))=0]`** are identical. That is a pointwise equivalence over all starts. The same readout at step 4 misses 485 basin starts and admits no false positives. Literal arrival at the target by step 5 counts only 30,966 starts. The step-five readout predicts the eventual basin before all of its members arrive at the fixed point. The backward cone has slice widths `16,16,16,16,6,2` and retains all 16 initial bits. Both estimators use this five-update marker and the same law. The ten-update result is the independent reference and fallback.

## Matched confidence and query budgets

Require `Pr(|estimate−p|≤ε)≥0.95` in the ideal circuit model. Use the existing phase-oracle and Grover conventions from `coherent_evolution.py` and `ross/terminal_oracle.py`. Use BHMT phase estimation with the ideal phase distribution in `ross/reference.py` as the estimator reference. The existing finite-shot tools use likelihood fitting and Clopper–Pearson inversion. Their archived depth schedules do not certify the requested errors for this basin, so the table uses the uniform BHMT bound and a median. The exact basin count is held out of schedule selection. [BHMT, Theorem 12](https://arxiv.org/abs/quant-ph/0005055) · [Archived likelihood estimator](https://github.com/Krosis123/Research/blob/5ed934c/ATLANTIS_Python/tools/benchmark_phenotype_amplitude.py)

For QAE choose the smallest power of two `M` satisfying `π/M+π²/M²≤ε`. Seven independent phase-estimation runs give median failure at most 0.02764 by the binomial tail at per-run success `8/π²`. Each run has `M−1` controlled Grover iterates. Each iterate calls one controlled marker phase, including one forward writer and one inverse writer, and one controlled diffusion. Controlled phases surround an uncontrolled writer and its inverse. Uniform preparation takes 16 Hadamards on the initial bits per run. The inverse QFT measures `log₂ M` phase bits per run and the estimate is the median of `sin²(πy/M)`.

Classical IID uses `ceil(L)`, where `L=ln(40)/(2ε²)`. Uniform sampling without replacement (WOR) targets the same law and uses Serfling's sufficient budget `ceil(L(N+1)/(N+L))` with `N=65,536`. Both are distribution-independent sufficient budgets. At `p≈0.538` Bernoulli variance is near its maximum, so a variance-aware stopping rule has limited variance to exploit. Exact hypergeometric inversion can tighten WOR confidence, and a seen-state cache also avoids duplicate rule evaluations for IID draws. [Sampling without replacement](https://projecteuclid.org/journals/bernoulli/volume-21/issue-3/Concentration-inequalities-for-sampling-without-replacement/10.3150/14-BEJ605.full)

| Error | IID trials / transitions | WOR trials / transitions | QAE `M` | Controlled marks = forward writers = inverse writers | Projected transition layers, forward + inverse |
|---:|---:|---:|---:|---:|---:|
| 0.05 | 738 / 3,690 | 730 / 3,650 | 128 | 889 each | 4,445 + 4,445 |
| 0.01 | 18,445 / 92,225 | 14,394 / 71,970 | 512 | 3,577 each | 17,885 + 17,885 |
| 0.001 | 1,844,440 / 9,222,200 | 63,289 / 316,445 | 4,096 | 28,665 each | 143,325 + 143,325 |

These layer counts describe direct five-step traversal on each side. Whole-state traversal for the same readout uses exactly those counts of `F` or XOR-`F` queries. Projected traversal evaluates only the needed local rules in each layer. The shared and BDD writers below fuse the predicate computation and issue zero separate whole-network queries. Their cost is in gates. Replacing the step-five marker with direct ten-step history would double the transition budgets on both sides. A clean checkpoint writer additionally recomputes layers.

## Circuit budgets and space tradeoff

Use the existing `TruthRule` representation from the archived case loader. Apply `coherent_evolution.py` for shared composition and `cone_checkpoint.py` for recursive uncomputation. The following are one-direction writer costs. X, CX and individual rotations count as elementary gates, and a Toffoli expands to 15 one- and two-qubit gates (6 CX). A clean ladder uses `2c−3` Toffolis and `c−2` ancillas for a `c`-control X. All counts exclude routing, fault tolerance and synthesis of the QFT rotations into a discrete gate set. No simulation or device timing enters these budgets.

| Writer before controlled phase and outer inverse | Wires before ladder scratch and QPE | Elementary gates | Toffolis | Elementary depth bound |
|---|---:|---:|---:|---:|
| Archived 10-step clean writer | 176 | 916,541 | 61,066 | 605,992 |
| Five-step projected history, retain intermediate slices | 72 | 190,063 | 12,664 | 190,063 |
| Five-step cone checkpoint, tight cap | 56 | 476,331 | 31,738 | 315,411 |
| Five-step shared terminal writer | 57 | 120,053 | 7,990 | 78,740 |
| Exact BDD writer, retain one bit per node | 579 | 14,644 | 941 | 14,644 |

Static scheduling preserves elementary gate order on each touched wire and reuses eight clean ladder bits for the shared and checkpoint writers. The history and BDD depth bounds serialize their gates. The 56-wire checkpoint uses 11 projected layer evaluations each way, with the same logical cone as the uncheckpointed writer. It saves 16 state/work wires over projected history, but only one over the shared writer, and costs almost four times as many gates as the shared writer. The BDD writer evaluates each node into a clean target via `low XOR (x AND low) XOR (x AND high)`, folding constant children. It uses 563 node bits. This lowers gate count and substantially increases width. Classical evaluation needs neither reversible history nor an inverse, so it benefits from the smaller cone without paying the checkpoint penalty.

The controlled two-readout phase costs 19 elementary gates and one Toffoli, including the negative BCL-2 test. The BDD root needs one CZ. Controlled diffusion on 16 bits, including the controlled sign, costs 502 elementary gates with 29 Toffolis. It borrows clean workspace after the writer is reversed. Thus one controlled iterate costs **240,627 elementary gates and 16,010 Toffolis** for the shared writer, or **29,791 and 1,911** for the BDD writer. Per-run overhead includes the initial 16 Hadamards and up to `2r+5r(r−1)/2+3 floor(r/2)` elementary phase-register gates for `r=log₂ M`, including swaps. Measurements are separate. Width below includes phase and work wires, with ancillary count relative to the 16 initial bits. Depth is the maximum uninterrupted circuit length bound per run, including inverse QFT. The seven runs are separate.

| Error | Writer | Total elementary gates | Total Toffolis | Logical wires (ancillary) | Max coherent depth bound |
|---:|---|---:|---:|---:|---:|
| 0.05 | Shared | 213,918,411 | 14,232,890 | 72 (56) | 20,066,256 |
| 0.01 | Shared | 860,724,361 | 57,267,770 | 74 (58) | 80,738,722 |
| 0.001 | Shared | 6,897,575,671 | 458,926,650 | 77 (61) | 647,014,468 |
| 0.05 | BDD | 26,485,207 | 1,698,879 | 586 (570) | 3,783,586 |
| 0.01 | BDD | 106,563,989 | 6,835,647 | 588 (572) | 15,223,412 |
| 0.001 | BDD | 853,961,731 | 54,778,815 | 591 (575) | 121,994,518 |

## Classical alternatives and decision

- **Exact counting.** Functional-graph enumeration can obtain all basins with 65,536 whole-network transitions and cached successors. Bottom-up model counting on the 563 reachable decision nodes, accounting for skipped variables, independently returns 35,271. This pass uses at most 563 node updates and no trajectory queries once the diagram exists. Construction also costs work. The fixed-order composition created 17,762 nonterminal nodes through the step-five equivalence check, with no full transition sweeps. The diagram is already needed for the BDD circuit option, so classical counting can use it directly.
- **Optimized sampling.** The same BDD gives at most 16 decision visits per draw, or a straight-line upper bound of 1,689 Boolean gates per evaluation from at most three gates per node, before sampling and accumulation. Even that bound gives 1.23M, 24.31M and 106.90M classical predicate gates at the WOR budgets. A direct trajectory sampler can also apply the shared projection, use bit-parallel batches and reuse successors. The archived transient histogram averages 4.765 steps to any verified fixed point, already cheaper than five full updates for first-hit processing before further optimization.
- **Crossover.** Against WOR, the quantum per-iterate work would need to cost below about 0.82, 4.02 and 2.21 classical trials, respectively, before phase-register overhead. The lowest-gate quantum construction here costs about 17.6 times the conservative straight-line classical predicate cost, before physical overhead. The query advantage at 0.01 and 0.001 therefore does not survive these gate constructions. At tighter precision this finite ensemble makes exact counting increasingly favorable. A crossover would require a domain large enough to keep sampling competitive with exact counting, a reversible marker and diffusion below the applicable work ratio, and sufficient coherence for the required Grover powers. Dense simulation of either tabulated design exceeds the existing GPU budget. The earlier sparse coherent writer only validates the archived terminal computation.

**Potential contribution.** Develop a certificate for an early, low-width readout that separates the eventual basin from competing fates, then use the certificate to minimize the coherent horizon and size the predicate oracle. For larger models, a candidate certificate could use a SAT equivalence check against attractor membership at a proved settling horizon, or upper and lower basin markers with a rigorously bounded disagreement mass. The specific research question is whether such certificates and cheap reversible markers exist on a family where the same reduction does not also make classical exact counting or stratified sampling cheaper. The MCF-7 example establishes the reduction and provides a negative control for that comparison. QAE for bounded reachability is established prior work. [Jeon et al.](https://doi.org/10.1145/3689731)

Verification used exact symbolic equality, a source-rule fixed-point check, archived basin-count agreement, static circuit compilation and analytical confidence arithmetic. No statevector or timing benchmarks were repeated.
