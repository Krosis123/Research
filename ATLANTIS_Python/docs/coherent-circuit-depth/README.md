# Coherent circuit depth optimization

This checkpoint compares multi-round Grover circuits for two conditioned readouts from the 1,076-variable multicellular rheumatoid arthritis model. The eight-bit apoptosis predicate uses two synchronous updates. The inflammation predicate inhibits the selected inputs to the model's disjunctive readout. The searches act on these regulatory cones with the source equations, external input conditions and initial pulse semantics from the previous validation. [Prior validation](../coherent-biological-search/README.md) · [Source biological study](https://doi.org/10.1038/s41746-024-01396-y)

## Why the previous contraction timed out

The 12-search-bit, 23-wire, eight-round ladder circuit again timed out at 170 seconds. cuTensorNet assembled the network and finished planning in 10.43 seconds. It selected 2.53 GiB of scratch workspace, zero cache and a projected contraction cost of `2.5873e16` floating-point operations. The final log entry was the start of contraction execution. The deadline fell inside execution after planning, with the requested workspace within the 4 GiB budget. The trace leaves internal allocation and kernel time within that last call unresolved. [Instrumented trace](results/legacy-eight-round.log) · [cuTensorNet optimizer and workspace](https://docs.nvidia.com/cuda/cuquantum/26.11.0/python/generated/cuquantum.tensornet.Network.html)

The 31-wire MPS case reached a separate admission guard. The guard charges `96 sum(D_i D_(i+1))` bytes, where `D_i = 2^min(i,w−i)` bounds the Schmidt rank at cut `i` on `w` wires. It charges three complex128 state representations including the physical dimension. The rejected circuit did not launch. Its actual ranks remain unmeasured.

## Exact quantum transformations

**Phase kickback.** A clean reversible predicate XOR into a flag gives its phase in one application when the flag is prepared in `|−⟩`. The circuit prepares the flag once, leaves it untouched by the diffusers and restores it at the end. The two-tick checkpoint still uncomputes every first-tick regulatory intermediate inside the reversible predicate. Within the diffuser, a relative-phase Toffoli ladder surrounds a target gate that leaves the ladder controls unchanged. Its inverse cancels these relative phases and restores the workspace. [Relative-phase Toffoli identities](https://doi.org/10.1103/PhysRevA.93.022311)

**Direct product phase.** A disjunction of distinct literals compiles to a multi-controlled `Z` with local polarities and, when required, a global phase. The compiler recognizes the structure in the regulatory expression. The resulting logical circuit contains preparation gates, a phase gate and a diffuser. The hardware-basis route lowers each controlled `Z` with one reusable clean work wire and a conditionally clean multi-controlled X synthesis. [Khattar and Gidney](https://arxiv.org/abs/2407.17966) · [Qiskit synthesis](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/synthesis)

**Contraction with round boundaries.** The product-phase backend reads each controlled phase and its paired local basis changes from the circuit. It represents the resulting reflection as `I − 2|v⟩⟨v|`, with `v` formed from one factor per qubit. It contracts `⟨v|ψ⟩` on GPU and updates the whole complex state tensor after each gate. Both reflection types reuse a contraction plan and workspace across rounds. This costs `O(r·2^n)` work and `O(2^n)` memory for `n` search wires and `r` rounds. The simulator keeps a coherent boundary state with all amplitudes, and that state imposes an exponential memory cost.

**Matrix product trial.** The same product-controlled gate can be applied as a rank-two MPO. Exact arithmetic keeps each full reflection of these uniform-search states in the span of two product states. The candidate rank cap allows for temporary bond growth when multiplying by the MPO. Numerical parity tests establish whether that representation works on the installed stack.

## GPU stage profile

The eight-bit apoptosis circuit retains five first-tick intermediates in its 14-wire checkpoint. The isolated stages below report level-1 `u,cx` compiled depth and timed cuStateVec runs in milliseconds, including initialization and readback. An isolated stage has its own transpilation and starts from zero. The composed circuit can cancel or reorder gates across block boundaries. [Legacy stage profile](results/apo8-legacy-blocks.json) · [Kickback stage profile](results/apo8-kickback-blocks.json)

| Stage | CX | Depth | GPU run and readback, ms |
|---|---:|---:|---:|
| State preparation, eight Hadamards | 0 | 1 | 5.68 |
| Reversible first-tick evolution | 22 | 13 | 5.00 |
| Terminal biological predicate | 44 | 79 | 6.09 |
| Erase first-tick state | 22 | 13 | 5.00 |
| Legacy marking Z | 0 | 1 | 4.78 |
| Legacy inverse predicate | 106 | 130 | 9.28 |
| Legacy complete phase oracle | 180 | 240 | 14.68 |
| Kickback complete phase oracle | 106 | 126 | 9.71 |
| Legacy diffuser | 66 | 97 | 8.15 |
| Kickback diffuser | 36 | 54 | 6.08 |

At 32 rounds the apoptosis circuit went from **7,872 to 4,544 CX gates** and **depth 10,529 to 5,633**, reductions of 42.3% and 46.5%. Two warm runs averaged 490 ms before and 305 ms after optimization. At eight rounds, forcing Aer fusion produced 51.4 ms average warm time compared with 73.0 ms under the default fusion policy. Aer reported `fusion.applied=true` only in the forced run. Qiskit optimization level 3 reduced 1,136 CX to 1,128 but increased depth from 1,409 to 1,424. These are single-host comparisons with two warm repetitions per configuration. [32-round baseline](results/apo8-legacy-32.json) · [32-round kickback](results/apo8-kickback-32.json) · [Aer fusion](results/apo8-kickback-aer-fused.json) · [Level 3 compilation](results/apo8-kickback-fusion.json)

For 12-bit inflammation at eight rounds, the one-clean-wire basis circuit executed with 13 total wires, 960 CX and depth 1,713. The legacy tensor circuit compiled to 23 wires, 2,832 CX and depth 4,065. The optimized physical-basis circuit cuts width by 10 wires, CX by 66.1% and depth by 57.9%. Aer verified all 4,096 amplitudes at this depth and took 67–73 ms in warm runs. [Basis-lowered GPU execution](results/infl12-product-dense-8.json) · [Legacy compile and timeout](../coherent-biological-search/results/inflammation-12-deep-plan.json)

## Multi-round execution and contraction scaling

The panel used the same fixed round counts for both objectives. Every passing row checked every search amplitude against the signed reference up to one global phase, including the total marked probability and workspace leakage. The GPU evaluations ran before the independent classical truth calculation. Separate phase controls are archived for both implementations. Extra rounds can reduce success, as the apoptosis result at two rounds shows. Neither objective uses a marked-state count to choose its circuit.

| Rounds | Apoptosis success, 8 search bits | Inflammation success, 12 search bits | Inflammation GPU contraction and update, warm median |
|---:|---:|---:|---:|
| 1 | 0.91474056 | 0.00219584 | 0.39 ms |
| 2 | 0.00088481 | 0.00609160 | 0.41 ms |
| 4 | 0.39720893 | 0.01964697 | 0.70 ms |
| 8 | 0.83720907 | 0.06891824 | 1.33 ms |
| 16 | 0.98618539 | 0.24314459 | 2.82 ms |
| 32 | 0.14226701 | 0.72221431 | 6.12 ms |

The 12-bit product contraction applied 64 reflection gates for 32 rounds. It planned two one-slice contractions in 285 ms, reserved 0.72 MiB of CuPy pool, and matched the exact success probability to `9.0e-14`, with maximum aligned amplitude error `5.3e-14`. At 20 bits the same 32-round circuit checked all 1,048,576 amplitudes, reached **0.40239%** success from a uniform fraction of `1/1048576`, and had an amplitude error of `6.3e-15`. It used a 112 MiB reserved pool, 297 ms of planning, about 191 ms of setup, and 22.5–24.0 ms warm GPU contraction and update time. The 20 logical wires exclude workspace that a gate-based hardware lowering would require. [12-bit result](results/infl12-blocked-32.json) · [16-bit result](results/infl16-blocked-32.json) · [20-bit result](results/infl20-blocked-32.json)

| Legacy 12-bit explicit contraction | Estimated FLOPs | Planning | First / repeated contraction | Outcome |
|---|---:|---:|---:|---|
| 1 round | 2.73 million | 0.426 s | 17.8 / 10.4 ms | Verified |
| 2 rounds | 3.98 billion | 0.723 s | 150.6 / 136.2 ms | Verified |
| 4 rounds, diagnostic retry | 624 billion | 6.59 s | 17.4 s | Verified after initial 100 s timeout |
| 8 rounds | 5.15 quadrillion | 24.9 s | No execution | FLOP guard |

The four- and eight-round legacy paths expose the cost of contracting whole circuits. The diagnostic retry at four rounds chose eight slices and used a 2.38 GiB workspace. The original two-repetition attempt timed out at 100 s and left no selected path or timing breakdown. Grouping the search wires at two rounds, using the diagonal-aware parser in both cases, reduced the estimated FLOPs from 3.98 to 2.78 billion and reserved pool from 321 to 213 MiB. Re-running the configured path reused its workspace. Enabling only diagonal parsing preserved the path estimate and pool size. These estimates describe selected paths from a bounded four-sample optimizer. [One-round path](results/infl12-path-1.json) · [Two-round path](results/infl12-path-2.json) · [Four-round retry](results/infl12-path-4-traced.json) · [Grouped order](results/infl12-path-grouped.json) · [Eight-round rejection](results/infl12-path-8.json)

The legacy 31-wire MPS guard estimated about **224 GiB** against 4 GiB available. The product circuit needed only 12 wires, but max bond extent 4 still failed amplitude parity at four or more rounds in the 12-bit case. The eight-round amplitude error was `0.00529`. Enabling the full 12-wire bond extent of 64 recovered eight-round parity to `2.3e-14` and 32-round parity to `4.5e-13`. The 32-round run took 4.58 s of initial computation and reserved about 98 MiB. The formal span bound alone is an insufficient admission test for this configured numerical implementation. The 20-bit capped-MPO attempt hit its 120 s deadline. [MPS guard](results/infl16-mps-guard.json) · [Small-cap parity failure](results/infl12-mpo-8.log) · [Full extent, eight rounds](results/infl12-mpo-cap64-8.json) · [Full extent, 32 rounds](results/infl12-mpo-cap64-32.json)

## Matched classical search

Each attempt charges one state preparation and one final verification. The legacy implementation uses a forward and inverse predicate for each marking operation. Kickback uses one reversible predicate evaluation per round. For the product circuit the table charges one unit per compiled marking operation plus terminal verification and also records the more conservative legacy-equivalent budget. Diffusion, compilation and all simulation costs stay visible separately. IID and without-replacement budgets match the measured single-attempt success probability using the independently verified marked fraction.

| Executed case | Success | Logical phase calls plus verification | Uniform draws to match | Distinct draws to match |
|---|---:|---:|---:|---:|
| Apoptosis, 8 bits, 1 round | 91.474% | 2 | 6 | 6 |
| Apoptosis, 8 bits, 16 rounds | 98.619% | 17 | 11 | 11 |
| Inflammation, 12 bits, 32 rounds | 72.221% | 33 | 5,246 | 2,959 |
| Inflammation, 20 bits, 32 rounds | 0.40239% | 33 | 4,228 | 4,220 |

For 12-bit inflammation, 65 draws under the legacy-equivalent comparison yield 1.57% IID and 1.59% without replacement. The structure-aware classical baseline found a witness in 25 partial evaluations, taking approximately 0.10 ms after the shared 1.61 ms of Boolean expression construction. Independent witness verification took about 1.55 ms. Exact vectorized evaluation of all 4,096 candidates took 1.70 ms. For 20 bits the structured witness took about 0.24 ms plus 1.71 ms for independent verification, with 41 partial evaluations. These classical methods see the same regulatory equations. The clearest gain remains a reduction in queries against uniform sampling. The stronger classical baselines still win once orchestration and circuit resources are included. [12-bit comparisons](results/infl12-blocked-32.json) · [20-bit comparisons](results/infl20-blocked-32.json)

## Amplitude estimation at matched reliability targets

The four-bit apoptosis experiment reran the fixed depths `(0, 1, 2, 4)` with 256 independent 32-shot blocks per depth. The optimized circuits used 224 coherent predicate evaluations and 128 terminal readouts per block. Classical Monte Carlo used the same pulse law and target. Both methods used nominal 95% confidence sets. A block passed jointly when its estimate was within 0.04 of truth, the set covered truth, and the set's span was at most 0.08. Truth was independently enumerated after simulation. [GPU shots, estimator outputs and raw classical counts](results/amplitude-kickback.json)

| Method | Calls per block | Joint passes | Exact 95% interval for joint pass rate |
|---|---:|---:|---:|
| GPU likelihood amplitude estimation | 352 | 249/256 | 94.45–98.89% |
| Classical Monte Carlo | 352 | 30/256 | 8.05–16.31% |
| Classical Monte Carlo | 576 | 244/256 | 91.96–97.55% |
| Classical Monte Carlo | 704 | 245/256 | 92.44–97.84% |

These observations show a call-budget improvement against matched-budget Monte Carlo for the joint target on this case. The uncertainty intervals overlap at the two higher classical budgets, and the pilot did not specify a noninferiority margin. Exact classical evaluation still gave the answer in 16 calls. The GPU shot batch took 0.290 s excluding compilation and fitting. Vectorized CPU sampling and evaluation took 0.0054 s across all 256 replicates and all classical budgets. The exact and structure-aware baselines retain the computational advantage on this case.

## Direct GPU regression and reproducibility

The strict direct cuStateVec path reproduced the archived seed-11808 initial state and both subsequent network states. It used 380 circuits across two updates and evaluated all 853 dynamic rules in each update, with zero classical rule fallback. These are local GPU circuits within the 1,076-variable trajectory. All **365 regression tests passed**. The new circuit tests check signed phase, all amplitudes, clean scratch and equivalence of the lowered product phase for both target polarities. [Strict direct GPU record](results/direct-smoke.json) · [Reproduction commands](REPRODUCTION.md)
