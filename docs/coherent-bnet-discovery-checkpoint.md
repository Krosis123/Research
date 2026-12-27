# Solution-independent coherent BNET discovery

`atlantis-bnet recurrence MODEL.bnet --horizon H` searches for **verified attractors reached from legal starts with a full-state repeat by H**. The default is one witness. Omit `--period` for unknown-period discovery, or supply an exact least period. The result `not_found_within_budget` leaves existence unresolved. The [integrity audit](quantum-architecture-integrity-audit.md) documents the preceding solution-conditioned experiment.

```powershell
python -m atlantis.bnet_cli recurrence path/to/model.bnet --horizon 4 --plan
python -m atlantis.bnet_cli recurrence path/to/model.bnet --horizon 4
```

## Terminal witness and execution

The existing importer preserves the source equations and explicit inputs. Preparation supports uniform free bits, independent uniform legal unary threshold levels with a symbolic closure check, and the minimum legal row. The shared one-step writer synthesizes exact local rule gates. Every dynamic coordinate remains in the history and equality comparisons. The unknown-period phase tests whether the last state equals any earlier full state. The exact-period phase checks the requested lag and rejects its proper divisors. BBHT chooses Grover rounds using its budget and random schedule without a supplied marked mass.

The final forward circuit writes the history and reversibly priority-encodes the smallest matching lag as a **binary quantum period register**. Zero means no valid recurrence. The exact-period mode writes its requested period only when the exact-period flags pass. The encoder reuses the clean phase rail as its selector, and the equality flags are erased before readout. A terminal measurement returns the period word and the history containing the closing state and every orbit phase. The host decodes the last `p` states before the repeated state as `quantum_cycle`. This is indexing measured data. The independent source-rule replay begins only after a positive quantum period word and checks the measured transitions, closure and least period. Choosing a canonical rotation changes only the presentation of that measured orbit.

## Adaptive simulation

The backend selector retains Aer CPU dense, CPU sparse, exact Aer CPU MPS and cuTensorNet. The sparse implementation now applies reversible permutations and phase flips to NumPy-packed multiword basis indices and complex amplitudes. At a mixing gate it checks for clean workspace and scatters into the start-register amplitude buffer, where Hadamards and rotations combine amplitudes. Distinct basis labels remain orthogonal through monomial blocks. This code executes circuit gates and receives no biological trajectories, mark lists or expected results. It uses double precision, no nonzero pruning threshold, and final Born sampling. Mixing outside the start register or with nonzero workspace is rejected.

The 12-million-visit cap previously protected a Python dictionary loop. The packed path admits up to 1.5 billion support visits per campaign, with a 60-second per-attempt simulation deadline. The estimate charges preparation and terminal witness work for every allowed attempt and limits total diffuser and oracle work using the BBHT call budget. Admission also charges packed-array memory and imposes the existing qubit and gate limits. The full-history envelope remains 24 dynamic bits, horizon 16 and 384 logical wires, subject to these tighter resource checks. Dense and exact MPS still use conservative storage bounds. cuTensorNet still uses the guarded GPU sampler. The yeast case below exceeded dense and MPS estimates and the 22-wire, 2,000-elementary-gate tensor admission limits. Those routes were not run on yeast. These are admission results for the configured executors. They give no exact tensor contraction lower bound.

## Full archived yeast projection

Loaded `examples/quantum/budding-yeast-taoma15.json` with `atlantis.io.load_network` (SHA-256 `8cf4ee90e02b0e15e6a8405e9338dcb8410847aeed0006dbb0ba802a14eef30d`). This is the repository's synchronous 15-protein projection with its original external inputs fixed off. Both campaigns used all **32,768** equally weighted starts, no additional clamps, horizon 3 and no supplied period, attractor, mark count or reference trajectory. Only the seed and search budget changed for the second campaign. The discovery command used the library call below from `ATLANTIS_Python`.

```python
from atlantis.io import load_network
from atlantis.quantum.bnet_recurrence import RecurrenceSettings, run_recurrence

model = load_network("examples/quantum/budding-yeast-taoma15.json")
result = run_recurrence(model, RecurrenceSettings(
    horizon=3, attempts=16, oracle_budget=14, seed=43,
))
```

The second campaign's ninth measurement used two Grover rounds and returned **period 1**. In the fixture's listed variable order, the measured history was `100000000111010 → 100000000001111 → 100000000000110 → 100000000000110`. Thus the measured fixed-point witness was `100000000000110`. Independent replay checked all three transitions. This establishes solution-independent witness recovery on the full archived projection under the three-update cutoff. No biological novelty, all-attractor enumeration or basin estimate was established.

