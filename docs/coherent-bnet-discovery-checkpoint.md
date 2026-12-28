# Solution-independent coherent BNET discovery

`atlantis-bnet recurrence MODEL.bnet --horizon H` searches for **verified attractors reached from legal starts with a full-state repeat by H**. The default is one witness. Omit `--period` for unknown-period discovery, or supply an exact least period. The result `not_found_within_budget` leaves existence unresolved. The [integrity audit](quantum-architecture-integrity-audit.md) documents the preceding solution-conditioned experiment.

```powershell
python -m atlantis.bnet_cli recurrence path/to/model.bnet --horizon 4 --plan
python -m atlantis.bnet_cli recurrence path/to/model.bnet --horizon 4
```


## Scope of the benchmark claims

The unrestricted runs prepare the entire declared legal domain. Sampled runs prepare only the declared cohort, weighted by index, including repeated rows. Small sampled support reduces simulation memory for that experiment and leaves exponential unrestricted sampling and simulation complexity open. A returned witness establishes an attractor reached from the measured start under the original rules and cutoff. It certifies neither coverage of all starts nor enumeration of all attractors.

The 720- and 1,087-variable witnesses in the earlier sampled panel were measured after zero Grover rounds. They establish coherent preparation, trajectory evolution, period measurement and witness extraction. Amplification benefit requires a comparison of success probabilities over the same domain and cutoff, with separate accounting for diffusion, inverse calls and verification.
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

## Sampled-domain coherent recurrence

`atlantis-bnet recurrence MODEL.bnet --horizon H --sample-size S --cohort-seed N` declares a separate search domain. `--cohort starts.npy` accepts binary rows in model order. `--archive-cohort manifest.json` opens and fingerprints the original ATLANTIS model and ordered cohort through its archive loader without opening the solution reference. Generated rows are IID draws from the legal domain with replacement. The uniform superposition weights **cohort indices**, so duplicates retain their multiplicity. Full-domain discovery remains the default when no cohort option is supplied.

The index register has `ceil(log2(S))` bits. Power-of-two domains use Hadamards. The arbitrary-size preparation splits each occupied prefix by its exact valid-child counts using controlled rotations. The inverse preparation and zero-index phase implement the matching diffuser. The loader applies a reversible XOR of the row at the selected index, using constant baseline bits and either shared prefix selection or individual address selection. It preserves the index and clears selector workspace. No QRAM or simulator-native table operation enters the accounting. Each phase oracle invokes the loader and its inverse, plus H forward and H inverse transitions. The terminal circuit loads and evolves once, and measures the index, state history and binary period. The independent replay checks the measured path and orbit against the original equations. Exclusions come only from already measured and verified orbits.

Packed sparse propagation stores at most the padded index domain during clean-boundary mixing, with up to S occupied labels in the prepared domain. The biological registers, writer scratch and history still contribute to each packed basis index. Small cohorts reduce amplitude storage even when gate cost, logical width or loader size remain large. The sampled builder reuses adaptive exact rule synthesis and, when needed, the same rule DAG compiler with more reusable clean workspace. The large-circuit gate profile counts native Toffolis and elementary `u,cx` gates by local decomposition. Its elementary depth is a block-scheduling **upper bound**. Counts include loading, recurrence, exclusion, cleanup, diffusion and terminal witness construction. These are logical costs and carry no routing or fault-tolerance estimate.

### Sampled benchmark results

The [sampled benchmark CSV](coherent-sampled-domain-benchmark.csv) records every attempt, resource refusal, model/configuration and cohort fingerprint, timing, count, and measured orbit. The [full-domain CSV](coherent-full-domain-benchmark.csv) and historical hybrid rows remain separate. The exact iMC1010v1 BNET has 720 total and 583 varying variables under the recorded boundary. The fingerprint-reproduced expanded E. coli export has 1,087 total and 935 varying variables. The corrected colorectal input has 197 total and 184 varying variables. The sampler did not receive prior attractors or evaluated trajectories.

