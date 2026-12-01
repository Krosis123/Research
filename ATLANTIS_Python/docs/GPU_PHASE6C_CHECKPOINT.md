# Phase 6C | Independent statistical basin-coverage certification

Base 95f2b6a. Audit API ccef4b3 and validation d4ad360. All 278 regression tests passed. The audit bounds undiscovered basin mass for a specified initial-state law and frozen, independently verified full cycles. Discovery can use biased quantum or classical proposals. The audit uses fresh classical trajectories. [Handover](RESEARCH_HANDOVER.md) | [Periodic search](GPU_PHASE6B3_CHECKPOINT.md) | [Raw results](GPU_BASIN_COVERAGE_RESULTS.jsonl)

## Prior work

The active Rossini controller can certify the finite model via exhaustive F^T checks when every start reaches a verified discovered cycle within T. Its ideal-shot QPE full-count stop remains heuristic. Grover and feedback-trace frequencies describe marked proposal laws. The prior rare-basin work at d896869 used exact binomial upper bounds in tools/audit_imc1010.py and tools/context_basin_panel.py. The latter used unresolved trajectories conservatively for individual cycle mass. The prior RA stopping trial used weighted fixed-look strata over a finite outcome pool and phenotype labels. This milestone retains those precedents and adds the shared full-cycle coverage endpoint and repeated-audit spending on the current branch. [Existing stopping logic](../atlantis/quantum/ross/adaptive.py)

The existing exact batch tracer moved to a shared module and is still used by the Phase 5D runner. The coverage framework uses exact Boolean transitions. Tensor diagnostics and arithmetic-error estimates from discovery do not supply audit probabilities. [Batch trajectory implementation](../atlantis/basin_trajectories.py) | [Tensor coverage notes](GPU_PHASE4D_CHECKPOINT.md)

## Statistical guarantee

Let C(x) be the eventual cycle of initial state x under the exact synchronous map. For X drawn from law mu and a frozen verified set D, q = Pr[C(X) outside D] is the undiscovered basin mass. Unknown cycles and unresolved trajectories both count as audit failures. This implementation waits for an exact repeat, so a path that arrives too late to witness its full orbit can still count as unresolved. The audit failure indicator dominates the true undiscovered indicator pointwise. An upper bound on its mean p_h therefore bounds q.

