# Research reproduction guide

This package starts from Phase 9C commit `920e2fc` and includes the Phase 9D audit on the same branch. Work from `ATLANTIS_Python` within the repository. The quickest review uses the stored evidence and offline tests. GPU reproduction is a separate check.

## Environments and hardware

| Purpose | Reproduction environment |
|---|---|
| CPU regression and Z3 | Windows CPython 3.12.10, [integrated lock](../requirements-integrated.lock.txt), Z3 5.4.1 from `z3-solver==5.4.1.0` for symbolic work, Graphviz executables on PATH for GUI tests. Phase 9D used headless Qt via `QT_QPA_PLATFORM=offscreen`. |
| Aer statevector | WSL2 Ubuntu x86_64, CPython 3.14.4 on the recorded host, Qiskit 2.6.2, Aer GPU 0.18.2, CUDA user libraries 12.9, cuStateVec 1.6.0.post1. [Aer GPU lock](../requirements-gpu-phase2a.txt) |
| Exact tensor, MPS and native CUDA Boolean | Separate WSL2 environment with CuPy 14.2.0, cuQuantum Python 26.11.0 and cuTensorNet 2.15.0. Its installed Aer is CPU-only in the recorded environment. [Tensor lock](../requirements-gpu-tensornet.txt) |

The measured hardware was an RTX 4060 Laptop GPU with 8,188 MiB available as total device memory and driver 616.56. Retain a 4,096 MiB per-job working budget and run GPU jobs sequentially. Each experiment has a five-minute outer limit. Use the isolated environment setup in the [Phase 2A checkpoint](GPU_PHASE2A_CHECKPOINT.md) and the [tensor setup](GPU_RESEARCH_CHECKPOINT.md). Record actual wheel availability, CPU, driver, CUDA runtime, simulator metadata and device samples. Replacing a package or driver changes the environment fingerprint. Keep Aer and cuTensorNet locks separate.

## Offline evidence check and figures

With the existing integrated environment activated, run the following from the project directory. On PowerShell set `$env:PYTHONPATH='.'` and `$env:OPENBLAS_NUM_THREADS='1'`. On Linux or WSL export those variables. Keep generated output outside the checked-in evidence directory.

~~~bash
python -m pytest -q
python tools/audit_research_evidence.py --output audit-local.json --figure phase9c-discovery.svg
~~~

The script re-parses saved JSON and JSONL, computes canonical-LF artifact hashes, checks Phase 9C denominators, budgets and GPU records, and independently enumerates 24 generated truth tables with Python's seeded RNG (`91004`). It generates a two-panel figure with per-arm Wilson intervals from the retained records. `--models path1 path2` separately records source file SHA-256 over raw bytes. When full Phase 9C per-case JSON output is available, add `--raw-phase9c /path/to/phase9c` to recount every trial from its full event history. Without those optional raw files, the recount field is zero by design and the checked-in per-trial summaries remain independently readable. [Evidence ledger](PHASE9D_EVIDENCE.json) · [Phase 9C machine panel](PHASE9C_PANEL.jsonl)

## Inputs and fingerprints

| Model or panel | Exact input and scope |
|---|---|
| Rossini4, Giacomantonio5, budding yeast | Committed fixtures referenced by the benchmark drivers. The yeast JSON raw-byte SHA-256 is `8cf4ee90e02b0e15e6a8405e9338dcb8410847aeed0006dbb0ba802a14eef30d` on the audit checkout. Git Windows line-ending settings can change a committed text file's raw byte hash. Use Git contents from the pinned revision for canonical identity. Source families and fixture scope are in the [handover](RESEARCH_HANDOVER.md). |
| Case Study 3 | Existing 201-variable network with 17 historical identity defaults. Those inputs and settings are separately recorded in [Phase 5D](GPU_PHASE5D_CHECKPOINT.md) and [Phase 6B1](GPU_PHASE6B1_CHECKPOINT.md). |
| BBM 242 fibroblast | Pinned BBM derivation validated by the [download and hash check in the runner](../tools/benchmark_external_grn.py). Main coherent examples fix 85 external variables at zero. The original map and export provenance are in [Phase 5D](GPU_PHASE5D_CHECKPOINT.md). |
| BBM 252 epidermis 2D | Exact 760-bit BNET SHA-256 `9daed797b2040d48640a3e0985c3bbdba5ce610d2e3287039a47baa1eef79323`. Use the committed [threshold/clamp manifest](EPIDERMIS2D_THRESHOLD_INPUTS.json). Pinned source metadata and both export conditions are described in [Phase 8D](MULTIVALUED_ENCODING_VALIDATION.md). |
| Other transfer exports and plant hold-outs | Use the [matched Phase 8 panel configuration](CLASSICAL_QUANTUM_COMPARISON.md) with the exact export files. [Phase 8C](REVERSIBLE_COMPILER_EVALUATION.md) links pinned BBM 084 and 133. [Phase 9D ledger](PHASE9D_EVIDENCE.json) records locally verified raw hashes for 084, 133, cancer183 and metabolism. Verify historical export identity wherever asserted before substituting similarly named models. |
| Synthetic controls | Drivers construct exact rules from source. Phase 9C's design function defines sinks, delay, modules and toggle without external inputs. Phase 9A/B drivers define longer periodic controls. |

