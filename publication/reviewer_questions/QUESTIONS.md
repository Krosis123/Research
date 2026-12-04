# Academic review questions and proposed answers

## Model and graph

1. **Why synchronous updates?** They define the tested deterministic map and permit exact reference replay. Asynchronous semantics need a separate state-transition model.
2. **How is the underlying network attributed?** Retain the original ATLANTIS citation, source author records and pinned BBM export links.
3. **Are all network bits genes?** Some are inputs, species or threshold encoding bits. Each report records its particular representation.
4. **How do missing rules behave?** Declared inputs and historical identity defaults are explicit. Unknown rules cannot silently become zeros.
5. **Are the 85 held inputs biological evidence?** They specify the tested computational context. Generalizing the resulting fixed point to free inputs is unsupported.
6. **How was threshold encoding established?** Source range metadata, ordered groups and checksums constrain the manifest. The engine checks sampled states and observed successors.
7. **Does a valid initial encoding ensure closure?** No. Closure requires a rule-level proof or exhaustive validation. Observed trajectories provide scoped evidence.
8. **What does a conservative dependency graph guarantee?** It contains every real edge of the conditioned rule. Extra edges can enlarge the cut without invalidating reconstruction.
9. **Is the feedback cut always minimum?** Exact minimum is labeled only when bounded combinatorial search proves it. Heuristic cuts are valid candidates.
10. **Why can acyclic nodes have temporal memory?** They can depend on earlier phases of feedback signals. Topological reconstruction uses full time vectors.

## Mathematics and implementation

11. **Why is periodic reconstruction unique?** Topological induction determines each nonfeedback time vector from already specified parents.
12. **When is a trace invalid?** Its reconstructed full states violate at least one omitted feedback equation or the exact-period constraint.
13. **Why test maximal proper divisors?** Every genuine smaller period dividing p also divides p/q for some prime factor q, so a repeated frame pattern is caught.
14. **Why require closure first?** Inequality at smaller lags also holds for a nonrecurrent state. Closure is an independent conjunct.
15. **Does each cycle correspond to one quantum label?** A least-period p cycle has p phase rotations before canonicalization. Expansion and projection preserve those phase labels.
16. **What can a zero-coordinate reduction mean?** A single empty candidate, whose equations determine satisfiability. It needs no superposition search.
17. **How does the nonlinear pivot work?** A variable present only as a lone linear term in one row has a unique expression in remaining variables. Apply that substitution everywhere.
18. **Are monomial columns independent variables?** Boolean row operations maintain identical equation zeros. Monomials remain products of coordinates and cannot be treated as free during lifting.
19. **Could elimination increase the oracle cost?** Yes. Symbolic expansion and additional controls may increase even as search width falls.
20. **How are ancillary wires cleared?** The predicate computes flags, phases without altering them, then inverts the computation.
21. **How is relative phase tested?** Exact complex amplitudes on superpositions and inverse behavior are compared with independently constructed references.
22. **Why use checkpoints?** They trade stored histories for bounded reversible recomputation. Gate totals can be worse.
23. **Do native MCX totals imply hardware gate budgets?** No. They depend on simulator gate basis and decomposition.
24. **Why use Grover if classical wins?** It measures whether meaningful coherent predicates and conditional proposal improvements exist, and identifies the resource costs that erase the observed query opportunity.
25. **Does BBHT guarantee a result within the budget?** No. Ideal expected query bounds require a suitable oracle model, and capped trials can miss existing solutions.
26. **What changes for nonuniform proposals?** Exact reversible preparation and its inverse enter every diffusion. The tested terminal oracle rejects unsupported threshold preparation.
27. **Does reduced-space sampling preserve basin probability?** The bijection is on phase-labelled satisfying traces. Arbitrary original starts and their basin weights are different objects.
28. **Can an empty search certify no cycles?** Mathematical contradiction, exhaustive bounded checking or justified solver evidence can do so. A failed stochastic search cannot.

## Evidence, hardware and statistics

