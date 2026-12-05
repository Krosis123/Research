# Local direct GPU simulation pilot

## Result

This pilot executed every dynamic rule directly on the RTX 4060 Laptop GPU at each synchronous update. Each direct experiment used Qiskit Aer with cuStateVec, serial simulator experiments, and a 4,096 MiB simulator working limit. The 500-, 600- and 1,000-node synthetic networks all produced independently verified period-two attractors. The 760-bit spatial Skin2D export produced a verified fixed point. The 1,076-bit multicellular RA stress case passed 60 direct updates and remained unresolved at that horizon. These are trajectories assembled from local quantum circuits on a classical host. The three target sizes are synthetic regulatory nodes. Skin2D represents 190 encoded spatial components from a 198-component source model. Distinct biological gene counts were not established.

### Direct execution

| Case | Boolean variables / GPU rules | Starts | GPU circuits | Max wires | Compiled gates / max depth | Updates verified | Transient lengths | Verified periods | End to end (s) |
|---|---:|---:|---:|---:|---:|---:|---|---|---:|
| Synthetic 100 | 100 / 100 | 1 | 400 | 9 | 360 / 13 | 10 | 8 | 2 | 2.93 |
| Synthetic 250 | 250 / 250 | 1 | 1,400 | 9 | 900 / 13 | 14 | 12 | 2 | 5.20 |
| Synthetic 500 | 500 / 500 | 1 | 2,800 | 9 | 1,800 / 13 | 14 | 12 | 2 | 8.95 |
| Synthetic 600 | 600 / 600 | 1 | 3,360 | 9 | 2,160 / 13 | 14 | 12 | 2 | 10.38 |
| Skin2D | 760 / 695 | 1 | 9,386 | 19 | 25,963 / 527 | 19 | 18 | 1 | 41.99 |
| Synthetic 1,000 | 1,000 / 1,000 | 1 | 5,600 | 9 | 3,600 / 13 | 14 | 12 | 2 | 17.35 |
| Synthetic 1,000 | 1,000 / 1,000 | 4 | 15,290 | 9 | 3,600 / 13 | 55 | 12, 10, 12, 13 | 2, 2, 2, 2 | 47.16 |
| Multicellular RA, 24-update cap | 1,076 / 853 | 1 | 19,176 | 25 | 2,560 / 69 | 24 | Unresolved | Unresolved | 54.34 |
| Multicellular RA, 60-update cap | 1,076 / 853 | 1 | 47,940 | 25 | 2,560 / 69 | 60 | Unresolved | Unresolved | 136.50 |

All rows in this table had zero classical rule fallback. Each executed record in [results](results) includes ordered state bits and attractor SHA-256 identifiers where an attractor was recovered, sampled GPU memory and utilization, configuration, and compilation, simulator job, classical orchestration and verification times. The four-start row recovered four different cycles. The field `gpu_rule_evaluations` counts rule outputs across trajectory rows, including results shared within a tick. The `circuits` field counts actual simulator executions. The experiment yields no attractor completeness or basin coverage certificate.

Compiled gate counts sum the reusable per-group circuit bodies once, excluding state preparation and probability output operations. Maximum depth is over those bodies. GPU circuits are counted across all updates. Aer records GPU and cuStateVec on every returned experiment. Device samples provide aggregate used VRAM and utilization, including desktop and runtime context allocations. The original six one-start runs showed sampled changes of 39–147 MiB above the pre-run device baseline and peak utilization of 35–49%. The 24-step RA run showed an 899 MiB sampled increase and 72% utilization. A raw double-precision state vector for 19 wires occupies 8 MiB. At 25 wires it occupies 512 MiB, with a conservative admission estimate of 1,536 MiB. Short-lived and concurrent allocations can alter device samples.

![Width and work plotted against network size](direct-scaling.svg)

The published-source RA stress case uses Biodivine's CaSQ export of the multicellular interaction map with all 223 external inputs held low. The original export contains three pairs of identifiers that differ only by case. The benchmark assigns stable one-to-one symbols, checks the indexed expression instructions against the original case-sensitive names and records both fingerprints. With the normal 21-wire limit, the compiler rejected one 24-input inflammation phenotype rule. ANF exceeded the term budget, and all alternatives exceeded the support budget. A bounded width check found a 25-wire zero-scratch decision-diagram lowering using 50 native operations. The opt-in direct width passed the existing memory guard and admitted all 853 dynamic rules. The main application retains its 21-wire default. [Default-width rejection](results/ra1076-default-width.json) · [25-wire execution](results/ra1076.json) · [Source and scope](provenance.json)

