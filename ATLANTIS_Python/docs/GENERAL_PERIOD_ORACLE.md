# Phase 9A | General exact-period oracle

## Exact return and divisor exclusion

Let `F` be the deterministic synchronous map after application of explicit clamps. If `F^p(x)=x`, the least positive return time `d` divides `p`. Write `p=ad+b` with `0≤b<d`. Iterating the return gives `F^p(x)=F^b(x)`, so minimality forces `b=0`. Every proper divisor `d` of `p` divides at least one `p/q`, where `q` is a distinct prime factor of `p`, since some prime divides `p/d`.

The exact predicate is therefore `F^p(x)=x` and `F^(p/q)(x)≠x` for every distinct prime `q` dividing `p`. Period one uses only the return. The comparison periods are 2 and 3 for period 6, and 4 and 10 for period 20. Testing all proper divisors is redundant.

## Feedback trace construction

Fix the proposed feedback sequence `z_0,...,z_(p-1)`. The remaining dependency graph is acyclic. In its topological order, compute every non-feedback variable at every phase from the previous phase's regulators, using the proposed feedback values whenever needed. All non-feedback predecessors have already been reconstructed for every phase. The resulting full periodic trace is unique for the candidate feedback trace. Its omitted feedback equations are exactly the residuals checked by the oracle. Thus zero residuals are equivalent to a full legal cyclic trajectory.

Rotating the candidate and then reconstructing gives the same full orbit with rotated time indices by uniqueness. The feedback trace is invariant under a shift precisely when the full trace is invariant. To reject period dividing `d=p/q`, check equality of every feedback bit in frames `t` and `t+d` for `0≤t<p-d`. Since `d` divides `p`, equality across these consecutive blocks implies equality also across the wrap. Equality of just one feedback frame is insufficient because a non-feedback node can carry delayed information.

The oracle computes equality flags from bounded residual blocks. It also computes one equality flag per maximal proper divisor, reusing the temporary comparison bank for each divisor. The sign flip requires all residual-completion flags to be one and every divisor-equality flag to be zero. Each comparison uses a reversible XOR into clean workspace and its inverse. Classical projected SAT uses the same whole-trace exclusion property and an independent original-rule replay of solver witnesses.

## Direct checkpoint construction

A clean update writes `(x,y) → (x,y ⊕ F(x))` using original Boolean rules, with reusable ancillary bits returned to zero. This is reversible even when `F` is many-to-one. To write `F^t(x)` into an existing target, allocate a clean midpoint, write `F^a(x)` with `a=floor(t/2)`, recursively write `F^(t-a)` from that midpoint into the target, then reverse the midpoint computation. The induction establishes the same XOR contract for every `t` with clean scratch. The update-call recurrence is `C(1)=1` and `C(t)=2C(floor(t/2))+C(ceil(t/2))`. For powers of two this is `t^(log2 3)`. A full-history write needs `2t-1` calls and keeps a linear chain. The complete phase oracle charges four write computations per tested time, including replay of the whole flag-compute circuit in reverse. [Reversible simulation time/space bounds](https://arxiv.org/abs/quant-ph/0101133)

Both designs implement `U† S U`. The reversible `U` computes the comparison flags, `S` applies the sign conditioned on the exact predicate, and `U†` restores every ancilla. Suppression adds a second sign only at a measured and independently verified rotation label that also satisfies the current predicate. The two phases cancel on that label. The verifier replays the original update rules, canonicalizes the cycle by its lexicographically smallest rotation, and returns all rotation labels for exclusion. Nothing is suppressed using a precomputed marked list.

## Admission and verification

The opt-in research API supports periods 1–20, trace search widths through 24 for construction, and bounded classical trace enumeration through 20 bits. Dense execution uses the separate pilot envelope. The stable desktop coherent mode and its original period guard remain unchanged. Regression tests cover multiple proper divisors, complex superpositions, inverse behavior, controlled relative phase, clean workspace, fixed inputs, SAT agreement and rotation suppression. The measured backend and failure statuses are in the [Phase 9A results](PHASE9A_RESULTS.md).