A byte hash identifies the export. It does not establish source-equation equivalence, correct missing-rule semantics, or applicability to other input contexts. Legacy and external inputs are linked or acquired by their documented paths. Their complete redistributable byte archive was not assembled in Phase 9D. Confirm licenses and acquisition instructions before archival release.

## Bounded reproduction commands

The commands below use WSL Bash and the existing separate virtual environments. Allocate a new output directory for each run. Each command reproduces a bounded evidence slice. The phase records specify the remaining cases, rejected jobs and comparison campaigns.

~~~bash
export PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 CUDA_VISIBLE_DEVICES=0
audit_out=$(mktemp -d)
aer_py="$HOME/.venvs/atlantis-gpu-phase2a/bin/python"
tensor_py="$HOME/.venvs/atlantis-tensornet/bin/python"

env CUSTATEVEC_LOG_LEVEL=5 CUSTATEVEC_LOG_FILE="$audit_out/custatevec.log" \
  timeout 90s "$aer_py" tools/validate_aer_gpu.py "$audit_out/parity.json"
timeout 150s "$tensor_py" tools/benchmark_compression.py budding-yeast-taoma15 adaptive --cap 128
timeout 130s "$aer_py" tools/benchmark_feedback_oracle.py bbm242
timeout 230s "$aer_py" tools/benchmark_periodic_feedback.py budding-yeast-taoma15 cached --native
timeout 100s "$aer_py" tools/benchmark_coverage.py calibration
timeout 285s "$aer_py" tools/benchmark_general_period.py matrix "$audit_out/phase9a.jsonl"
timeout 285s "$aer_py" tools/benchmark_reduced_trace.py search "$audit_out/phase9b-search.jsonl"
mkdir "$audit_out/phase9c"
timeout 285s "$aer_py" tools/benchmark_rare_basin_search.py aer sink10 "$audit_out/phase9c/aer-sink10.json"
timeout 285s "$tensor_py" tools/benchmark_rare_basin_search.py cuda sink7 "$audit_out/phase9c/cuda-sink7.json"
python tools/summarize_rare_basin_panel.py "$audit_out/phase9c" "$audit_out/phase9c-subset.jsonl"
~~~

Use the [Phase 6D SAT commands](GPU_PHASE6D_CHECKPOINT.md) and [Phase 8 matched CPU/CUDA/quantum panel scripts](CLASSICAL_QUANTUM_COMPARISON.md) for full baseline comparisons, with `requirements-integrated.lock.txt` and locally verified Z3 for the Windows portions. For Phase 8D the retrospective discovery uses seed 84033 and the fresh standalone audit uses 84002. Phase 9C uses trial seeds 4100–4131, four cold seeds where configured, a 24-proposal cap, a 96-query cap, 64 verifier steps, 512 independent audit starts at seed 198501 and a 50 ms comparison prefix. [Full Phase 9C case/configuration list](PHASE9C_RESULTS.md)

## Release checklist

- Preserve raw successful, censored and rejected rows with exact case version, backend options, representation, state order, update law, clamp assignments, trial budgets and seeds. [Historical artifact index and commands](RESEARCH_HANDOVER.md) · [Phase 9D machine evidence](PHASE9D_EVIDENCE.json)
- A fresh parity JSON with original sample counts, circuit metrics and backend metadata is included. The verbose trace remains external. Its raw SHA-256 was `b9fe2db598651e98e0095c6cfc10aacdbae81681c7ee9fdcbe4853fcb127a698`. The hardware command regenerates a new trace. Trace timings and byte hashes naturally differ across runs. [Raw Phase 9D parity output](PHASE9D_GPU_PARITY.json)
- Regenerate figures from the panel, with proposal success and the logical-work score labelled separately. Retain compilation-only and resource-rejected cases in the supplement. Reproduction tolerances concern masks, probabilities and trajectories. Timing claims require fresh measurements and a named device. [Manuscript plan](MANUSCRIPT_PLAN.md)
- The formal proofs, original tests and independent recount ship with this repository. Larger raw Phase 9C proposal logs remain locally generated files and can be recreated from the run matrix. No archive, venv or cache is required in Git. [Formal audit](FINAL_MATHEMATICAL_AUDIT.md)
