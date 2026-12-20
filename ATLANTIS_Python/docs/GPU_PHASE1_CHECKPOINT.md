# ATLANTIS GPU feasibility and Phase 1 checkpoint

**30 November 2026 · `codex/atlantis-gpu-phase1` · audited base `507eaa4`**

Start with Qiskit Aer GPU statevector execution under local WSL2. It can run the existing Qiskit circuits through ATLANTIS's executor interface. Validate cuStateVec activation on the selected Aer build and use CUDA-Q as a separate NVIDIA execution path once circuit translation passes parity checks. Keep IBM as a secondary physical validation backend and pause new NISQ rare-basin experiments.

## Local environment

| Item | Audit observation |
| --- | --- |
| Host | Windows 11 Home build 26200, Intel Core i7-13650HX, 15.8 GiB OS-visible RAM, Python 3.12 |
| GPU | GeForce RTX 4060 Laptop GPU, Ada compute capability 8.9, one device, 8,188 MiB VRAM, WDDM with display active |
| Driver | NVIDIA 616.56, `nvidia-smi` reported CUDA UMD 13.4. Toolkit presence is a separate check. No Windows `nvcc` on PATH or `CUDA*` environment variables observed. |
| WSL2 | Existing Ubuntu 26.04.1 x86_64 with Python 3.14.4, `/dev/dxg`, `libcuda.so.1` and working `/usr/lib/wsl/lib/nvidia-smi`. About 7.6 GiB guest RAM and 5,946 MiB free GPU memory in one snapshot. No `nvcc` on PATH or `/usr/local/cuda*` detected. |
| Libraries | Existing Windows `.venv-atlantis` imports Qiskit 2.6.2 and Aer 0.18.2. `AerSimulator().available_devices()` returned `('CPU',)`. Ubuntu's default Python reported none of Qiskit, Aer, CUDA-Q or cuQuantum installed. |

WSL2 has working driver visibility and is the first local candidate. The existing Ubuntu and Python combination needs wheel verification. Prefer a pinned Ubuntu 24.04 x86_64 and Python 3.12 environment to align with ATLANTIS and NVIDIA's tested distributions. Use an isolated guest environment or a verified GPU-enabled container. Keep the Windows driver as the WSL GPU driver and supply the Linux CUDA user-space runtime required by the chosen packages. A native Linux GPU host is a fallback for runtime or telemetry compatibility. Reserve remote hardware for workloads that exceed verified local resource limits. [NVIDIA CUDA on WSL](https://docs.nvidia.com/cuda/wsl-user-guide/index.html) · [CUDA-Q installation](https://nvidia.github.io/cuda-quantum/latest/using/install/local_installation.html)

## Reusable code and evidence

- `atlantis/model.py`, `analysis.py` and `classical_jobs.py` provide the network and CPU baseline paths. `atlantis/quantum/adapter.py` maps supported rules into the quantum compiler's representation.
- `atlantis/quantum/ross/circuits.py` builds reversible ANF time evolution, Grover-style suppression search, and actual QPE counting as Qiskit circuits. `qiskit_counts` transpiles to `u` and `cx`, checks compiled depth and gate count, runs Aer, and returns counts and resource metadata. Preserve relative-phase and inverse-evolution semantics plus the final measurement mapping.
- `atlantis/quantum/engine.py` exposes `Settings`, `preflight` and `run`. `ross/adaptive.py` already calls an injected `circuit_executor` for both search and QPE with a `(counts, metadata)` contract. This is the primary integration seam. `hardware.py` and `ibm.py` use the same seam for authenticated IBM execution. `experiments.py` provides durable job storage.
- Existing `reduced` execution, `exact` counting and `classical_audit` may enumerate `2^n` states. The reduced mathematical reference, exact-M hybrid circuit mode, and actual-QPE circuit mode must remain explicitly identified. Large-circuit eligibility cannot assume enumeration is available. Current results report combined excluded coverage from counting, while `basin_sizes` is unset. Individual basin probabilities need a separate reference and an explicitly defined measurement-to-basin mapping for validation.
- [Integration benchmark log](BENCHMARK_CURRENT.md) records 20 deliberately rejected 25-qubit statevector cases under the 1 GiB budget and 20 completed five-gene CPU MPS runs. [Handoff](../HANDOFF.md) records 175 passing historical tests and mock-tested IBM integration. These are prior results. This audit ran device and package probes only.
- The rare-basin continuation at `d896869` is separate from the GPU branch. Its `ATLANTIS_Python/research/AUTONOMOUS_RESEARCH_LOG.md`, entries 17–20, and the `research-note-2026-11-24` checkpoint preserve compiler, symbolic and statistical research provenance. The continuation reports compilation of a 16-gene known-cycle oracle at 32/48/80 qubits and 24,406/47,138/92,602 CX gates for horizons 1/2/4. These are compiled resources for a supplied cycle. The branch also has experimental mixed compilation worth revisiting under separate authorization. It was inspected via Git and remains separate. The pre-existing untracked `ATLANTIS_Python/tools/mcf7_cycle_oracle_audit.py` was left untouched.