| Campaign | Attempt / phase-call budget | Executed attempts / phase calls | Forward / inverse updates | Classical verification | Elementary gate equivalents | Support visits | Sparse / end-to-end seconds |
|---|---:|---:|---:|---:|---:|---:|---:|
| Seed 42, budget exhausted | 8 / 8 | 8 / 5 | 39 / 15 | 0 | 168,376 | 591,621,304 | 2.02 / 5.20 |
| Seed 43, verified fixed point | 16 / 14 | 9 / 3 | 36 / 9 | 3 | 142,782 | 511,533,064 | 1.43 / 4.66 |
| Total work to this witness across both campaigns | | 17 / 8 | 75 / 24 | 3 | 311,158 | 1,103,154,368 | 3.46 / 9.86 |

The circuit used **79 logical wires** and measured 62 bits (60 history bits and two period bits). Both campaigns peaked at 32,768 live labels and had maximum terminal norm deviation about `1.3e-14`. The simulator array bound was 5.5 MiB. Whole-process peak working set was approximately 194 MiB and 209 MiB respectively, including Python, Qiskit and compilation. The runs used CPU NumPy 2.5.4 and Qiskit 2.6.2 on Windows with an Intel i7-13650HX. The second campaign's conservative support-work admission bound was 1,425,014,784 visits. Its largest planned attempt allowed seven rounds. The largest executed attempt had two rounds. The old visit cap was too restrictive for this packed representation and workload. These results do not measure the old dictionary implementation's runtime.

| Circuit block | Native gates | Elementary gates | CX | Elementary depth |
|---|---:|---:|---:|---:|
| Preparation | 15 | 15 | 0 | 1 |
| One clean phase oracle | 1,693 | 16,897 | 6,816 | 9,602 |
| One diffuser | 115 | 871 | 324 | 544 |
| Terminal history and period writer | 1,121 | 9,927 | 4,020 | 5,688 |
| Largest executed attempt, two rounds | 4,752 | 45,478 | 18,300 | 25,926 |
| Largest planned attempt in campaign two, seven rounds | 13,792 | 134,318 | 54,000 | 76,521 |

## Matched costs and limits