| Workload | Cohort / cutoff | Attempts / Grover | Forward / inverse / verification updates | Logical wires | Elementary gates, cumulative | Result |
|---|---:|---:|---:|---:|---:|---|
| Yeast 15 | 16 / 4 | 8 / 5 | 52 / 20 / 0 | 101 | 237,968 | Budget exhausted |
| Yeast 15 | 16 / 8 | 6 / 1 | 56 / 8 / 16 | 166 | 227,429 | Two distinct period-two witnesses |
| Colorectal 197 | 4 / 4 | 1 / 0 | 4 / 0 / 0 | 9,660 | 2,343,882 | Exact DAG circuit ran, no witness |
| iMC1010v1 720 | 4 / 8 | 1 / 0 | 8 / 0 / 8 | 5,843 | 433,256 | Verified period one |
| iMC1010v1 720 | 16 / 8 | 4 / 0 | 32 / 0 / 8 | 5,846 | 1,858,350 | One period-one witness, second unresolved |
| iMC1010v1 720 | 64 / 8 | 1 / 0 | 8 / 0 / 8 | 5,847 | 453,092 | Verified period one |
| iMC1010v1 720 | 256 / 8 | 1 / 0 | 8 / 0 / 8 | 5,849 | 519,254 | Verified period one |
| iMC1010v1 720 | 512 / 8 | 1 / 0 | 8 / 0 / 8 | 5,850 | 608,143 | Verified period one |
| iMC1010v1 720 | 4 / 32 | 1 / 0 | 32 / 0 / 32 | 19,861 | 1,753,668 | Verified period one |
| Expanded E. coli 1,087 | 4 / 8 | 1 / 0 | 8 / 0 / 8 | 9,363 | 643,707 | Verified period one |

The first 720-variable witness was measured at cohort index 2. The SHA-256 of its full model-order bit string is `458e3522b74b8788008910ea92e84acad6f98cf412b88ece21e274e47968d300`. The 1,087-variable witness was also measured at index 2, with bit-string SHA-256 `7cc2e6426b7a2a2d8dc3763bb3acc27c5b1217d1dfefffac412412cf4b2270b0`. Both full bit strings and histories are in the CSV. The 720-variable S=4, H=8 run reached four live sparse labels, a 3,584-byte simulator array bound, 0.681 seconds of CPU sparse execution and 7.756 seconds worker end to end. At S=256 the corresponding values were 256 labels, 229,376 bytes, 1.348 seconds and 10.080 seconds. At S=512 the corresponding values were 512 labels, 458,752 bytes, 2.540 seconds and 16.209 seconds. At S=4, H=32 they were four labels, 10,592 bytes, 2.603 seconds and 16.928 seconds. These array bounds exclude the Python and circuit process. Whole-process peaks are in the CSV.

The S=1,024 combined trajectory and loader exceeded the 300,000-native-gate construction guard. At 10,000 rows the exact 720-variable loader alone required 2,951,799 native gates against the 300,000 attempt guard. Prefix sharing reduces address-selection overhead while the row data still have to be encoded. At H=48 the four-row 720-variable attempt required 417,897 native gates. At H=200 the full history and index require 117,185 wires against a 60,000-wire construction guard. The successful H=32 run retained the full coherent history. Packed-state memory was small for that cohort, and recomputation would add gate work, so multi-step checkpointing was not used. The 197-variable model initially failed exact local synthesis for `rac`. Allowing the existing full rule DAG and reusing its clean workspace removed that local limit for the four-update pilot.

For the matched 720-variable S=4, H=8, one-witness classical sample-and-test worker, a first sampled start reached a verified recurrence after four forward transitions. The coherent run used eight coherent forward calls, zero inverse calls and eight independent verification calls. That one pair of runs gives no performance or success-probability advantage. In the gate-level ledger, R total Grover iterations and A attempts cost `H(R+A)` forward and `HR` inverse transition queries and `R+A` forward and `R` inverse loader calls, before verification. Any ideal amplification improvement depends on the marked fraction **within the declared cohort** and includes this circuit overhead. The full-domain results, the previous hybrid benchmark's trajectory analysis over an entire supplied cohort, and the sampled one- or multiple-witness objectives are distinct.

The targeted recurrence, importer/engine, evolution and archived-cohort regression selection passed 55 tests. Production workloads above used generated cohorts. The archive loader was validated separately using the original fingerprinted manifest format.