## Backend selection and dependencies

| Backend | Phase 2 role and compatibility |
| --- | --- |
| Classical CPU, reduced reference, Aer CPU statevector, IBM | Preserve existing settings and defaults. Use classical and CPU statevector results as independent reference points where the workload permits. Keep existing IBM submission controls. |
| Aer GPU statevector | First GPU adapter. Use an isolated Linux x86_64 `qiskit-aer-gpu` environment with compatible Qiskit, Python and CUDA runtime. The GPU wheel supplies the `qiskit_aer` import. Require explicit `device="GPU"` and `method="statevector"`. `cuStateVec_enable=True` may be ignored if Aer lacks cuStateVec support, so confirm the build and use library/kernel evidence before attributing results to cuStateVec. |
| Aer GPU tensor network | Try `method="tensor_network"` with explicit GPU on the pinned build. Latest method docs list cuTensorNet and GPU-only execution. Availability across packaged builds and operation support need runtime checks. Request counts or selected marginals to avoid materializing dense outputs. |
| Aer CPU MPS and CUDA-Q GPU MPS | Aer `matrix_product_state` is CPU-only and remains the first MPS reference. CUDA-Q `tensornet-mps` provides a single-GPU approximation path. Record bond caps and truncation settings and check observed loss of low-probability outcomes against exact references. |
| CUDA-Q native and direct cuQuantum | CUDA-Q `nvidia` provides statevector and `tensornet` provides general tensor contraction. Pin CUDA-Q and a supported CUDA runtime. Validate a small circuit translator for the actual ATLANTIS gates and measurement mapping before trusting CUDA-Q outputs. Direct cuQuantum is a fallback for tensor contraction controls and diagnostics. Its Qiskit `CircuitToEinsum` converter requires bound parameters and disallows intermediate measurement and reset. Handle terminal measurements explicitly. |

