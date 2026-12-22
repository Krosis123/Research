# Structural follow-up findings

## Equal-workload yeast replay

The two prior yeast records implement the same clean writer, on the same 15 named initial and 15 terminal rails:

    |x>|y>|0> -> |x>|y XOR F^16(x)>|0>.

Here F is the published-source synchronous yeast rule map in the declared context. The shared writer retains interned temporal subexpressions and reverses them after writing the target. The balanced writer keeps at most four full-width intermediate states live, repeatedly erasing and recomputing them. These are two implementations of one output contract.

All occupied basis indices were remapped and checked independently against the original Boolean equations. The H/S preparation spans every input label with explicit relative phases. Across three runs each, both writers verified all 32,768 complex amplitudes, with errors near 10⁻¹⁸ and zero scratch leakage. The full-history comparator also passed.

| Writer | Total wires | Native gates | Allocator-reserved bytes | Warm gate time, median |
|---|---:|---:|---:|---:|
| Shared | 240 | 3,535 | 2,961,920 | 3.01 ms |
| Balanced checkpoint | 90 | 9,315 | 2,671,104 | 5.58 ms |
| Full history | 255 | 3,565 | 2,964,480 | 3.02 ms |
| Weighted temporal cone, one replay | 90 | 8,667 | 2,632,704 | 5.21 ms |
| Weighted temporal cone, one replay | 120 | 5,243 | 2,427,904 | 3.04 ms |

The latest benchmark selected the faster warm shared writer. The width increase records a schedule choice. Runtime and memory are different objectives. The sparse engine carries r prepared input wires as 2^r amplitude entries and a multiword basis index per entry. Its state component grows as O(2^r ceil(W/64)), with W the logical width. Its execution for admitted monomial suffixes visits O(2^r G ceil(W/64)) index words in the worst case for G gates. This explains why a 2.67× wire decrease reduced the measured allocator pool by about 10% and did not halve gate time. The 4 GiB GPU budget covers the working allocation, and sampled device-wide usage includes other processes. General interference gates are outside that sparse suffix contract. [Original audit](../../final-quantum-audit/README.md)

## Weighted temporal-cone checkpointing

For a target set T at horizon h, define C_h = T. For t from h−1 down to zero, let C_t be the union of the original conditioned rule dependencies of C_(t+1), computed from the supported reversible lowerings after constant substitution. Given C_t at time t, one step computes C_(t+1) exactly. Induction gives the same projected terminal state as applying the full map. Rules depending on zero inputs contribute constants. All rule writers XOR into their destination and return rule scratch to zero.

Let w_t = |C_t|, c_t be the one-step native gate count, b the usable intermediate register budget, and A(i,j,b) the best clean gate count in the recursive split family for an interval. The compiler uses

    A(i,i+1,b) = c_i
    A(i,j,b) = min over i < k < j, w_k <= b:
               2 A(i,k,b-w_k) + A(k,j,b-w_k).

A split reserves w_k wires, computes the midpoint, writes the right endpoint, and applies the left inverse. The two subcalls share the other free wires and reusable rule scratch. Induction proves the clean XOR contract for arbitrary destination y. Retaining a midpoint during both children requires its full width, and child gate counts add with the left counted twice. Therefore the recurrence is optimal within this stated recursive family, under the fixed one-step lowering cost model. The natural table has O(h² b) states and O(h³ b) time. Endpoints and common rule scratch are added to the peak. This bound does not assert optimality over arbitrary pebblings, general Boolean synthesis, transpiled CX costs, or elapsed GPU time.

