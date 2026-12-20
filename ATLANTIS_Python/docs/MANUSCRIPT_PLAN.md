# Manuscript plan

## Central claim

Exact periodic feedback-trace reduction can make selected coherent attractor predicates small enough to simulate on a commodity GPU. The gain comes from the regulatory structure and applies on both sides of the classical–quantum comparison. The paper's contribution is the implemented and tested workflow, its proof of predicate equivalence, and an evidence-based account of where reductions and amplification help or fail. [Claims matrix](CLAIMS_EVIDENCE_MATRIX.md)

## Candidate titles

1. Feedback-Reduced Coherent Attractor Search in Synchronous Boolean Networks
2. Exact Periodic Oracles for Boolean Regulatory Networks and Their Classical Baselines
3. When Structural Reduction Helps Quantum Attractor Search

## Research questions

1. When does a conditioned periodic feedback trace yield a smaller clean phase oracle after exact constraint elimination?
2. Does that reduction help a bounded coherent algorithm beyond what the same structure gives SAT, enumeration or ordinary trajectories?
3. Under which transient and target-period conditions does amplitude amplification improve the probability of independently verified rare-basin discovery?
4. How much original-law basin mass do verified discovery sets cover after a fresh, conservative audit?

## Abstract outline

- **Problem.** State dimension and update structure constrain coherent Boolean attractor search. Apparent gains can also come from counting cycle states, using cached probabilities or exploiting structure available to a classical solver.
- **Method.** Give the exact periodic-trace projection and reconstruction, clean phase oracle, independent original-rule replay and explicit ideal-query/cold-runtime accounting. Use frozen sets for the separate coverage endpoint.
- **Results.** Show the 12-wire conditioned fixed-point example, the executed 19-wire yeast period-two result and the favorable 12-wire synthetic period-20 control. Show a synthetic proposal-budget benefit and the matched cold and classical results. Keep compiled failures and numerical rare-event failures visible.
- **Conclusion.** The method supports exact coherent simulation in selected structured cases. Practical and physical advantage remain unestablished. Negative results identify where model, predicate and accounting choices determine the outcome.

## Paper structure and evidence placement

| Section | Main paper | Supplement or omit |
|---|---|---|
| Model and endpoint | Synchronous dynamics and fixed inputs, original variables versus search and workspace wires, identity discovery versus basin coverage | Full manifests and import conventions in supplement. Omit the claim of demonstrated 400–500-gene coherent execution. |
| Structural reduction and oracle | Trace bijection, proper-divisor test, exact reversible phase and uncomputation | Full gate identities, compilation profiles, workspace bounds and all fixture replays in supplement. |
| Hardware and methods | Explicit GPU verification and matched classical baseline design | Fresh parity, library locks, timing methodology, u/CX versus native counts, status for rejected and compile-only jobs. Omit historical timings lacking a matched endpoint from comparative plots. |
| Case studies | BBM 242 conditioned fixed point, yeast period two, synthetic affine period 20 and one nonlinear rejection | Earlier GPU and hybrid pilot series, complete period tables and local 760-bit results in engineering supplement. |
| Rare-basin experiment | Equal proposal success, cold limits, exact structural competitors, delay false positives and return-witness sensitivity | The 128 logical-update proxy with its assumptions, all seeds and Wilson intervals, warm cache sensitivity and CUDA subset. Keep absolute time and query equivalents on different axes. |
| Coverage and limitations | Declare and freeze the law and sets. Use BBM 242 to show period-limited discovery can have low coverage | Strata, round confidence spending and epidermis valid-level validation in supplement. Report unresolved/missing results and young proof claims explicitly. |

## Review readiness

Proceed to an external mathematical and artifact review as a bounded methods study. Scientific priority before submission is independent reproduction of the core GPU and classical results with export checksums, then source-semantics review of the large biological cases, then a focused literature review of the specific combination of exact feedback reconstruction and coherent periodic marking. Formal proof certification for bounded SAT and finite-precision tensor certificates would strengthen claims in those sections. The current cache design, thin cold replication and limited biological held-out transfer rule out a speedup headline. Acknowledge the difference between a static single-device study and a platform-independent performance result. [Reproduction guide](REPRODUCIBILITY_GUIDE.md) · [Final experimental audit](FINAL_EXPERIMENTAL_AUDIT.md)

Phase 9D closes with the audit and these review materials. Major algorithm development remains paused.