## Affine initialization and matched amplification

An optional `--cohort-generator affine` uses a seed to draw A and b over GF(2) for the varying Boolean coordinates. It applies `x(i)=Ai XOR b` with X and CNOT gates and leaves authored fixed inputs in their declared context. The loader is included in the oracle and its inverse. Index preparation is Hadamard for powers of two and uses the exact valid-index splitter otherwise. The diffuser reflects about the same valid-index state. The existing IID, explicit archive and full-domain modes remain available. For a domain with declared threshold groups, affine generation rejects the request and the exact table loader remains available.

The compiler records rank, distinct rows, duplicates, cohort fingerprint, gate depth and memory. The 10,000-index 720-variable cohort had rank 14 and no duplicates. Its loader used **4,360 native and elementary gates** (293 X and 4,067 CNOT, depth 362, zero Toffolis), compared with 2,951,799 native gates for the earlier 10,000-row IID table. The circuits represent different ensembles of starting states. The generator's parameters occupy 8,745 bytes in the current byte representation. The host also materializes the 7.2 MB cohort for exact fingerprints and measured-start validation. Packed simulator storage is accounted separately.

### Production runs

The [affine benchmark CSV](coherent-affine-benchmark.csv) records preparation, loader and inverse-loader calls, gates, logical wires, depth bounds, process and simulator memory, compilation and simulation times, failed attempts and measured witnesses. The original sampled and full-domain CSVs retain their results. Sampled-domain flags in the refreshed [sampled CSV](coherent-sampled-domain-benchmark.csv) distinguish the experimental domain and zero-round evidence.

| Exact model and affine domain | Cutoff | Logical wires | Forward / inverse / verification updates | Elementary gates | Result |
|---|---:|---:|---:|---:|---|
| 720 variables, 10,000 indices | 8 | 5,855 | 8 / 0 / 8 | 437,119 | Period-one witness |
| 720 variables, 10,000 indices | 16 | 10,528 | 16 / 0 / 16 | 868,347 | Period-one witness |
| 720 variables, 16 indices | 32 | 19,863 | 32 / 0 / 32 | 1,726,270 | Period-one witness |
| 720 variables, 16 indices, bounded BBHT | 4 | 3,508 | 12 / 4 / 4 | 709,624 | First shot missed, one-round shot verified |
| 1,087 variables, 16 indices | 8 | 9,365 | 8 / 0 / 8 | 643,377 | Period-one witness |
| 197 variables, four indices | 4 | 9,660 | 4 / 0 / 0 | 2,343,609 | Search unresolved |

The 10,000-index horizon-16 run used 51,818 native Toffolis, an elementary depth upper bound of 553,304, 10,000 live amplitudes and a 23.125 MiB packed-array bound. It spent 3.336 seconds in sparse propagation and 10.438 seconds in compilation on the existing Windows CPU environment. Those resource numbers are simulator measurements and logical estimates. The 10,000-index horizon-32 plan called for 2,782,787,504 support visits against a 1.5 billion budget. The horizon-200 plan was refused before synthesis. With 583 varying variables it needs at least 117,183 history wires, before adding the index and workspace, against a 60,000-wire construction guard. The largest executed cutoff reached 32 with the smaller cohort.

### Fixed-dose controls and independent references

The benchmark fixed the tested rounds and cohorts before gate execution. For each arm the sparse backend propagated the actual circuit once and drew independent terminal Born samples from that resulting distribution. Logical circuits, transitions, loading and verification are charged for every shot, including misses. Simulation time describes one gate propagation per arm. An independent, separately invoked worker measured the marked fraction by H afterward. Its output was never read by the discovery worker. The production search retains bounded BBHT with unknown marked fraction.

