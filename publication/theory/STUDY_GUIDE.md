# ATLANTIS technical study guide

A self-contained route from Boolean dynamics to the audited experiments. The numbered contents and solutions are linked in the Markdown version. Citation keys refer to the [literature index](../literature/index.json).

## Contents

1. [Boolean regulatory networks](#1-boolean-regulatory-networks)
2. [Attractors and basin distributions](#2-attractors-and-basin-distributions)
3. [Enumeration, SAT and graphs](#3-enumeration-sat-and-graphs)
4. [Quantum states and gates](#4-quantum-states-and-gates)
5. [Reversible Boolean synthesis](#5-reversible-boolean-synthesis)
6. [Phase oracles and amplification](#6-phase-oracles-and-amplification)
7. [Feedback reconstruction](#7-feedback-reconstruction)
8. [Exact-period predicates](#8-exact-period-predicates)
9. [Exact coordinate elimination](#9-exact-coordinate-elimination)
10. [Statevector simulation](#10-statevector-simulation)
11. [MPS and errors](#11-mps-and-errors)
12. [Rare-basin discovery](#12-rare-basin-discovery)
13. [Coverage certification](#13-coverage-certification)
14. [Complexity and experimental interpretation](#14-complexity-and-experimental-interpretation)
15. [Solutions](#solutions)

## 1. Boolean regulatory networks

**Prerequisite.** Propositional logic and binary vectors.

The state x is an n-bit vector. The synchronous rule F returns F(x) by reading all coordinates from the same old x. A dependency edge i to j means changing x_i can change F_j with the remaining inputs held fixed. A conservative graph may retain extra edges. Conditioning replaces clamped coordinates by constants before evaluating dependencies. At time t the state is F composed t times, with the identity map at t=0.

**Worked example.** For F(a,b)=(b, NOT a), start 00. Updating both together yields 01, then 11, then 10, then 00. A sequential in-place implementation changes the map because the second assignment can read a different a.

Diagram: `rules + clamps -> one immutable input snapshot -> new state`.

**Misunderstanding.** A missing input rule can require a declared identity or clamp. It does not automatically mean zero. Encoded bits and biological entities need separate dimensions.

**Code and reading.** `atlantis/bnet.py:load_bnet` and `atlantis/quantum/bnet_engine.py:_encoding`. Kauffman, original ATLANTIS, and BBM.

**Practice 1.** Hold a=0 in the example and apply only the b rule. Find the fixed point. **Reviewer question.** Which validated source determines the update law and input context?

## 2. Attractors and basin distributions

**Prerequisite.** Chapter 1 and discrete probability.

A directed functional graph gives every state one successor. By pigeonhole, within 2^n+1 visited states there is a repeat. If the earliest repeat is at t with earlier index s, the orbit has transient length s and least period t-s. Determinism makes the suffix periodic. Rotations identify the same cycle. For law mu, its basin mass is the sum of mu(x) over all starts reaching it.

**Worked example.** A two-bit map sends 00 and 01 to 00, 10 to 11, and 11 to itself. Under uniform starts each fixed point has basin mass 1/2 and cycle-state mass 1/4. Under a point mass at 10, the second basin has mass one.

Diagram: `01 -> 00 -> 00   |   10 -> 11 -> 11`.

**Misunderstanding.** A finite horizon can leave paths unresolved even when every path has some eventual cycle.

**Code and reading.** `atlantis/basin_trajectories.py:batch_cycle_details`, `canonical`. Berdahl and Kauffman.

**Practice 2.** Give the transient length and period from 10. **Reviewer question.** Can a reported attractor frequency be interpreted under another sampling law?

## 3. Enumeration, SAT and graphs

**Prerequisite.** Chapters 1–2 and conjunctions of constraints.

Enumeration can build an exact successor graph with one F evaluation per state, then label cycles by traversal. SAT instead introduces x(t) for t modulo p and enforces x(t+1)=F(x(t)). Any witness is a p-closed orbit. Exclude smaller-period returns and block every rotation after output. Exhaustion is certified only to the extent the solver's UNSAT evidence and encoding are justified. SCCs expose feedback but edges between components still carry constraints.

**Worked example.** For F(a)=NOT a, p=2 imposes a1=NOT a0 and a0=NOT a1. Labels 01 and 10 are rotations of one solution. For p=1, a0=NOT a0 is impossible.

Diagram: `x0 -> x1 -> ... -> x(p-1) -> x0`.

**Misunderstanding.** Finding one SAT cycle gives no estimate of its basin mass or the cost of enumerating all cycles.

**Code and reading.** `atlantis/synchronous_sat.py:enumerate_cycles`. Dubrova and Teslenko, Akutsu et al., and Mori and Akutsu.

**Practice 3.** Compare the variable counts for direct unrolling at n=5, p=4 and a two-vertex feedback cut. **Reviewer question.** Is UNSAT supported by a checkable proof or solver status?

## 4. Quantum states and gates

**Prerequisite.** Vectors, inner products and complex numbers.

A pure n-wire state is the normalized vector psi=sum_x c_x |x>. A gate U is unitary when U-adjoint U=I, preserving norm. Computational-basis measurement yields |c_x|^2. The Hadamard maps |0> to (|0>+|1>)/sqrt(2) and |1> to (|0>-|1>)/sqrt(2). CNOT toggles the target conditional on its control. Apply H then CNOT to |00> to obtain (|00>+|11>)/sqrt(2).

Diagram: `|0> --H--control-- ; |0> -----X------`.

A product state has a rank-one coefficient matrix across a cut. The Bell amplitudes form a rank-two diagonal matrix, so no product factorization exists. A common phase cancels in all measurement probabilities. A relative sign can change later interference.

**Misunderstanding.** A superposition is not a list of readable answers.

**Code and reading.** `tools/validate_aer_gpu.py`, `tools/benchmark_general_period.py:probabilities`. Grover, Brassard et al., Vidal.

**Practice 4.** Apply H to (|0>-|1>)/sqrt(2). **Reviewer question.** What verified evidence distinguishes coherent signs from truth-table replay?

## 5. Reversible Boolean synthesis

**Prerequisite.** Chapters 1 and 4.

The overwrite x -> F(x) is generally noninjective. Keep x and XOR into a destination, making (x,b) -> (x,b XOR F(x)) an involution. The algebraic normal form over GF(2) writes XOR as addition and AND as multiplication. An empty monomial is one, so toggling implements constants, CNOT implements a literal, and Toffoli implements a two-literal monomial. Build and unbuild shared intermediates to return scratch to zero. Checkpoint schedules recompute history to trade operations for space.

**Worked example.** OR(a,b)=a XOR b XOR ab, since 11 gives 1 XOR 1 XOR 1=1. Apply two CNOTs and one Toffoli into the same target.

Diagram: `inputs -> temporary terms -> XOR target -> reverse temporaries`.

**Misunderstanding.** Fewer wires need not lower depth or memory on every backend.

**Code and reading.** `atlantis/quantum/ross/factored.py:_emit_terms`, `general_period.py:update_plan` and `trajectory_writer`. Bennett, Bryant and Wille–Drechsler.

**Practice 5.** Write an ANF for NOT a AND b. **Reviewer question.** What gate basis and scratch contract were counted?

## 6. Phase oracles and amplification

**Prerequisite.** Chapters 4–5 and elementary trigonometry.

A phase oracle multiplies each valid basis state by -1. Compute U_f, apply a sign on the flag, and reverse U_f. Since the mark does not change the computed bits, the inverse clears them. For normalized preparation psi, decompose psi into sin(theta)|good>+cos(theta)|bad>, where sin^2(theta)=lambda is the total marked mass. The mark reflects the good component and diffusion 2|psi><psi|-I reflects about psi. Their product rotates by 2 theta. After r iterations the marked probability is sin^2((2r+1)theta). If lambda is unknown, randomized iteration schedules mitigate overshoot. Budget exhaustion leaves the search inconclusive.

**Worked example.** One marked label among four has theta=pi/6. One iterate gives sin^2(pi/2)=1. Two iterates give 1/4 again.

Diagram: `prepare A -> [mark, A†, zero reflection, A] repeated -> measure -> verify`.

**Misunderstanding.** Bounded simulation and circuit-cache hits are not oracle complexity measurements.

**Code and reading.** `atlantis/quantum/ross/unknown_search.py:search` and `grouped.py:amplify`. Grover, BBHT and Brassard et al.

**Practice 6.** Find the marked probability at r=3 in the example. **Reviewer question.** How is preparation charged for each iterate?

## 7. Feedback reconstruction

**Prerequisite.** Chapters 1–3 and topological ordering.

A feedback vertex set S intersects every directed cycle. Its removal leaves a DAG. A candidate specifies z(t) for every vertex in S at each t modulo p. For a remaining variable v, set x_v(t)=F_v(x(t-1 mod p)). In topological order, each dependency is already available as an entire time vector. Inductively the extension is unique. Verify the omitted feedback equations. Any closed orbit projects to a trace satisfying them, and extension reconstructs it exactly.

**Worked example.** For F(a,b)=(b,a), take S={a}. For p=2, a=(0,1) implies b=(1,0). The full states 01 and 10 satisfy both equations. For p=1, a=0 implies b=0 and both equations hold.

Diagram: `trace a(t) -> reconstruct b(t)=a(t-1) -> verify a(t)=b(t-1)`.

**Misunderstanding.** A cut of size k need not be minimum and uses pk candidate bits before elimination.

**Code and reading.** `atlantis/feedback.py:feedback_vertices`, `Reconstruction.extend`, `residual_polynomials`. Mochizuki and Veliz-Cuba.

**Practice 7.** Count the phase-labelled valid p=2 traces in the example before excluding smaller periods. **Reviewer question.** Did conditioning or support estimation delete any real dependency?

## 8. Exact-period predicates

**Prerequisite.** Chapters 2 and 7, and divisibility.

A return F^p(x)=x implies the least period d divides p. If d<p, choose a prime q dividing p/d, then d divides p/q. Therefore testing inequality at each maximal proper divisor p/q suffices, once closure holds. Trace rotation commutes with reconstruction by uniqueness, so an equality of time-shifted feedback traces forces equality of the full trajectory. A proper divisor lag can only eliminate a valid closed trajectory of smaller period.

**Worked example.** For p=12, exclusion lags are six and four. A three-cycle divides six and a four-cycle equals four. A genuine period twelve passes both exclusions.

Diagram: `closure at p AND no equality at maximal proper divisors -> least p`.

**Misunderstanding.** Pairwise inequalities at those lags alone do not show closure.

**Code and reading.** `atlantis/feedback.py:maximal_divisors`, `atlantis/quantum/ross/general_period.py:trace_plan` and `checkpoint_plan`. Akutsu et al. and Drobyshev–Bokov.

**Practice 8.** Compute the lags for p=18. **Reviewer question.** Why does checking feedback coordinates detect a smaller full-state period?

## 9. Exact coordinate elimination

**Prerequisite.** Chapters 5, 7, and linear equations over GF(2).

Write constraints as equalities g_i(z)=0 in the square-free Boolean ring. Replacing a row by its XOR with another preserves the common zero set. If z_j occurs only in the monomial z_j of a selected row, solve z_j=h(remaining). Substitute in every residual and period exclusion. Every projected solution is valid by substitution; every reduced solution lifts uniquely using h. Iterating yields a bijection, lifting in reverse elimination order.

**Worked example.** z1 XOR z2 z3=0 and z1 XOR z2=0 reduce to z2(1 XOR z3)=0. Free assignments (z2,z3) are (0,0),(0,1),(1,1). Recover z1=(0,0,1) respectively. It is nonlinear, and the valid labels are not a linear space implied by Gaussian elimination.

Diagram: `equations -> directed definitions + residuals -> verified reduced label -> reverse lift`.

**Misunderstanding.** Fewer candidate bits do not imply fewer gates. Substitutions can expand the residuals.

**Code and reading.** `atlantis/quantum/ross/reduced_trace.py:xor_basis`, `eliminate`, `Substitutions.expand` and `reduced_phase`. Elspas, Davis–Putnam, Veliz-Cuba.

**Practice 9.** Reduce z1 XOR z2=0 and z1 XOR 1=0. **Reviewer question.** Which operation enforces exact inverse lifting for nonlinear definitions?

## 10. Statevector simulation

**Prerequisite.** Chapter 4 and binary storage units.

Store every amplitude. For n wires and complex128 values, minimum array storage is 16 times 2^n bytes. A one-wire gate processes amplitude pairs; dispatch, allocation, host retrieval and transpilation add other costs. Simulation on an RTX performs classical arithmetic on ideal quantum amplitudes. Metadata, device traces and a reference comparison establish the execution mode.

**Worked example.** At n=27 the amplitude array is 2 GiB. A 4 GiB working budget can still reject it after workspace and safety allowance.

Diagram: `logical circuit -> transpilation -> GPU statevector -> probabilities -> original-rule replay`.

**Misunderstanding.** The count of regulatory variables processed by local tables is not the simulated circuit width.

**Code and reading.** `tools/benchmark_general_period.py:dense_backend` and `probabilities`. QuEST, Aer documentation, Markov–Shi.

**Practice 10.** How much raw amplitude storage is required at n=28? **Reviewer question.** Which memory fields represent a process pool, total device use or computed minimum?

## 11. MPS and errors

**Prerequisite.** Chapters 4 and 10, matrix rank and singular values.

An MPS expresses amplitudes as products of local tensors. Across a bipartition, a canonical representation exposes Schmidt coefficients s_i with sum s_i^2=1. Remove terms of total squared weight w and renormalize. Overlap with the original is sqrt(1-w) by orthogonality, so the pure-state trace distance is sqrt(w). The triangle inequality and invariance under common unitary evolution accumulate at most sum_j sqrt(w_j). Any one measurement event error is bounded by this distance. The derivation assumes exact arithmetic and correctly accounted truncations.

**Worked example.** Keep one Bell Schmidt term. Discard w=1/2, trace distance is 1/sqrt(2), and measuring the dropped basis outcome moves its probability from 1/2 to zero.

Diagram: `sites -> canonical cut -> truncate and renormalize -> event comparison`.

**Misunderstanding.** Small absolute error or a small bond dimension may still destroy relative accuracy for rare outcomes.

**Code and reading.** `atlantis/quantum/ross/reduced_trace.py:probability_admission` and `tools/benchmark_compression.py`. Vidal, Markov–Shi, Fuchs–van de Graaf.

**Practice 11.** Bound absolute event error after discarding weights 0.0001 and 0.0004. **Reviewer question.** Do recorded diagnostics conservatively enclose floating-point error?

## 12. Rare-basin discovery

**Prerequisite.** Chapters 2 and 6 and conditional probability.

With known cycle union D and horizon H, mark x if F^H(x) is outside D. Every truly unknown-basin start is marked, but late entrants to D can also be marked. Adding F^(H+lag)(x)=F^H(x) proves the terminal is on an unknown cycle with period dividing lag. This sacrifices recall. If verified target mass b_m lies among total marked mass lambda, its share within the marked stream remains b_m/lambda under ideal amplification. Apply original trajectory replay before crediting proposals.

**Worked example.** A toy distribution has one rare marked label and nine false positives, equally weighted. Even perfect amplification of that pool yields only 1/10 rare success per proposal from the marked component.

Diagram: `original starts -> finite-horizon mark -> amplified proposals -> verified hit or miss`.

**Misunderstanding.** No-hit search does not prove absence. Fixed proposal budgets do not equal fixed wall costs.

**Code and reading.** `atlantis/quantum/ross/terminal_oracle.py:symbolic_terminal` and `checkpoint_terminal`. Rossini, BBHT, Montanaro.

**Practice 12.** Can lag two witness an already reached period-three cycle? **Reviewer question.** Which competitive solver sees the same rules used to build the oracle?

## 13. Coverage certification

**Prerequisite.** Chapters 2 and 12 and iid Bernoulli samples.

Freeze verified D using discovery data. Let q be original-law probability of an undiscovered cycle. Count each unresolved audit path as a miss. This gives an indicator greater than or equal to true undiscovered membership, so its mean q_h is at least q. For m independent draws, the miss count is binomial. If k<m, invert P_u(X <= k)=alpha to obtain upper limit u for q_h and lower bound 1-u for coverage. At k=0 this is alpha^(1/m). For known stratum weights, combine one-sided upper limits with a union bound, assigning unsampled strata upper limit one. Spending alpha over fresh rounds accommodates adaptive stopping.

**Worked example.** With zero misses in 100 draws and alpha=.05, the lower bound is .05^(1/100), about .9705. A rare unseen basin can still fit in the gap.

Diagram: `discovery -> freeze set -> fresh audit starts -> classify misses -> one-sided bound`.

**Misunderstanding.** Reusing the discovery sample for the audit invalidates the advertised guarantee.

**Code and reading.** `atlantis/coverage.py:audit`, `upper_binomial` and `repeated_audit`. Clopper–Pearson and Berdahl.

**Practice 13.** If an unsampled stratum has weight .2, what is the largest possible conservative lower bound overall? **Reviewer question.** Where is the record of seeds, conditioning and the frozen set?

## 14. Complexity and experimental interpretation

**Prerequisite.** Chapters 3, 6, 9 and 10.

Full-state exact enumeration has 2^n starts before structural shortcuts. A feedback trace uses up to 2^(p|S|) candidate assignments. Reduction to r free bits makes that 2^r; symbolic preprocessing may still grow exponentially. For M marks an ideal black-box search uses order sqrt(2^r/M) queries to obtain a mark under suitable scheduling. In a simulator work also includes gate-by-gate amplitude operations, repeated preparations, compilation, receipt and verification. A classical solver can use the same rules and elimination. Report proposals, queries, total wires, workspace, timeout statuses and measured cold wall time separately.

**Worked example.** A seven-bit predicate with one marked label has a nominal sqrt(128) query scale. If symbolic elimination identifies the only valid label directly, the structured solver does not need to probe 128 possibilities.

Diagram: `symbolic work + compile + execute + replay -> protocol time; oracle queries form a different ledger`.

**Misunderstanding.** Failure to observe a practical quantum speedup does not invalidate a verified circuit. A verified circuit does not establish an advantage.

**Code and reading.** `tools/replicate_review_benchmarks.py` and `tools/benchmark_rare_basin_search.py`. Drobyshev–Bokov, white-box Grover, BBHT.

**Practice 14.** Explain why 128 update equivalents do not equal 128 classical transitions in cost. **Reviewer question.** Which claim survives the exact-enumeration, SAT and cold-process comparisons?

## Solutions

1. The clamp gives F_b=1, so 01 is fixed.
2. 10 reaches 11 in one update; the period is one.
3. There are 20 direct Boolean frame variables versus eight feedback bits before constraints or workspace.
4. The result is |1>. The negative interference component exchanges H's output.
5. (1 XOR a)b=b XOR ab.
6. sin^2(7 pi/6)=1/4.
7. Four. The constant traces are fixed points; the two nonconstant traces are rotations of the same two-cycle.
8. Nine and six, by removing one factor of two or three.
9. Substitute z1=z2, giving z2=1 and hence the unique state 11.
10. 4 GiB before workspace.
11. At most .01+.02=.03 under exact canonical truncation accounting.
12. No. Returning after two steps would imply the least period divides two.
13. At most .8, since the unknown upper limit for the unsampled stratum is its entire .2 weight.
14. A logical phase count uses algorithmic update equivalents and omits diffusion, actual gate structure, compilation and hardware. A vectorized classical update can simultaneously advance many starts. The same numeric score can correspond to very different wall cost.