The [Pathwise Lasso accounting](coherent-quantum-discovery-checkpoint.md#3-matched-query-and-gate-costs) charges H forward plus H inverse applications per phase query, and H more forward applications for each terminal history and period writer. Preparation, comparison, uncomputation, diffusion, terminal measurements and independent verification are included in the ledger. The gate basis is unrouted `u,cx`; measurement is reported as a separate terminal readout. The sparse simulator executes the native circuit. No fault-tolerant or routed estimate was made.

On the same measured start, a classical first-repeat table would obtain the closing witness with three forward transitions. Searching under the same uniform proposal law calls for early-stopping trajectory replay as a baseline, with memoization or a full successor graph as structural alternatives. A bounded SAT encoding can also use the same equations, horizon and repeat predicate. The two adaptive campaigns supply no matched success-rate or classical crossover evidence. Simulator wall times establish feasibility on this hardware. They establish no quantum algorithmic advantage.

Thirty-nine targeted tests passed, covering quantum period encoding, proper divisors, fixed points, unknown cycles, transients, legal threshold preparation, clean mixing across multiword labels, interference and existing small BNET/GPU-facing behavior. That validation used a bounded one-witness run. Arbitrary weighted laws, coherent enumeration, completeness and basin estimation are outside its implemented scope.


## Distinct witnesses and increasing cutoffs

Use `--targets K` to stop after at most K distinct witnesses. Attempts and phase calls are total budgets across exclusion stages. The preparation law remains unchanged. After positive terminal measurement and successful independent verification, the next circuit contains the union of the observed orbit phases. Reversible equality against the terminal state computes membership. Each full-state pattern is disjoint, so toggling its equality into the shared flag implements the union. The oracle phase requires recurrence and nonmembership, and the terminal period encoder makes the same check even for a zero-round proposal. Flags and membership are uncomputed. A different rotation or a transient reaching an already reported orbit therefore gives no new witness. No known solutions or prior checkpoint results were inputs.

`run_recurrence_series` carries these verified measurements in process across strictly increasing unknown-period horizons under one initial law. Search budgets reset for each explicitly configured horizon. The circuit is replanned when observed orbit phases change. A resource refusal preserves prior results and identifies the blocked stage. Reaching the requested count is a stopping condition. Exhausting a finite search is unresolved and provides no completeness certificate.

```python
from atlantis.io import load_network
from atlantis.quantum.bnet_recurrence import RecurrenceSettings, run_recurrence_series

model = load_network("examples/quantum/budding-yeast-taoma15.json")
schedule = [(4, 12, 8, 42), (6, 10, 5, 43), (8, 8, 4, 44), (12, 5, 2, 45), (16, 3, 1, 46)]
results = run_recurrence_series(model, [
    RecurrenceSettings(h, targets=3, attempts=a, oracle_budget=q, seed=seed)
    for h, a, q, seed in schedule
])
```

### Full-domain yeast series

All horizons used the pinned synchronous projection above, all 32,768 uniform starts, and zero experimental clamps. The series started with an empty exclusion set. Period words and complete orbit phases were measured on the circuit before source replay.

| Cutoff | Prior excluded orbit states | New verified periods | Logical wires | Attempts / phase calls | Forward / inverse / verification updates | Elementary gate equivalents / maximum executed depth | Sparse visits / seconds |
|---|---:|---|---:|---:|---:|---:|---:|
| 4 | 0 | 2, 1 | 97 | 12 / 5 | 68 / 20 / 8 | 290,531 / 34,281 | 1,032,290,304 / 2.598 |
| 6 | 3 | 2 | 129 | 10 / 3 | 78 / 18 / 6 | 346,667 / 56,315 | 1,238,597,632 / 2.884 |
| 8 | 5 | Admission refused with exclusions | 162 planned | 0 / 0 | 0 / 0 / 0 | No execution | 1,623,326,720 estimated against 1.5 billion |
| 12 | 5 | Budget exhausted | 226 | 5 / 2 | 84 / 24 / 0 | 385,797 / 69,633 | 1,355,514,026 / 3.186 |
| 16 | 5 | Gate admission refused before adding exclusions | 293 planned | 0 / 0 | 0 / 0 / 0 | 150,654 planned against 150,000 | No execution |
| **Total executed** | | **3 distinct orbits** | **226 peak** | **27 / 10** | **230 / 62 / 14** | **1,022,995 / 69,633** | **3,626,401,962 / 8.668** |

The measured cycles, in fixture variable order, were `100000011000000 ↔ 100001100111111` and fixed point `100000000000110` at cutoff 4, followed by `100000010000010 ↔ 100000100101111` at cutoff 6. This recovered three distinct previously documented orbit identities without providing them to this campaign. Cutoff 12 returned no additional witness under its declared budgets.

The same Windows CPU environment reported 24.06 seconds end to end for the series, including admission and gate decomposition, and a 261.2 MiB process peak working set. The packed simulator kept at most 32,768 live labels throughout. Its array bound was 5.5 MiB at cutoff 4, 5.75 MiB at cutoff 6, and 6 MiB at cutoff 12. The multiword representation allowed the construction ceiling to move from 256 to 384 logical wires. Gate count and support visits were the binding limits. At cutoff 12 with five excluded orbit states, one phase oracle used 72,170 elementary gates at depth 41,119, terminal witness construction used 47,928 at depth 27,997, and the diffuser used 871 at depth 544. These include exclusion and its reversal in both blocks. The planner and stage results expose per-stage profiles so the changed predicates are charged.

Full history remained resident within the bounded sparse workspace. Multi-step checkpointing was therefore deferred. Recomputing quantum history would add transition applications to the binding work budgets. The same clean rule and ladder workspaces are reused between ticks. The full measured history still supplies every phase of the returned orbit. Phase-oracle calls charge H forward and H inverse applications, witness attempts charge H forward applications, and independent replay is recorded separately.

### Larger source BNET

Imported the 16-variable `case study networks/CaseStudy2a/Network.bnet` (SHA-256 `b691b2ad1132e77e87531eb490d3ff0d1e0ac6d421e89dfb15eaa1439d340c1a`) with no fixed inputs and all 65,536 starts. Its shared ANF compiler exceeded the symbolic product budget. The existing adaptive reversible one-tick rule lowering admitted the same equations without classical rule execution. At cutoff 4 even a zero-round witness compiled to 270,501 elementary gates, exceeding the 150,000 limit. At cutoff 2 the three-attempt plan also exceeded the sparse work cap. Two zero-round coherent measurements ran at cutoff 2, with unknown period and 68 wires. Neither returned a witness. This establishes execution at the larger support size and leaves its attractor search unresolved.

Each cutoff-2 attempt used 135,150 elementary gates at depth 88,195. The campaign charged four forward updates, zero inverse updates and zero classical replay. It used 1,481,900,032 support visits, a peak of 65,536 live labels, an 11 MiB simulator array bound and 3.98 seconds of sparse simulation (8.16 seconds end to end, 277.4 MiB process peak). The 52-variable Case Study 4 BNET was refused at the 24-dynamic-bit guard. No fixture was reduced to fit. These are simulator feasibility and bounded search results. They make no claim of complete enumeration, basin mass, or quantum advantage.

## Full-domain benchmark handoff

The [benchmark CSV](coherent-full-domain-benchmark.csv) and [resource plot](coherent-full-domain-benchmark.png) preserve the completed full-domain panel. At H=5 the 15-variable yeast search recovered two distinct measured cycles. The unmodified 16-variable BNET completed at H=2 and the unmodified 18-variable BBM 026 completed at H=4 and H=8 without a witness within their budgets. Separate classical workers used the same declared start law and cutoffs. The exact prior 720-variable and 1,087-variable E. coli artifacts were fingerprint-verified and rejected by the full-domain admission guard with 583 and 935 free coordinates respectively. The corrected 197-variable case, archived larger BBM models and bounded exact tensor probes are included in the CSV. Historical hybrid results are separate because their cohorts and execution contracts differ.
