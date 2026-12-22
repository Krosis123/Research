# Replication checkpoint

Branch `atlantis-tison-replication`, based on `6ae3002`. The original and current application codes were preserved. No IBM hardware work was performed.

- Read the original article, supplementary methods and results, workbooks, worked examples and in-repository MATLAB implementation. Recovered exact frozen case inputs. Audited both TISON publications, the official documentation, source-only repository listing and the public case-data folder inventory.
- Replayed all four original models. The deterministic yeast and all eight MCF-7 conditions agree with every archived attractor table. Python evaluated three 10,000-start lists for each of the five colorectal and 17 HCT-116 conditions. Across these 660,000 sampled trajectories, 2,789 remained unresolved at the historical 200-tick cutoff.
- Verified same-host MATLAB results for yeast, two MCF-7 conditions and both 201-node pilots. Original MATLAB 10,000-start trials were censored at 125 seconds. BoolNet independently agreed for yeast and MCF-7 triple treatment.
- Verified strict GPU circuits through 1,087 Boolean variables, including the distinct-gene 924 case. The benchmark includes the exact publisher-workbook rebuild of the 572-gene iMC1010v1 export. The two 201-node models passed strict GPU execution with eight archived starts after the existing ANF adapter bypassed the DNF compilation bottleneck. Phase-verified coherent terminal execution matched exhaustive basin counts on both small original biological problems.
- Preserved the two workbook discrepancies, missing TISON engine, censored MATLAB runs, exhaustive MCF-7 stochastic memory rejection and the 16-update MCF-7 coherent work-budget rejection. The locally downloadable raw archive contains the original experimental records and a SHA-256 manifest. Repository records contain checksummed summaries of the large sampled cycle outputs.
- Passed 49 targeted regressions. The data reducer cross-checks matching cohort traces, historical attractor states, simulated fate means and chart source cells.

The complete external archive is `ATLANTIS-TISON-Replication-Results.zip` (120,333,013 bytes). Its SHA-256 is `2638f699f216993ecec1437ea7953f25b1b82ec5ea7cab0fdda84ddb6c43dbf1`. The archive passed the ZIP integrity check and contains per-entry SHA-256 checksums, full original cycle records, timing logs, MATLAB outputs, and the reports and figures.

An author-supplied local TISON runtime is required for a controlled direct TISON comparison. Server-memory MCF-7 stochastic replay and a second independent hardware replication remain outstanding. The measured gains are classical engine wall time and verified GPU simulation capacity. Neither establishes practical quantum advantage.

[Supervisor summary](PROFESSOR_SUMMARY.md) · [Comparison](ATLANTIS_TISON_COMPARISON.md) · [Case evidence](CASE_STUDY_REPLICATION.md) · [Scalability](SCALABILITY_RESULTS.md) · [Reproduction](REPRODUCE.md)
