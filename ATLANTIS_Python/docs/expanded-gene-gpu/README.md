# Direct GPU evaluation of 924 verified biological genes

ATLANTIS evaluated **935 published regulatory formulas** for unperturbed *E. coli* K-12 MG1655 in aerobic glucose on an RTX 4060 Laptop GPU. The targets included **924 distinct RefSeq protein-coding genes**, exceeding the 600-gene milestone. All 935 outputs matched the authors’ separate evaluator, and every one of the 823 outputs available in the authors’ published glucose table matched. The previously verified 572-gene trajectory benchmark remains independently reproducible at `d84f5b9`. [Raw execution and identity audit](results/aerobic-glucose.json) · [572-gene reproduction](../distinct-gene-gpu/REPRODUCTION.md)

## Model and gene identities

The sources are the paper’s published iMC1010v2 table and its normalized RegulonDB v12 extension. The inherited layer contains 583 explicit formula rows, 572 of which map to current protein-coding Gene IDs. The extension contributes 352 author-inferred formulas, all for independently mapped protein-coding genes. The extension uses strong or confirmed transcription-factor interactions as inputs to rule construction. These evidence labels apply to the source interactions. The authors’ combined Boolean formulas and proxy substitutions remain computational model assumptions. The exact locus joins use the RefSeq MG1655 assembly `GCF_000005845.2`, chromosome `NC_000913.3`. Nine unmatched historical tags and two pseudogenes were evaluated but are outside the protein-coding count. [Primary study, §2.2](https://doi.org/10.1371/journal.pcbi.1014469) · [Pinned author artifact](https://github.com/maranasgroup/auxotroph-design/tree/01d975f5a6c1dfd86b3768e8b29728d2d426c1e0) · [RegulonDB v12](https://doi.org/10.1093/nar/gkad1072) · [RefSeq assembly](https://www.ncbi.nlm.nih.gov/datasets/genome/GCF_000005845.2/)

The inherited table has 1,010 rows, including 427 literal constants, and the extension file has 637 rows, including 285 constitutive defaults. One extension formula replaces an inherited constant at the same locus. The simulation counts the resulting 935 distinct formula targets once each. Of the 924 verified genes, **887** have Boolean outputs that vary over their abstract independent inputs. **567** remain nonconstant as functions of their gene inputs after fixing the aerobic-glucose signal bits. These are local function counts. The measured condition provides one value per target and no claim of arbitrary independent variation of all 924 genes. [Machine-readable counts and exclusions](results/aerobic-glucose.json)

## Regulatory semantics and validation

The source first solves the wild-type metabolic steady-state problem to obtain flux signals, then computes gene activity from those signals and the transcription-factor dependencies. The benchmark recomputes the aerobic-glucose boundary using HiGHS and the pinned iML1515 SBML. The selected solution has objective 0.6923213 and maximum mass-balance residual \(6.11\times10^{-13}\). The exact recorded boundary is also available for reproduction if another LP solver selects a different optimum. [Primary study, §2.2](https://doi.org/10.1371/journal.pcbi.1014469) · [Boundary and solver metadata](results/aerobic-glucose.json)

The 935 formulas have no cycles in their gene dependency graph. Four topological batches cover 202, 489, 106 and 138 outputs. Each batch receives the metabolic condition bits and any previously resolved gene bits as **basis-state controls**. A reversible circuit computes each output, with small independent circuits packed into wider GPU submissions. The host schedules dependencies and reads the output bits between layers. The source evaluator runs afterward and never supplies a regulatory output to execution. All experiments report `device=GPU` and `cuStateVec_enable=true` in Aer metadata. There was zero CPU regulatory-rule fallback, and no transition tables or cached classical regulatory outputs were used. The reported 822 coding-gene comparisons to the archived table are a subset of the 924 reference-checked coding genes. [Runner](../../tools/run_regulatory_extension.py) · [Raw execution](results/aerobic-glucose.json)

The importer preserves the pinned evaluator’s token and proxy behavior, including its fallback for tokens left unresolved by the author’s signal substitutions. A preliminary parser check caught two disagreements caused by those substitutions. The pinned semantics and authored activity table determined the final behavior. The reported activity vector is the unique assignment for these feed-forward Boolean equations at the recorded boundary. The source specifies conditional activity evaluation and supplies no synchronous time evolution for this extension, so this experiment reports no biological trajectory, cycle, transient or basin. The earlier 572-gene trajectory uses a separately published dynamical formulation. [Previous trajectory experiment](../distinct-gene-gpu/README.md)

## Measured resources

| Metric | Result |
|---|---:|
| Local reversible circuit instances | 935 |
| Packed GPU circuit submissions across nine Aer jobs | 259 |
| Largest submitted circuit | 15 qubits |
| Maximum native gate depth | 62 |
| Native gates including basis preparation | 4,649 |
| Native X / CX / CCX / MCX gates | 2,551 / 629 / 626 / 843 |
| Circuit transpilation | 0.315 s |
| Cumulative GPU job time, including submission and readback | 1.651 s |
| Regulatory evaluation and verification wall time | 3.684 s |
| Separate boundary preparation wall time | 0.380 s |
| Device-wide peak memory and before-run reading | 2,283 / 2,151 MiB |
| Peak sampled device utilization | 25% |
| GPU working budget | 4,096 MiB |
| Maximum deterministic-output probability error | 0 |

The run used WSL2, driver 616.56, Qiskit 2.6.2, Aer GPU 0.18.2, NumPy 2.5.5 and SciPy 1.18.1. Device readings include other GPU activity. Circuit counts and depths use Aer’s native gates, where CCX and MCX remain multi-qubit operations. The maximum simultaneous width measures an individual submission. The full experiment uses local basis-state circuits and host scheduling.

## 1,000-gene feasibility

The limiting factor in this pilot was **availability of source-backed rules with verified gene identities**. The 924 protein-coding targets passed within the GPU budget, with a largest circuit of 15 wires. Removing the identity criterion would still leave 935 formulas. Adding constitutive defaults would increase the row count without adding gene-specific regulatory relationships.

The bounded search checked the UCSD executable model catalog, the 2009 *E. coli* regulatory-matrix paper, the Biodivine Boolean model collection and the curated Boolean network meta-analysis. The matrix paper derives multiple regulatory reactions from individual Boolean formulas, so its reaction count cannot be used as a distinct-gene count. The largest spatial models found in the existing panel include repeated cell or spatial components. The meta-analysis reports models up to 302 genes. RegulonDB interaction records alone do not specify a complete executable Boolean update law. No screened source supplied 1,000 verified distinct genes with suitable individual formulas and reproducible execution semantics. This is a result of the bounded search. [UCSD model catalog](https://systemsbiology.ucsd.edu/InSilicoOrganisms/Ecoli/EcoliRegulations) · [Regulatory-matrix paper](https://doi.org/10.1371/journal.pcbi.1000403) · [Biodivine](https://bbm.sybila.fi.muni.cz/) · [Boolean network meta-analysis](https://doi.org/10.1126/sciadv.adj0822)

## Reproduction

Run from `ATLANTIS_Python` under WSL2 with the existing isolated Aer GPU environment. The commands keep source datasets and generated models outside the repository. The runner checks every consumed artifact against its pinned SHA-256. Fetching the SBML through Git preserves the full blob. A raw HTTP download was truncated during the pilot.

```bash
set -e
export PYTHONPATH=. CUDA_VISIBLE_DEVICES=0 OPENBLAS_NUM_THREADS=2 PYTHONDONTWRITEBYTECODE=1
aer="$HOME/.venvs/atlantis-gpu-phase2a/bin/python"
data="$(mktemp -d)"
source_commit=01d975f5a6c1dfd86b3768e8b29728d2d426c1e0
timeout 150s git clone --filter=blob:none --no-checkout \
    https://github.com/maranasgroup/auxotroph-design.git "$data/source"
for path in data/iMC1010.csv data/delta_gene_rules_normalized_v2.csv \
    data/iML1515.xml scripts/01_rfba_multi_carbon.py outputs/multi_carbon_gene_activity.csv; do
    timeout 150s git -C "$data/source" cat-file blob "$source_commit:$path" > "$data/${path##*/}"
done
curl -fsSL --max-time 90 --max-filesize 3000000 \
    'https://ftp.ncbi.nlm.nih.gov/genomes/all/GCF/000/005/845/GCF_000005845.2_ASM584v2/GCF_000005845.2_ASM584v2_feature_table.txt.gz' \
    -o "$data/MG1655-feature-table.txt.gz"
timeout 60s "$aer" -m tools.run_regulatory_extension "$data" "$data/boundary.json"
timeout 270s "$aer" -m tools.run_regulatory_extension "$data" "$data/boundary.json" \
    --annotation "$data/MG1655-feature-table.txt.gz" --output "$data/aerobic-glucose.json"
```

Compare the source hashes, activity vector and both mismatch lists with the archived JSON. To replay the exact LP boundary, extract its `boundary` object into the input manifest before the GPU command. The laptop result was also replicated in an initial bounded validation run with identical activity and checks. Preserve timings as host-specific observations. No additional dependency is needed beyond the existing Aer environment.

The full regression suite passed all **371 tests**, including two new checks for authored signal substitutions and feed-forward scheduling.
