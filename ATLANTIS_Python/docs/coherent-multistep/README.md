# Coherent multi-step biological evolution

Exact cuTensorNet evaluated a **32-variable conditioned regulatory module for 16 updates** on the RTX 4060. The circuit used **105 wires**, including 32 initial-state wires, 32 destination wires and 41 clean scratch wires. The GPU contracted eight selected complex amplitudes and the full norm. The phase-aligned maximum amplitude difference was `5.19e-20`. A separate, reduced-input circuit retained all 32 output variables and used 14 initial wires and 41 scratch wires. Its independent exhaustive input audit confirmed that all 14 retained variables can influence the terminal state. [Raw panel](results/panel.json)

The source is the pinned Biodivine BBM 243 export of the published multicellular rheumatoid arthritis model. Modules hold their external regulators at an identified state from the previously verified trajectory. The 32-variable module uses snapshot 16, has 37 effective cross-variable edges and contains a 14-variable strongly connected component. Every in-scope target has a nonconstant one-step rule after boundary conditioning. Components can represent complexes, cell compartments or activity states. The variable counts in this report measure Boolean regulatory components. The yeast results use the repository’s published-source 15-protein synchronous projection of the stochastic cell-cycle model. [RA model study](https://doi.org/10.1038/s41746-024-01396-y) · [RA source fingerprints](../biological-gpu-scaling/provenance.json) · [Yeast study](https://doi.org/10.1038/s41540-024-00452-3)

## Coherent execution and verification

The clean writer implements `|x⟩|y⟩|0⟩ → |x⟩|y XOR F^T(x)⟩|0⟩`. It writes a synchronous update into fresh reversible registers. In the shared schedule, each layer reads the preceding layer’s Boolean functions. Identities, constants and equal subexpressions share symbolic nodes. The compiler constructs polynomials over those existing nodes and avoids expanding their descendants into a truth table. It computes the required history, XORs terminal readouts into the output register, and reverses the history operations. For a selected readout, the compiler retains its backward dependency cone. This construction acts on arbitrary amplitude and phase assignments by linearity. The execution path consumes gates and uses no transition tables, precomputed marked labels or classical reconstruction between updates. [Compiler](../../atlantis/quantum/coherent_evolution.py) · [Regression tests](../../tests/test_coherent_evolution.py)

The existing full-history and balanced-checkpoint writers are independent scheduling baselines. Full history uses approximately `n(T+1)` wires and `2T−1` XOR updates. Balanced checkpointing uses approximately `n(2+ceil(log₂ T))` wires and recursively pays `2C(floor(T/2))+C(ceil(T/2))` update calls, where `C(1)=1`. Both may need rule-local scratch. The older direct terminal compiler synthesizes a small truth table of `F^T` during compilation. This pilot uses the rule-wise reversible writers. The published yeast fixture supplies authored local rule tables, which are converted to reversible gates before execution. [Existing checkpoint writer](../../atlantis/quantum/ross/general_period.py) · [Existing direct synthesis](../../atlantis/quantum/ross/reversible.py)

The pre-existing product-phase search contracts each circuit-derived rank-one reflection into the complete CUDA boundary state and updates its amplitudes coherently. Its proof and implementation depend on a product reflection. Multi-step phenotype marking uses a general reversible circuit and does not satisfy that restriction. Direct local GPU modes read basis-state outputs between regulatory updates for host assembly. The new evolution circuits keep the quantum registers live until terminal verification. Exact MPS uses zero truncation cutoffs and an extent sufficient for the worst-case exact state on admitted widths. Final stored MPS bonds include padded dimensions and cannot be read as physical Schmidt rank. [Product reflection backend](../../tools/benchmark_coherent_depth.py) · [Tensor and MPS APIs](https://docs.nvidia.com/cuda/cuquantum/26.11.0/python/generated/cuquantum.tensornet.experimental.NetworkState.html)

The verifier prepares an input superposition with alternating phase gates and checks amplitudes against an independent evaluation of the imported rules. Full-vector comparisons cover memory-admitted dense cases through **24 wires** and the 16-wire tensor and MPS controls. The dense interference test applies Hadamards after clean terminal phase marking and agrees with its independent signed transform. Wider tensor runs verify four labelled transitions, forbidden output and scratch amplitudes, and both crossed entries of a two-by-two input/output amplitude minor where the outputs differ. The widest run’s minor had magnitude `2.33e-10`, exceeding the numerical probe errors and witnessing input/output entanglement. The 105-wire result includes the full norm and selected amplitudes. It does not establish full-vector parity over that space. [Verifier and result format](../../tools/benchmark_coherent_evolution.py)

## Width and depth scaling

The following runs use double-precision exact contraction for the same 32-variable module. The table lists the sampled number of initial variables that influence at least one output at the indicated horizon. The 14-variable count at horizon 16 was also verified exhaustively in the separate reduced-input circuit. Every full-register row prepared 32 independent initial qubits. The output register encodes all 32 biological variables even when their terminal dependencies shrink.

| Updates | Wires | Scratch | `u,cx` gates | CX | Depth | Influential initial variables | Cold / warm readout |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 64 | 0 | 140 | 58 | 44 | ≥24 | 0.093 / 0.044 s |
| 2 | 66 | 2 | 137 | 56 | 26 | ≥17 | 0.105 / 0.040 s |
| 4 | 72 | 8 | 174 | 73 | 30 | ≥14 | 0.118 / 0.041 s |
| 8 | 82 | 18 | 216 | 93 | 38 | ≥14 | 0.162 s |
| 16 | 105 | 41 | 309 | 139 | 38 | 14 | 0.218 s |
| 16, reduced initial register | 87 | 41 | 291 | 139 | 38 | 14 | 0.178 / 0.064 s |

The 105-wire run took 1.350 s end to end. cuTensorNet selected 181.5 KiB of scratch for its amplitude accessor and reported cache reuse for later amplitude probes. The CuPy pool reserved 0.333 MiB after use, and device-wide sampled memory peaked at 1,757 MiB. The same simulator passed a 66-wire, 32-variable, 16-update module at snapshot 6. That module’s terminal circuit needed only two influential inputs and reduced to 36 wires. Module topology and horizon affect resource requirements even at the same biological width.

The 8-variable, eight-update compiler comparison used 16, 40 and 72 wires for shared, checkpoint and full-history scheduling. Those circuits used 8, 180 and 60 CX gates, respectively. Dense cuStateVec checked all `2^24` amplitudes for the 12-variable, two-update case. MPS passed the same case with terminal probes and full norm. Paired and register-major layouts both stored maximum bond extent 512. They reserved 1,115 and 1,091 MiB respectively. The 42-wire MPS case exceeded the worst-case rank admission guard, so its actual bonds remain unmeasured. Dense GPU fusion controls reproduced the same 16-wire state within tolerance. Timing samples are single-host observations.

The 15-protein yeast model needed 44 wires, 2,100 CX gates and compiled depth 2,916 for two updates. Its exact GPU contraction used 418 MiB of reserved pool memory, with 5.659 s cold and 1.542 s warm readout. At four updates both the paired and register-major 72-wire circuits hit their deadlines. The traced register-major path chose 3.06 GiB scratch and estimated `6.02e18` operations for its amplitude contraction. The 120-wire balanced-checkpoint run on the 20-variable module also timed out. Its chosen path requested 2.53 GiB scratch and estimated `9.46e19` operations. In both traced failures execution entered contraction with admitted workspace. The observed bottleneck was the selected contraction’s work, with circuit structure and reversible history strongly affecting that work. The first 32-variable connected-scope selection was rejected because it found no qualifying module. Growing downstream from active feedback components produced the successful 32-variable scopes. [Panel and path trace extracts](results/panel.json)

## Multi-step phenotype search

The yeast search marks SBF or Cdc14 activity **after two executed model updates**, using only the selected readout’s initial-state cone. The oracle uses a terminal `Z` with clean uncomputation or XOR phase kickback into a terminal flag prepared in `|−⟩`. The latter keeps the flag in its eigenstate through all rounds and restores it at the end. The quantum search acts on initial conditions of the conditioned model. Experimental biological intervention and global coherence across the original whole models are outside these results.

| Target | Free search wires | Total wires | Rounds | GPU marked probability |
|---|---:|---:|---:|---:|
| SBF | 7 | 12 | 0 | 0.125000 |
| SBF | 7 | 12 | 1 | 0.781250 |
| SBF | 7 | 12 | 128 | 0.962695 |
| SBF | 7 | 12 | 256 | 0.000749 |
| Cdc14 | 5 | 8 | 1 | 0.843750 |
| Cdc14 | 5 | 8 | 256 | 0.865461 |

The SBF basis-decomposed 256-round circuit exceeded its gate guard. The successful Aer-native submission used 46,091 actual instructions. Its separately compiled `u,cx` estimate was 147,717 gates, including 69,114 CX. It took 1.155 s cold and 0.711 s warm for GPU execution and readback. All 128 clean search amplitudes and the total marked probability matched the independent reference. The SBF marked-probability error was `3.57e-15`. High round counts can overshoot, as the 256-round SBF result demonstrates. Classical marked sets are calculated only for verification of completed runs. [Search and resource results](results/panel.json)

## Reproduction and preserved checkpoints

The experiment ran in WSL2 with driver 616.56, Aer GPU 0.18.2 and cuQuantum 26.11.0. The budget was 4 GiB and subprocess deadlines were below five minutes. Raw runs record gates, basis widths, compiler timing, runtime, device readings, fixed inputs and verification scope. The 1,076-component, 572-gene and 924-gene strict direct paths passed replay checks. All 376 tests passed, including five new coherent evolution checks. [Reproduction commands](REPRODUCTION.md) · [572-gene checkpoint](../distinct-gene-gpu/README.md) · [924-gene checkpoint](../expanded-gene-gpu/README.md)
