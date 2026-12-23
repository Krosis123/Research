# Native GPU benchmark checkpoint

The first 10,000-start archived control cohort for each 201-variable model completed with native cuStateVec. Both used Simulation 2, every dynamic regulatory function ran as a quantum circuit, and the original 200-update cutoff was preserved.

| Original condition | Analysis seconds | Verified attractors | Unresolved starts | Agreement |
|---|---:|---:|---:|---|
| Colorectal control | 29.25 | 1,554 | 1 | Independent per-start replay and archival basin/fate counts |
| HCT-116 control | 28.63 | 1,937 | 47 | Independent per-start replay and archival basin/fate counts |

These runs complete the task that the previous Aer attempts on these specific cohorts censored before one complete synchronous update. The independent 4, 16, 64, 128, 256 and 1,024 start profiles also reached their prescribed completion criteria in both controls. At 1,024 starts, HCT-116 retained eight unresolved trajectories under the original horizon. The 16-start preliminary ablations show that native batching and removing Aer submission overhead were essential. Adaptive partitioning does not improve every cohort.

Exact conditioned support graphs have 64 mandatory self-loops in each large control. Four disjoint cycles outside those vertices prove a lower bound of 68. Checked infeasibility certificates at 68, together with verified cuts of size 69, establish the minimum cut for both graphs. The bounded fixed-point symbolic substitutions retained 73 and 74 free variables respectively. These observations do not establish a smaller coherent oracle. All execution and verification were local.

See [method, timing and reproduction](NATIVE_BATCHING.md). The stable desktop branch and previous research package are preserved.
