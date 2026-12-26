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

Use the existing Aer GPU environment for local or dense execution and the cuTensorNet environment for `tensor` and `mps`. Run from `ATLANTIS_Python` with `PYTHONPATH=.` if the package is not installed. Replace the example model and configuration paths with your files.

```bash
export PYTHONPATH=.
aer=~/.venvs/atlantis-gpu-phase2a/bin/python
timeout 295s "$aer" -m atlantis.bnet_cli model.bnet --config run-inputs.json --plan
timeout 295s "$aer" -m atlantis.bnet_cli model.bnet --config run-inputs.json \
  --mode auto --starts 8 --horizon 256 --seed 42 --memory-mib 4096 --output result.json
```

The installed `atlantis-bnet` entry point and `python -m atlantis.cli bnet` accept the same arguments. In the desktop app, open **BNET GPU Discovery** from the main window. Select the model and any configuration file, then check the plan or run discovery. **Details** contains the full record, which you can save with **Export JSON**. On Windows the dialog defaults to the Ubuntu WSL distribution and sends the job to the same CLI in the existing WSL Aer or cuTensorNet environment. To use the local Python process, clear the WSL field in **Advanced**. The command line is available without the desktop dependencies.

| Mode | Work performed |
|---|---|
| `direct` | Runs grouped reversible GPU circuits during every synchronous update. Duplicate local assignments within a batch share a circuit execution. |
| `tables`, `grouped` | Simulates grouped circuits in a uniform local input superposition. Decodes each deterministic input-output map, then reuses those tables while assembling synchronous trajectories classically. |
| `auto` | Selects direct execution for any number of starts. Choose `tables` explicitly to reuse GPU-generated maps. Both modes support arbitrary observed periods. |
| `dense` | Budgeted unknown-count coherent search with a feedback-trace phase oracle and Aer GPU statevector. |
| `tensor`, `mps` | The same coherent proposal procedure with exact cuTensorNet contraction or uncapped GPU MPS. |

All modes require GPU execution. Hybrid modes reject unsupported regulatory rules by default. Add `--allow-classical-rules` to explicitly permit partial classical rule evaluation. The report names each such rule and the reason. A run with zero verified GPU circuits is an execution error. The result separately reports fixed inputs, original bit order, cycle states, sampled frequencies, time, width and memory telemetry.

Hybrid trajectories support `--distribution uniform` and `--distribution zero`. Uniform draws Boolean bits independently and draws levels independently and uniformly within each explicitly supplied threshold group and fixed-input setting. Zero starts use the minimum admissible encoding. The Python API also accepts explicit start rows. Any observed hybrid state that violates the supplied encoding stops the run.

The coherent modes are opt-in, cover exact periods 1–4 within the existing oracle limits, and intentionally exclude the sampled frequency field. Explicitly ordered threshold groups require a hybrid mode because the coherent oracle scans unrestricted feedback bits. A failed proposal search supplies no completeness guarantee. Tensor planning uses a conservative admission envelope and the backend's device workspace check. MPS uses its separate resident-payload estimate and the existing uncapped width limit. Dense memory failure does not determine tensor circuit complexity. The computation reports no globally amplified result from grouped local execution.

Use `--audit-samples N` for an independent, fixed-size classical basin audit of the frozen, verified discovery set. Its seed stream is separate from discovery. Unknown or unresolved draws count against the one-sided 95% confidence bound. The coverage is conditional on the stated input settings and audit distribution. Choose uniform explicitly when you need a uniform starting-state basin bound.

## Reversible compiler policies

| `--compiler` | Behaviour |
|---|---|
| `auto` | Command-line and desktop default. Uses the grouped ANF circuits, and compiles each rule that ANF rejects as an exact ESOP circuit, or as a sequence of circuits when one circuit cannot hold it. The plan is identical to `anf` when ANF admits every rule. |
| `anf`, `adaptive` | Unchanged policies from the archived benchmarks. `BnetSettings()` in Python still defaults to `anf`. |

The command line and desktop now start from `INTERACTIVE_PROFILE`: `auto`, a 50,000-circuit budget, batches of 128, 12-wire product packing and a 290 s limit. To replay an archived command that relied on the former defaults, add `--compiler anf --circuit-budget 12000 --direct-batch-size 16 --direct-pack-width 0 --timeout 240`.

A rejected plan lists each function, its reason, the required and available wires, the memory estimate and a compatible setting. See the [197-variable report](strict-197/README.md).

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