| Matched domain, cutoff | Independent p | Observed k=0 | Observed k=1 | Observed k=2 | Predicted P(0), P(1), P(2) |
|---|---:|---:|---:|---:|---|
| Two-bit circuit calibration, H=1 | 0.25 | 60/256 | 256/256 | 66/256 | 0.25, 1, 0.25 |
| 720 variables, 16 indices, seed 53, H=4 | 0.25 | 8/32 | 32/32 | 11/32 | 0.25, 1, 0.25 |
| 1,087 variables, 16 indices, seed 53, H=4 | 0.25 | 4/32 | 32/32 | 12/32 | 0.25, 1, 0.25 |
| 720 variables, seed 59, H=4 | 0.50 | 17/32 | 16/32 | — | 0.50, 0.50, — |
| 1,087 variables, seed 59, H=4 | 0 | 0/32 | 0/32 | — | 0, 0, — |

The sine-squared prediction applies to the measured recurrence flag. The successful one-round arms verify the measured attractors. They establish amplification for particular cohorts and cutoffs. Increasing k can reduce success, and changing the generated cohort can move the marked fraction to zero or one half. The independent H=8 reference for seed 53 had one distinct orbit and every start marked in both large models. Each H=8 exclusion experiment first discovered and replayed that orbit with a separate zero-round shot (eight forward coherent and eight verification updates). After exact exclusion, both k=0 and k=1 returned 0/16 on each model. No useful remaining rare-target workload was observed in those cohorts.

Independent coverage panels used eight size-16 cohorts per generator. All rows were distinct in this panel. At H=4 the 720-variable mean hit fraction was 25.0% for both affine and IID, but affine had two empty cohorts against zero for IID. For 1,087 variables, affine averaged 21.9% against 29.7% for IID, with two empty cohorts against zero. Yeast H=8 averaged 60.2% for affine and 56.3% for IID, with the same mean distinct-orbit count (2.875). Distinctness and preservation of uniform marginals over the draw of A and b do not imply joint independence within a cohort.

An experimental `affine-mixed` loader applies three seed-driven layers of disjoint Toffolis to the varying output coordinates and reverses the permutation during uncomputation. It preserves distinctness and changes the ensemble geometry. The same eight-seed H=4 reference panel gave 25.8% mean hit fraction and no empty cohorts on each E. coli model. This limited panel motivates further evaluation and gives no independence or universal coverage guarantee. The actual mixed 720-variable run measured and verified a witness after one Grover round, with an initial miss included. Its loader used 10,181 elementary gates, compared with 1,451 for the plain size-16 affine loader.

### Cost ledger and checkpoint decision

The period encoder now shares a reversible OR of earlier flags and reuses the comparison workspace. For the exact 720-variable model at H=32, the terminal witness block excluding loader gates fell from 1,752,625 to 1,724,815 elementary gates in the recorded profiles. The exclusion predicate also shares common literals of already verified orbit states where doing so saves gates. Its literals apply only to the predicate. They do not hold biological coordinates fixed.

The production ledger remains H(R+A) forward and HR inverse transition calls for R rounds and A attempts. It charges R+A forward and R inverse loads plus verification, output and diffusion. At p=1/4 the ideal k=1 success is one. Eleven independent zero-round shots are needed for at least 95% success at that p, or 44 horizon-4 transition calls if each complete trajectory is charged. One k=1 shot charges 12 transition calls before verification and the additional reversible gate costs. This comparison concerns a specified proposal law and per-shot query accounting. An independent matched classical early-stop run on the 720-variable affine seed-53 H=4 cohort found a witness in 12 actual transitions. The bounded BBHT run used 12 forward and four inverse queries before independent replay. The separate exact SAT worker found a bounded witness and a fixed-point witness, and returned UNSAT for an exact period-two witness from that cohort by H=4. The exact-period runs answer narrower questions. The SAT solve exploits the explicit rule equations rather than treating transitions as black boxes. Prior hybrid cohort-wide results remain unmatched to this single-witness objective.

For a segmented history using the existing clean trajectory writer, 16-step blocks at H=200 could retain block endpoints plus one 16-step work buffer. Even the full local-history variant costs 387 update calls merely to produce the clean endpoints (12 blocks of 16 and one of eight, each with 2L-1 calls). Recurrence still has to visit internal frames coherently and undo the computation. Witness extraction must produce the measured cycle. The binding 10,000-index limit at H=32 is support visits, and packed storage fit at H=16. Checkpoint replay would add work to the binding budget, so the benchmark retains full coherent history. No full-domain coverage, complete enumeration or physical quantum advantage is claimed.
