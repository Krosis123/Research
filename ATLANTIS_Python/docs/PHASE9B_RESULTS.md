# Phase 9B | Exact structural reduction results

The opt-in prototype eliminates periodic consistency constraints before any search. Benchmarks use the unchanged synchronous rules and fixed inputs. GPU jobs use the RTX 4060 Laptop GPU in WSL2, with Aer GPU/cuStateVec validation, the 4 GiB working limit, and a 22-wire/12-search-bit dense pilot margin. The main matrix executes a single coherent Grover iterate on admitted configurations. Candidate truth sets used for validation are generated only after circuit construction. It compares reconstructed cycle identities across admitted architectures.

## Period 20 and resource limits

On the synthetic composition of a period-four affine component and an order-five linear component, elimination reduced the trace register from **60 to 6 search qubits**. The clean oracle used **12 total qubits**, with 105 native Aer oracle gates, including 66 CX and four native MCX. The RTX 4060 executed it and recovered the expected marked probability law. The 60 marked states correspond to three distinct period-20 cycles. Independent SAT and original-rule replay agree. This demonstrates exact period-20 quantum simulation on a favorable structure. The remaining six bits are the dimension of the full original state.

The nonlinear modulo-20 counter exceeded the 4,096-term substitution cap. Its period-20 checkpoint construction used 38 wires and remained outside the GPU execution envelope. The simple twenty-variable ring has no feedback consistency variables to eliminate at period 20. Its reduction used the same 20 input bits and 30 total wires, so it remained unexecuted. A matrix row labeled constructed or compiled only contains no GPU result.

| Fixture | Exact period | Search bits before → after | Trace wires → reduced wires | Reduced result |
|---|---:|---:|---|---|
| Ten-variable ring | 10 | 10 → 10 | 21 → 18 | GPU executed. The savings are comparator workspace. |
| Binary counter | 6 | 18 → 3 | 32 → 11 | GPU executed. Checkpoint also executed at 18 wires. |
| Affine 4×5 composition | 20 | 60 → 6 | Phase 9A trace cap → 12 | GPU executed. |
| Nonlinear coupled latches | 1 | 7 → 1 | 13 → 2 | GPU executed, with two exact solutions. |
| Held-out nonlinear synthetic | 3 | 9 → 9 | 19 → 19 | Both circuits executed and found an empty predicate. |
| Rossini4 | 1 | 3 → 3 | 7 → 6 | GPU executed. The same five fixed points and search cardinality. |
| Giacomantonio5 | 2 | 4 → 1 | 11 → algebraic proof | Infeasible exact period proved after eliminating three bits. |
| Yeast15 | 1 | 5 → 0 | 11 → algebraic solution | One exact fixed point reconstructed without a GPU search. |
| Yeast15 | 2 | 10 → 10 | 20 → 20 | GPU executed. Reduced circuit had more native gates. |
| Yeast15 | 3 | 15 → 13 | 27 → 25 | Reduced circuit compiled and was not executed. |
| BBM 084, held-out plant model | 1 | 7 → 7 | 13 → algebraic proof | Contradiction proved by row operations. |
| BBM 133, held-out plant model | 1 | 0 → 0 | Acyclic → algebraic solution | Unique fixed point reconstructed. |

The yeast period-three substitution spent 9,380 monomial products and reached an intermediate size of 1,001 terms. It moved the statevector working estimate below 4 GiB, while the resulting 25-wire, 13-search-bit circuit and roughly 17,000 native oracle gates stayed outside this pilot. The earlier witnessed feedback lower bound of 201 for the 760-bit model also exceeds this phase's 160-bit symbolic input cap even at period one. Successful reductions on biological examples are strongest where they simplify or solve the **classical** predicate. The data do not establish an end-to-end coherent advantage on a biological network. [Matrix measurements](PHASE9B_MATRIX.jsonl) · [SAT and enumeration comparisons](PHASE9B_CLASSICAL.jsonl)