29. **Did the GPU run genuine quantum circuits?** Aer GPU and cuStateVec metadata and gate/sampling traces support classical simulation of ideal quantum states.
30. **Did the 760-bit network run as a global coherent circuit?** Its rules were evaluated in local subcircuits. CPU composition and table lookup supplied synchronous trajectories.
31. **What was actually simulated for the 371-variable case?** A conditioned reduced 12-wire fixed-point oracle plus original-state reconstruction and replay.
32. **Why is the affine period-twenty case favorable?** Six reduced search bits are the same dimensionality as the original affine state, and classical algebra can exploit that structure.
33. **Did yeast period three execute coherently?** The cited comparison is compile-only. Phase two has separate executed coherent evidence.
34. **Where did compilation fail?** The nonlinear period-twenty control hit the term guard and yeast terminal composition hit the product guard. Other rows record width-based rejections.
35. **Was the classical comparison weak?** It includes direct vectorized trajectories, exact reduced enumeration, SAT and matched local tables where applicable. A specific white-box tensor solver remains unbenchmarked.
36. **Are 128 updates equal work?** No. They are logical update equivalents and omit gates, preparation, compilation and hardware.
37. **What counts as a cold run?** New interpreter and simulator state. The machine, driver and OS caches were shared.
38. **Are timing repetitions independent biological draws?** The cancer cohort repeats a fixed starting state. Sink repetitions vary proposal seed.
39. **Did larger sample size change the runtime conclusion?** Ten scoped fresh-process repeats per arm confirmed longer GPU paths for the matched central comparisons.
40. **Why did terminal exclusion mark known-basin starts?** At finite H, late entrants have not yet reached the known forward-invariant cycle union.
41. **What does the return witness lose?** It misses starts not yet on a cycle at H and cycles with periods incompatible with the chosen lag.
42. **What can capped MPS distort?** Individual event probabilities, especially at small true mass. A measured norm and small bond count do not certify accuracy.
43. **Is the tensor bound fully numerical?** The trace-distance argument is exact arithmetic. Floating operations need an additional certified enclosure.
44. **Do zero audit misses imply all attractors were found?** The confidence interval bounds residual basin mass. Tiny unseen basins can remain.
45. **Why count unresolved audits as misses?** It dominates true uncovered membership pointwise, giving a conservative result without assumptions about eventual resolution.
46. **Can repeated rounds reuse draws?** Conditional validity requires fresh audit draws and specified spending. Reusing the same observations for discovery and certification can bias the bound.
47. **Do shared audit seeds spoil per-set inference?** Matched cohorts induce dependence among comparisons. Per-set inference still applies under correct freeze and iid starts. Simultaneous conclusions need allocation.
48. **What does the exact-binomial label mean?** It refers to finite-sample inversion, independently of conservative floating endpoint representation.
49. **Is SAT UNSAT proof checked externally?** The published records are solver-reported. Independent proof certificates remain a review item.

## Publication and reproducibility

50. **Is a novelty claim justified?** No priority result is established. The candidate contribution is a carefully tested combination with explicit failures and comparators.
51. **What does recent local-rule work add?** Its restricted-family exact-period dichotomy identifies tractable families and worst-case hardness. It changes which classical baselines ought to be strongest.
52. **Does white-box search defeat every Grover application?** The cited algorithm exploits oracle structure in a different access model. Its oracle-simulation cost must also be measured.
53. **How can a reviewer obtain the exact model?** Use the pinned downloader and SHA-256 manifest. Include the declared clamps and encoding law in any reproduction.
54. **Has another machine reproduced the results?** No independent run is recorded. The kit reports host information, comparators and skipped GPU workloads.
55. **What is the strongest submission objection?** Narrow biological coverage and strong classical baselines constrain significance. Present a scoped methods contribution and let external review assess scientific fit.
56. **Why retain negative experiments?** They distinguish resource failure, semantic false positives and approximation error, all of which determine where the method can be used.
57. **What is needed before submission?** Human review of theorem wording, author metadata, venue disclosure, model rights, independent replication status and final claims.
