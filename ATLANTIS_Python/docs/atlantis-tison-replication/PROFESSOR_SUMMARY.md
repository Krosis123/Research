# Supervisor summary

**The four published ATLANTIS models reproduce their principal computational results.** The study ran the original MATLAB R2016a toolbox on the same laptop as the new Python and RTX 4060 implementations. TISON is distributed as a hosted service and its released repository supplies no runnable local engine. Its same-host timing and network-size ceiling remain undetermined.

| Original case | Replicated result | Key qualification |
|---|---|---|
| 11-node yeast | All seven attractors and exact MATLAB basin counts. Thirteen-state cell-cycle path and full archived probability vector reproduced. | One phased coherent GPU run reproduced all 2,048 starting amplitudes and basin counts. |
| 16-node MCF-7 | All eight deterministic treatment results match the archived attractors. The strongest modeled combination produces 71.88% apoptosis. | Full stochastic simulation needs a 32 GiB transition matrix before workspace. The pruned run recovers the five reported point-attractor labels. |
| 201-node colorectal model | Three original 10,000-start ensembles per condition. Final standalone normal proliferation averages 3.05% on replay. | The workbook gives 3.04% and the article text gives 1.3%. Simulation 2 gives 1.35%. |
| 201-node HCT-116 | All 16 modeled interventions and control replayed on all three archived ensembles. All published relative fate means were recovered from the workbook formulas. | The formulas omit Simulation 2 and use Simulation 3 twice. The report supplies the equal-weight calculation and compares separately against the experimental sensitivity values. |

**Classical CPU was fastest on the matched original-case discovery workloads.** For the full 16-node triple-treatment case, original MATLAB took 6.74 s, vectorized Python 0.279 s, native CUDA 0.832 s cold and direct GPU quantum simulation 69.43 s cold. The new framework also executed strict GPU quantum circuits on the network containing 924 verified protein-coding genes, represented by 1,087 Boolean variables. These measurements support computational reproducibility and scalability. They establish no practical quantum advantage.

[Full comparison table](ATLANTIS_TISON_COMPARISON.md) · [Case-study evidence and figures](CASE_STUDY_REPLICATION.md) · [Matched scalability results](SCALABILITY_RESULTS.md) · [Reproduction](REPRODUCE.md)
