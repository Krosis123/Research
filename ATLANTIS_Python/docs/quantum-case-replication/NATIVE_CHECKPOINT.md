# Native GPU benchmark checkpoint

Native cuStateVec completed all 66 original 10,000-start cohorts across 22 biological conditions, for 660,000 trajectory starts. The original archived model inputs, ordered states and 200-update cutoff were preserved. Each run checked per-start orbit and transient agreement by independent deterministic replay. The resumed audit also checked cycle identities, counts, periods, fates and unresolved counts against the original archive. It re-read completed runs without repeating GPU discovery. The machine-readable [cohort audit](native-cohort-audit.json) records every condition and replicate.

| Original study | Conditions | Cohorts | Starts | Unresolved at cutoff | Native simulated circuits |
|---|---:|---:|---:|---:|---:|
| Colorectal tumorigenesis | 5 | 15 | 150,000 | 132 | 5,449,423 |
| HCT-116 drug-target interventions | 17 | 51 | 510,000 | 2,657 | 15,768,793 |

Across the two studies, 657,211 starts reached verified attractors within the declared limit. The 2,789 unresolved starts remain in the denominator. The results establish the outcome of the archived finite-horizon experiments. Completeness over all initial states was outside this workload.

Every dynamic regulatory function was evaluated with local FP64 quantum circuits on an RTX 4060 Laptop GPU. Maximum simultaneous circuit widths were 12–13 wires. The executor simulated 21,218,216 local circuits, including some disjoint packed circuits, and assembled 35,228,841 synchronous trajectory-row updates. There was zero classical regulatory-rule fallback and no transition-table substitution. The CuPy allocator reserved 147.2 MiB in these archived runs. That number measures the process pool rather than whole-device VRAM. Analysis clocks ran from 11.59 to 74.15 seconds per cohort.

## Full-control quantum comparisons

The two control rows below use Simulation 2. Their orbit counts refer to distinct cycles within each cohort.

| Original condition | Analysis seconds | Verified attractors | Unresolved starts | Agreement |
|---|---:|---:|---:|---|
| Colorectal control | 29.25 | 1,554 | 1 | Independent per-start replay and archival basin/fate counts |
| HCT-116 control | 28.63 | 1,937 | 47 | Independent per-start replay and archival basin/fate counts |

Previous Aer attempts censored these two cohorts before completing a whole synchronous update. Within the same native backend, changing fixed grouping to adaptive scheduling reduced colorectal analysis from 75.52 to 29.25 seconds (2.58×) and HCT-116 from 76.68 to 28.63 seconds (2.68×). These are observed single-cohort comparisons. For colorectal, the number of local input preparations in the first update dropped from 89,148 to 19,632. For HCT-116 it dropped from 86,154 to 19,248. Fixed grouping remains competitive on smaller cohorts.

## Paired MATLAB timing

Three cold analysis trials per backend at 128 colorectal starts gave medians of 40.32 seconds in the original MATLAB toolbox and 22.81 seconds in native cuStateVec, a 1.77× speedup. The warm median ratio was 1.63×. At 128 HCT-116 starts the original median was 13.76 seconds. Only one native cold run completed at that size (21.32 seconds) and two reached the 54-second cap. The preliminary 2× observation did not reproduce across both models.

The first tested sizes with a cold analysis gain were 128 starts for colorectal and 512 for HCT-116. Both 512-start controls favored native cuStateVec in repeated cold trials. Colorectal medians were 76.85 seconds in MATLAB and 24.99 seconds in native cuStateVec, or 3.08×. HCT-116 medians were 52.41 and 29.01 seconds, or 1.81×. Native cuStateVec completed both 1,024-start prefixes. MATLAB returned the HCT-116 result but timed out at 1,024 colorectal starts. The original MATLAB 10,000-start workers failed before producing usable timings, so no 10,000-start MATLAB speedup ratio was measured. There was no compatible timed TISON run.

The timing boundaries and censoring records limit the comparison to matched runs on this laptop. The results compare software executions of the same deterministic task. The 201-variable runs combine local quantum gate simulation with classical synchronous assembly.

## Executor ablations

At 16 colorectal starts, the fixed-group native baseline took 7.78 seconds in median warm analysis across two matched-protocol trials. With the grouping held fixed, one-statevector batches took 36.35 seconds, per-gate synchronization took 31.27 seconds, an uncached device allocation for each statevector batch took 9.72 seconds, and forced product packing took 9.77 seconds. Each variant is one independently verified warm run. Forced packing submitted 6,805 cold batches compared with 6,396 in the fixed-group baseline. Odd tails and width limits can offset the benefit of packing independent inputs. The first allocation-ablation attempt used an unavailable CuPy API. The completed trial allocates device memory directly and the initial failure remains in the log.

For four archived starts, the previous Aer packed backend took 51.27 seconds in colorectal and 45.25 seconds in HCT-116 in one independently verified cold analysis each. Native medians across three cold runs were 6.47 and 6.89 seconds. Original MATLAB remained faster at that small workload.

## Structural and simulator limits

Exact conditioned support graphs have 64 mandatory self-loops in each large control. Four disjoint cycles outside those vertices prove a lower bound of 68. Checked infeasibility certificates at 68, together with verified cuts of size 69, establish the minimum cut for both graphs. The bounded fixed-point symbolic substitutions retained 73 and 74 free variables respectively. These observations do not establish a smaller coherent oracle. All execution and verification were local.

The HCT-116 native 1,024-start pair executed 24,405 batches and made 980,746 native gate API calls per pass. Analysis took 64.46 seconds cold and 43.31 seconds warm. The synchronization-and-copy clock fell from 34.68 to 18.40 seconds and accounted for 16.28 seconds of the 21.15-second difference. The counters explain where wall time accumulated. They cannot separate GPU clock changes, execution stalls and host contention. Two warm HCT-116 attempts at 256 starts reached the 54-second analysis cap despite completing their cold passes.

The warmed CUDA Graph gate microbenchmark preserved complex amplitudes and was faster than repeated gate submission. The production-shaped trajectory probe failed with an illegal CUDA memory access. The bounded desktop executor uses stream-ordered cuStateVec batches. Graph capture remains an opt-in research probe and its failure log is preserved.

## Desktop validation

The Windows desktop selected Native cuStateVec through the WSL bridge and returned GPU metadata from cuStateVec 1.15.1 on the RTX 4060. It resolved a two-state test cycle and enabled JSON export and the basin landscape. A separate desktop run on the first four archived colorectal control starts executed 12,066 local quantum circuits and matched the independently replayed attractor IDs, basin counts and unresolved count. The existing Aer direct execution mode remained selectable.

All 402 regression tests passed across the full-suite run and targeted reruns. The targeted reruns supplied Graphviz and the local fake-runtime fixture dependencies that the initial Windows environment lacked. The local fixture used a simulated backend. Test and desktop validation logs accompany the raw timing records.

See the [professor comparison](NATIVE_PROFESSOR_COMPARISON.md), [matched timings and ablations](NATIVE_MATCHED_COMPARISON.md), [measurement ledger](native-measurements.csv), [reproduction guide](NATIVE_BATCHING.md) and [native gate audit](NATIVE_GATE_AUDIT.md).
