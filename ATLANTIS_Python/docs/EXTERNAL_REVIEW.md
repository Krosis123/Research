# ATLANTIS research release candidate 1.0.0-rc1

The research code and regression suite are frozen at the Phase 9D audit baseline `1d883da`. The repository organization commit was retained before the review materials were added. The [mathematical audit](FINAL_MATHEMATICAL_AUDIT.md), [experimental audit](FINAL_EXPERIMENTAL_AUDIT.md), [claims matrix](CLAIMS_EVIDENCE_MATRIX.md), [literature audit](LITERATURE_NOVELTY_AUDIT.md) and [manuscript plan](MANUSCRIPT_PLAN.md) define the scope of the evidence. This is an artifact review candidate, separate from the application version.

## Cold-run replication

The review campaign ran 70 fresh processes across seven methods. Each worker had a 150-second outer timeout, rotated method order and started from a fresh Python process with no shared simulator, compilation or probability cache. The GPU, driver, OS page cache and machine were shared. This is same-machine fresh-process replication. No independent second-machine reproduction has occurred.

| Workload | Method | Completed | Median seconds [Q1, Q3] |
|---|---|---:|---:|
| Affine synthetic period 20 | Exact reduced enumeration | 10/10 | 0.0467 [0.0443, 0.0508] |
| Affine synthetic period 20 | GPU iterate and reference validation | 10/10 | 0.461 [0.403, 0.605] |
| Synthetic 7-bit sink | Vectorized CPU, 24 proposals | 10/10 | 0.00165 [0.00154, 0.00177] |
| Synthetic 7-bit sink | GPU terminal search, 24 proposals | 10/10 | 0.663 [0.569, 0.716] |
| Epithelial cancer model | Vectorized CPU | 10/10 | 0.0131 [0.0128, 0.0137] |
| Epithelial cancer model | CPU-generated local tables | 10/10 | 0.264 [0.246, 0.269] |
| Epithelial cancer model | GPU quantum-generated local tables | 10/10 | 2.596 [2.522, 2.627] |

The affine protocol includes construction, one coherent iterate and reference masking. The classical arm enumerates all 64 reduced labels. The GPU check recovered the expected marked law for 60 labels representing three verified cycles at 12 total wires. The two paths have different operational outputs. Sink timings include independent trajectory verification and any probability-cache fills within a trial. Sink discovery succeeded on 10/10 GPU versus 2/10 CPU trials at equal proposals, with distinct seeds 51000–51009. The measured wall costs do not support a speedup. Cancer uses the Phase 8 fixed one-start cohort, seed 8317 and horizon 64. Its timer is preparation plus the first trajectory pass. All methods matched the original sampled start hash, verified period-20 identity and transient. Cancer timing repeats are repetitions of the same workload rather than independent biological discoveries. GPU table execution is local and trajectories reuse tables classically. The [raw results](PHASE10A_COLD.jsonl) and [summary](PHASE10A_COLD_SUMMARY.json) also preserve worker elapsed times including interpreter startup and variability ranges.

## Installation and validation on a second machine

The review runs used an Intel Core i7-13650HX and RTX 4060 Laptop GPU on Windows 11/WSL2, Ubuntu 26.04.1 x86_64, kernel `6.6.114.1-microsoft-standard-WSL2`, driver `616.56`, and 8,188 MiB physical VRAM. The experiment budget was 4,096 MiB. Use NVIDIA CUDA 12-compatible GPU access through `nvidia-smi`, separate isolated environments, and one GPU worker at a time. A Linux environment with a compatible driver and available wheels is a candidate replication host. Keep driver, GPU, OS, interpreter and memory details with any timing comparison.

From the extracted `ATLANTIS_Python` directory, use Windows CPython 3.12.10 for the regression environment. Install Graphviz separately and put `dot` on PATH. The package includes original regression inputs and licenses. It excludes the historical Graphviz installer.

~~~powershell
py -3.12 -m venv .venv-review
.\.venv-review\Scripts\python.exe -m pip install -r requirements-integrated.lock.txt z3-solver==5.4.1.0
.\.venv-review\Scripts\python.exe -m pip check
$env:PYTHONPATH='.'
$env:QT_QPA_PLATFORM='offscreen'
$env:OPENBLAS_NUM_THREADS='1'
.\.venv-review\Scripts\python.exe -m pytest -q
.\.venv-review\Scripts\python.exe tools/audit_research_evidence.py --output audit-local.json
.\.venv-review\Scripts\python.exe tools/make_review_figures.py figures-local
~~~

