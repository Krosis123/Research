# Final deterministic quantum benchmark

The source audit covers all four original ATLANTIS studies and the three sizes in Supplementary Tables S5–S7. It fingerprints the upstream input files, rule tables, weighted inputs, mutation files, archived starts, fate logic and converted BNETs. The BNET aliases map bijectively to the original ordered names. For yeast and all eight MCF-7 conditions, the audit checked the complete state space against the original weighted update, including basal values and tie behavior. For all 22 larger configurations it enumerated the union of the original and converted local supports under the declared clamps. The four unregulated reporting coordinates lack regulatory or fate dependents and use the archived zero convention. [Source audit](original-source-audit.json) · [Original article](https://doi.org/10.1038/s41598-018-22031-3) · [Supplement](https://static-content.springer.com/esm/art%3A10.1038%2Fs41598-018-22031-3/MediaObjects/41598_2018_22031_3_MOESM1_ESM.pdf)

All 75 original deterministic cohorts completed through the desktop's native archive workflow. The 1,186,336 starts include both exhaustive small-model workloads and 66 archived 10,000-start cohorts. Every completed run reproduced the archived cycle states, exact periods, basin counts, fates and unresolved counts. The 2,789 unresolved starts remained in the denominator. The archive executor checked every synchronous transition against the independently audited reference rules. Every dynamic regulatory rule was executed with FP64 cuStateVec gates, with zero classical fallback and no transition-table substitution or state truncation. Classical work included compilation, within-update input deduplication, synchronous assembly and verification.

The larger models use a separately declared seeded distribution and a 200-update cap. The 300-variable epidermis and 355-variable metabolism encodings were checked against the original component IDs and level ranges. Skin2D uses its previously fingerprinted encoding manifest. The 572 and 924 values count verified protein-coding targets in the two E. coli exports. The multicellular rheumatoid arthritis and Skin2D variables include repeated biological contexts. Model and input manifests preserve those distinctions.

The matched 1,024-start Skin2D and expanded E. coli runs completed on native cuStateVec with independent per-update verification. The original MATLAB workers reached their bounded window on those workloads. At smaller sizes original MATLAB completed both models and produced matching orbits and basin counts. These are workload-specific capacity observations. A cuStateVec batch-budget stop, a truth-table adapter rejection and a MATLAB process timeout have separate statuses in the raw ledger.

The paper reported deterministic runs on the 201-variable models, so 201 is a tested size. The separate 16-variable exhaustive probabilistic calculation needed the authors' 128 GB server. The supplement attributes the large deterministic failure to BoolNet, reports an isolated update timing for BooleSim and explains the missing GINsim measurement by its input format. That historical memory limitation concerns stochastic analysis, which the current deterministic GPU results do not address. Equivalent same-host or sufficiently specified TISON timing evidence was unavailable. [Source and TISON review](../atlantis-tison-replication/SOURCES.md)

## Reproduce

Use the [desktop setup](README.md) and **Choose a benchmark model**. Select **Native cuStateVec**, leave **auto** as the compiler, and choose **Full cohort** for the selected manifest. The published v1.01 repair evidence has its own [validation record](V101_VALIDATION.md).

From `ATLANTIS_Python` in WSL, the research clock calls the same Python archive function as the application. For one supplied manifest:

```bash
export PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
~/.venvs/atlantis-tensornet/bin/python tools/time_final_desktop.py \
  case-studies/case1-00-r2.json yeast-gpu.json --passes 2 --seconds 125
```

Use `tools/run_final_matlab.ps1` in Windows PowerShell with MATLAB R2016a. Both arms use the same frozen ordered samples and threshold or Boolean state constraints. The analysis-only clock includes discovery and fate classification and excludes the separately measured GPU verification. Cold and warm measurements are separate replays, with fresh circuit execution each time. GPU device memory is sampled across the device. CPU memory is measured per process where the runner or watchdog reports it. The raw ledger records missing readings and each attempted run. Independent timing ratios require complete outcome agreement and three isolated trials in each arm.

Build the three-table PDF and CSV from the retained run directory with `python -m tools.report_final_benchmarks RUNS ORIGINAL_MANIFESTS LARGER_MANIFESTS OUTPUT`. The evidence archive contains raw outcomes, bounded-run logs, exact model fingerprints and package checksums.