cuStateVec uses full-state GPU primitives. cuTensorNet supports contraction, marginal evaluation and sampling without requiring a dense output. Current standalone NVIDIA requirements list Linux, CUDA 12 or 13, compute capability 7.5+, and cuTENSOR 2.8+ for cuTensorNet. Direct Python integration also needs matching cuQuantum bindings and a compatible GPU array backend such as CuPy. Resolve exact versions against the chosen wheel or container before installation and lock each environment independently. [Aer installation](https://qiskit.github.io/qiskit-aer/getting_started.html) · [Aer methods and capabilities](https://qiskit.github.io/qiskit-aer/stubs/qiskit_aer.AerSimulator.html) · [CUDA-Q simulator targets](https://nvidia.github.io/cuda-quantum/latest/using/backends/simulators.html) · [cuQuantum requirements](https://docs.nvidia.com/cuda/cuquantum/latest/getting-started/index.html) · [cuStateVec](https://docs.nvidia.com/cuda/cuquantum/latest/custatevec/overview/index.html) · [cuTensorNet](https://docs.nvidia.com/cuda/cuquantum/latest/cutensornet/) · [Qiskit converter](https://docs.nvidia.com/cuda/cuquantum/latest/python/generated/cuquantum.tensornet.CircuitToEinsum.html)

## Estimated local capacity

The existing compiler allocates `n(T+1)` wires for search and adds `p` QPE wires for actual counting. The additional `nT` history wires are working storage even when Qiskit's `num_ancillas` is zero. Transpilation and simulator allocation may change executed width. Counting applies `2^p − 1` Grover iterations across controlled powers. Reversible rule synthesis, multi-controlled phase decompositions and repeated forward/inverse evolution drive depth and two-qubit gate cost. Current defaults cap width at 22, statevector budget at 1,024 MiB with a 3× allowance, compiled depth at 200,000 and circuit size at 500,000. The symbolic gate estimate is a lower bound and the compiled metric is checked after transpilation.

| Simulated qubits | Complex64 vector | Complex128 vector |
| ---: | ---: | ---: |
| 25 | 0.25 GiB | 0.5 GiB |
| 26 | 0.5 GiB | 1 GiB |
| 27 | 1 GiB | 2 GiB |
| 28 | 2 GiB | 4 GiB |
| 29 | 4 GiB | 8 GiB |
| 32 | 32 GiB | 64 GiB |

These are `2^q × 8` or `2^q × 16` bytes for one vector. The free-memory snapshot gives a vector-only ceiling of 29 single or 28 double. With ATLANTIS's provisional 3× allowance and an initial 4 GiB planning budget, the estimated upper test points are 27 single and 26 double. Actual workspace, free VRAM, host RAM, depth and runtime may reduce both. Begin parity checks on small circuits in double precision. At `T=3`, five genes give 20 search qubits and 23 with three precision qubits. At `T=1`, 16 genes already use 32 search qubits.

Tensor feasibility depends on contraction path, intermediate memory, output size and entanglement. MPS cost depends on qubit order and bond growth, with truncation potentially altering rare-event probabilities. An estimate for a dense vector gives no tensor-network width guarantee. At `T=1`, the current 400–500 gene compiler would allocate 800–1,000 search wires before QPE. Reaching that biological scale requires later structure-aware investigation and direct accuracy evidence.

## Phase 2 implementation and acceptance plan

1. Provision the isolated WSL2 Linux environment after authorization. Record resolved versions, GPU identity, driver, runtime, precision and package capabilities. Run one bounded entangled-circuit smoke test with explicit GPU selection. Check `available_devices()`, experiment result metadata and independent GPU kernel or activity evidence under WSL. If WSL telemetry is insufficient, use a compatible profiler or a native Linux host. Treat missing evidence as unverified and fail explicit GPU requests when unavailable. Verify cuStateVec separately from generic Aer GPU execution.
2. Add a local executor selected through backward-compatible settings. Reuse `circuit_executor` for search and counting, and preserve the `(counts, metadata)` contract and existing CPU/IBM entry points. Record requested and effective backend, simulated width, compiled resources, precision, seed and timing. Make preflight method-aware and guard actual compiled width, host/GPU memory, shots, depth, gates and worker deadline. Use a bounded worker so cancellation applies to a blocked native simulator call. Keep classical enumeration and exact-M limits independent of circuit limits.
3. Reproduce small historical cases with paired CPU and GPU double-precision runs using identical circuit inputs. Verify analytic marginals and QPE bit order on small circuits, then compare sampled distributions using declared statistical tolerances. Check canonical fixed points and cycles, per-basin probabilities where the reference and measurement mapping support them, and QPE coverage estimates separately against exact enumeration. Capture the circuit and configuration identity, seeds and shot counts. Include a negative test for a GPU request when only CPU is available.
4. Enable bounded Aer GPU tensor-network execution if the selected build exposes it. Preserve CPU Aer MPS and validate CUDA-Q `tensornet` or `tensornet-mps` through a separate adapter against the same cases. Check gate semantics, measured-bit mapping, ancilla cleanup where expected, and probability parity before using translated circuits for research. Record contraction workspace limits and MPS truncation diagnostics where exposed. Keep unsupported operations explicit and use exact small-case rare probabilities to measure approximation error.
5. Add a standalone bounded validation entry point and targeted backend tests, then run the full regression suite at the verified Phase 2 checkpoint. Retain the result metadata and mark unsupported backend and operation combinations explicitly. Wider sweeps and structure changes remain later milestones.

## Stop point

Phase 1 is complete. GPU visibility is confirmed and GPU circuit execution is unverified. The required runtime and GPU simulator packages are absent from the audited Ubuntu Python environment. WSL package compatibility, Aer cuStateVec build support, tensor method availability, GPU execution evidence and achievable resource limits remain open. The branch contains the integrated circuit pipeline and references the separate rare-basin experiments without importing them. No packages were installed, no benchmarks or regression suites were run, and no simulator or application code changed. The next action after explicit Phase 2 authorization is the isolated WSL2 Aer GPU smoke test.
