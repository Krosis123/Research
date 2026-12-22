# Reproduction commands

Use the separate `atlantis-tison-replication` worktree from `ATLANTIS_Python`. The audited dependencies are [the existing Aer GPU and CuPy environments](../competitive-attractors/REPRODUCE.md), MATLAB R2016a, the isolated BoolNet 2.1.9 R prefix and an analysis Python with OpenPyXL and Matplotlib. All model sources remain outside Git except for the project’s original archived case inputs.

## Original cases and same-host tools

```bash
out=$(mktemp -d)
bash tools/run_atlantis_replication.sh "$out"
```

For the unmodified MATLAB kernel, export the matching input pack from the same case loader. For example, export Case 4 AKT inhibition from Simulation 2 at 128 starts. The command writes only an input pack. The original engine runs from its existing MATLAB files.

```powershell
$env:PYTHONPATH = '.'
python tools/replicate_atlantis_cases.py 4 0 matlab-input "$env:TEMP/hct128.mat" --starts 128
./tools/run_atlantis_matlab_replication.ps1 "$env:TEMP/hct128.mat" "$env:TEMP/case4-128-matlab-deterministic"
```

The deterministic wrapper takes the case number and condition index. The archived file names determine the 201-node condition order, which the result records preserve. In the MATLAB source wrapper, `archived` means the official archived state list and `prune` starts from the full original ensemble before the first-image reduction. The Windows wrapper records timed-out executions above the outer deadline and samples the process working set.

## Short scalability and coherent runs

Use the [pinned BBM checkout](../competitive-attractors/REPRODUCE.md), the [924-gene E. coli inputs](../competitive-attractors/ecoli924/REPRODUCE.md), the [pinned skin BNET](../MULTIVALUED_ENCODING_VALIDATION.md) and the [1,076-variable RA download](../biological-gpu-scaling/REPRODUCTION.md). Place the RA export at `$sources/ra1076.bnet`. The model preparer reuses recorded clamps and only accepts the 572-gene publisher-workbook reconstruction if it emits the exact previous BNET and input manifest.

```bash
curl -fLS --max-time 45 \
   'https://static-content.springer.com/esm/art%3A10.1038%2Fnature02456/MediaObjects/41586_2004_BFnature02456_MOESM2_ESM.xls' \
   -o "$sources/iMC1010v1.xls"
python -m tools.prepare_atlantis_replication_panel "$sources"
bash tools/run_atlantis_replication_extension.sh "$out" "$sources" "$BBM" "$ecoli" "$skin"
"$ATLANTIS_BOOLNET_PREFIX/bin/Rscript" tools/replicate_atlantis_boolnet.R "$sources/yeast.bnet" "$out/boolnet-yeast.json"
"$ATLANTIS_BOOLNET_PREFIX/bin/Rscript" tools/replicate_atlantis_boolnet.R "$sources/mcf7.bnet" "$out/boolnet-mcf7.json"
```

The extension uses the selected standard 8-start, 8-tick workload. The DNF-to-ANF 201-node follow-up invokes the existing truth-table adapter with `--anf-export`, which changes representation while preserving regulatory function. The coherent benchmarks verify complex amplitudes before deriving terminal basin counts.

## Regenerate evidence and plots

```bash
python -m tools.summarize_atlantis_replication "$out" "$out/report"
```

For a plot-only replay of the checked-in data, use `docs/atlantis-tison-replication/raw` in place of `"$out"`. The input directory contains JSON summaries and optional live MATLAB MAT outputs. The summarizer records source workbook hashes and independently reconstructs spreadsheet comparisons. The separate `benchmark-runs.csv` includes all successes and rejected records. Large original cycle records are kept in the external ZIP. The repository preserves their file hashes and canonical cycle-count digests. Rebuild the external ZIP by adding `--archive /path/to/new-results.zip` to the summary command while pointing at the original run directory. [Source audit](SOURCES.md)
