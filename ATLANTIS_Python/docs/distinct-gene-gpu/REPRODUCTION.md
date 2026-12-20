# Reproduce the distinct-gene GPU validation

Run from `ATLANTIS_Python` in WSL2. Reuse the isolated Aer GPU 0.18.2 and cuQuantum 26.11.0 environments. The experiments used an RTX 4060 Laptop GPU, driver 616.56 and a 4 GiB GPU working cap. Commands bound each individual GPU or preprocessing execution. The original rule workbook, annotation and metabolic model are downloaded outside Git. [Existing environment and model setup](../coherent-biological-search/REPRODUCTION.md)

```bash
export CUDA_VISIBLE_DEVICES=0 OPENBLAS_NUM_THREADS=2 PYTHONDONTWRITEBYTECODE=1
aer="$HOME/.venvs/atlantis-gpu-phase2a/bin/python"
tn="$HOME/.venvs/atlantis-tensornet/bin/python"
root="$(mktemp -d)"
out="$root/results"
workbook="$root/iMC1010v1.xls"
metabolic="$root/iJR904.json.gz"
genome="$root/MG1655-feature-table.txt.gz"
curl -fsSL --max-time 90 --max-filesize 2000000 \
    'https://systemsbiology.ucsd.edu/sites/systemsbiology.ucsd.edu/files/Attachments/Images/downloads/Ecoli_core/iMC1010v1.xls' \
    -o "$workbook"
curl -fsSL --max-time 150 --max-filesize 2000000 \
    'https://biggdata.ucsd.edu/static/models/iJR904.json.gz' -o "$metabolic"
curl -fsSL --max-time 90 --max-filesize 3000000 \
    'https://ftp.ncbi.nlm.nih.gov/genomes/all/GCF/000/005/845/GCF_000005845.2_ASM584v2/GCF_000005845.2_ASM584v2_feature_table.txt.gz' \
    -o "$genome"
printf '%s  %s\n' \
    5fda62b33b0a323fd094940558158a61ffec382f08497ee5b247f28870a661ff "$workbook" \
    94aac2f6a6d3a1b6e7e8c2f824381d4e4c5900b8b0401fb9a0841996bb3eb071 "$metabolic" \
    4d10f03a9620e8e5c8433906bbb7d37f10dad868c7015bd5b455c9305302c6f0 "$genome" |
    sha256sum --check
"$aer" -m pip install --target "$root/xls-reader" xlrd==2.0.2
export PYTHONPATH=".:$root/xls-reader"
timeout 235s "$aer" tools/prepare_imc1010.py "$workbook" "$metabolic" "$genome" "$out"
```

The preprocessor computes and stores the fixed boundary profiles. Feasible optimal flux vectors can vary across HiGHS versions. For exact reproduction, compare the generated `conditions` against the archived `source-audit.json`. The archived input profiles contain the actual predicate values from this pilot. With matching source hashes, reproduce those predicate values and use the matching archived config before running if your solver selects a different optimum. The regulatory rule import is independent of the optimum. [Recorded source audit](results/source-audit.json) · [Aerobic config](results/glucose-aerobic-config.json) · [Anaerobic config](results/glucose-anaerobic-config.json)

```bash
for medium in aerobic anaerobic; do
    timeout 270s "$aer" tools/run_imc1010.py "$workbook" "$out" "glucose-$medium" \
        "$out/trajectory-$medium-zero.json" --distribution zero --chunk 12
    for seed in 2501 2502 2503; do
        timeout 270s "$aer" tools/run_imc1010.py "$workbook" "$out" "glucose-$medium" \
            "$out/trajectory-$medium-$seed.json" --seed "$seed" --chunk 12
    done
done
timeout 100s "$tn" tools/probe_imc1010_coherent.py "$workbook" "$out" "$out/coherent-hycf.json"

ra="$HOME/atlantis-biological-scaling/ra1076.bnet"
timeout 160s "$aer" tools/resume_direct_gpu.py "$ra" "$out/direct-ra-replay.json" \
    --case-safe-symbols --seed 11808 --chunk 2 --target 128 --batch 128 --pack-width 12
timeout 140s "$tn" tools/benchmark_scalable_intervention.py "$ra" persistent20 \
    "$out/coherent-ra-256.json" --rounds 256
timeout 170s "$tn" tools/benchmark_coherent_depth.py "$ra" "$out/exact-mps-replay.json" \
    --case inflammation --bits 12 --rounds 32 --backend mpo --strategy product --mpo-extent 64 --phase-check
timeout 120s "$tn" tools/benchmark_scalable_intervention.py "$ra" persistent20 \
    "$out/amplitude-ra-replay.json" --mode estimate
```

The runner resumes at the same trajectory checkpoint only if the model, boundary profile and initial law match. Each chunk rechecks prior transitions and appends new quantum updates. Run individual experiments sequentially. Compare period, transient and source replay counts before treating a resumed run as complete. Modified environment files create a separate model instance.

Run `python -m pytest -q` from `ATLANTIS_Python` in the Windows project environment with `PYTHONPATH=.`, `QT_QPA_PLATFORM=offscreen` and Graphviz on `PATH`.