The matrix contains 20 GPU executions, three compile-only rows, nine construction-only rows, four algebraic resolutions, and six other resource rejections including the nonlinear term-cap failure. Its widest executed circuit used 21 wires. The SAT comparison uses the original equations and agrees on all rows it exhausted. It timed out on the 10- and 20-variable rings and supplies only partial witnesses for those cases.

## Search budgets and uncertainty

The target identity used in scoring was assigned after the proposal campaigns. Proposal caps were 12 or the number of independent labels if smaller. Each quantum trial additionally had a 24-oracle-query cap. Cached, uniform and without-replacement arms used 32 trials. Uncached verification used the first eight seeds. The raw record includes 95% Wilson intervals, actual oracle invocations, verification updates, transpilation and GPU timings, and device memory samples.

| Candidate domain | Cached quantum hits | Uniform hits | Without replacement hits | Cached campaign |
|---|---:|---:|---:|---:|
| Affine period-20 reduction | 32/32 | 32/32 | 32/32 | 4.276 s |
| Latches, unreduced seven-bit trace | 20/32 | 4/32 | 4/32 | 0.894 s |
| Latches, reduced one-bit trace | 21/32 | 24/32 | 32/32 | 0.051 s |

On the unreduced latch trace, the quantum estimate was 62.5% with a Wilson interval of 45.3–77.1%, versus 12.5% and 5.0–28.1% for uniform sampling. This advantage is per proposal. The original rare basin remains 1/128, while projection puts its only attractor on one of just two independent labels. Every reduced label is marked. The reduced campaign spent zero oracle queries, and testing both labels without replacement always found the rare point. Exact reduced enumeration took about 0.27 ms after reduction. The unreduced 128-label enumeration also fit the quantum wall budget at about 6.4 ms.

On the affine control, exhaustive verification of all 64 reduced labels took 0.038 s after roughly 0.003 s of reduction. The 32-trial uniform and permutation campaigns took 0.078 s and 0.090 s. The eight uncached quantum trials took 33.16 s. Under the separate 24-evaluation budget, every affine classical trial again hit its target. The unreduced latch rate at 24 distinct classical evaluations was 7/32. Counting a classical predicate evaluation and a coherent phase invocation under numerically equal caps does not imply equal costs. Enumeration and fast classical proposals remain stronger under the measured wall budgets. [Full search and equal-budget comparison](PHASE9B_SEARCH.jsonl)

## Accuracy safeguards

The prior rare-event estimate of **0.079%** under MPS cap four fails the event-level guard against the **23.633%** reference. In the new reduced period-20 case, exact contraction and uncapped MPS agree with the exact 0.8789% target probability. The cap-four result was 1.5202%, with 0.6413 percentage points of error. It also fails the 25% relative-error rule. The capped/uncapped change signals the problem in both cases. An uncapped run reaching the same value would still require exact validation or a certified uncertainty bound for the intended event. The new case used a sampled device-wide peak of 2,178 MiB. [Tensor results](PHASE9B_TENSOR.jsonl) · [Admission rule](REDUCED_COHERENT_ORACLE.md)

## Reproduce

From `ATLANTIS_Python`, set `PYTHONPATH=.` and `OPENBLAS_NUM_THREADS=1`. Use the existing Aer GPU environment for the first two jobs and the cuTensorNet environment for the third. Run the jobs sequentially.

```bash
timeout 285s ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_reduced_trace.py matrix matrix.jsonl --heldout 084.bnet 133.bnet
timeout 285s ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_reduced_trace.py search search.jsonl
timeout 285s ~/.venvs/atlantis-tensornet/bin/python tools/benchmark_reduced_trace.py tensor tensor.jsonl
```

Run `python tools/benchmark_reduced_trace.py classical classical.jsonl --heldout 084.bnet 133.bnet` from the existing Windows environment with Z3. The held-out arguments are the byte-pinned BBM exports from Phase 8C. The synthetic fixtures and their rules are generated by the harness. A first search harness attempt stopped before its first proposal due to a missing import. The corrected run produced the bounded campaigns.
