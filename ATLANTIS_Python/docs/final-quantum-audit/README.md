# Final quantum optimization and engineering checkpoint

Baseline `2462ba3` on `local-gpu-scaling`. This phase passed four-, eight- and sixteen-update coherent evolution on the 15-protein yeast model using an exact GPU sparse statevector. It strengthened verification of the prior 105-wire module, compared unknown-count amplification methods, and reproduced seven milestones on the RTX 4060 Laptop GPU. [Integrity audit](QUANTUM_INTEGRITY.md) · [Backend architecture](BACKENDS.md) · [Reproduction](REPRODUCTION.md) · [Study guide](STUDY_GUIDE.md) · [Source roadmap](READING_ROADMAP.md) · [Claims matrix](CLAIMS.md)

## Yeast contraction and exact sparse gate execution

The earlier four-update yeast tensor run timed out in contraction at 72 wires. Its traced path requested 3.06 GiB of workspace. This phase profiled a fixed complex amplitude with an explicit cuTensorNet path, recording operands, planning time, the largest intermediate and slicing. Lowering to native controlled gates and changing the path search reduced the estimated work substantially. Each profiled plan exceeded the preset `3e12` FLOP launch bound. The requested minimum slice count sets a lower limit. The optimizer can choose a larger count to fit the memory or optimizer constraints.

| Four-update path | Operands | Planning, s | Estimated FLOPs | Slices | Largest intermediate |
|---|---:|---:|---:|---:|---:|
| Compiled u,CX, four samples | 10,768 | 73.76 | 3.08e20 | 8,589,934,592 | 1 GiB |
| Native gates, four samples | 14,070 | 55.52 | 7.06e13 | 1,024 | 2 GiB |
| Native gates, sixteen samples, minimum 16 slices | 14,070 | 73.42 | 2.67e13 | 512 | 2 GiB |

The successful representation exploits the same gate sequence’s exact sparse support. A CUDA thread carries the multiword basis index and complex amplitude for one prepared branch and applies every suffix gate. It keeps the entire occupied support on the device until terminal readout. The independent verifier checks every occupied index, amplitude, norm and clean scratch register. The maximum phase-aligned error across the yeast cases was `1.36e-18`. Circuit counts below use native reversible writer gates and exclude input preparation.

| Schedule | Updates | Total wires | Scratch wires | Writer gates | Complete support | Cold / warm gate execution |
|---|---:|---:|---:|---:|---:|---:|
| Shared | 4 | 72 | 42 | 799 | 32,768 | 99.90 / 0.59 ms |
| Shared | 8 | 128 | 98 | 1,711 | 32,768 | 20.32 / 1.07 ms |
| Shared | 16 | 240 | 210 | 3,535 | 32,768 | 21.07 / 3.04 ms |
| Balanced checkpoint | 16 | **90** | **60** | 9,315 | 32,768 | 26.84 / 5.66 ms |
| Full history | 16 | 255 | 225 | 3,565 | 32,768 | 18.47 / 3.12 ms |

The shared 16-update run took 1.20 s end to end and reserved 2.83 MiB in the simulator pool. The checkpoint reduced width by 150 wires relative to the shared schedule and increased gate applications 2.64 times. For this circuit family, gate support and the number of prepared branches determine sparse cost. cuTensorNet’s selected paths were limited by contraction work, slicing and planning. The pool metrics measure simulator allocations and the raw records separately preserve device-wide memory and sampled utilization. The runs were short relative to some telemetry samples, so utilization gives coarse context. The first sparse sampling attempt encountered a missing cuRAND library. The successful version generates seeded uniforms on the host and samples the GPU cumulative Born distribution.

## Stronger verification of the 105-wire module

The 16-update writer has 32 initial rails, 32 terminal rails and 41 scratch wires. Checking the writer’s instructions identified 18 initial rails outside its gate support. Those wires retain their known H or HS product states, so exact factorization leaves 14 coherently active inputs. The CUDA run checked all **16,384** nonzero amplitudes and basis indices in the active component. The support comparison verified all outputs and zero workspace on every branch. Its maximum amplitude error was `1.68e-18`. The verified input/output Schmidt rank was **8,192**.

An additional gate circuit computed the terminal state, marked one output with Z and applied the inverse writer. All 16,384 signed amplitudes and clean terminal/scratch rails matched the independent phase reference to `3.83e-18`. The run also drew 256 Born samples from the CUDA support. A separate exact cuTensorNet light-cone contraction on the original circuit gave $\langle Y_4\rangle=1$ for a phase-prepared spectator, $\langle Z_1\rangle\approx0$ for an output and $\langle Z_{64}\rangle,\langle Z_{104}\rangle\approx1$ for scratch wires. The output marginal matched the sparse calculation. An initial generic tensor expectation/sampling request reached its 110 s timeout. The light-cone requests passed in 2.63 s end to end. Together these provide complete support verification for the factorized circuit and independent selected-property verification on the original tensor representation. Dense full-vector verification remains a separate 24-wire result. [Raw optimization evidence](results/optimization.json)

## Adaptive search and accounting

Both policies start with a uniform state on seven SBF inputs and execute the two-update predicate on a 12-wire circuit. BBHT draws Grover depths from its growing window. Fixed-point search tries successively deeper $\pi/3$ circuits. Each policy can use 60 target-phase calls and 12 attempts per trial, and it stops after an independently verified measured candidate. The count of good inputs is measured independently after the run for analysis.

| Method | Verified trials | Target-phase calls | Coherent writer calls | Candidate checks | Classical update checks | GPU job time |
|---|---:|---:|---:|---:|---:|---:|
| BBHT | 64/64 | 57 | 57 | 199 | 398 | 1.41 s |
| π/3 fixed point | 64/64 | 405 | 810 | 178 | 356 | 1.74 s |

There were no estimation calls in either policy. The benchmark records 1.65 s and 1.98 s for the two search loops including compilation and candidate verification. The separate four-circuit GPU verification curve measured marked probabilities of 0.125000, 0.330078, 0.699342 and 0.972822 with 0, 1, 4 and 13 target-phase calls. Curve setup and diagnostic oracle calls are outside the search trial budget and in the raw data. The pinned 256-round SBF run reproduced a marked probability of 0.000749. Adaptive stopping succeeded on this case, where a fixed large round count overshot. [BBHT](https://arxiv.org/abs/quant-ph/9605034) · [Grover π/3](https://doi.org/10.1103/PhysRevLett.95.150501)

## Engineering closeout

The fresh replays cover the synthetic 1,000-node trajectory, the verified period-130 biological cycle, the 572-gene fixed point, the 924-gene conditional activity evaluation, the 256-round SBF run, 20-input amplitude estimation and the 105-wire tensor circuit. The 24-wire exact MPS check also passed. All **382 tests** passed, including six new regression checks. The audit records traditional dense and tensor resource limits, preserves the archived comparison modes, and makes default BNET auto mode execute quantum gates directly for multiple starts. Historical checkpoints `d84f5b9`, `f40e3f8`, `2462ba3` and `468914b` anchor the earlier results. [Reproduction evidence](results/reproduction.json)