At the same 90-wire cap, 8,667 vs 9,315 gates is a verified **6.96% native-gate reduction** for this full yeast writer. At 120 wires the weighted choice trades more storage for 5,243 native gates. At a tight cap the planner can reject. At a generous cap it can match an existing schedule with the same gate cost. The 240-wire comparison leaves 3,531 weighted gates versus 3,535 shared. Moderate Pareto gains here justify further held-out testing. They do not establish a new reversible-pebbling theorem. Temporal projection, ANF support simplification, clean inverse computation and reversible pebbling all have prior art. The measured adaptation is explicit nonuniform slice sizing and gate-optimal split selection within a GRN writer family. [Bennett](https://mathweb.ucsd.edu/~sbuss/CourseWeb/Math268_2013W/Bennett_Tradeoffs.pdf) · [Space-constrained reversible compilation](https://arxiv.org/abs/1510.00377) · [XOR-AND-inverter graph synthesis](https://www.nature.com/articles/s41534-021-00514-y)

For basin discovery, reducing the recurrent graph to an FVS alone does not preserve the original basin law. For example, u′=0 and v′=v OR u has one recurrent coordinate v, but for v=0 the initial u decides the final class. After the longest acyclic path has flushed the original transient registers, acyclic values are functions of the appropriately time-indexed feedback history and fixed boundaries. The distribution of that history still depends on the original starts. This distinction motivates periodic witness synthesis with conditioned feedback traces, separately from exact basin-probability estimation.

## Where rarity comes from

Write y_i = x_i XOR s_i for the signed controls. Their first normalized successor is the conjunction of all y_i. Each later coordinate copies its predecessor. All ones is fixed. For every other start the successor writes zero to the first coordinate, preserving at least one zero forever. It shifts through the remaining positions, leaving all zeros within n updates. The rare basin is a single start of mass 2^-n. The graph's single self-loop requires the cut {x0}, and removing it leaves an acyclic shift. The structural solver can check its two feedback assignments and replay a witness using O(n) work in this rule representation. Exponentially small basin mass is compatible with a trivial structural witness. This eliminates this family as a meaningful contender for a quantum-versus-white-box crossover.

The quantum circuits compile the original signed conjunction and restore every temporary control. At widths 8 through 24 the GPU flag-oracle shot results agreed with exact amplitude amplification within the predeclared 99.99% binomial intervals. A target-specific alternative conjugates a multi-controlled X on the final data bit by H, yielding the same phase with no flag wire. The signed controls are restored explicitly. Its 24-variable dense estimate falls from 1,536 MiB to 768 MiB and the circuit passed under the 1,024 MiB policy. One- and repeated-shot timings at 24 variables remained seconds. The 28-variable dense case was preflight-rejected under 4 GiB, and the structural baselines still verified its witness. The phase lowering is established controlled phase synthesis.

For the 24-variable seed-54 run, the original-rule adaptive literal walk and FVS witness completed in about 0.64 and 1.47 ms. Z3 complete fixed-point enumeration took about 16.7 ms. Ideal independent uniform proposals require 38,630,967 draws for 90% discovery. The 95:5 mixture of signed 0.9-biased proposals and uniform draws requires 30. Its likelihood correction for the rare indicator is p/q, where p=2^-n and q=0.95×0.9^n+0.05p. These are analytical draw budgets, checked against the sampled mixtures. Importance bias corrects statistics under the original law as needed. It is not used to redefine the original basin.

Each executed Grover depth has separate construction, compilation, first GPU job, batch GPU job and original-rule replay timings. The cost ledger charges r phase calls plus one readout predicate check, and 2r+1 equivalent restricted update calls for compute/inverse/readout accounting. These abstract charges exclude any time extrapolated to a full biological update. Whole-network updates used for witness replay are reported separately. Fixed-budget probabilities in the raw records are analytical projections parameterized by the measured job timings and the exact law. GPU counts are observed device samples, and the one-job deadline field is measured. A full repeated, independently restarted equal-wall-clock campaign and strongly coupled rare-basin families remain open. No crossover inference generalizes from this tractable control. [Unknown-count query bounds](https://arxiv.org/abs/quant-ph/9605034)

## Evidence and next discrimination test

The main open question is whether a rare basin remains hard for competitive structural methods after controlling feedback search width, reachable temporal slice width and output selectivity. A defensible next panel should include multiple non-monotone feedback-dependent rare basins for which a signed conjunction, a unique output and a one-bit cut no longer certify the outcome. Freeze recovery budgets and compare exact BDD/SAT, adaptive structural proposals and coherent circuits using a full frozen runtime protocol. On the simulation side, use unequal temporal cones and an output complexity metric to test whether the documented gate and memory improvements generalize. The current study demonstrates a real compiler trade-off and a sharp counterexample to treating rarity alone as evidence of a possible end-to-end advantage.

[Protocol](PROTOCOL.md) · [Raw records](raw/)

## Bounded external results and empirical budget blocks

BoolNet returned 18 complete runs, including the fixed point of the yeast model when its finite-table input path replaced the failed symbolic import/search path. Three symbolic workers failed under the 1,536 MiB address-space cap. The high-fan-in cases were rejected by the finite-table import guard. fASP returned 12 complete runs after the isolated runtime and clingo API adapter were in place. Five recorded earlier runs are integration failures. The independent complete-set comparison covered 26 case, period and method combinations. Expanded gate-level QiGA produced 12 verified witness results and five zero numerical residuals. Two configurations were excluded by the 20-wire MPS limit. The residual cases are interpreted using independent exact references where available. The expanded comparison still does not measure the implementation specialized to the paper's oracle form.

Measured shot flags and classical draws were partitioned into independent blocks at equal logical budgets. With 24 predicate evaluations, the 12-variable control gave 155/1,024 verified GPU block hits at depth 8 and 2,047/2,048 importance block hits. The 24-variable control gave 0/1,024 and 1,745/2,048, respectively. The importance sampler uses the same literal structure exposed to the oracle compiler. A conserved whole-network update budget cannot be inferred by calling every phase instruction a biological iteration. The separate restricted-update block score and witness-replay charges make the cost model explicit. Wall-clock deadline trials were measured for both classical proposal laws and for the first cold quantum job. The broader equal-confidence curves remain model-based comparisons.

The synthetic nonlinear modular control also executed a selective 16-step writer with 29 wires under a 30-wire cap. It used 981 gates and verified all 32 active amplitudes, compared with 79 wires and 441 gates for the shared writer. The 60-wire selective yeast request was rejected. These outcomes distinguish the improvement for a constrained modular terminal readout from a general promise of a narrow circuit.

The lead result for external review is the verified 90-wire yeast gate reduction and the bound for the modeled scheduling family. Scientific originality of the contrast with generalized pebbling remains unestablished. The benchmark outputs and environment are ready for a second-host replay. Same-host timing on a strongly coupled, independently selected rare-basin panel is the remaining discriminator for a search crossover. [Summary](summary.json) · [Reproduction](REPRODUCE.md)
