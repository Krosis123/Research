# Competitive study checkpoint

Branch **attractor-benchmarks**, based on d63a001 from **local-gpu-scaling**, in the dedicated C:/Bio_research_attractor_benchmarks worktree.

- Captured a pinned model registry, solver capability review and task-specific protocol. New experiments include bounded exact enumeration, symbolic counts, matched trajectory runs, executed rare-basin and estimation circuits, coherent first-witness probes and exact coherent evolution.
- Retained the worker failures and resource ceilings. Exact solver agreement covers 165 complete model-period pairs. The biological quantum result at period two verified a yeast witness on 22 wires. The largest exact circuit covered by the new evolution runs has 240 logical wires and 32,768 occupied amplitudes on 15 active input wires.
- Baseline Windows regression passed with 383 tests and two optional external-solver tests skipped there. The targeted WSL suite passed all 14 tests including the optional solvers. Windows Graphviz was taken from the existing desktop installation through PATH after the isolated worktree's first check failed on the missing executable.
- The largest strict direct quantum regulatory trajectories in the inherited engineering record are evaluated separately from new 4,000-variable classical synthetic experiments. The new comparisons provide support for genuine quantum execution, resource reduction and increased proposal success under controlled assumptions. Measured end-to-end performance still favors the relevant classical alternatives.

Outstanding scope includes same-host BoolNet/fASP and counting-specific solver tests, additional biological provenance and model coverage, multiple hosts, independent benchmarking of QiGA beyond its prior five-case pilot, and a validated structural predictor. The existing experiments give a defensible negative result under their stated scope. Extend the benchmark matrix if an external reviewer identifies a specific missing endpoint.

[Results](RESULTS.md) · [Reproduction](REPRODUCE.md) · [Research log](RESEARCH_LOG.md) · [Professor briefing](PROFESSOR_SUMMARY.md) · [Manuscript draft](MANUSCRIPT_DRAFT.md)