The configured resource caps limited the extended run to 50,000 circuits and a 245-second simulator deadline. At 799 circuit executions per update, 63 updates would exceed the circuit cap. The 60-update run spent 131.02 s in simulator jobs and peaked at 2,386 MiB sampled device-wide VRAM. It verifies direct simulation of the model under the declared inputs and leaves the attractor unresolved. The figure uses the shorter 24-update run. [60-update record](results/ra1076-60-updates.json)

### Execution mode audit

| Existing route | Computation |
|---|---|
| `direct` | For each tick, the host gathers local input bits from the same old state and prepares basis-state inputs to reversible group circuits. Aer evaluates the circuits and returns output probabilities. The host reads deterministic output labels, assembles the synchronous successor, detects cycles and runs an independent replay. |
| `tables` and `grouped` | GPU circuits generate local truth tables once. CPU lookup and assembly implement subsequent regulatory updates. `auto` may select this mode, so the strict pilot explicitly selects `direct`. |
| `dense`, `tensor`, `mps` | Coherent feedback-coordinate proposals use statevector or exact tensor execution for admitted short-period predicates. Classical reconstruction verifies candidate attractors. These modes use the existing exact search predicates and resource guards. |
| Full-state reversible evolution | The historical compilers carry logical states and auxiliary history through a coherent circuit. This is a different execution contract from this pilot's per-tick basis-state evaluation. |
| Classical fallback | Available only with explicit consent for hybrid modes. Restricted rules cause the strict benchmark to fail instead. Fixed external inputs are declared stationary conditions and have no dynamic rules. |

The direct engine caches compiled circuits only. Within one tick it submits a circuit once per distinct input assignment for each group and can share that result across trajectories in the same tick. The next tick submits circuits again even if it encounters the same inputs. It checks complete and unique coverage of all regulatory targets, backend metadata for every admitted result, and deterministic output probability to `1e-9`. Benchmark replay independently applies the original expression evaluator to every state update, then checks each complete cycle against the same equations. This classical verification checks results after obtaining them from circuits. Skin2D uses the existing fingerprinted Van Ham manifest and validates every initial and successor state under the 65 zero-clamped external bits.

### Batching and hardware resources

The matched 1,000-node single-start runs executed 5,600 circuits with the same attractor and transient. Batch limits of 16 and 64 used 350 and 98 simulator submissions and took 19.08 s and 17.35 s respectively. Simulator job time was 16.79 s and 16.03 s. This is one run per setting on one host. The larger batch cap reduces launches, with timing variability unmeasured. Compilation took about 0.16–0.19 s. The execution path retains the existing bounded grouping, adaptive per-rule synthesis, clean-ancilla reuse within groups, and serial simulation per batch. No persistent GPU state or cross-job memory reuse is assumed. Keeping assignments, outputs and cycle detection GPU-resident would require a different host-to-device interface. Circuit cutting adds contraction or sampling work across boundaries, and this pilot had no local width or memory failure that required it for the six primary runs.

Aer directly supports multi-control gates. For the 1,000-node circuit collection it reported 600 explicit CX, 1,400 CCX and 800 MCX instructions. Skin2D used 312 CX, 378 CCX and 6,872 MCX. These are logical instructions per compiled collection rather than physical device gate counts. A textbook ancilla-free six-CX decomposition of CCX alone accounts for 8,400 additional CX in the synthetic collection and 2,268 in Skin2D before the MCX decomposition, layout, routing or compiler cancellation. Group widths of 9 and 19 are before any extra hardware compile ancillas. The 13- and 527-layer depths precede native gate synthesis and routing. Repeated basis preparation, measurement, early/late state readout, limited connectivity and error accumulation across long entangling sequences would all matter on hardware. No physical backend, transpiler target or device error rate was used to infer hardware performance.

### Global coherent execution

The period-one reduced-coordinate planner rejected the large cases before quantum execution. The verified heuristic feedback cuts were 300, 360 and 600 for the synthetic 500-, 600- and 1,000-node cases. Even their mandatory `A`-node self-loops require 100, 120 and 200 feedback variables respectively. Each exceeds the compiler's 20-trace-bit fixed-point admission limit before oracle workspace is considered. The current coherent predicates cannot enforce Skin2D's valid threshold state space. The all-zero-input multicellular RA model admitted a 15-variable feedback cut for its 853 free variables, then hit an exact symbolic ANF term guard in the coherent oracle. These are different bottlenecks. Switching from dense statevector to TN or MPS cannot bypass the present predicate-construction guards. A monolithic complex128 dense vector for the synthetic 500-node input register alone takes `2^504` bytes before an output register or scratch is added.

