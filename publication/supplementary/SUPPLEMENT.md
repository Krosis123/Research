# Supplement to Feedback-Reduced Coherent Attractor Search

## Reconstruction and rotation

Let G contain every essential conditioned dependency. Removing a feedback vertex set S leaves a DAG. Compute each remaining vertex's entire p-frame time vector from the previous phase of its parents in topological order. Induction proves uniqueness because every parent is a clamp, a given trace coordinate, or an earlier complement vertex. Retaining an extra edge may increase cost. Removing an unwitnessed real dependency breaks the proof. Every closed full-state trajectory projects to a consistent trace. The omitted feedback equations guarantee closure after extending the trace.

On a closed orbit every return lag is a multiple of least period d by division with remainder. If d divides p and d<p, choose a prime dividing p/d. Then d divides the maximal proper divisor p/q. Identity of a shifted trace implies identity of its full extension by uniqueness. A least-p orbit has exactly p distinct phase labels. Projection and algebraic reduction preserve that multiplicity; verification canonicalizes rotations.

## Exact elimination and a reversible circuit

Work in the square-free Boolean quotient ring. XOR row addition is invertible and preserves common zeros. Whenever z_i occurs only as the linear monomial z_i in an equation, write z_i=h with h independent of z_i. For every other equation and every divisor comparison, substituting h gives exactly its value on the lifted input. Every full solution projects to a reduced solution, and every reduced solution has exactly one lift. Compose this bijection and reverse the sequence of definitions to reconstruct. Empty satisfying assignments and contradictions are separate zero-dimensional cases. Product and term caps bound attempted symbolic work; the transformation supplies no promise of compression.

A monomial controls an X into an XOR target. Compute scratch clauses, phase the joint valid pattern and reverse the computation. Marking leaves the work bits unchanged, so inversion returns them to zero. An excluded rotation must receive a correction only if its predicate is valid; duplicate labels would undo suppression. Full-history circuits retain each state. Checkpoint XOR writers recover intermediate states, XOR into a destination and reverse the prefix. Factored and decision lowering can trim symbolic or width costs while increasing gate work. Report gate basis, total wires, search wires, depth, scratch, compile status, backend execution and replay separately.

## Probability-error and coverage proofs

A normalized canonical split truncates squared mass w. Orthogonal Schmidt terms mean the retained state overlaps the previous one by sqrt(1-w); pure-state trace distance is sqrt(w). Under common exact unitary evolution the distance is invariant, and the next truncation adds at most its own sqrt(w) by the triangle inequality. The accumulated bound limits every measurement event's absolute error. Relative error needs a positive certified lower bound on exact mass. Finite-precision QR/SVD and finite sampling are distinct error sources. A numerical diagnostic or empirical event match cannot replace that guarantee.

Freeze cycle identities before drawing the fresh audit. Each unresolved path or outside cycle counts as a miss. Its indicator dominates truly undiscovered membership, so the finite-horizon miss probability bounds uncovered basin mass. Conditioned on fixed choices and iid starts the miss count is binomial. Test inversion gives an upper confidence limit u. At zero misses, (1-u)^m=alpha; at all misses or zero draws set u=1. For disjoint strata with known normalized weights, simultaneous upper limits yield their weighted sum by a union bound. Unsampled strata contribute full weight. Fresh adaptive rounds can spend alpha/2^j, fixed before each draw. Choosing a freeze based on the audit it will be scored against invalidates this evidence.

## Artifact and command map

Use ATLANTIS_Python as working directory, PYTHONPATH=., the pinned environments in docs/EXTERNAL_REVIEW.md, and sequential GPU execution with a 4 GiB working budget.

| Claim | Raw data | Reproduction |
|---|---|---|
| Phase-labelled affine period-20 reduction, wire counts and verified cycles | docs/PHASE9B_MATRIX.jsonl, affine_4x5 / reduced | timeout 285s python tools/benchmark_reduced_trace.py matrix matrix.jsonl. Repeat with classical for SAT and reduced enumeration. |
| Conditioned fixed-point width and replay | docs/GPU_FEEDBACK_ORACLE_RESULTS.jsonl, bbm242 | timeout 130s python tools/benchmark_feedback_oracle.py bbm242; held inputs zero |
| Yeast exact-period search | docs/GPU_PERIODIC_FEEDBACK_RESULTS.jsonl | timeout 230s python tools/benchmark_periodic_feedback.py budding-yeast-taoma15 cached --native |
| Matched cold timings and rare hits | docs/PHASE10A_COLD.jsonl | python tools/replicate_review_benchmarks.py review-cold.jsonl --model external-models/cancer183.bnet; per-worker 150-second limit |
| Terminal false positive marks | docs/PHASE9C_PANEL.jsonl, aer-delay-short | timeout 285s python tools/benchmark_rare_basin_search.py aer delay-short delay.json |
| MPS selected-event failure | docs/PHASE9B_TENSOR.jsonl, phase9a_rare_replay | timeout 285s python tools/benchmark_reduced_trace.py tensor tensor.jsonl in the cuTensorNet stack |
| BBM 242 simultaneous coverage | docs/GPU_FINAL_BIOLOGY_RESULTS.jsonl | tools/benchmark_final_biology.py bbm242; original settings and runner details in docs/GPU_PHASE6E_CHECKPOINT.md |
| Compiler resources | docs/GPU_PHASE5D_CHECKPOINT.md and its linked JSONL | Match yeast horizon two, four outputs and basis. Use named historical compiler drivers. |
| Backend parity and coverage calibration | docs/PHASE9D_GPU_PARITY.json and docs/GPU_BASIN_COVERAGE_RESULTS.jsonl | timeout 90s python tools/validate_aer_gpu.py parity.json; timeout 100s python tools/benchmark_coverage.py calibration |
| 760-bit threshold-valid hybrid execution | docs/PHASE8D_VALIDATION.json and docs/EPIDERMIS2D_THRESHOLD_INPUTS.json | tools/validate_multivalued_bnet.py with exact export and manifest; see checkpoint docs/MULTIVALUED_ENCODING_VALIDATION.md |

Phase 10A contains all seven groups and ten repeats per group. Sink trials use 51000–51009, and the matched cancer start is fixed by seed 8317 with horizon 64. Full process elapsed time includes interpreter startup, while protocol timers specify measured computational work. Phase 9C inputs, discovery/audit seeds, caps and intervals are in its results report. The Phase 10A review archive retains full Phase 9C event histories. The publication figures are reproducible with ATLANTIS_Python/tools/make_review_figures.py, including rejected markers and interval distinctions.

## Rejected and constrained experiments

The nonlinear period-20 fixture exceeded symbolic terms; the 20-variable rotation control reached a compile-only or resource-rejected outcome. Yeast period-three compiled in a scoped design and does not establish execution. Yeast terminal and return-witness symbolic composition exceeded product caps. BBM 084 failed a Phase 9C width guard and BBM 133 had no novel basin. Fixed truncation distorted selected event probabilities. Phase 9C warm quantum samples reused probability laws, and cold Phase 10A repeats share one driver and host. A logical update score excludes gates, compilation, diffusion and orchestration. The biological audit bounds sampled basin mass, not completeness. Paths and selection criteria remain available in the original phase records.
