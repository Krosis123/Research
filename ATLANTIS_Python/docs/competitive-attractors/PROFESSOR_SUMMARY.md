# ATLANTIS benchmarking briefing

We asked when a quantum-circuit approach solves a Boolean regulatory network problem more efficiently than a classical solver using the same equations. This study separated finding a verified cycle, proving that every cycle of a specified period was found, measuring basin probability, and simulating a coherent circuit. Those tasks have different computational costs and different kinds of evidence.

- Independent exact methods agreed on all 165 checked model-period pairs. At 4,000 variables three synthetic networks were easy for a classical solver, while a fourth of the same size hit output or time limits. The regulatory structure and number of answers mattered more than node count alone.
- Quantum circuits improved the probability of proposing a rare-basin state. On one control with a basin of size 1/4,096, the GPU simulation found it in 63 of 144 trials, versus one of 144 for ordinary random sampling. The circuit method spent about half a second per standalone 24-proposal trial, compared with about a millisecond for a classical batch. It also performed additional oracle work. This is a proposal-probability improvement, with no measured wall-time advantage.
- The same RTX 4060 ran genuine coherent quantum evolution for 16 yeast updates. The 240 logical wires came from reversible history and scratch registers. The computation had 15 active initial wires and 32,768 occupied amplitudes. Its exact sparse representation is the reason it fit on the GPU.
- The classical GPU solver and the quantum GPU simulator are distinct. Conventional CUDA did improve warm trajectory throughput on a larger measured workload. Direct quantum packing made the quantum implementation faster than its own unpacked version, while vectorized classical evaluation still finished the matched biological cohort sooner.

The findings support a comparative methods and reproducibility paper. They provide no evidence of practical quantum advantage or a new mathematical theorem. An academic reviewer can evaluate whether the paper's most useful contribution is the benchmark design, the strict verification, or the characterization of which circuit structures can be simulated efficiently.

[Results](RESULTS.md) · [Manuscript draft](MANUSCRIPT_DRAFT.md) · [Reproduce the study](REPRODUCE.md)