The small positive control used the same exact reversible phase-oracle compiler on two coupled synthetic motifs. It checked all 64 feedback labels against full-state reconstruction and original equations, then derived the phase signs and interference reference independently. Both exact cuTensorNet and uncapped GPU MPS reproduced the reference across 12 circuit wires. The largest phase-aligned amplitude error was `1.43e-13`, with scratch leakage below `4.82e-26`. The measured all-zero interference probability was `0.66015625`. The all-to-all `u,cx` compilation used 3,150 CX gates and depth up to 6,853. Exact TN took 6.8–8.4 s per circuit and reserved 70–77 MiB in the CuPy pool. Exact MPS took 79–81 s, reserved about 133 MiB and returned a maximum stored bond extent of 64. This extent is not the numerical Schmidt rank. The reserved pool total is not the optimizer's contraction workspace. These measurements demonstrate correct coherent phases and uncomputation on the control and expose an MPS cost on this circuit. They do not establish how generic monolithic TN or MPS would scale on the large panels. All approximation safeguards remain intact. [Raw coherent record](results/coherent.json) · [NVIDIA tensor-network interfaces](https://docs.nvidia.com/cuda/cuquantum/latest/python/tensornet.html)

### Reproduce

Start in `ATLANTIS_Python` inside WSL. Reuse the audited [Aer GPU and cuTensorNet environments](../EXTERNAL_REVIEW.md) and the pinned model URLs in [provenance.json](provenance.json). Confirm the model hashes before running. The direct runs used Qiskit 2.6.2, Aer GPU 0.18.2, cuStateVec 1.6.0.post1 and NVIDIA driver 616.56. Use `--mode direct --compiler adaptive` with the normal `python -m atlantis.bnet_cli` entry point. The integer settings `--direct-batch-size` and `--direct-alternative-width` are exposed there. The benchmark harness adds per-update independent replay.

```bash
export PYTHONPATH=. OPENBLAS_NUM_THREADS=2 CUDA_VISIBLE_DEVICES=0
mkdir -p local-results
aer="$HOME/.venvs/atlantis-gpu-phase2a/bin/python"
tn="$HOME/.venvs/atlantis-tensornet/bin/python"
for size in 100 250 500 600; do
  timeout 285s "$aer" tools/benchmark_direct_scaling.py "local-results/synthetic-$size.json" --size "$size"
done
timeout 285s "$aer" tools/benchmark_direct_scaling.py local-results/epidermis-2d.json --epidermis /path/to/big_model.bnet --horizon 32
timeout 285s "$aer" tools/benchmark_direct_scaling.py local-results/synthetic-1000.json --size 1000
timeout 285s "$aer" tools/benchmark_direct_scaling.py local-results/synthetic-1000-batch16.json --size 1000 --batch 16
timeout 285s "$aer" tools/benchmark_direct_scaling.py local-results/synthetic-1000-4starts.json --size 1000 --starts 4
timeout 285s "$aer" tools/benchmark_direct_scaling.py local-results/ra1076-default-width.json --bnet /path/to/ra1076.bnet --horizon 24 --fix-undeclared-inputs-zero --case-safe-symbols
timeout 285s "$aer" tools/benchmark_direct_scaling.py local-results/ra1076.json --bnet /path/to/ra1076.bnet --horizon 24 --fix-undeclared-inputs-zero --case-safe-symbols --alternative-width 25
timeout 285s "$aer" tools/benchmark_direct_scaling.py local-results/ra1076-60-updates.json --bnet /path/to/ra1076.bnet --horizon 60 --fix-undeclared-inputs-zero --case-safe-symbols --alternative-width 25
timeout 285s "$tn" tools/probe_coherent_scaling.py local-results/coherent.json --epidermis /path/to/big_model.bnet --ra /path/to/ra1076.bnet
python tools/plot_direct_scaling.py local-results local-results/direct-scaling.svg
```

The synthetic generator connects each five-node feedback motif to its predecessor in a directed ring. Every rule is nonlinear and depends on each of its declared inputs. The dependency graph is strongly connected. The family controls local-rule complexity across sizes, so the narrow wires and near-linear circuit count are specific to this sparse construction. The biological cases provide separate stress tests.

## Checkpoint

The pilot branches from `468914b`. All 354 regression tests passed on the existing Windows environment, including six added cases. Tests check resubmission on repeated inputs, sharing of identical inputs within a tick, complete circuit coverage, budget-constrained wider lowering, preservation of case-sensitive model symbols, and absence of inactive padding in the synthetic motif. GPU checks ran separately in the recorded WSL2 environments. The remaining limitations are circuit execution and host submission cost for long direct trajectories, the need for a threshold-aware coherent predicate, and the symbolic expansion guard on reduced RA oracles. No IBM cloud job was submitted.
