# Independent reproduction kit

Use a clean checkout or the publication archive and start with ATLANTIS_Python/docs/EXTERNAL_REVIEW.md. Windows CPython 3.12 with the integrated lock is the measured regression stack. On Linux use CPython 3.12, Graphviz, Qt offscreen system libraries and install from ATLANTIS_Python/requirements.txt plus z3-solver==5.4.1.0. Run pip check before proceeding. The Linux GitHub Actions configuration requests CPU tests; hosted success requires actual completed jobs. WSL2 and native Linux NVIDIA runs need the separate Aer environment. For clean GPU setup use the pinned Aer requirements and networkx==3.7 as recorded in Phase 10A. Keep the tensor environment separate.

From the repository root, run python publication/reproduction/reproduce.py PATH_TO_NEW_REPORT for CPU validation. Pass --models PATH to an existing exact model directory, optionally populated by ATLANTIS_Python/tools/fetch_review_models.py. Pass --gpu-python PATH_TO_GPU_PYTHON on the OS hosting CUDA, or run the script inside WSL with --gpu-only --gpu-python pointing at its Aer environment. Review individual checks and compare original and new timings only under named hardware and timing boundaries. The report exposes missing inputs and logs skipped GPU work. One central round checks reproduction behavior; Phase 10A's 70 workers are the measured replicated series.

For an offline minimal example, use the CPU reproduction entry point and inspect audit.json for a direct truth-table countercheck. To run the small matched synthetic GPU workload, invoke ATLANTIS_Python/tools/replicate_review_benchmarks.py from ATLANTIS_Python with an output filename, --cases sink7 --runs 1. Use the selected dependency environment and PYTHONPATH=. .

Manually verify the archive checksum before extraction. No authorship, venue disclosure or external results are inferred from local checks.

Use python publication/reproduction/setup_cpu.py PATH to inspect the selected CPU dependency set. Add --install to create a new isolated environment. Install Graphviz and any OS-level Qt libraries separately before running the full tests.
