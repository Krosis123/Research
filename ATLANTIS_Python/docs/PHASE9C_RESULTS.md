# Phase 9C results and checkpoint

Coherent amplification increased the probability of finding synthetic rare basins under matched proposal counts, and some gains survived a matched logical update budget. No end-to-end advantage over the strongest applicable classical method was demonstrated. The cold GPU samples lost to vectorized CPU trajectories, and exact classical solvers recovered the bounded-period synthetic targets quickly using the same rules and known cycle. Prepare the manuscript with these results and stop this line of coherent optimization unless a new predicate comes with a credible advantage under cold accounting.

## Matched discovery

The policy was frozen before the held-out runs. Every stochastic arm starts with the same verified cycle from the all-zero state, with explicit external inputs held at zero in the held-out models. The uniform CPU, vectorized CPU and native CUDA comparators receive identical starts per seed. Stratified proposals balance the lowest two coordinates, adaptive proposals alternate uniform starts and local mutations, and the permutation arm samples without replacement. Each uses the same domain, novelty criterion and verification limit. Stratified, adaptive and quantum proposals deliberately change the proposal law. The independent audit always uses the uniform Boolean law conditional on clamps.

The table reports trials discovering at least one independently verified least-mass novel basin. The rare label is assigned from a separate exhaustive observer over the Boolean start space, after discovery. The two numbers per arm are successes at 24 proposals and at 128 logical updates. Each denominator is 32. The strongest sampled classical comparator is selected descriptively after the experiment, separately for each budget. Exact structural and SAT solvers are reported separately below.

| Case | Dynamic bits | Smallest novel basin mass | Terminal | Return witness | Best sampled classical |
|---|---:|---:|---:|---:|---:|
| AND sink | 3 | 12.5% | 32 / 32 | 32 / 32 | 32 / 32 |
| AND sink | 7 | 0.78125% | 32 / 32 | 32 / 32 | 7 / 7 |
| AND sink | 10 | 0.097656% | 32 / 23 | 32 / 10 | 1 / 1 |
| AND sink | 13 | 0.012207% | 19 / 4 | 19 / 0 | 1 / 1 |
| Delayed shift, H=2 | 7 | 0.78125% | 3 / 0 | 32 / 21 | 7 / 6 |
| Same shift, H=7 | 7 | 0.78125% | 32 / 12 | 32 / 11 | 7 / 6 |
| Period-two toggle | 6 | 3.125% | 32 / 32 | 32 / 32 | 18 / 18 |
| Independent modules | 6 | 1.5625% | 11 / 11 | 11 / 11 | 13 / 13 |
| Rossini4 | 4 | 6.25% | 32 / 32 | 32 / 29 | 32 / 32 |
| Giacomantonio5 | 5 | 12.5% | 32 / 32 | 32 / 32 | 32 / 32 |
| Budding yeast | 15 | 13.29% | Rejected | Rejected | 31 / 26 |
| Held-out BBM 133 | 8 | No novel basin | 0 / 0 | 0 / 0 | 0 / 0 |

The controlled sinks vary feedback size and mass while keeping one-step convergence. The delayed shift varies horizon at fixed rules and basin mass. Its first two steps mark 124 of 128 starts with terminal exclusion, including 123 known-basin starts. The return witness and the longer terminal horizon each mark only the actual rare-basin start. Charging for the longer horizon reduces the gain under the work budget. The existing on-cycle circuit found the delayed shift's target in 28/32 trials at 128 updates because the target is an accessible fixed-point state. It also found the least-mass modules basin in 28/32 trials. It has no generic way to preferentially sample long transients to an unknown cycle, and it was evaluated only for small fixed-point-oriented cases. The period-two toggle demonstrates a genuine cyclic target in this panel.

For the 13-bit sink, terminal discovery was 59.4% at 24 proposals (Wilson 95% interval 42.3–74.5%) and 12.5% at 128 updates (5.0–28.1%). The best sampled classical arm had 1/32 at both budgets, with a 0.6–15.7% interval. The pilot has limited precision for the smaller work-budget difference. For the 10-bit sink, the terminal method's 23/32 at 128 updates gives a 54.6–84.4% interval versus 1/32 for uniform sampling. These findings concern circuit-assisted proposal distributions and the defined work proxy. Structural enumeration used the same biological equations and solved these sink instances directly.

## Time, execution and hardware

The 50 ms warm prefix uses simulation-derived probabilities already in memory. Those probabilities came from genuine GPU circuits and each new iteration count requires a circuit fill. After filling, repeated draws from an identical law are classical. For every case with an executed primary quantum arm, its 24-proposal warm median took about 3–11 ms, versus about 0.2–0.5 ms for vectorized CPU. The warm 50 ms window generally contained the entire proposal cap. This comparison measures success in that bounded window and cannot establish maximum wall-time throughput.

Separate four-seed cold trials included oracle construction, circuit assembly and transpilation, preparation and diffusion, GPU acquisition and independent replay. They clear the proposal cache per trial in an already initialized process. Fresh process or driver starts were outside the timing boundary. The table uses the same four seeds on both sides.

| Case | Cold terminal success by 50 ms | Cold vectorized CPU success by 50 ms | Median terminal first success across completed cold trials |
|---|---:|---:|---:|
| 7-bit sink | 0/4 | 1/4 | 124 ms |
| Rossini4 | 1/4 | 4/4 | 82 ms |

