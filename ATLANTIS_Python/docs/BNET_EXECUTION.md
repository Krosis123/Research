# BNET GPU attractor discovery

The public BNET interface accepts a UTF-8 `.bnet` or `.bnet.txt` file with comma-separated target and rule, an optional `targets,factors` header, and optional comment lines beginning with `#`. Use `!` or `~` for negation, `&`, `^`, `|`, and parentheses. Use `0` and `1` for constants. Non-identifier names are supported and backticks delimit names that contain spaces or operator characters. Target order is retained. Variables referenced without update rules are recorded as external inputs and need explicit values for GPU discovery.

Use a JSON file to supply those values and optional ordered threshold groups. This example declares three bits encoding successive levels, with `low` implying the lowest threshold is reached. Group members must be disjoint and listed in ascending threshold order. Omit `threshold_groups` for a model that has no separate encoding information.

```json
{
  "inputs": {"signal": 1},
  "threshold_groups": [["low", "medium", "high"]]
}
```

## Run from WSL

Use the Aer GPU environment for `direct` and `dense`. Use the cuQuantum environment for `native`, `tensor` and `mps`. Run from `ATLANTIS_Python` with `PYTHONPATH=.` if the package is not installed. Replace the example model and configuration paths with your files.

```bash
export PYTHONPATH=.
aer=~/.venvs/atlantis-gpu-phase2a/bin/python
timeout 295s "$aer" -m atlantis.bnet_cli model.bnet --config run-inputs.json --plan
timeout 295s "$aer" -m atlantis.bnet_cli model.bnet --config run-inputs.json \
  --mode auto --starts 8 --horizon 256 --seed 42 --memory-mib 4096 --output result.json
```

The installed `atlantis-bnet` entry point and `python -m atlantis.cli bnet` accept the same arguments. In the desktop app, open **BNET GPU Discovery** from the main window. Select the model and any configuration file, then check the plan or run discovery. **Details** previews the report. **Export JSON** saves the full record. **Basin landscape** opens the observed basin sizes and attractor periods. On Windows the dialog sends the job to the selected WSL distribution. Clear the WSL field in **Advanced** to use the local Python process.

To set up **Native cuStateVec**, use NVIDIA GPU access in WSL2 and create its named environment from `ATLANTIS_Python`.

```bash
python3 -m venv ~/.venvs/atlantis-tensornet
~/.venvs/atlantis-tensornet/bin/python -m pip install -r requirements-gpu-tensornet.txt networkx==3.7
```

For the repaired 197-variable case, browse to `case study networks/CaseStudy1/Network-corrected.bnet` and select `case study networks/CaseStudy1/Network-inputs.json` as the configuration. Choose **Native cuStateVec**, eight starts, a horizon of 256 and seed 42. Leave the reversible compiler on `auto`. To replay a packaged cohort, browse for its manifest under **Archived benchmark cohort**. A zero prefix runs the full cohort. [v1.01 validation](https://github.com/Krosis123/Research/blob/0d862c0/ATLANTIS_Python/docs/quantum-case-replication/V101_VALIDATION.md)

| Mode | Work performed |
|---|---|
| `direct` | Runs grouped reversible GPU circuits during every synchronous update. Duplicate local assignments within a batch share a circuit execution. |
| `native` | Runs reversible FP64 statevector gates through cuStateVec, including exact staged synthesis when needed. CPU regulatory-rule fallback is disabled. |
| `tables`, `grouped` | Simulates grouped circuits in a uniform local input superposition. Decodes each deterministic input-output map, then reuses those tables while assembling synchronous trajectories classically. |
| `auto` | Selects direct for one start and tables for multiple starts. These modes both support arbitrary observed periods. |
| `dense` | Budgeted unknown-count coherent search with a feedback-trace phase oracle and Aer GPU statevector. |
| `tensor`, `mps` | The same coherent proposal procedure with exact cuTensorNet contraction or uncapped GPU MPS. |

All modes require GPU execution. Hybrid modes reject unsupported regulatory rules by default. Add `--allow-classical-rules` to explicitly permit partial classical rule evaluation. The report names each such rule and the reason. A run with zero verified GPU circuits is an execution error. The result separately reports fixed inputs, original bit order, cycle states, sampled frequencies, time, width and memory telemetry.

Hybrid trajectories support `--distribution uniform` and `--distribution zero`. Uniform draws Boolean bits independently and draws levels independently and uniformly within each explicitly supplied threshold group and fixed-input setting. Zero starts use the minimum admissible encoding. The Python API also accepts explicit start rows. Any observed hybrid state that violates the supplied encoding stops the run.

The coherent modes are opt-in, cover exact periods 1–4 within the existing oracle limits, and intentionally exclude the sampled frequency field. Explicitly ordered threshold groups require a hybrid mode because the coherent oracle scans unrestricted feedback bits. A failed proposal search supplies no completeness guarantee. Tensor planning uses a conservative admission envelope and the backend's device workspace check. MPS uses its separate resident-payload estimate and the existing uncapped width limit. Dense memory failure does not determine tensor circuit complexity. The computation reports no globally amplified result from grouped local execution.

Use `--audit-samples N` for an independent, fixed-size classical basin audit of the frozen, verified discovery set. Its seed stream is separate from discovery. Unknown or unresolved draws count against the one-sided 95% confidence bound. The coverage is conditional on the stated input settings and audit distribution. Choose uniform explicitly when you need a uniform starting-state basin bound.

## Python API

```python
from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import BnetSettings, plan_bnet, run_bnet

network = load_bnet("model.bnet", inputs={"signal": 1})
settings = BnetSettings(mode="auto", starts=8, seed=42)
print(plan_bnet(network, settings))
result = run_bnet(network, settings)
```

The planner reports the largest SCC, a candidate feedback-cut size, fan-in, two-step dependency size, local circuit width estimate, bounded ANF work, and GPU memory. A candidate cut is a verified sufficient cut. Its size can exceed the minimum. Runtime reports include the largest measured compiled circuit width, compiled gate counts, GPU job and compilation time, elapsed time, and device-wide sampled memory and utilization. The sampled values include other device activity. Local tables are cached within the run, and the trajectory timing measures reuse separately from the table-generation job.

Use an outer process deadline when an exact wall-clock stop is required. The Python deadline is checked between stages and limits Aer hybrid result waits. Native coherent simulator calls can complete after the cooperative deadline.
