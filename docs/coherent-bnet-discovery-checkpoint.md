# Solution-independent coherent BNET discovery

`atlantis-bnet recurrence MODEL.bnet --horizon H` searches for **one verified attractor reached from a legal start, with a full-state repeat by H**. Omit `--period` for unknown-period discovery, or supply an exact least period. The result `not_found_within_budget` leaves existence unresolved. The [integrity audit](quantum-architecture-integrity-audit.md) documents the preceding solution-conditioned experiment.

```powershell
python -m atlantis.bnet_cli recurrence path/to/model.bnet --horizon 4 --plan
python -m atlantis.bnet_cli recurrence path/to/model.bnet --horizon 4
```

## Terminal witness and execution

The existing importer preserves the source equations and explicit inputs. Preparation supports uniform free bits, independent uniform legal unary threshold levels with a symbolic closure check, and the minimum legal row. The shared one-step writer synthesizes exact local rule gates. Every dynamic coordinate remains in the history and equality comparisons. The unknown-period phase tests whether the last state equals any earlier full state. The exact-period phase checks the requested lag and rejects its proper divisors. BBHT chooses Grover rounds using its budget and random schedule without a supplied marked mass.

The final forward circuit writes the history and reversibly priority-encodes the smallest matching lag as a **binary quantum period register**. Zero means no valid recurrence. The exact-period mode writes its requested period only when the exact-period flags pass. The encoder reuses the clean phase rail as its selector, and the equality flags are erased before readout. A terminal measurement returns the period word and the history containing the closing state and every orbit phase. The host decodes the last `p` states before the repeated state as `quantum_cycle`. This is indexing measured data. The independent source-rule replay begins only after a positive quantum period word and checks the measured transitions, closure and least period. Choosing a canonical rotation changes only the presentation of that measured orbit.

## Adaptive simulation

The backend selector retains Aer CPU dense, CPU sparse, exact Aer CPU MPS and cuTensorNet. The sparse implementation now applies reversible permutations and phase flips to NumPy-packed multiword basis indices and complex amplitudes. At a mixing gate it checks for clean workspace and scatters into the start-register amplitude buffer, where Hadamards and rotations combine amplitudes. Distinct basis labels remain orthogonal through monomial blocks. This code executes circuit gates and receives no biological trajectories, mark lists or expected results. It uses double precision, no nonzero pruning threshold, and final Born sampling. Mixing outside the start register or with nonzero workspace is rejected.

The 12-million-visit cap previously protected a Python dictionary loop. The packed path admits up to 1.5 billion support visits per campaign, with a 60-second per-attempt simulation deadline. The estimate charges preparation and terminal witness work for every allowed attempt and limits total diffuser and oracle work using the BBHT call budget. Admission also charges packed-array memory and imposes the existing qubit and gate limits. The full-history envelope remains 24 dynamic bits, horizon 16 and 256 logical wires, subject to these tighter resource checks. Dense and exact MPS still use conservative storage bounds. cuTensorNet still uses the guarded GPU sampler. The yeast case below exceeded dense and MPS estimates and the 22-wire, 2,000-elementary-gate tensor admission limits. Those routes were not run on yeast. These are admission results for the configured executors. They give no exact tensor contraction lower bound.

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

Thirty-nine targeted tests passed, covering quantum period encoding, proper divisors, fixed points, unknown cycles, transients, legal threshold preparation, clean mixing across multiword labels, interference and existing small BNET/GPU-facing behavior. This remains a bounded one-witness architecture. Arbitrary weighted laws, coherent enumeration, completeness and basin estimation are outside its implemented scope.
