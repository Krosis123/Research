# Phase 4C dependency-cone synthesis

**30 November 2026 · Base `3354281`**

## Implementation and verification

The opt-in compiler unrolls synchronous regulation by horizon. At each layer it forms a structural superset by taking unions along active ANF edges, including feedback edges. Each layer reads the previous layer even inside an SCC. It substitutes proven constants, builds a truth table over the union of available functional supports, then uses the Boolean Möbius transform to recover the exact ANF. Variables absent from the resulting ANF cannot influence that result. A node at a given time is computed once and reused by its dependents during compilation. A budget-limited child can prevent a proof even if its eventual contribution would cancel. Such outputs are recorded as unresolved.

Emission reuses the existing exact reversible ANF and cube synthesis. With zero workspace, the oracle maps `(x,y)` to `(x,y XOR F^T(x))` in `2n` wires, with the terminal block last. It preserves the input, supports dirty output targets, and requires no additional logical scratch. The existing search and counting builders supply suppression and controlled-QPE semantics. Terminal states can still be transient. The compiler leaves attractor verification and coverage policy to the caller. When an operation needs historical states, the selector requires the original history builder.

Compiler limits include horizon 16, a configurable per-node union width, cumulative table entries, a cooperative truth-table construction deadline, and a degree-weighted gate-work ceiling. Standard runs used width 8, 16,384 entries and two seconds. The selector reports candidate width and degree-weighted work, used as a serial depth proxy. It applies a 3× dense double-precision memory allowance, including optional precision wires and a 4 GiB ceiling, then picks lowest estimated work and width. This is a dense-memory admission rule. Tensor contraction resource use still needs measurement. The proxy does not predict a transpiler's gate count or physical depth, which are recorded separately in the benchmark. The outer process timeout bounds the measurement runs.

Candidates include full history, the bounded global compiler for at most eight genes, local cones, pebbling and mixed synthesis. The mixed construction emits proven bits directly, computes unresolved bits using a shared pebbled terminal oracle, copies those bits, then uncomputes the scratch. It was exercised by a coherent regression. It is dominated by plain pebbling under the current work and width estimates and was never selected. If every compatible candidate exceeds bounds, the selector reports an error. Shared quantum subexpression materialization and BDD synthesis remain unmeasured. Local ANFs and existing cube factoring were sufficient for the first exact implementation.

