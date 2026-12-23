# Original ATLANTIS case studies and GPU quantum simulation

The GPU columns time the archived-cohort worker from input loading through independent verification. Original MATLAB times are recorded cold analysis-stage times on the same laptop. TISON has no equivalent timed local result in the distribution audited. A dash means unmeasured.

| Condition | Original starts | MATLAB analysis | TISON | Strict direct GPU | Packed GPU | Agreement |
|---|---:|---:|---|---:|---:|---|
| Yeast | 2,048 | 4.36 s | Unavailable | 6.02 s | 5.77 s | Cycle identities, basin counts and fates |
| MCF-7 control | 65,536 | 5.74 s | Unavailable | 56.11 s | 62.34 s | Cycle identities, basin counts and fates |
| MCF-7 triple | 65,536 | 6.74 s | Unavailable | — | 110.06 s | Cycle identities, basin counts and fates |
| Colorectal | 10,000 per cohort | 125 s timeout on archived cohort | Unavailable | Representative bounded arm | 0/15 finished; 0 advanced a full update | No complete transition in initial sweep |
| HCT-116 | 10,000 per cohort | 125 s timeout on AKT cohort | Unavailable | Representative bounded arm | 0/51 finished; 0 advanced a full update | No complete transition in initial sweep |

Full packed runs recorded 8 completed, 67 censored and 0 other outcomes across 75 cohorts.

The deterministic 201-variable pilots are sampled case replays. Their censored full-cohort rows do not establish final basin sizes. Coherent fixed-point search and coherent terminal evolution are separate workloads and have their own results. The original stochastic analyses are outside the strict circuit trajectory implementation.

- Yeast control workload – packing changed 962 to 915 circuit executions and 6.02 s to 5.77 s in one cold comparison.
- MCF-7 control workload – packing changed 3,453 to 3,408 circuit executions and 56.11 s to 62.34 s in one cold comparison.

Original published deterministic timings used their own hosts. Yeast was reported at 2 s, MCF-7 with host-specific ceilings of 4–12 s, colorectal at 1,410–3,515 s, and HCT-116 at 1,095–2,662 s. These measurements have no same-host speedup ratio. See the original replication source audit.

## Full MCF-7 retry outcomes

- Etoposide + Nutlin – complete at 119.43 s and matched the reference.

## Cohort-aware group splitting

- Control (10,000 starts) – censored; 0 whole updates and 6,525 circuits.
- Control (4 starts) – complete; 61 whole updates and 7,885 circuits.
- HCT-116 Control (10,000 starts) – censored; 0 whole updates and 6,525 circuits.
- HCT-116 Control (4 starts) – complete; 61 whole updates and 6,927 circuits.
- HCT-116 RAC inhibition (10,000 starts) – censored; 0 whole updates and 512 circuits.
- HCT-116 RAC inhibition (10,000 starts) – censored; 0 whole updates and 512 circuits.
- HCT-116 RAC inhibition (10,000 starts) – censored; 0 whole updates and 384 circuits.
