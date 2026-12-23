# Adaptive native cuStateVec execution

This follow-up starts at `a952477` on `quantum-case-benchmarks`. It preserves the BNET models, ordered archived cohorts, synchronous semantics, 200-update cutoff and earlier benchmark results. The experimental executor is invoked only by a research worker. The desktop change gives the same canonical cycle identifier to the basin chart, the result table and archived result export.

## Cost and partitioning

Let `O` be a set of targets, `S = ∪(Sᵢ : i ∈ O)` its union of exact conditioned regulatory supports, and `D = |π_S(X)|` the number of distinct projections of the declared starting cohort. Shared supports reduce the union width and can also lower gate cost when identical ANF monomials reuse a clean scratch wire. The template width is `w = |S| + |O| + scratch`. Measure the circuit's gate count `g`, depth `d` and control count `cⱼ` for each gate. Within each existing SCC-based output group of at most four targets, enumerate its at most 15 set partitions. The choices retain the whole group, separate every target, or use a mixed partition. The search does not merge targets across the original groups.

For a candidate with `k` independent copies per product circuit and native batch size `b`, define `N = ceil(D/k)` statevectors and `J = ceil(N/b)` batch submissions. Candidates use `k ∈ {1,2}` under the working-memory limit and base batch sizes 32, 128 and 512. Fit a nonnegative measured-cost model with features proportional to

```text
J, D, J·k·g, J·d, N·2^(kw), N·k·Σⱼ 2^(kw-cⱼ), N·2^(k|O|).
```

These represent batch overhead, row preparation, host gate calls, depth, statevector initialization, controlled gate work and readout. The gate-traffic term is a proxy. It cannot model the exact NVIDIA implementation for every layout. Coefficients are fitted by nonnegative least squares to timed small GPU gate batches. The initial cohort selects a fixed schedule for the trajectory run. Later cohort contraction and hardware jitter can change the best partition. The selected policy is optimal only within each enumerated group for the fitted additive model. The benchmark compares it with the original grouping and all-singleton partitions on the same native executor.

## Exactness and GPU resource controls

Each local circuit implements the same reversible target-write map from basis inputs prepared from the preceding synchronous state. All targets read the preceding state. Repartitioning therefore preserves the simultaneous update. Product packing uses disjoint registers, so each local output marginal is invariant. An output constant at zero still has an explicit identity operation. No result map from one transition is reused at a later transition.

The worker submits controlled gate matrices to native `custatevecApplyMatrixBatched` on FP64 complex statevectors. A persistent CuPy allocation pool and reusable statevector/workspace storage eliminate repeated full backend construction. The nominal statevector working block is 128 MiB and the per-process allocator is limited to 4 GiB or available memory, whichever is smaller. NVIDIA's internal allocations and whole-device allocations should be distinguished from the measured CuPy reserved pool. Exact marginal readout uses `custatevecAbs2SumArrayBatched`. Classical work consists of model loading, partition selection, basis preparation, synchronous assembly, trajectory tracking and independent verification. Separate native host clocks cover gate enqueue, readout API time and final synchronization plus copy. CUDA events measure stream intervals, which may include gaps while the host issues work. These event intervals do not isolate kernel time. [NVIDIA cuStateVec API](https://docs.nvidia.com/cuda/cuquantum/latest/custatevec/overview/index.html)

The timed analysis includes trajectory discovery and fate classification. Cold end-to-end time includes application preparation through availability of the in-memory result. Native cold preparation includes calibration and compilation. The original MATLAB and native workers rebuild or prepare their analysis state for cold trials. Warm MATLAB reuses the loaded model data and runtime while reinitializing its analysis object. Warm GPU reuses calibration, the circuit plan and native allocations. Independent checks are outside both analysis clocks. Process startup and file export have separate costs. The early scaling pilot included result formatting, so a matched rerun takes precedence in the summaries when available.

## Prior work and novelty assessment

Multiple-output support decomposition, shared reversible subexpressions and ESOP-to-Toffoli synthesis are established. Cost-guided circuit synthesis and vendor-provided batched statevector execution are also established. The specific implementation here couples observed cohort projection cardinalities with calibrated submission, gate and memory proxies to navigate the small partition search for this synchronous trajectory workload. That is a testable engineering adaptation. The reviewed sources do not establish priority for the combined scheduling policy or a general novelty claim. Quantum circuit cutting optimizes a different problem involving reconstruction across cuts in a globally coherent circuit. [Support minimization and multi-output decomposition](https://www.cs.york.ac.uk/rts/docs/SIGDA-Compendium-1994-2004/papers/1995/iccad95/pdffiles/06a_2.pdf) · [ESOP optimization for quantum compilation](https://si2.epfl.ch/demichel/publications/archive/2019/RC19.pdf) · [NVIDIA batched statevectors](https://docs.nvidia.com/cuda/archive/13.1.0/cuquantum/25.06.0/custatevec/overview.html) · [Circuit-cutting scope](https://qiskit-extensions.github.io/circuit-knitting-toolbox/circuit_cutting/explanation/index.html)

## Coherent structural feasibility

Build a dependency graph from the exact conditioned ANF supports. Every directed self-loop forces its vertex into any feedback cut of that graph. After removing those vertices, each vertex-disjoint directed cycle forces another deletion. An exhaustive bounded branch on a witnessed cycle can certify infeasibility at a candidate cardinality if all branches close. A time- or node-limited run makes no minimum claim. This graph certificate applies to the specified representation. It does not bound every possible circuit encoding of the dynamics.

For fixed points, separately form the exact polynomial constraints `Fᵢ(x) ⊕ xᵢ = 0` over GF(2). If a residual is `xⱼ ⊕ h(x_without_j)` and no monomial of `h` contains `xⱼ`, substitute `h` into all other constraints and retain a reverse reconstruction order. This gives a bijection between solutions of the residual system and the original fixed points. A substitution is skipped if a local or a cumulative expansion budget would be exceeded. The procedure is exact for every performed substitution. The selected order and the result under a symbolic budget carry no optimality claim. Separate fate-row constraints concern only those requested fixed-point predicates. These results do not transfer to periodic dynamics without time-expanded constraints. [Boolean network model reduction and scope](https://pmc.ncbi.nlm.nih.gov/articles/PMC7597850/)

## Reproduce

Use the existing isolated WSL `atlantis-tensornet` environment with CuPy and the cuStateVec bindings, the archived case bundle from the previous report, and a local licensed MATLAB for the original comparison.

```bash
export PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python tools/benchmark_native_cases.py case-studies/case3-04-r2.json runs/crc-1024.json --starts 1024 --seconds 90 --passes 2
python tools/benchmark_native_cases.py case-studies/case4-03-r2.json runs/hct-10000.json --starts 10000 --seconds 235
python tools/profile_fixed_point_elimination.py runs/structure.json case-studies/case3-04-r2.json case-studies/case4-03-r2.json
python tools/profile_native_gate_submission.py runs/gate-probe.json
python tools/report_native_cases.py runs report
```

Select `--policy grouped` or `--policy singleton` for the matched partition ablations. The bounded expansion worker admits a study after its 10,000-start control run completes with reference agreement. It executes the remaining archived cohorts sequentially. MATLAB uses the unmodified original kernels through `tools/run_matched_matlab_cases.ps1` and `tools/benchmark_matlab_cases.m`. TISON availability remains as documented in the [source audit](../atlantis-tison-replication/SOURCES.md).
