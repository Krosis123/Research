# Publication decision

**Recommendation: reframe the manuscript around a different contribution. Do not submit the current methods-led version.** A scoped benchmark or artifact paper could be justified if independent reviewers agree that the panel isolates a useful computational question. A new algorithm or quantum-speedup manuscript is unsupported by the current record.

| Category | Assessment |
|---|---|
| A. Potentially original mathematical contribution | Unsupported for current claims. The periodic-trace map is equivalent to classical phase expansion plus feedback reconstruction. Divisibility, functional substitution, clean reversible compilation and unknown-count amplification are established. Prior reduced-space Grover work already combines parity elimination and reversible residual checking. [Mandrà et al.](https://arxiv.org/abs/1512.00859) |
| B. Distinguishable computational methodology | Limited to the implementation. The inspected quantum GRN works use different search spaces and predicates. This combination may distinguish a software artifact, but the composition supplies no new structural theorem or competitive method claim. |
| C. Original experimental or benchmarking contribution | Strongest candidate. Matched controls, independent replay, edge cases, exact failures and explicit end-to-end cost accounting are useful if positioned as an artifact or comparative study. The panel and host scope limit generalization. |
| D. Primarily reproduction and engineering | Substantial component. Credit adapters, provenance, reproducibility and device checks on their demonstrated scope. |

Lead with a question about when structural reduction changes total coherent resource requirements and how those changes compare with classical access to the same rules. Use the affine period-twenty example as a correctness check beside the nonlinear guard failure. Preserve the conditioned biological results and limits. Give classical baselines and failure modes the same prominence as proposal gains.

Before review, seek independent verification of the equivalence and a second-machine timing run, or state the one-host limitation. Add or clearly identify the absent affine counting and proof-aware classical SAT baselines. The PRX white-box algorithm is relevant prior art and was not benchmarked here. A venue requiring a new theorem is a no-go on these claims. The [ranked gaps](UNEXPLORED_RESEARCH_GAPS.md) are separately approvable possibilities.

An earlier combined coherent implementation may yet be found. A broader forward-citation census, paywalled works and code-only artifacts remain incompletely assessed. These gaps do not overturn the demonstrated equivalences. The existing manuscript and audited results are preserved.
