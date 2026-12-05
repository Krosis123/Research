# Phase 11A results

**Decision: B and C on this panel.** Exact elimination improves the calculated cost of finding one witness for a subset of the non-affine cases. In other cases, it trades fewer logical wires for a more expensive oracle. The findings support a focused comparative benchmark and reproducibility paper. A new mathematical contribution and practical quantum advantage remain unsupported.

## Frozen design and correctness

The panel was committed and pushed at 1a02c64 before evaluation. It contains 36 non-affine held-out configurations (12 new 5–8-variable networks × three periods), six affine controls and four previously used biological controls. The periods on a model share its rules. The five circuit arms use all-to-all U/CX, optimization level 0 and transpiler seed 17. The [panel](PHASE11A_PANEL.json) freezes the GPU cohort, guards and 90% ideal success target. Aer GPU 0.18.2 used cuStateVec on the RTX 4060 Laptop GPU under WSL2 with the 4 GiB budget. The existing Windows environment used Python 3.12, Qiskit 2.6.2 and Z3 5.4.1.0 for classical results and regression tests. The full suite passed all 348 tests after adding the existing Graphviz 2.38.0 installation to the test process PATH. The initial run without that PATH entry failed five Graphviz GUI tests.

- **Independent reconstruction.** Built a separate p-layer DAG from essential edges obtained by truth-table differences under the same clamps. Assigned each phase-variable pair in topological order using the original update table. Checked every omitted equation and every proper divisor. It matched ATLANTIS on the full reconstructed vectors, closure and exact-period labels across 36 configurations and 20,980 trace assignments. Full-state replay independently matched the exact cycles. Ten expanded traces exceeded the 13-bit exhaustive guard and retained the full-state and SAT comparisons.
- **Affine baseline.** Local truth-table transforms recognize affine rules and detect non-affine rules. For each d|p, a bitset GF(2) solver counts solutions of F^d(x)=x as 2^(n−rank) if consistent. Divisor subtraction gives least-period counts. A bounded listing filters shorter returns and matches independent original-rule replay. The six controls agreed, including noninvertible rules and nonzero offsets. Affine-offset p=4 has eight exact points in two orbits. The count path does not enumerate its solution space. [Affine exact-period prior art](https://arxiv.org/html/2606.30270v2)
- **Checkable SAT.** Full p-layer Z3 and feedback-projected DAG Z3 completed all 46 cases. Each had 22 exhausted cases with witnesses and 24 UNSAT cases. The independent certificate path encoded the full periodic constraints from truth tables, blocked all rotations of witnessed cycles, and used a bounded proof producer with a separate reverse-unit-propagation checker. The standalone replay verified 64 original-rule cycle witnesses and all 46 terminal empty-clause proofs, including every CNF hash, without invoking a solver. Proofs certify the full CNF. Both Z3 encodings agree with the independently verified witnesses.
- **Failed attempt.** The first proof checker rejected six cases because it did not normalize duplicate literals. A focused fix and regression assertion corrected the checker. Only the affected cases were retried. [Initial failure records](PHASE11A_CLASSICAL_INITIAL_FAILURES.jsonl)

## Reversible costs and GPU execution

| Arm | U/CX compiled | Verified on RTX 4060 | Separately CPU phase checked | Guarded or resolved symbolically |
|---|---:|---:|---:|---:|
| Full history | 45 | 10 | 4 | 1 guarded |
| Checkpoint ANF | 45 | 10 | 4 | 1 guarded |
| Adaptive checkpoint | 45 | 10 | 4 | 1 guarded |
| Feedback trace | 45 | 11 | 10 | 1 guarded |
| Exactly reduced trace | 29 | 4 | 6 | 17 resolved symbolically |

Compiled-arm records include logical gate counts, decomposed CX and total gates, depth, width-depth, preparation, diffusion, classical compilation time and allocated ancillas. The four compile guards were dense-elimination-4 p=3 (unreduced, 39 wires) and yeast p=2 (all three trajectory arms, 47 wires). All 46 circuit workers returned records, with zero timeouts. Arms outside the simulation envelope retain their compile-only label.

45 GPU arms across 11 configurations passed clean phase and one-iterate probability checks. The maximum executed width was 20 total wires, and the largest executed reduced circuit had 13. Maximum phase-amplitude error up to global phase was 1.68×10⁻¹⁶. Maximum marginal probability error was 3.61×10⁻¹⁶. Single-iterate GPU calls took 4.15–94.17 ms, excluding compilation. Observed whole-device peaks were 1,528–1,776 MiB, with an increase of up to 104 MiB above the first observed sample in the monitoring window. These are device-wide nvidia-smi samples, with neither allocator attribution nor sub-sample peak resolution. The one-iterate protocol checks execution and correctness. It does not measure repeated time to first verified witness.

## What improved and what failed

- **Matched search target.** Six of 16 positive held-out configurations beat the cheapest compiled comparator gate budget by at least 25%. The other ten tied, and the median ratio was 1.00. The reduced trace won 10 of 15 positive pairings against the unreduced trace alone. That comparison gives a more favorable view than comparison against the compiler portfolio.
- **Source of the savings.** Every primary win chose zero Grover rounds in both arms. The savings arise from the increased witness fraction and decreased preparation width after classical reduction. The same six beat the best comparator in a separate calculated sensitivity test forcing exactly one Grover iteration per attempt. Four share one modular family at period three. In modular-2 p=3, reduction changes search/total wires from 6/26 to 4/11 and CX from 1,778 to 1,684 relative to the cheapest primary comparator. Relative to that case's 14-wire trace it increases CX from 1,296 to 1,684. This is a Pareto trade-off.
- **Counterexample.** Dense-elimination-4 p=3 eliminates 16 of 24 feedback coordinates and yields eight search and 19 total wires. The adaptive trajectory comparator also searches eight bits and uses 34 total wires. The reduced oracle has 139,322 CX versus 5,482 CX for the trajectory arm. Both are compile-only. Yeast p=2 increases from 64,328 CX to 73,800 CX at the same 20 total wires and search width.
- **Predictors.** Larger cut, syntactic DAG size and fan-in were associated with worse ratios in the 16 pooled positive comparisons. Eliminated-coordinate count agreed with a larger ratio in 30 of 67 untied pairs, and substitution products in 30 of 68. Local algebraic degree had no untied comparisons. Cases share rule families and periods, and the observations are unadjusted. Shared-expression counts are representation-dependent. These data provide no validated general selector, structural threshold, or stronger mathematical criterion than matched amplification with measured circuit costs.
- **Classical baseline.** Optimized original-rule vector enumeration took 0.11–10.13 ms and returned every exact witness. Full SAT including construction and replay ranged 4.58–45.72 ms and FVS DAG SAT 0.47–40.60 ms. Certificate costs are timed separately. These measurements are different from the GPU's single-iterate timer. The evaluated scope supplies no end-to-end advantage. [White-box QiGA assessment and prior art](STRUCTURAL_CIRCUIT_COST_ANALYSIS.md)

Keep the provisional manuscript on hold. A comparative paper should lead with observed trade-offs, zero-query attribution and independently checkable classical results. A more substantial mathematical investigation would need a predictor that generalizes beyond these families and predicts actual oracle cost before synthesis.

## Reproduction

From ATLANTIS_Python set PYTHONPATH=. and run workers sequentially. Use the existing isolated environment with Z3, NumPy and Qiskit for classical baselines. Choose an output path outside Git.

    python tools/run_phase11a.py docs/PHASE11A_PANEL.json classical /tmp/PHASE11A_CLASSICAL.jsonl
    python tools/verify_phase11a.py docs/PHASE11A_PANEL.json docs/PHASE11A_CLASSICAL.jsonl

Use the audited WSL Aer environment with CUDA and OPENBLAS_NUM_THREADS=2 for the GPU study. The driver enforces a hard per-case wall limit of 120 s.

    python tools/run_phase11a.py docs/PHASE11A_PANEL.json gpu /tmp/PHASE11A_CIRCUITS.jsonl
    timeout 60s python tools/phase11a_qiga.py docs/PHASE11A_PANEL.json dense-elimination-1-p1

For the figure and summary, copy the two JSONL inputs to a scratch directory and pass it to tools/summarize_phase11a.py using Matplotlib. Proof replay accepts the same panel text with Windows or Linux line endings. The historical records retain the raw SHA-256 of the original mixed-newline panel checkout.

[Machine-readable summary](PHASE11A_SUMMARY.json) · [Circuit records](PHASE11A_CIRCUITS.jsonl) · [Classical records and certificates](PHASE11A_CLASSICAL.jsonl) · [Circuit comparison figure](PHASE11A_CIRCUIT_COST.pdf) · [Break-even argument](STRUCTURAL_REDUCTION_BREAK_EVEN.md)