Tests exhaustively compared functional influence and terminal truth values against independent `Network.step` on a feedback network with a constant. They checked complex amplitudes, dirty targets, clean scratch, inverses, suppression, complete cyclic-attractor labels and controlled-QPE amplitudes. The full regression suite passed 208 tests with 24 Qt/Matplotlib deprecation warnings. A next verification option is to assert that an independently unrolled Boolean model and a synthesized output disagree for some input. A SAT result supplies a counterexample, and UNSAT proves equivalence for that model and horizon. No SAT result is claimed here. [Programming Z3](https://z3prover.github.io/papers/programmingz3.html)

## Measurements

The standard matrix used Rossini4, Giacomantonio5, unmodified and Whi5-clamped 15-gene yeast, modular 12-gene and sparse 20-/30-gene controls, and a dense 10-gene control. Horizons were 1, 3 and 5. The benchmark separately records Python preprocessing time and peak allocation, circuit construction and transpilation, circuit counts and depth, statevector samples, contraction time and CuPy pool reservations, and final MPS bonds for the small rows. Pool reservations and Python allocations are narrower metrics than total GPU or host peaks. Statevector metadata gives Aer resource estimates. GPU timings are single observations.

| Fixture and horizon | Max structural / proven functional width | Local entries | Logical qubits | CX | GPU contraction |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rossini4, 5 | 4 / 4 | 256 | 8 | 100 | 199 ms |
| Giacomantonio5, 5 | 5 / 3 | 280 | 10 | 62 | 115 ms |
| Yeast, 1 | 5 / 5 | 164 | 30 | 704 | 1.25 s |
| Yeast Whi5 clamped to 0, 1 | 5 / 5 | 153 | 30 | 632 | 1.18 s |
| Modular synthetic 12, 5 | 1 / 1 | 120 | 24 | 12 | 12 ms |
| Sparse synthetic 20, 5 | 1 / 1 | 200 | 40 | 20 | 12 ms |
| Sparse synthetic 30, 5 | 1 / 1 | 300 | 60 | 30 | 13 ms |

Seventeen of 24 rows passed exact GPU contraction checks. Small-model results are full terminal distributions. Larger-model results are **two-output marginals of the compiled quantum circuits**, validated against independent synchronous trajectories over the structural union for those outputs. They establish neither full joint probabilities nor attractor-discovery accuracy at those widths. Unmodified yeast horizon 1 had a 512-entry independent reference, 7.7 ms instrumented preprocessing, a 16,568-byte Python allocation peak and a 36,239,872-byte CuPy pool reservation. The standard statevector run yielded nine passes, eight memory skips and seven local-synthesis skips. Small rows also ran uncapped GPU MPS, with maximum probability error below `6e-15`. Exact small-model marginals reproduce the Phase 4B basin probabilities, including Rossini4's `1/16` outcomes.

The widened yeast follow-up diagnosed the main bottleneck. With width 11 and 32,768 entries allowed, both horizon-2 variants compiled, with 2,192/1,926 local entries and 10,859/9,977 CX gates for unmodified/clamped yeast. The unmodified horizon-2 contraction produced no validated result by the 100-second deadline. The separate compilation-only diagnostic retained the resource measurements for both variants. At horizon 3, several cones were still unresolved. With width 8, all longer-horizon yeast cases were skipped. Structural support grew to 15 for unmodified yeast at horizon 5. The dense control exceeded width 8 at horizon 1. Sparse shift controls kept one initial dependency per output at every tested horizon.

## Comparison and next direction

Phase 4B comparator logs were reused. At horizon 5, Rossini4 and Giacomantonio5 local synthesis produced the same qubit and CX counts as global direct. On the five-gene fixture the local support fell to three genes, but total local table work across five layers was 280 entries compared with 160 global output truth bits plus the cost of evolving 32 inputs. Entry counts alone do not establish a classical compiler speedup. On the 12-gene shift control, local synthesis keeps the 24-wire horizon-5 circuit within the statevector budget, while full history and pebbling would require 72 and 60 wires respectively. This is a favorable synthetic control. For yeast horizon 1, baseline and cone width are both 30. The yeast result demonstrates bounded compilation and exact GPU marginal execution beyond five genes, with no evidence yet of a multi-step biological scaling gain.

The next research direction is to limit **composed gate cost** as well as cone width. Compare factored or shared reversible synthesis on the yeast horizon-2 outputs against the measured ANF decomposition and use independent Boolean equivalence checks before benchmarking. For the current tests, retaining history remains useful when its width fits and direct composition raises gate costs. Production defaults remain unchanged.

## Reproduction and stop

From `ATLANTIS_Python` in WSL2, set `PYTHONPATH=.` and `CUDA_VISIBLE_DEVICES=0`. Run `tools/benchmark_dependency.py tensor NEW.jsonl` under the existing tensor venv with a 100-second timeout, or `statevector NEW.jsonl` under the Aer GPU venv with a 90-second timeout. Add `--yeast-followup` and use `compile` to reproduce the widened compilation-only diagnostic. The historical oversized ZIP blocker remains. Phase 4C ends at this checkpoint.

[Tensor results](GPU_DEPENDENCY_TENSOR.jsonl) · [Statevector results](GPU_DEPENDENCY_STATEVECTOR.jsonl) · [Yeast compilation diagnostics](GPU_DEPENDENCY_YEAST_COMPILE.jsonl)
