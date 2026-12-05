# Structural reduction break-even

## What is held fixed

All arms seek one independently verified orbit of specified least period p. An orbit has p phase-labelled representatives in each of the four positive-width bijective formulations. For a frozen endpoint, K = p times the number of eligible orbits. An unreduced trace or a separate formulation that intentionally changes multiplicity must use its own K. This comparison concerns periodic points, while basin mass uses an initial-state probability law and trajectory resolution. A reduced search label cannot be used as an original biological initial-state draw.

For a search space of s bits let N = 2^s and λ = K/N. For j Grover rounds from a fresh uniform state, the ideal hit probability is P(j) = sin²((2j+1)asin√λ). For target q, the number of independent attempts allowed at that fixed j is m(j) = ceil(log(1−q)/log(1−P(j))), with one for P(j)=1, and infeasible when P(j)=0. The frozen protocol uses q=0.9, j=0 through the first peak rounded up, with a cap of 4,096. It chooses the least worst-case gate budget for those schedules. This is a retrospective resource estimate with the true label count. The executed circuit is always one iterate, independent of K. Failed bounded search provides no zero-solution guarantee.

Let Pₛ denote the native state-preparation gate count, O the clean phase-oracle gate count including uncomputation, and D the diffusion gate count. The budget is m(j)(Pₛ+j(O+D)), excluding measurement and classical costs. The runner also records m(j)j oracle calls, CX at the selected gate-optimal schedule, and the additive serial depth upper bound. Stopping at the first verified hit gives a different expected-work objective. Neither objective covers exhaustive enumeration of all attractors. [Boyer et al., Theorem 3](https://arxiv.org/pdf/quant-ph/9605034) · [Brassard et al.](https://doi.org/10.1090/conm/305/05215)

## Break-even and limits

In the common rare-mark, large-N limit for one witness, target-matched amplification scales as √(N/K). Ignoring setup and holding scheduling constants fixed, reduction wins on gate cost roughly when

    (O_r + D_r) / (O_b + D_b) < √[(2^s_b / K_b) / (2^s_r / K_r)].

When K is equal the right side reduces to 2^((s_b−s_r)/2). The exact finite metric above handles high marked fractions, integer rounding and schedules with zero iterations. A gate ratio gives no wall-time guarantee. In an uncached comparison add symbolic preprocessing, compilation, per-attempt preparation/verification and actual evolution time. The width guard changes which arms are comparable. At w wires the provisional working estimate is 48·2^w bytes, distinct from state-vector payload 16·2^w and sampled device-wide use.

The finite-budget expression is an application of the amplitude-amplification success law. The width formulas are implementation-specific and the success law is established. A criterion stronger than break-even would predict residual synthesis cost, symbolic explosion or admission from structure without first measuring the gates that determine the relationship. The panel tests diagnostic features without fitting a rule. A short post-substitution form is descriptive and can arrive too late to avoid expensive synthesis.

Even one eliminated input can increase expanded expression size dramatically. For example, replacing a Boolean variable constrained to OR of m inputs in a residual condition can replace that variable by 2^m−1 expanded GF(2) monomials. A Boolean OR DAG for the same expression uses m−1 ORs. This illustrates dependence on the representation and the chosen schedule. Fan-in, FVS size, period, algebraic degree and number of eliminated variables alone say little about cancellations, common subexpressions, or multi-control implementation. The example is a basic Boolean identity and supplies no new lower bound for all reversible circuits.
