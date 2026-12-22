# Reproduction and scope

Use the attached [prior environment specification](../REPRODUCE.md). Baseline runs were under Ubuntu WSL2 on the same RTX 4060 host as the initial comparative study. Run workers sequentially from ATLANTIS_Python. Use independent JSON output names so existing evidence remains intact.

    export PYTHONPATH=.:tools:"$HOME/.local/atlantis-benchmark-deps"
    export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 CUDA_VISIBLE_DEVICES=0
    export AER_PY="$HOME/.venvs/atlantis-gpu-phase2a/bin/python"
    export TENSOR_PY="$HOME/.venvs/atlantis-tensornet/bin/python"
    out=$(mktemp -d)
    for mode in shared checkpoint history; do
        timeout -k 5 90 "$TENSOR_PY" -m tools.benchmark_cone_checkpoint yeast "$mode" "$out/yeast-$mode.json"
    done
    for width in 64 75 90 120 240; do
        timeout -k 5 90 "$TENSOR_PY" -m tools.benchmark_cone_checkpoint yeast cone "$out/cone-$width.json" --max-wires "$width"
    done
    timeout -k 5 90 "$TENSOR_PY" -m tools.benchmark_cone_checkpoint modular cone "$out/modular.json" --target x0 --trim --max-wires 30
    for width in 8 12 16 20 24 28; do
        for seed in 54 89 135; do
            timeout -k 5 150 "$AER_PY" -m tools.benchmark_rare_budget "$width" cpu "$out/rare-$width-cpu-$seed.json" --seed "$seed"
        done
        timeout -k 5 150 "$AER_PY" -m tools.benchmark_rare_budget "$width" gpu "$out/rare-$width-gpu.json" --memory 4096
        timeout -k 5 150 "$AER_PY" -m tools.benchmark_rare_budget "$width" gpu "$out/rare-$width-phase.json" --lowering phase --memory 1024
    done

The competitor experiments installed BoolNet 2.1.9 and jsonlite through conda-forge and created a separate Python 3.12.16 prefix for fASP 0.3.0, PyEDA 0.29.0 and clingo 5.8.0. Micromamba 2.10.0 extracted into the user's local directory. The bundled toolchain built legacy PyEDA Espresso with gcc in GNU17 mode and downgraded legacy pointer-type diagnostics to warnings. Both runtimes use isolated prefixes.

    base="$HOME/.local/atlantis-competitor-tools"
    export MAMBA_ROOT_PREFIX="$base/mamba"
    "$base/bin/micromamba" create -y -c conda-forge -p "$base/boolnet" r-boolnet=2.1.9 r-jsonlite
    "$base/bin/micromamba" create -y -c conda-forge -p "$base/fasp" python=3.12 pip
    CC="$base/boolnet/bin/x86_64-conda-linux-gnu-gcc" \
      CFLAGS="-std=gnu17 -Wno-error=incompatible-pointer-types -Wno-error=implicit-function-declaration -Wno-error=int-conversion" \
      "$base/fasp/bin/python" -m pip install fASP==0.3.0 pyeda==0.29.0 clingo==5.8.0
    export ATLANTIS_BOOLNET_PREFIX="$base/boolnet" ATLANTIS_FASP_PREFIX="$base/fasp"
    for arm in boolnet fasp qiga; do
        timeout -k 5 45 "$AER_PY" tools/benchmark_external_attractors.py rossini4 "$arm" 1 "$out/rossini4-$arm.json" --bbm "$BBM"
    done
    "$AER_PY" -m tools.summarize_structural_followup

The R adapter uses BoolNet's symbolic SAT through period p and reports only exact-period witnesses. The runtime still includes any shorter cycles returned by that API. The fASP adapter uses the published conjunctive BNET reader and ASP program generator. It uses clingo's Python API to preserve reliable completion status. These are external implementations, with the adapters separately measured. Child address space is capped at 1,536 MiB and the process deadline at 12 s. AMD64 Linux conda-forge artifacts are required for the recorded installation. The gate-level QiGA implementation uses CPU Aer MPS with sufficient bond cap at admitted widths, one oracle simulation, uniform subtraction and conditional marginal draws. This is the generic algorithm, with different gates and tensor representation from the paper's specialized clause construction. A tiny residual is a numerical result and does not by itself certify unsatisfiability. [QiGA paper](https://doi.org/10.1103/PhysRevX.14.041029) · [fASP paper](https://doi.org/10.4230/LIPIcs.CP.2023.35) · [BoolNet manual](https://search.r-project.org/CRAN/refmans/BoolNet/html/getAttractors.html)

The compiler and runtime failures are preserved. The first R-yeast worker ended before recording a result. Initial fASP attempts hit the compiler requirement and then Python-version contamination and CLI exit semantics. Only results produced by the repaired isolated adapters and checked against original-rule replay should enter completion rates. The failed initial writer profile passed bytes to an interface expecting MiB. The corrected replay uses the documented 4,096 MiB quota and was checked independently.
