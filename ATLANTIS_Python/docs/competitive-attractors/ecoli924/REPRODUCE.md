# Reproduce the 924-gene comparison

Run from the benchmark worktree's `ATLANTIS_Python` directory in WSL2. The recorded host used an Intel Core i7-13650HX, an RTX 4060 Laptop GPU, NVIDIA driver 616.56 and a 4 GiB GPU working limit. The benchmark uses the isolated Aer GPU and tensor environments and their existing Python and CUDA package versions. The secondary dependencies are clingo, Z3, AEON, Matplotlib, the pinned CubeWalkers source and a separate BoolNet 2.1.9 R prefix. [Environment, versions and CubeWalkers setup](../REPRODUCE.md) · [BoolNet environment](../structural-followup/REPRODUCE.md)

## Reproduce just the completeness certificate

Given a folder containing `ecoli-924-aerobic-glucose.bnet` and `ecoli-924-aerobic-glucose.inputs.json`, verify the committed certificate with Python's standard library.

```bash
src=/path/to/the/existing/model-folder
python3 tools/verify_ecoli924_certificate.py "$src" \
    docs/competitive-attractors/ecoli924/raw/certificate.json
```

Both file fingerprints are enforced before the verifier parses the equations.

| File | SHA-256 |
|---|---|
| BNET | `367856fad5b0b9a361b51791b544371469a2eeaa9ecf7c7ff2668ff1b0e7308a` |
| Input JSON | `a9b7d922d433aa4420d8007d38516c83443a74327ed80670bcc4ee1793feb241` |

### Rebuild the inputs from the pinned source

The archived data files need only be downloaded into a temporary workspace. The preparer uses the existing lowering code and recorded boundary, then checks that both output files match the exact original fingerprints before it writes them. No additional flux solving or gene activity evaluation enters this step. [Model provenance and import assumptions](../../expanded-gene-gpu/README.md)

```bash
set -e
work=$(mktemp -d)
mkdir "$work/rules"
aer="${AER_PY:-$HOME/.venvs/atlantis-gpu-phase2a/bin/python}"
source_rev=01d975f5a6c1dfd86b3768e8b29728d2d426c1e0
timeout 150s git clone --filter=blob:none --no-checkout \
    https://github.com/maranasgroup/auxotroph-design.git "$work/published-source"
for file in iMC1010.csv delta_gene_rules_normalized_v2.csv; do
    timeout 90s git -C "$work/published-source" cat-file blob "$source_rev:data/$file" \
        > "$work/rules/$file"
done
src="$work/model"
"$aer" -m tools.prepare_ecoli924_benchmark "$work/rules" \
    docs/expanded-gene-gpu/results/aerobic-glucose.json "$src"
python3 tools/verify_ecoli924_certificate.py "$src" \
    docs/competitive-attractors/ecoli924/raw/certificate.json
```

## Reproduce the sequential benchmark

With the environments above, specify the CubeWalkers checkout and a fresh results directory. Defaults for `AER_PY`, `TENSOR_PY`, `BENCH_DEPS` and `ATLANTIS_BOOLNET_PREFIX` match the workspace's isolated installations. The script bounds each worker and preserves rejection or timeout records. Five updates are used for every matched trajectory cohort and one update for the width ablation. BoolNet is scheduled through 1,024 starts. Worker JSON records distinguish method status from a process exit.

```bash
export CUBEWALKERS=/path/to/pinned/cubewalkers
# Set ATLANTIS_BOOLNET_PREFIX if the isolated BoolNet prefix has a different path.
results="$(mktemp -d)/ecoli924"
bash tools/run_ecoli924_benchmark.sh "$src" "$results"
```

The four frozen starts can also be inspected directly. Scale cohorts are nested, and the JSON includes both the start-cohort hash and the full reference trajectory hash. The CSV and figures are generated from the raw runs, and the summarizer rejects same-cohort trace disagreement. The experiment checks every frame following each method run. [Frozen starts](raw/original-four-starts.csv) · [Machine-readable results](summary.json)

To rebuild the committed figures and CSV from the existing records, use a new destination. To check the existing adapted solvers and compiler support, run the targeted regression tests from the same environment.

```bash
export BENCH_DEPS="${BENCH_DEPS:-$HOME/.local/atlantis-benchmark-deps}"
export PYTHONPATH=".:tools:$BENCH_DEPS" OPENBLAS_NUM_THREADS=1
aer="${AER_PY:-$HOME/.venvs/atlantis-gpu-phase2a/bin/python}"
"$aer" tools/summarize_ecoli924.py --raw docs/competitive-attractors/ecoli924/raw \
    --output "$(mktemp -d)"
"$aer" -m pytest -q tests/test_cone_checkpoint.py tests/test_attractor_benchmark_adapters.py \
    tests/test_synchronous_sat.py tests/test_phase11a_reference.py
```
