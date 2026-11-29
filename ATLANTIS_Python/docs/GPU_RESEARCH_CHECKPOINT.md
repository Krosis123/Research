# ATLANTIS GPU research checkpoint

**30 November 2026 · `codex/atlantis-gpu-phase1` · starting checkpoint `859ddee`**

## GPU statevector integration

`Settings(engine='aer_gpu', precision='double', max_memory_mib=4096)` selects Aer GPU with cuStateVec through the existing circuit executor. `aer` selects CPU statevector, and `single` selects complex64. The desktop exposes both settings. Preflight and compiled-width checks apply a 3× statevector allowance. GPU selection fails on a CPU-only build, and execution fails if Aer metadata does not report GPU statevector with cuStateVec. Existing IBM execution retains its own executor and confirmation path.

On WSL2 the integrated GPU run executed five 16-qubit Rossini4 search circuits and recovered all five exact fixed-point attractors for four genes. The existing exact-M and coverage audit still use classical enumeration. A seven-qubit, two-gene QPE test produced identical CPU and GPU histograms with 4,096 shots and the same Aer seed. The Phase 2A amplitude and trace evidence is in the [validation checkpoint](GPU_PHASE2A_CHECKPOINT.md). The 40-test quantum integration suite passed at the statevector commit `723010f`.

## GPU tensor-network integration

