# Original ATLANTIS quantum case studies

The public comparison covers synchronous attractor discovery through quantum circuits. The original MATLAB toolbox is the method reference. Independent replay of the original equations checks output correctness. No IBM Quantum service is involved.

## Run the desktop application

On Windows, use Python 3.12 and the existing WSL2 Ubuntu GPU environment. In the extracted project folder, create a Windows virtual environment with `py -3.12 -m venv .venv`, then run the following in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m atlantis
```

For Graphviz regulatory-network layouts and SVG export, add the Graphviz `bin` directory to the Windows `PATH`. [Graphviz downloads](https://graphviz.org/download/)

On a fresh machine, install the NVIDIA driver with WSL support and configure Ubuntu under WSL2. From the extracted folder in Ubuntu, create the named GPU virtual environment and verify NVIDIA device access.

```bash
python3 -m venv ~/.venvs/atlantis-gpu-phase2a
~/.venvs/atlantis-gpu-phase2a/bin/python -m pip install -r requirements-gpu-phase2a.txt
~/.venvs/atlantis-gpu-phase2a/bin/python -m pip install 'scipy>=1.14' 'networkx>=3.3'
/usr/lib/wsl/lib/nvidia-smi
```

Open **BNET GPU Discovery** and select **Choose a benchmark model**. The bundled chooser lists the original archived cohorts, the seven scalability models and the `v1.01` case-study configurations. **Full cohort** uses every archived start. The manifest pins the fixed inputs and trajectory cutoff. Prefixes are available for a small local check. Large workloads can reach the time or circuit cap before completing a synchronous update.

Choose **Native cuStateVec** under **Execution mode** for the validated native GPU path. On Windows this mode uses `~/.venvs/atlantis-tensornet` in the selected WSL distribution, with `requirements-gpu-tensornet.txt` and NetworkX 3.7. Use the existing **direct** mode to compare the previous Aer backend. The shared limit counts Aer circuit submissions in direct mode and GPU batches in native mode. Native mode calibrates its own exact ANF partitioning, packing and batching. The **Review resource plan** button checks admission before discovery.

The **auto** compiler starts with grouped ANF and compiles rejected rules with exact ESOP or multiple quantum stages as needed. Stages may pass measured intermediate bits forward within a synchronous update. Each stage executes gates and the next update starts from a fresh circuit input. Keep **auto** selected for the 197-variable `v1.01` study.

Set up the native environment from the extracted folder in Ubuntu if this named environment is absent.

```bash
python3 -m venv ~/.venvs/atlantis-tensornet
~/.venvs/atlantis-tensornet/bin/python -m pip install -r requirements-gpu-tensornet.txt networkx==3.7
```

Select **Basin landscape** once the run finds verified attractors. Drag to rotate and use the toolbar to save the figure. The table gives biological fate, period, and sampled basin count. Height is the fraction of all starts. Horizontal coordinates project representative attractor states. Export JSON retains the full cycles, timings, diagnostics and unresolved count.

Large landscapes plot the 60 largest observed basins with the original cohort denominator. The table and JSON retain every observed attractor, and the cycle labels agree across the views.

The desktop checks archived transitions during discovery and records verification separately from the analysis clock. See the [final benchmark protocol](FINAL_VALIDATION.md) for timing boundaries and the [v1.01 validation](V101_VALIDATION.md) for the network compatibility results.

The bundle contains one yeast condition, eight MCF-7 treatments, five colorectal stages with three cohorts each, and 17 HCT-116 conditions with three cohorts each. The original stochastic flux analyses and HCT-116 drug-sensitivity regressions are outside this deterministic circuit workflow. The fate rules classify modeled outcomes.

## Reproduce the runs

Activate the GPU environment and set `PYTHONPATH=.` from the project folder. Set `OPENBLAS_NUM_THREADS=1` and `OMP_NUM_THREADS=1` for comparable measurements.

```bash
python -m atlantis.bnet_cli --archive case-studies/case1-00-r2.json --mode native --compiler auto --circuit-budget 50000 --timeout 120 --output yeast-result.json
python tools/time_final_desktop.py case-studies/case1-00-r2.json yeast-timing.json --passes 2 --seconds 125
```

The earlier Aer and coherent experiments use their own commands and settings.

```bash
python tools/run_quantum_cases.py suite case-studies runs pilots
python tools/run_quantum_cases.py suite case-studies runs full
python tools/run_quantum_cases.py suite case-studies runs extra
python tools/run_quantum_cases.py suite case-studies runs split
python tools/run_quantum_cases.py profile case-studies first-update-profile.json
python tools/plot_quantum_cases.py runs docs/atlantis-tison-replication report --preflight first-update-profile.json
```

Run the coherent comparison as a separate workload. Use the statevector environment for `dense` and the existing `requirements-gpu-tensornet.txt` environment for `tensor` or `mps`.

```bash
python tools/run_quantum_cases.py worker case-studies/case1-00-r2.json runs/yeast-period-1.json --mode dense --pack 0 --period 1 --seconds 45
python tools/run_quantum_cases.py worker case-studies/case1-00-r2.json runs/yeast-fused.json --prefix 128 --fusion 1 --seconds 50
python tools/run_quantum_cases.py worker case-studies/case2-00-r2.json runs/mcf7-numeric-keys.json --packed-keys --seconds 110
```

The run host reported RTX 4060 Laptop GPU, 8,188 MiB device memory, NVIDIA driver 616.56 and WSL2 kernel 6.6.114.1. The direct quantum workers used Python 3.14.4, Qiskit 2.6.2 and Aer GPU 0.18.2. The desktop smoke test used Windows Python 3.12 in an isolated Qt environment.

The suite runs GPU workers sequentially. The full sweep allows 120 seconds per small-model condition and 10 seconds per 201-variable cohort, followed by representative 120-second retries. Censored records can include verified GPU circuit executions within an incomplete synchronous update. The 4 GiB simulator limit and the separate packed-history admission limit apply independently.

## Interpret the results

The state prepared across disjoint circuit registers is a tensor product. After applying each circuit, the marginal distribution of its output register is identical to that circuit's distribution in isolation. Product packing reduces experiment dispatches, while the dense amplitude count grows exponentially in the sum of packed widths. Individual circuits wider than the packing target run on their original widths. At each update, identical local input assignments are grouped and evaluated anew through simulated gates. Classical work loads models, prepares and compiles circuits, assembles state rows and independently verifies them.

Numeric input grouping sorts bit-packed local assignments and preserves the circuit inputs and destination rows. Gate fusion is separate and is recorded from Aer metadata. The main arms share constant-input substitution and exact ANF synthesis. Grouped synthesis can share controls and use scratch. Neither a new scratch-recycling policy nor an isolated gate-rewriting speedup is measured here. [Qiskit Aer simulation options](https://qiskit.github.io/qiskit-aer/stubs/qiskit_aer.AerSimulator.html)

For a group with target supports `S₁, …, Sᵣ`, let `D(S)` count distinct projections of the initial cohort onto `S`. The old circuit needs `D(S₁ ∪ … ∪ Sᵣ)` basis preparations at the first update. Splitting into individual circuits needs `Σᵢ D(Sᵢ)` before product packing. The opt-in scheduler splits when the latter is strictly below 80% of the former. Every circuit still evaluates the same target rule on the previous synchronous state. The output is invariant to this partition when rules have disjoint output targets and all read the same prior state. This selection rule uses input projections only. It predicts early work and carries no optimality guarantee over the trajectory.

Coherent fixed-point search uses a feedback-reduced phase oracle. The resulting proposals cannot measure starting-state basin proportions. Dense memory grows with the full oracle width, including scratch. Contraction slicing trades workspace for extra contractions, and exact MPS cost depends on the bond dimensions. Archived sparse evolution verifies joint amplitudes and has a different computational scope from Grover search. [NVIDIA cuTensorNet documentation](https://docs.nvidia.com/cuda/cuquantum/26.12.0/cutensornet/index.html)

Model and fate data are from Shah et al., *Scientific Reports* 8, 3554 (2018) and the BIRL ATLANTIS distribution. Manifests fingerprint the BNET rules, start arrays, fate rules and reference attractors. The 201-variable models explicitly retain 13 original fixed inputs and four unused reporting coordinates. Those four coordinates have no regulatory or fate dependents, and zero is used as their reporting convention. [Original article](https://doi.org/10.1038/s41598-018-22031-3) · [BIRL distribution](https://github.com/BIRL/ATLANTIS)

The available TISON release describes hosted operation. The source audit found no callable local engine or equivalent published case timing. Original MATLAB R2016a cold-stage times were recorded on the benchmark laptop, and original published timings are kept separate. [TISON paper](https://doi.org/10.1016/j.jmb.2026.170025) · [Source audit](../atlantis-tison-replication/SOURCES.md)
