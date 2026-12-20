# Competitive attractor benchmark protocol

Base software is d63a001 on local-gpu-scaling. The desktop and archived research branches are separate. All new timings use one WSL2 host and a single worker at a time.

## Tasks and acceptance

| Task | Target | Comparison |
|---|---|---|
| A | Exact fixed-point witnesses, time to first witness and completion | Full SAT, feedback SAT, clingo ASP, AEON symbolic BDD, feedback enumeration and vector exhaustive enumeration |
| B | Exact period p, with closure and canonical rotation | Same arms except AEON fixed-point analysis. Periods are scored independently |
| C | Verified discovery of a designated rare basin | Matched proposal and wall-clock budgets, unsuccessful trials retained |
| D | Basin mass under a declared start law | Exact small state graphs and independent binomial runs. Sampling and coherent estimation are accounted for separately |
| E | Correct coherent evolution to a fixed horizon | Statevector, sparse, MPS and tensor records distinguish complete support and selected-property checks |

All models use synchronous Boolean updates. Missing and source-declared identity inputs in the external panel are held at zero by explicit policy. These are conditioned Boolean experiments. Reference exactness, witness replay, cross-solver agreement and estimator confidence are reported separately. Two independently implemented encoders can share an input interpretation error. A complete solver status is conditional on that encoding and period.

## Before collecting results

Pilot uses the three archived small quantum fixtures and a seeded rare basin control. Expansion uses deterministic synthetic families and held-out BBM IDs selected for structural variety and coverage before timing. The registry records source revisions, exact SHA-256, state law, seeds and generated rule fingerprints. Large synthetic cases target 256, 1,000 and 4,000 variables in addition to small exact checks. Size alone is treated as an inadequate difficulty measure.

Use three fresh processes per selected exact-timing case. Use a 12 s process envelope, 3 s solver-only soft deadline for Z3 and a 256-witness cap. Retain unsupported, rejected and censored configurations. Record process-launch wall time separately from algorithm time, shared import and model preparation. For interpreters that can expose time to first verified witness, include that measurement. Other arms retain a missing field. Warm comparisons may reuse prepared state transitions and circuit artifacts only when reported. GPU experiments keep a 4 GiB working budget and a hard 300 s per-worker ceiling. Device-wide telemetry, process RSS and allocator counters have different meanings.

A baseline counts as external software evidence only when that implementation runs. The synchronous ASP adapter targets clingo and is distinct from published fASP. Symbolic fixed points from an asynchronous graph are admissible because the fixed points of a deterministic Boolean map solve the same simultaneous update equations. Its asynchronous cycles are outside Task B. Completeness certificates, where absent, remain a distinct limitation.

Published cross-hardware results and inherited ATLANTIS measurements are sourced separately. A circuit-width improvement, an oracle-query improvement and a wall-clock improvement are different endpoints. Rules, masks, oracle source and solver inputs are frozen before examining the held-out outcomes. Only add an optimization after diagnosing a reproducible bottleneck and evaluate it in a separate, declared experiment.