Use CPython 3.14.4 in WSL for the pinned [Aer GPU stack](../requirements-gpu-phase2a.txt) and a separate [cuTensorNet stack](../requirements-gpu-tensornet.txt), adding the recorded `networkx==3.7` to each. The packaged GUI metadata targets Python 3.12–3.13. GPU drivers here run the project from source using `PYTHONPATH`. If a WSL interpreter lacks `ensurepip`, use the distro `python3 -m pip --python ...` bootstrap documented in [Phase 2A](GPU_PHASE2A_CHECKPOINT.md). Keep operator timing comparisons separated by hardware and dependency set.

~~~bash
python3 -m venv ~/atlantis-review-aer
aer_py="$HOME/atlantis-review-aer/bin/python"
"$aer_py" -m pip install --only-binary=:all: -r requirements-gpu-phase2a.txt networkx==3.7
"$aer_py" -m pip check
export PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 CUDA_VISIBLE_DEVICES=0
"$aer_py" tools/fetch_review_models.py external-models
timeout 90s "$aer_py" tools/validate_aer_gpu.py review-parity.json
"$aer_py" tools/replicate_review_benchmarks.py review-cold.jsonl --model external-models/cancer183.bnet
~~~

The replication driver contains the per-worker timeout. Record `pip freeze --all` and driver/device metadata on the review machine. [Other model and benchmark commands](REPRODUCIBILITY_GUIDE.md)

## External models and attestations

[The model manifest](REVIEW_MODELS.json) pins seven catalog exports and two original encoding sources by URL and byte SHA-256. Phase 10A fetched and validated every checksum. The catalog retains model copyrights with their respective authors and publishers, so externally downloaded model files are supplied by verified retrieval rather than redistribution. The original repository's licensed built-in examples and regression fixtures are included. [Catalog provenance and copyright notice](https://github.com/sybila/biodivine-boolean-models/blob/314b2fed94689c38d3aaaf8101ed622b3501c7f7/README.md)

Historical result JSON carries explicit named clamp assignments where used. The BNET transfer scripts assign omitted inputs zero for the replicated configurations. For the 760-bit study, use the byte-pinned export and the [source-verified threshold and clamp manifest](EPIDERMIS2D_THRESHOLD_INPUTS.json). The threshold-valid and unrestricted Boolean distributions remain separate. BBM 242 coherent fixed-point claims apply only to the recorded zero-input context. Case Study 3 retains the archived identity defaults, whose scope is documented in [Phase 6B1](GPU_PHASE6B1_CHECKPOINT.md).

## Figure captions and package inventory

1. **Architecture** distinguishes local quantum circuits with classical composition, global coherent search, and independent CPU validation.
2. **Feedback oracle** shows projection, periodic constraints, elimination, phase marking and uncomputation. Measured labels are expanded and replayed against original rules.
3. **Compiler resources** compare matched yeast horizon-two four-output marginal configurations. Width and compiled CX can move in opposite directions. [Source](GPU_PHASE5D_CHECKPOINT.md)
4. **Period scalability** shows synthetic rotation controls and total wires on a logarithmic axis. Markers distinguish actual execution, compile-only and resource rejection. The dotted line is the 22-wire pilot gate. [Source](PHASE9A_RESULTS.md)
5. **Structural reduction** shows log₂ candidate-space size before and after elimination. Equal points show no reduction. Six affine reduced bits are the full original state width of that fixture. [Source](PHASE9B_RESULTS.md)
6. **Cold runtime** shows individual fresh-process repetitions, median and interquartile range. Panels use distinct protocol timers as described above and have independent x-axes.
7. **Rare-basin success** uses Phase 9C seeded trials and per-arm Wilson 95% intervals. The logical-update prefix measures a proxy rather than equivalent physical or computational work. [Source](PHASE9C_RESULTS.md)
8. **MPS event error** contrasts the exact and cap-four probabilities for the same selected event. The raw benchmark retains the admission failure. [Source](PHASE9B_TENSOR.jsonl)
9. **Coverage certification** shows simultaneous 95% lower bounds for captured basin mass on BBM 242 at zero-held inputs. The CPU trajectory and combined arms reached the same lower bound. This is a statement about a sampling law and frozen discovered set. [Source](GPU_PHASE6E_CHECKPOINT.md)

The ZIP contains source from its recorded Git commit, the project tests and fixture subset needed for them, checkpoints, evidence tables, 31 full Phase 9C result JSON files including guarded cases, the Phase 10A raw JSONL, and the nine figures as SVG and PDF. Package checksums cover every entry except the checksum list itself. Cache directories, installers, unnecessary historical binaries, extended MATLAB result exports, nested archives, private IBM job artifacts, external model files and unrelated legacy app snapshots are outside the review ZIP. The full repository retains its historical files. [Supervisor briefing](SUPERVISOR_BRIEFING.md)