Native CUDA Boolean execution independently matched vectorized CPU labels, canonical cycles and transient lengths for all 3,840 proposals over five cases, including BBM 133. Native CUDA warm medians were 0.52–1.46 ms versus 0.23–0.44 ms for the matched CPU batches. The GPU benchmark intentionally kept the same small batch size of 24. Its result leaves larger batches untested. On the 13-bit sink, exact classical FVS enumeration took 1.90 ms for period one after 4.35 ms of structural preprocessing. The existing reduced-trace enumerator used one bit and took 0.75 ms for period one after the same preprocessing. The independent synchronous SAT reference took 16.8 ms end to end for period one and 10.6 ms for period two. The latter found no exact two-cycle. Exact methods were capped by period and by their individual work limits, and their results describe identities, not basin masses.

Hardware was the RTX 4060 Laptop under WSL2. Aer state-vector runs verified `device=GPU` and cuStateVec in result metadata. GPU and CPU memory fields include sampled device-wide usage and process RSS; device-wide usage includes other allocations. The sampled device-wide maximum was 2,156 MiB under the 4,096 MiB budget. The largest successful circuit had 22 total wires for the checkpoint oracle on the 7-bit delay control. The largest synthetic search register had 13 bits and used 14 total wires. In that case a 44-round circuit had 2,565 simulator-basis gates and depth 441. Its measured assembly, compilation and GPU-call times were approximately 2.2, 37 and 74 ms. GPU-call time includes statevector retrieval and host overhead. The maximum measured probability discrepancy against exact masks and Grover predictions was about `1.6e-15`. Clean-workspace leakage checks are recorded per circuit. No circuit required tensor approximation.

## Transfer, coverage and limitations

Both symbolic compositions rejected yeast at the product-work cap before circuit creation. The 58-dynamic-variable BBM 084 exceeded the pilot's 16-independent-wire gate before either matched CUDA or Aer sampling. Exact SAT independently excluded periods one and two under its declared input condition, in a combined 21.5 ms wall time. This result leaves higher periods open. BBM 133 was a zero-mark control with one observed fixed point and no novel basin in exhaustive bounded replay. The panel therefore demonstrated no held-out biological improvement. The repository's threshold-valid discovery and certification remain available. Coherent threshold-state preparation was untested and the new oracle rejects that input law.

For each recorded prefix, the audit uses 512 fresh starts and the conservative one-sided exact 95% coverage bound. Its seeds are distinct from discovery and frozen sets are fixed before audit draws. Unresolved outcomes count as misses. Aggregate lower bounds are reported as descriptive means over trials, with a shared independent audit cohort to compare methods. For example, the 7-bit sink gave mean warm bounds of 99.42% for terminal amplification and 97.63% for uniform sampling, but its cold terminal bound averaged 97.45%. In the 13-bit sink the audit cohort missed the rare basin altogether. The reported mean 99.42% bound was identical even though discovery differed. At that basin mass, a 512-draw audit misses the rare basin with probability about 94%. The certificate concerns total basin mass and cannot establish rare-attractor recall or completeness.

The main bottlenecks are false-positive long-transient marks, the increasing cost of reversible evolution, symbolic composition growth, and simulator compilation and acquisition costs. Classical structural methods can also exploit the rule coincidences that make some reversible oracles cheap. The 32-trial and four-trial cold cohorts, partial CUDA subset, period caps and Boolean-only state preparation constrain generalization. The evidence supports a conditional black-box query result only. See the [formal analysis and cost model](QUANTUM_RARE_BASIN_SEARCH.md).

## Reproduction

From `ATLANTIS_Python`, use the existing Phase 2A Aer GPU environment and the Phase 8 CUDA and Z3 environments. Select one case per invocation and run GPU cases sequentially. The retained [JSONL panel](PHASE9C_PANEL.jsonl) includes per-arm budget metrics, Wilson intervals, time to first verified discovery, proposal and work totals, unresolved counts, oracle checks, circuit profiles, audit counts and exact-reference basin counts. The complete proposal-level records can be regenerated locally. Cold probes apply only to `sink7` and `rossini4`. Runtime measurements vary with process state and device load.

~~~bash
export PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
mkdir -p /tmp/phase9c
timeout 285s ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_rare_basin_search.py aer sink7 /tmp/phase9c/aer-sink7.json
timeout 285s ~/.venvs/atlantis-tensornet/bin/python tools/benchmark_rare_basin_search.py cuda sink7 /tmp/phase9c/cuda-sink7.json
timeout 285s python tools/benchmark_rare_basin_search.py classical sink7 /tmp/phase9c/classical-sink7.json
python tools/summarize_rare_basin_panel.py /tmp/phase9c /tmp/phase9c-panel.jsonl
~~~

The Aer controls are `sink3`, `sink7`, `sink10`, `sink13`, `delay-short`, `delay-long`, `toggle` and `modules`. The biological cases are `rossini4`, `giacomantonio5` and `budding-yeast-taoma15`, plus the pinned `084.bnet` and `133.bnet` paths from Phase 8C. CUDA cases are `sink7`, `sink13`, `delay-short`, `toggle` and the `133.bnet` path, with an explicitly rejected `084.bnet` case. The structural panel contains the same controls except `delay-long`, which shares its rules with `delay-short`. Run it in the Windows Z3 environment if absent from WSL. The pilot charges six reversible updates per delay-short checkpoint query. That campaign was rerun to correct the initial four-update work charge.

The external BNET files have SHA-256 `1c6762ad3375379a13af83388d399abd73cb0be200b4976d2ea45238f2f42d80` and `92aaa9282e97d878551dca965e1a944c56cb854416386f5a77332713a1ee1d38` respectively. Use the catalog exports pinned in [Phase 8C](REVERSIBLE_COMPILER_EVALUATION.md). Oracle regression coverage is in `tests/test_terminal_oracle.py`. Full regression passed 343 tests. Phase 9C stops here.