For fixed m conditionally IID draws, K failures have a binomial law given the frozen choices. The one-sided Clopper-Pearson upper bound solves Pr_U[Bin(m,U) <= K] = delta when K<m. The implementation uses the Beta(K+1,m-K) inverse survival probability, or 1-delta^(1/m) for zero failures and m>0. No samples or all failures give U=1. The lower coverage bound is 1-U. Exact refers to finite-sample test inversion. The implementation uses double-precision library quantiles and stable log/expm1 for zero failures. It supplies no machine-certified enclosure for those computations. [Clopper and Pearson](https://doi.org/10.1093/biomet/26.4.404)

For disjoint strata with known weights w_s and correct conditional draws, allocate sum(delta_s) <= delta. Simultaneous limits give U_global = sum(w_s U_s) by a union bound, with an unsampled stratum contributing its full weight. Correlated starts require the joint conditional law. The guarantee assumes the supplied normalized proportions are the intended weights. Estimated weights require separate error control. Conditional IID draws are needed within strata. The union bound permits dependence across strata.

For round r, decide the horizon, counts and confidence spend delta/2^r before observing outcomes. Re-verify and freeze D, then draw fresh audit samples. Conditional validity and iterated expectation bound the chance of any false upper bound over the rounds by delta. Stop only at a completed round satisfying the target. Discovery can use earlier audit information if the next certificate uses fresh draws. The guarantee assumes valid sampling, frozen choices and exact synchronous dynamics. It covers probability mass, including when the lower bound is close to one. [Audit implementation](../atlantis/coverage.py)

## Discovery integration and correctness

The intake verifies full states against every original cycle equation and fixed-input constraint, then canonicalizes rotations. The biological pilot imports prior feedback-reduced fixed-point and exact-period search outputs from unknown-count Grover runs with suppression. It rechecks full states before freezing them. The same intake can receive Rossini or approximate discovery proposals. Audit sampling consumes no amplified counts. Historical circuit counts and timing are recorded as discovery costs. This milestone ran no GPU jobs.

A synthetic proposal-bias stress test dropped the rare all-ones fixed point, duplicated the common point and corrupted one proposed state. The verifier rejected the invalid state. With only the common cycle frozen, five unknowns in 3,500 draws gave U=0.003331, covering the actual missing mass 1/1,024. With both verified cycles, zero failures in a separate audit gave U=0.001053. Each comparison spent delta=0.025. The stress test demonstrates a discovery-efficiency failure while retaining a valid audit law. It is a synthetic perturbation, with no inference about actual quantum noise.

Tests cover exact binomial inversion, zero samples, all failures, unknown and unresolved outcomes, positive-weight unsampled strata, joint conditioning and freeze-before-sampling. The repeated-round test injects a new discovery during one audit and confirms the expanded set is used only in a fresh round. The 100,000-replicate calibration at m=160 yielded fixed-look noncoverage frequencies of 0%, 0%, 3.387% and 4.854% at failure probabilities .001, .01, .1 and .5. A separate four-look threshold experiment with confidence spending observed 3.348% of trials with any evaluated bound below its true round failure probability. These empirical checks complement the finite-sample proof. [Tests](../tests/test_basin_coverage.py)

## Biological results

Comparison families spend a total of 0.05 per model, with the repeated yeast demonstration a separate family. Rows give conservative lower bounds, including unresolved failures.

| Model and frozen set | Samples | Unknown / unresolved | Coverage lower bound |
|---|---:|---:|---:|
| Rossini4 major cycle only | 400 | 136 / 0 | 61.13% |
| Rossini4 five quantum-verified cycles | 400 | 0 / 0 | 99.08% |
| Giacomantonio5 major cycle only | 400 | 57 / 0 | 81.93% |
| Giacomantonio5 both quantum-verified cycles | 400 | 0 / 0 | 99.08% |
| Yeast fixed point only, uniform | 1,200 | 396 / 0 | 63.51% |
| Yeast two period-two cycles only, uniform | 1,200 | 787 / 0 | 31.01% |
| Yeast combined quantum set, uniform | 1,200 | 0 / 0 | 99.58% |
| Yeast combined quantum set, stratified | 1,200 | 0 / 0 | 99.04% |
| Case Study 3, H=32 | 512 | 4 / 468 | 5.48% |
| Case Study 3, H=64 | 512 | 27 / 127 | 65.39% |
| Case Study 3, H=128 | 512 | 76 / 0 | 81.48% |
| BBM 242 quantum fixed point only | 1,200 | 852 / 0 | 26.45% |
| BBM 242 fixed point plus prior CPU cycles | 4,000 | 3 / 0 | **99.78%** |

Exact undiscovered masses were 31.25% and 12.5% for the small major-cycle subsets. For yeast they were 34.00% with the fixed point only, 66.00% with both periodic cycles only and zero for the union, using the saved exhaustive reference. The uniform stratified comparison split Whi5 0/1 equally. The separate correlated law conditioned Whi5 and SBF jointly on 00 or 11 with probabilities 0.7 and 0.3. Other coordinates were uniform. Under that law exact missing mass for the fixed-only set was 36.52%. Mixture sampling gave U=39.89% and sampling 600 per stratum with divided confidence gave U=41.92%. Correlation was preserved. Stratification did not tighten these examples at the same total draw count. Per-stratum masses, bounds and spending are in the raw logs.

The repeated yeast demo tested one periodic cycle, then both periodic cycles, then their union with the fixed point. Each round used 600 fresh draws. Failure counts were 474, 413 and zero. Spending .025, .0125 and .00625 gave upper missing-mass bounds of 82.19%, 73.03% and 0.8423%. The final round cleared the 99% coverage threshold with total spending .04375. The discovery sequence replays saved verified outputs. It illustrates fresh certification after expansion without re-running discovery.

Case Study 3 held the 17 archived identity inputs at zero. The longer horizon converted unresolved starts into recognized or unknown cycles. Fresh per-horizon cohorts were used, so their counts are not paired transitions. Batch audit wall time rose from 0.173 s at H=32 to 0.415 s at H=128. Trajectory generation and tracing took 0.131 to 0.376 s. The remaining cost includes reverification of 29 cycles, classifications and the confidence bound. Exact basin mass is unknown.

BBM 242 used the pinned catalog network with all 85 externals fixed to zero and the remaining coordinates drawn uniformly. The base set used the one verified Phase 6B.2 fixed point. The expanded set adds prior CPU-discovered cycles from Phase 5D and keeps eight distinct cycles after independent verification. Earlier draws were used only to define D. The two new audits spent .025 each for simultaneous 95% coverage confidence. The expanded set passed 99% and missed 99.9%, with an upper missing-mass bound of 0.2190%. Its 0.774 s audit included 0.762 s for ordinary drawing and tracing and 0.013 s for certification overhead. The fixed-point-only baseline remaining near 26% demonstrates why exact fixed-point search does not resolve the full basin landscape.

## Reproduction and scope

From ATLANTIS_Python in WSL Ubuntu, run PYTHONPATH=. OPENBLAS_NUM_THREADS=1 timeout 100 ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_coverage.py FIXTURE. Fixtures are rossini4, giacomantonio5, yeast, case3, bbm242, rare-control and calibration. All work is CPU-only. Model inputs, seeds, horizon, budgets, verified canonical cycles, observed counts and costs are in the results file. The sample generator and stratum weights describe a computational initial law. Conclusions are conditional on that law, exact model semantics and fresh independent draws. Phase 6C stops here.
