# Phase 9B | Reduced coherent oracle

## Construction and cost

Input consists of the independent trace coordinates. The compiler substitutes the eliminated definitions into the remaining consistency equations and the whole-trace maximal-divisor comparison banks. It then writes each small block of ANF polynomials into clean work bits. A controlled X writes whether the block is all zero into an equality flag. Reversing the block write restores its temporary bits. Divisor banks reuse comparison workspace and produce one flag each.

The oracle applies a sign when all consistency blocks are zero and every divisor bank has a nonzero comparison. It reverses all flag construction. On the search basis it implements `|y,0⟩ ↦ (−1)^P(y)|y,0⟩`, and hence the same operation on arbitrary coherent input amplitudes by linearity. Verified suppression applies a second sign on an admitted label so it cancels only there. No terms are synthesized from enumerated marks. The production and Phase 9A oracle paths remain separate.

For block size `b`, let `m` be the number of retained consistency rows and `m_d` the retained row count for divisor `d`. The ancilla count is the largest actual block size, plus `ceil(m/b)` residual flags, plus the largest `ceil(m_d/b)` shared comparison bank, plus one divisor flag per nontrivial bank. A constant-true predicate uses one marker bit. Native gate work is linear in total emitted monomials and block work for a fixed gate model. Transpiled CX work depends on control arities and target decomposition. The circuit report records both logical dimensions and compiled operations. Classical witness reconstruction costs a pass over the stored definition terms and the original-rule replay. Reprojecting all rotations is a classical post-measurement operation, included in verification timing.

The smaller search space holds the same marked rotations. A nominal BBHT count scales with `sqrt(2^r/M)` for positive `M` under ideal assumptions. The resource accounting includes reduction, rule-equation generation, complete uncomputation, amplitude amplification, and independent verification. End-to-end classical enumeration uses these same coordinates. Processing time is particularly important when elimination already leaves only a few labels.

## Rare-event accuracy admission

Choose an event and a relative-error tolerance before reading approximate results. This pilot uses 25 percent. With an exact event probability `p`, accept the tested estimate `p̂` only if `|p̂−p|≤0.25p`. Without exact data, a certified total-variation bound `δ` implies `|p̂−p|≤δ` and `p≥max(0,p̂−δ)`. Require `δ≤0.25 max(0,p̂−δ)`. If the event lower bound vanishes, a positive uncertainty fails admission.

For a sequence of exact normalized pure-state truncations with certified discarded weights `w_j`, the telescoping trace-distance bound is at most `sum sqrt(w_j)`, plus any independently certified numerical error. Measurement cannot increase trace distance. The earlier adaptive compression diagnostics estimate this under ideal local truncation and do not provide a finite-precision certificate. Convergence between the capped and uncapped results is useful for screening and locating problematic events, but agreement alone does not give a rigorous error bar. The API rejects uncertified results when there is no exact event reference, even if the estimated state norm or aggregate success mass looks acceptable. [Existing compression bounds and limitations](GPU_PHASE4D_CHECKPOINT.md)

Regression cases cover Gaussian and nonlinear equivalence over all labels of small systems, seeded random systems, budgets, rotation replay, arbitrary complex phases, ancilla cleanup, inverse behavior and confidence admission. [Structural proof](STRUCTURAL_SEARCH_REDUCTION.md)
