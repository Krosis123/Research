# Reproduce the comparative benchmarks

Start from this worktree's ATLANTIS_Python directory. The parent software revision is d63a001. The desktop, historical results and application algorithms are outside this patch. The timed host is WSL2 kernel 6.6.114.1, Intel Core i7-13650HX, 20 logical CPUs and 7,825 MiB visible RAM. The RTX 4060 Laptop GPU has 8,188 MiB and driver 616.56. Benchmarks use one fresh process per worker, no concurrent benchmark workers, one BLAS/OMP thread and a 4 GiB GPU working budget. The audited Aer statevector helper permits up to two internal Aer threads. Record persistent CUDA JIT cache use when interpreting cold runs. The compiled CubeWalkers kernels use an isolated cache directory per batch.

Use the existing Python 3.14.4 isolated environments from the [engineering audit](../final-quantum-audit/REPRODUCTION.md). The Aer arm uses Qiskit 2.6.2, Aer GPU 0.18.2 and NumPy 2.5.5. The tensor and native CUDA arm uses CuPy 14.2.0, cuTensorNet 2.15.0 and the audited tensor lock. An isolated target directory holds optional analysis dependencies. The host did not have an ensurepip-enabled Python venv, so this installs no global packages.

    export AER_PY="$HOME/.venvs/atlantis-gpu-phase2a/bin/python"
    export TENSOR_PY="$HOME/.venvs/atlantis-tensornet/bin/python"
    export BENCH_DEPS="$HOME/.local/atlantis-benchmark-deps"
    "$AER_PY" -m pip install --target "$BENCH_DEPS" clingo==5.8.0 z3-solver==4.16.0.0 biodivine-aeon==1.3.0 matplotlib==3.10.9
    export PYTHONPATH=".:tools:$BENCH_DEPS" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
    export BBM=/path/to/biodivine-boolean-models
    export CUBEWALKERS=/path/to/cubewalkers
    git clone https://github.com/sybila/biodivine-boolean-models "$BBM"
    git -C "$BBM" checkout 314b2fed94689c38d3aaaf8101ed622b3501c7f7
    git clone https://github.com/jcrozum/cubewalkers "$CUBEWALKERS"
    git -C "$CUBEWALKERS" checkout db83923a1b5315477d6dd8a2c852b028ecac80d6
    out=$(mktemp -d)
    "$AER_PY" tools/benchmark_attractor_solvers.py pilot "$out/exact-pilot.jsonl"
    "$AER_PY" tools/benchmark_attractor_solvers.py expansion "$out/exact-biological.jsonl" --bbm "$BBM" --only bbm-003 bbm-005 bbm-006 bbm-008 bbm-010 bbm-002 bbm-004
    small=(); large=()
    for f in feedforward modular dense affine shared rare rotation long-transient scale-free small-world; do
        for n in 8 12; do for seed in 17 41 83; do small+=("$f-$n-$seed"); done; done
    done
    for f in feedforward modular scale-free small-world; do
        for n in 64 256 1000 4000; do large+=("$f-$n-41"); done
    done
    "$AER_PY" tools/benchmark_attractor_solvers.py expansion "$out/exact-synthetic.jsonl" --only "${small[@]}" --periods 1 3 --methods vector z3-full clingo --trials 1
    "$AER_PY" tools/benchmark_attractor_solvers.py expansion "$out/exact-large.jsonl" --only "${large[@]}" --periods 1 --methods aeon z3-full z3-fvs clingo --trials 1
    "$AER_PY" tools/benchmark_attractor_solvers.py expansion "$out/exact-long-period.jsonl" --only rotation-8-17 rotation-12-17 affine-8-17 --periods 4 8 12 --methods vector clingo z3-full --trials 1 --skip-structure
    bash tools/run_attractor_comparison.sh "$out/gpu"
    ln -s "$out"/gpu/*.json "$out/"
    "$AER_PY" tools/summarize_attractor_benchmarks.py "$out" "$out/report"

For exact-cycle records over 32 variables the saved witnesses are little-endian packed hexadecimal arrays in original network order. The registry fingerprints verify the external BNET files before parsing. Derived fixture BNETs are generated from the archived inputs, including a lossless conversion of yeast truth tables. Tests independently compare every yeast transition on all 32,768 states. The external panel uses unmodified update equations and sets its missing and explicit identity source variables to zero. This declaration is a benchmark context, not a biological inference. Gene counts without independent identifier mappings remain unknown. Historical threshold-valid and unrestricted comparisons are preserved separately in the [Phase 8 report](../CLASSICAL_QUANTUM_COMPARISON.md).

The time and memory caps apply to individual workers. Do not replace failed rows. The archival initial smoke attempts and the repaired AEON runs illustrate version/API and semantic graph issues. Results on another GPU or host require a new record rather than comparison of wall times across environments.
