# ATLANTIS Phase 2A GPU validation checkpoint

**30 November 2026 · `codex/atlantis-gpu-phase1` · Phase 1 base `649c52d`**

Phase 2A passed. The isolated WSL2 environment ran all four circuit cases on the RTX 4060 Laptop GPU. Aer identified the GPU, cuStateVec traced gate and sampling operations, and all numerical and statistical checks passed. The [validation record](GPU_PHASE2A_RESULTS.json) includes the observed package versions, experiment metadata, measured counts, exact marginals, executor histories, trace summary and timestamped utilization samples.

## Environment and reproduction

The target is the existing Ubuntu 26.04.1 x86_64 WSL2 guest with CPython 3.14.4. Aer 0.18.2 publishes a compatible CPython 3.14 Linux wheel, so the guest interpreter can be reused. The [dependency lock](../requirements-gpu-phase2a.txt) includes Qiskit 2.6.2, Aer GPU 0.18.2, CUDA runtime 12.9.79, cuQuantum 24.8.0 and cuStateVec 1.6.0.post1. Aer GPU brings cuTensorNet and cuTENSOR as dependencies. This validation uses the statevector method exclusively. [Aer GPU installation](https://qiskit.github.io/qiskit-aer/getting_started.html) · [Published Aer GPU wheels](https://pypi.org/project/qiskit-aer-gpu/0.18.2/)

Run in the WSL2 guest. The guest's Python can create a venv with `--without-pip`. The distro pip bootstraps the isolated venv via `--python`, because `ensurepip` is absent. The installation used a local wheel cache with PyPI SHA-256 verification. To reproduce using that cache, add `--no-index --find-links "$HOME/.cache/atlantis-phase2a-wheels"` to the install command.

```bash
cd /mnt/c/Bio_research/ATLANTIS_Python
phase2_env="$HOME/.venvs/atlantis-gpu-phase2a"
python3 -m venv --without-pip "$phase2_env"
python3 -m pip --python "$phase2_env/bin/python" --disable-pip-version-check \
  install --only-binary=:all: -r requirements-gpu-phase2a.txt
"$phase2_env/bin/python" -m pip check
"$phase2_env/bin/python" -m pip freeze --all

phase2_out=$(mktemp -d "$HOME/.cache/atlantis-phase2a.XXXXXX")
env PYTHONPATH=. CUDA_VISIBLE_DEVICES=0 CUSTATEVEC_LOG_LEVEL=5 \
  CUSTATEVEC_LOG_FILE="$phase2_out/custatevec.log" \
  timeout 90s "$phase2_env/bin/python" tools/validate_aer_gpu.py "$phase2_out/parity.json"

TZ=UTC /usr/lib/wsl/lib/nvidia-smi \
  --query-gpu=timestamp,utilization.gpu,memory.used --format=csv --loop-ms=250 \
  > "$phase2_out/activity.csv" &
monitor_pid=$!
sleep 2
env PYTHONPATH=. CUDA_VISIBLE_DEVICES=0 timeout 40s "$phase2_env/bin/python" \
  tools/validate_aer_gpu.py "$phase2_out/activity.json" --activity-probe
sleep 2
kill "$monitor_pid"
```

## Verification protocol

- Run Bell, three-qubit GHZ, a phase-interference circuit, and the existing Rossini4 search circuit in double precision. Compute the maximum elementwise CPU/GPU amplitude difference after global-phase alignment. Check each simulator's exact measured marginal against the expected distribution. The absolute tolerance for both tests is `1e-10`.
- Use 8,192 shots with independent simulator seeds 91 and 92. Check empirical marginals against ground truth using a two-sided Hoeffding bound with Bonferroni correction across four circuits, two devices and at most 16 outcomes per circuit. The familywise error bound is 1%. Check the pairwise CPU/GPU empirical error against twice the per-device limit. Disallow unexpected outcomes and incomplete shot totals.
- Compute Rossini4 ground truth by applying the original network rules for three steps to all 16 starting states. Verify each terminal state is fixed. Test adaptive discovery using the existing CPU path and a validation-only GPU callback through `circuit_executor`. Preserve the existing exact-M classical counting and coverage audit. Compare the sampled histograms, exact terminal probabilities and reported attractors.
- Require Aer device detection and `device=GPU`, `method=statevector` and `cuStateVec_enable=True` in GPU experiment metadata. Check the NVIDIA level-5 API trace for cuStateVec gate and sampling operations. Track device-wide utilization during a bounded 16-qubit probe at the same width as Rossini4. Aer uses the 4,096 MiB planning budget and the harness caps all circuits at 16 qubits and 2,048 operations. [AerSimulator options](https://qiskit.github.io/qiskit-aer/stubs/qiskit_aer.AerSimulator.html) · [cuStateVec trace levels](https://docs.nvidia.com/cuda/cuquantum/latest/custatevec/api-reference/custatevec/index.html)

## Observed results

`pip check` passed, and the installed package versions matched the lock. The WSL GPU probe identified the RTX 4060 Laptop GPU, driver 616.56 and 8,188 MiB VRAM. Aer exposed `CPU` and `GPU`. The tested Aer build rejects `target_gpus` as a constructor option. `CUDA_VISIBLE_DEVICES=0` selected the GPU externally and the experiment metadata reported target GPU 0. A separate run in the existing Windows CPU-only environment failed at device discovery as intended. Five targeted Windows regression tests passed.

| Circuit | Simulated qubits | CPU/GPU amplitude error | Maximum exact marginal error | CPU/GPU empirical probability difference |
| --- | ---: | ---: | ---: | ---: |
| Bell | 2 | 0 | 1.11e-16 | 0.003174 |
| GHZ | 3 | 0 | 1.11e-16 | 0.003174 |
| Interference | 1 | 1.24e-16 | 1.11e-16 | 0.007690 |
| Rossini4 search | 16 | 2.44e-16 | 8.88e-16 | 0.007324 |

The largest empirical deviation from ground truth was 0.009399 across both devices. The per-device threshold was 0.02489, and the pairwise threshold was 0.04978. Exact Rossini4 basin sizes were `0000` → 11, `0011` → 2, `1011` → 1, `1101` → 1 and `1111` → 1, out of 16 initial states. Each adaptive run executed five search circuits, recovered the same five attractors and returned `complete_classically_certified`. The classical coverage audit is part of that result.

The cuStateVec trace showed device 0, double-precision `custatevecApplyMatrix` calls at widths 1, 2, 3 and 16, and `custatevecSamplerSample` during the validation run. It also logged 13 `custatevecDestroy` messages about uninitialized handles. Both parity runs completed successfully. Level 2 exposed only those cleanup messages, so the retained evidence uses level 5. The JSON preserves a summary of API trace lines, which can contain multiple lines per call. Raw logs and telemetry from the retained run are in the guest at `~/.cache/atlantis-phase2a.DpXAzB`.

The activity probe completed 120 bounded runs in 3.0 seconds. Median device-wide utilization was 7% before, 39.5% during and 5% after. Activity-window peak utilization was 45% and peak device memory was 2,476 MiB. A separate spike reached 61% before the probe, so the shared-device counters corroborate execution while the API trace ties GPU operations to Aer. The largest state vector used in the smoke tests was 1 MiB.

## Stop point

All Phase 2A criteria were met. The pinned environment and validation callback are ready for reuse. The guest venv contains the installation. The host Python, driver and system CUDA were outside the install targets. Production ATLANTIS code and existing research were preserved. Phase 2B can start with integrating the verified statevector executor under the existing backend interface after explicit authorization.
