# ATLANTIS quantum research — supervisor summary

2026-12-27

**Recommendation.** Retain the validated GPU simulator and the full ATLANTIS scope: deterministic trajectories, attractors, basin and fate statistics, and stochastic landscapes. A hybrid using quantum amplitude estimation (QAE) for a specified basin probability is the strongest quantum candidate. It saved transition queries at two tested precisions, but none of the audited workloads established a gate-level crossover against a strong classical baseline. The comparison follows the Pathwise Lasso paper by charging state preparation, oracle construction and inverse calls, and output extraction. [Pathwise Lasso](https://arxiv.org/pdf/2612.05447v1) · [Architecture decision](quantum-architecture-checkpoint.md)

## What was validated

Native cuStateVec executes batches of local reversible Boolean circuits on basis states. The host prepares assignments, reconstructs synchronous successors and verifies cycles. The 1,087-variable *E. coli* benchmark includes 924 verified coding targets and uses at most 12 wires per submitted circuit, with 1,879 native gates across the compiled local bodies and maximum local depth 25. The v1.01 compatibility panel independently replayed 25,662 transitions across 38 configurations. These runs establish simulation scale and agreement with the regulatory rules. Coherent evolution was tested separately on smaller networks. [Scaling and case evidence](https://github.com/Krosis123/Research/blob/quantum-case-benchmarks/ATLANTIS_Python/docs/atlantis-tison-replication/SCALABILITY_RESULTS.md) · [v1.01 validation](https://github.com/Krosis123/Research/blob/quantum-case-benchmarks/ATLANTIS_Python/docs/quantum-case-replication/V101_VALIDATION.md)

Replication recovered all seven yeast attractors, the archived yeast probability vector and the deterministic MCF-7 attractors under all eight conditions. It also replayed the archived colorectal and HCT-116 cohorts. In triple-treatment MCF-7, two apoptotic attractors account for 71.88% of starts. The selected attractor alone has 35,271 of 65,536 starts, identified exactly by a five-update marker. In colorectal, a four-variable signature separated the selected cycle from the archived rivals, but replayed SAT witnesses refuted it as a basin marker. [Biological replication](https://github.com/Krosis123/Research/blob/quantum-case-benchmarks/ATLANTIS_Python/docs/atlantis-tison-replication/CASE_STUDY_REPLICATION.md) · [MCF-7 certificate](qae-basin-resource-checkpoint.md) · [Colorectal counterexamples](early-basin-marker-checkpoint.md)

## From queries to resources

With matched input laws and confidence, trajectory sampling uses (O(H/\varepsilon^2)) transition evaluations for a bounded basin probability and QAE uses (O(H/\varepsilon)) coherent calls including inverses. For a witness class of mass (p\), classical sampling uses (O(H/p)) evaluations and amplitude amplification uses (O(H/\sqrt p)) calls before verification. Fixed-point search has the usual square-root black-box gain, but SAT and feedback reductions change the comparison when rules are explicit. Classical successor caching can enumerate the full state graph in one transition query per state. A search or scalar estimate still leaves the work of extracting complete cycle lists, per-start assignments or a ranked landscape. [Query analysis](quantum-feasibility-checkpoint.md) · [Matched workflow](quantum-architecture-checkpoint.md)

| Archived circuit or resource budget | Gates | Toffolis | Depth | Logical wires |
|---|---:|---:|---:|---:|
| Coherent MCF-7, 10-update writer, verified on all 65,536 amplitudes | 10,089 native | — | 8,887 native | 176 |
| MCF-7 QAE, shared writer, error 0.01 at 95% confidence | 860.7M elementary | 57.27M | ≤80.74M | 74 |
| MCF-7 QAE, BDD writer, same accuracy | 106.6M elementary | 6.84M | ≤15.23M | 588 |
| Colorectal, one compiled step-four surrogate phase oracle | 13,945 elementary | 768 | 1,914 scheduled | 919 |
| Noisy yeast occupancy QAE, error 0.01 at 95% confidence | ≤2.064B elementary | 35.88M | ≤295M | 5,002 |

QAE rows are logical budgets, with total gates across runs and maximum coherent depth per run. They exclude routing and error correction. The noisy yeast estimate also incurs rotation synthesis, with a leading typical T-count on the order of 50 billion. [Compiled MCF-7 writer](https://github.com/Krosis123/Research/blob/quantum-case-benchmarks/ATLANTIS_Python/docs/atlantis-tison-replication/raw/coherent-mcf7-h10.json) · [MCF-7 budgets](qae-basin-resource-checkpoint.md) · [Colorectal oracle](early-basin-marker-checkpoint.md) · [Yeast budget](quantum-architecture-checkpoint.md)

At 0.01 error, MCF-7 QAE used 35,770 projected transition layers versus 71,970 for sampling without replacement. Even the cheaper BDD quantum writer exceeded the classical gate budget, and exact counting on the same 563-node diagram already returned the answer. For noisy ATLANTIS, both sides can sample local Bernoulli updates without building the dense matrix. The quantum circuit still pays for coherent history, reflections and synthesized rotations. [Classical comparisons](qae-basin-resource-checkpoint.md) · [Stochastic kernel](quantum-architecture-checkpoint.md)

## What could change the decision

- **Requirements that persist.** A many-to-one regulatory map needs a reversible embedding that preserves enough information for inversion. An eventual-basin claim needs a settling, tail or invariant certificate. Explicit classical outputs take work proportional to the information returned. Generic trajectory iteration and arbitrary empirical cohort loading have no known free shortcut.
- **Costs that can change.** Full history registers, Toffoli ladders, checkpoint schedules, local rotation banks and the chosen QAE schedule are implementation choices. A compact legal input law, smaller exact dependency cones, cheaper reflections or a specialized evolution algorithm could lower costs. Fault-tolerant hardware would also need enough logical width, depth and T throughput. A crossover requires a useful workload where the quantum oracle is cheap and the same reductions leave exact or optimized classical counting expensive. [Resource tradeoffs](quantum-architecture-checkpoint.md)

**Questions for supervisor guidance**

1. Which original ATLANTIS model, initial-state law and basin or fate probability would make a scalar quantum result scientifically useful alongside the classical landscape and cycle outputs?
2. Should the theoretical contribution target a provable separation on a structured Boolean-network family, or a resource bound that explains when exact classical methods erase the advantage?
3. What logical width, coherent depth and T budget should a candidate meet before implementation is justified, and which classical baselines should it be required to beat?