Aer 0.18.2 ran a three-qubit GHZ circuit with `device=GPU` and `method=tensor_network`. It returned 62 `000` and 66 `111` from 128 shots. The [pinned Aer contractor source](https://github.com/Qiskit/qiskit-aer/blob/0.18.2/src/simulators/tensor_network/tensor_net_contractor_cuTensorNet.hpp) derives a contraction workspace limit from 90% of available device memory divided by OpenMP threads. This path cannot enforce the configured ATLANTIS workspace limit directly. CUDA-Q offers a percentage scratch control and documented tensor and MPS targets. Direct cuTensorNet offers an absolute workspace limit and a Qiskit circuit converter, so it was chosen for integration. [Aer simulator methods](https://qiskit.github.io/qiskit-aer/stubs/qiskit_aer.AerSimulator.html) · [CUDA-Q tensor simulators](https://nvidia.github.io/cuda-quantum/latest/using/backends/sims/tnsims.html) · [cuQuantum NetworkState](https://docs.nvidia.com/cuda/cuquantum/latest/python/generated/cuquantum.tensornet.experimental.NetworkState.html)

`cuquantum_tn` uses explicit CUDA device 0 and limits the per-run CuPy pool and cuTensorNet workspace to the configured budget. Driver and native overhead outside the pool can contribute to device memory use. The adapter accepts ideal circuits with one fully measured final register and preserves the classical bit order. It requests measurement samples directly from the network. The separate WSL2 environment is pinned because cuQuantum Python 26.11 requires newer NVIDIA libraries than Aer GPU 0.18.2 permits. [Tensor environment lock](../requirements-gpu-tensornet.txt)

```bash
cd /mnt/c/Bio_research/ATLANTIS_Python
tn_env="$HOME/.venvs/atlantis-tensornet"
python3 -m venv --without-pip "$tn_env"
python3 -m pip --python "$tn_env/bin/python" install --only-binary=:all: -r requirements-gpu-tensornet.txt
"$tn_env/bin/python" -m pip check
env PYTHONPATH=. CUDA_VISIBLE_DEVICES=0 CUTENSORNET_LOG_LEVEL=5 \
  CUTENSORNET_LOG_FILE="$HOME/.cache/atlantis-tensornet-trace.log" \
  timeout 120s "$tn_env/bin/python" tools/validate_tensornet.py
```

The 16-qubit Rossini4 marginal was computed on CUDA device 0 and agreed with classical enumeration to `6.44e-15`. cuTensorNet traces recorded marginal and sampler calls with device scratch, including 33,563,136 bytes for the 8,192-shot sample. On this single trial the GPU contraction sampled in 137 ms using about 32 MiB of CuPy pool reservations. Aer CPU statevector sampled in 15 ms. The integrated GPU discovery returned all five exact attractors and was classically certified. Peak host RSS for the combined validation process was 1,712 MiB, which includes both reference and GPU checks. [Tensor validation results](GPU_TENSORNET_RESULTS.json)

## Matrix product state

`Settings(engine='aer_mps', mps_max_bond_dimension=None, mps_truncation_threshold=1e-16)` retains the existing CPU backend and enables explicit compression controls. The [bounded diagnostic](../tools/validate_mps.py) uses a fresh process per run because Aer aggregates its MPS log within a process. It records the logged bond maxima and local discarded values, exact marginal errors, elapsed execution time and peak process RSS. The logged discarded values are local truncation diagnostics and do not constitute a global probability error bound.

| 16-qubit Rossini4 | Highest logged bond | Max marginal error | Simulator wall time | Peak process RSS |
| --- | ---: | ---: | ---: | ---: |
| Uncapped | 9 | 1.16e-11 | 45.8 ms | 321 MiB |
| Cap 1 | 1 | 0.31234 | 35.9 ms | 320 MiB |
| Cap 2 | 2 | 0.09365 | 43.2 ms | 321 MiB |

Cap 2 reduced three true Rossini4 probabilities of `1/16` to approximately `1.56e-13`, `3.90e-7` and `4.97e-12`. On a two-qubit weakly entangled circuit, cap 1 reduced the `0.001` outcome to zero and Aer logged a local discarded value of `0.001`. Cap 2 reproduced that synthetic probability. These single-run timings include result retrieval and the RSS includes the whole process. [CPU MPS results](GPU_CPU_MPS_RESULTS.json)

`cuquantum_mps` selects GPU MPS in the tensor environment. The adapter uses exact MPO application, supports a bond cap and discarded-weight cutoff, and reports final bond dimensions. `mps_truncation_threshold=0` disables the cutoff. NVIDIA's path does not expose the full bond-growth history or individual discarded weights through this executor. The diagnostic instead records the final squared norm and normalizes probabilities for comparison. A loss of squared norm after many operations is a property of the resulting approximate state and cannot be interpreted as a sum of local discarded weights. [cuTensorNet MPS controls](https://docs.nvidia.com/cuda/cuquantum/latest/python/generated/cuquantum.tensornet.experimental.MPSConfig.html)

Uncapped GPU MPS matched the Rossini4 marginal to `3.66e-15`, with a final maximum bond of 64. GPU MPS recovered all five attractors through the production executor with the cutoff disabled. The five search calls took 2.0–21.8 s each and the highest reported final bond across them was 256. The implementation's retained bond dimensions differ from Aer CPU MPS's logged dimensions, so they are backend diagnostics. GPU cap 1 removed the synthetic `0.001` outcome and reduced the retained squared norm to approximately `0.999`. GPU cap 2 preserved the synthetic outcome but significantly biased Rossini4, with max normalized marginal error `0.167`. [GPU MPS results](GPU_MPS_RESULTS.json)

Use `tools/validate_tensornet.py --mps` in the tensor environment for the GPU MPS diagnostic. Run `tools/validate_mps.py` in the Aer environment for the CPU MPS diagnostic. Set `PYTHONPATH=.` from `ATLANTIS_Python` for both.

## Bounded scaling pilot

The [pilot runner](../tools/benchmark_gpu_pilot.py) used 2,048 shots per row and ran GPU processes sequentially. It compared eight widths from 5 to 32 on a nearest-neighbor chain with a `1/32` outcome, a six-layer scrambled 16-qubit circuit with 48 two-qubit gates, and the four-gene 16-qubit Rossini4 circuit. The 12 Rossini history qubits are separate from the four initial gene qubits. Each row had a 35-second deadline. Statevector preflight checked available memory and estimated three times the dense state size. The baseline pilot was capped at 300 seconds. A separate capped-MPS diagnostic followed the uncapped MPS errors.

```bash
cd /mnt/c/Bio_research/ATLANTIS_Python
timeout 300s "$HOME/.venvs/atlantis-gpu-phase2a/bin/python" tools/benchmark_gpu_pilot.py \
  --tensor-python "$HOME/.venvs/atlantis-tensornet/bin/python" \
  --output "$HOME/.cache/atlantis-gpu-pilot.jsonl"
for width in 24 26 28 32; do
  env PYTHONPATH=. CUDA_VISIBLE_DEVICES=0 timeout 35s "$HOME/.venvs/atlantis-tensornet/bin/python" \
    tools/benchmark_gpu_pilot.py --worker mps_gpu chain_capped "$width"
done
```

| Circuit | CPU statevector | GPU statevector | GPU contraction | CPU MPS | GPU MPS |
| --- | ---: | ---: | ---: | ---: | ---: |
| 16-qubit Rossini4 | 9.6 ms | 159 ms | 617 ms | 141 ms | 1.70 s |
| 16-qubit scrambled | 14.5 ms | 262 ms | 745 ms | 4.75 s | 7.12 s |
| 26-qubit chain | 3.51 s | 502 ms | 5.47 s | 50 ms | 755 ms, cap 2 |
| 32-qubit chain | Budget skip | Budget skip | 6.18 s | 59 ms | 679 ms, cap 2 |

Times are single cold-process observations and exclude transpilation, which is recorded separately. Each row records compiled depth, size including measurements, two-qubit gates and available bond diagnostics. Exact contraction path costs were unavailable through the executor. GPU memory is device-wide sampled usage with an idle baseline. It can include display activity and miss short peaks. At 26 qubits the GPU statevector peaked at 2,669 MiB device-wide with a 1,522 MiB baseline. At 32 qubits GPU contraction peaked at 2,274 MiB from a 1,514 MiB baseline. Cap-2 GPU MPS peaked at 1,745 MiB from a 1,505 MiB baseline. CPU peak process RSS on the 32-qubit MPS row was 297 MiB. The 32-qubit chain had depth 33 and 31 two-qubit gates.

Of 54 rows, 46 passed the per-row sampling checks, four were statevector budget skips and four uncapped GPU MPS rows failed at 24–32 qubits. The pinned cuTensorNet wrapper rejects uncapped output extents above its theoretical 1,024 limit even on a low-rank circuit. ATLANTIS now requires an explicit cap above 21 circuit qubits for this backend. Cap 2 recovered the analytically rank-2 chain at all four failed widths. Its 32-qubit shot estimate for the `1/32` outcome differed by `0.001953`. The same cap substantially distorted Rossini4 in the exact marginal diagnostic. All five backends observed the five known Rossini4 attractors in the pilot, and the scrambled GPU MPS row reached final bond 256. The scrambled comparison checks empirical per-outcome deviations with finite sampling and cannot establish rare-outcome accuracy across its full support. [Baseline pilot rows](GPU_PILOT_RESULTS.jsonl) · [Capped MPS rows](GPU_PILOT_CAPPED_RESULTS.jsonl)

## Phase 4 hypothesis and stop point

Prioritize GRN-aware wire ordering that keeps regulatory interactions and reversible history registers close across cuts. Compare reordered versions of the same circuit at fixed gate semantics. Track maximum bond, contraction workspace, and exact rare-outcome probability error before and after reordering. The large change in MPS time and bond dimension at fixed width motivates this experiment. The cap-2 contrast between the chain and Rossini4 motivates allocating precision by measured probability error. SCC partitioning, ancillary reuse, reversible simplification and contraction ordering remain hypotheses to test after collecting cut and workspace diagnostics. Quantitative rare-event error bounds remain open.

Phases 2B, 2C, 2D and the bounded Phase 3 pilot are complete. The final Windows regression suite passed 189 tests and emitted 16 existing Qt/Matplotlib deprecation warnings. The largest measured systems were a 32-qubit synthetic chain on tensor and MPS paths and a 26-qubit synthetic chain on full statevector. The largest tested ATLANTIS network here was Rossini4 with four genes and 16 circuit qubits. Phase 4 remains outside this checkpoint.

## Git synchronization

The designated remote is `origin/gpu-quantum-research`. `git ls-remote` returned no matching remote branch. Four reachable ZIP blobs absent from the local remote-tracking refs exceed GitHub's 100 MiB limit. Their sizes are 360,489,173, 149,750,670, 131,225,395 and 123,603,413 bytes. Push is blocked by the historical objects. The local branch and user files are preserved. A separately authorized history strategy is required to publish this lineage. [GitHub file limits](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)
