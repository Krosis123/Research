# Scalable coherent biological intervention

The RTX 4060 executed all six cases through 256 Grover rounds, including two 20-bit predicates assembled from interacting regulatory variables. The largest validation checked all 1,048,576 amplitudes at each checkpoint. The most useful search result was the 18-bit synovial predicate. Its success rose from 0.05150% to 99.09% at 32 rounds. Classical structural search still found and verified a witness faster end to end.

## Biological cases and verification

The pinned multicellular rheumatoid arthritis export has 1,076 Boolean components, including 853 dynamic rules and 223 fixed inputs. The original publication describes a separate calibrated 1,104-node reconstruction. This pilot uses the published CaSQ equations with the explicit `MIR192` input and two initial dynamic components specified in the panel. Each candidate bit flips one initial Boolean component. Subsequent synchronous updates follow the original rules, with external inputs held fixed. Some components represent phosphorylated states or complexes. The panel sizes count independent simulation variables. [Frozen case definitions](panel.json) · [Zerrouk, Augé and Niarakis](https://doi.org/10.1038/s41746-024-01396-y) · [Previous stable-locus annotation](../large-biological-validation/README.md)

The panel includes the eight-bit continuity case and five multi-readout cases screened in an exploratory pass. The candidates came from backward dependency cones. The screen removed variables with zero influence under the conditioned background and dropped a redundant angiogenesis condition. It stopped at the listed widths and froze the sites and readouts before execution. These pulse models define computational interventions under declared simulation conditions. Clinical efficacy and treatment effects are outside the experiment.

| Case | Bits | Readouts and times | Marked assignments | Nonzero mixed-derivative pairs |
|---|---:|---|---:|---:|
| Fibroblast | 8 | Apoptosis on at update 2 | 87 / 256 | 28 / 28 |
| Fibroblast | 12 | Apoptosis on and proliferation/survival off at update 3 | 605 / 4,096 | 66 / 66 |
| Macrophage | 16 | M1 apoptosis on and joint matrix degradation off at update 2 | 9,495 / 65,536 | 120 / 120 |
| Synovial | 18 | M1 apoptosis on with M1 survival, matrix degradation and inflammation off at update 2 | 135 / 262,144 | 153 / 153 |
| Persistent fibroblast | 20 | Fibroblast apoptosis on and proliferation/survival off at both updates 2 and 3 | 5,064 / 1,048,576 | 179 / 190 |
| Synovial | 20 | Fibroblast apoptosis on with fibroblast survival, joint inflammation and matrix degradation off at update 2 | 14,256 / 1,048,576 | 189 / 190 |

All variable influences and joint-condition ablations were exhaustively verified against the original BNET equations. Removing any of the four persistent fibroblast conditions increased the marked count from 5,064 to 12,992, 7,314, 11,520 or 52,608 respectively. The symbolic supports of those four readouts include seven shared pulse sites. Mixed Boolean derivatives detect nonadditive dependence on pairs, including dependencies introduced by conjunction. Internal regulation, dependence across times and the logical combination of readouts all contribute to the observed counts. [Persistent 20-bit verification](results/search-persistent20.json) · [Synovial 20-bit verification](results/search-synovial20.json)

An independent MathML interpreter checked **3,057,152** full-network dynamic outputs against the pinned original SBML. It used 256 assignments per case, exhaustive at eight bits and seeded without replacement at larger widths. The records include original SBML species identifiers. Separately, Aer cuStateVec executed the lowered phase and readout circuits for widths 8, 12 and both 20-bit cases. The worst observed amplitude error in that cross-check was `3.63e-16` and worst probability outside clean workspace was `3.67e-15`. [SBML check](results/source-persistent20.json) · [22-wire Aer cross-check](results/aer-synovial20.json)

## Quantum circuit and resource accounting

The compiler folds fixed inputs and initial conditions into a shared time-indexed Boolean expression DAG. Symbolic Boolean-ring identities lower each predicate to XORs of mixed-polarity products. Each product becomes a controlled phase flip over its selected control subspace. Terminal readout uses the same controls to toggle a real flag qubit. The GPU applies each gate to the corresponding slice of the full complex state tensor, then contracts the uniform-state reflection with cuTensorNet. Each subsequent round receives the updated coherent state. The contraction plan is reused across rounds. The compiler uses the regulatory expression and its operations. The execution inputs contain no marked-state vector or truth table. Oracle construction and the evolution of GPU amplitudes finish before the independent exact scorer runs. [cuTensorNet contraction API](https://docs.nvidia.com/cuda/cuquantum/26.11.0/python/generated/cuquantum.tensornet.Network.html)

For a predicate `f = p₁ XOR … XOR pₖ`, the product of the diagonal gates contributes `∏ⱼ(−1)^pⱼ(x) = (−1)^f(x)`. The direct phase has no simulated scratch. The gate-based Qiskit plan lowers wide controls using one reusable clean work wire, with an additional target wire during terminal readout. In this implementation a search attempt uses one layer of Hadamards, one phase oracle and one diffuser per round, and one terminal verification. The source trajectory is symbolically composed into the exact unitary. The phase circuit requires zero separate inverse-predicate calls. Internal gate lowering restores its clean workspace. [Khattar and Gidney synthesis](https://arxiv.org/abs/2407.17966)

| Case | Logical controlled phases per oracle | Basis phase width | Basis CX per phase | Phase depth | Existing decision compiler CX / depth | Diffuser CX / depth | Flag CX / depth |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fibroblast 8 | 6 | 9 | 102 | 188 | 578 / 816 | 36 / 68 | 133 / 238 |
| Fibroblast 12 | 21 | 13 | 554 | 990 | 2,802 / 3,441 | 60 / 108 | 674 / 1,192 |
| Macrophage 16 | 128 | 17 | 5,244 | 9,207 | 8,540 / 11,283 | 84 / 148 | 6,019 / 10,513 |
| Synovial 18 | 24 | 19 | 1,336 | 2,346 | 3,644 / 3,284 | 96 / 168 | 1,468 / 2,590 |
| Persistent fibroblast 20 | 50 | 21 | 3,168 | 5,546 | 7,174 / 9,188 | 108 / 188 | 3,468 / 6,018 |
| Synovial 20 | 240 | 21 | 14,622 | 25,384 | 26,938 / 30,310 | 108 / 188 | 16,062 / 27,806 |

Basis values are compiled isolated blocks in `u,cx`. Summing these gives 32-round gate totals including terminal flag computation of 47,292 CX for synovial 18, 108,300 for persistent fibroblast 20 and 487,422 for synovial 20. They describe an unrouted concatenation of the basis blocks. GPU search uses native controlled-phase slices and contractions. The persistent 20-bit phase circuit used 55.8% fewer CX gates than the existing decision compiler at the same width. The larger of the two 20-bit oracles required 4.6 times as many CX gates as the persistent oracle. The earlier eight-bit explicit checkpoint phase reached depth 126 with 106 CX at 14 wires, so that option remains shallower on the continuity case. [Basis compile records](results) · [Existing checkpoint phase](../coherent-circuit-depth/results/apo8-kickback-blocks.json)

## Multi-round search and timing

| Case | Prior success | 32 rounds | 64 rounds | 128 rounds | 256 rounds | 256-round GPU cold / average warm sweep |
|---|---:|---:|---:|---:|---:|---:|
| Fibroblast 8 | 33.984% | 14.227% | 96.971% | 7.245% | 84.592% | 95 / 71 ms |
| Fibroblast 12 | 14.771% | 23.677% | 33.938% | 56.371% | 93.054% | 539 / 121 ms |
| Macrophage 16 | 14.488% | 6.053% | 1.133% | 3.106% | 45.944% | 1,223 / 705 ms |
| Synovial 18 | 0.05150% | 99.089% | 4.506% | 18.960% | 63.657% | 161 / 152 ms |
| Persistent fibroblast 20 | 0.48294% | 96.372% | 19.142% | 68.528% | 81.146% | 397 / 324 ms |
| Synovial 20 | 1.35956% | 93.505% | 34.924% | 96.455% | 6.707% | 1,553 / 1,293 ms |

Success values sum the measured GPU amplitudes over independently verified labels and agree with the separately executed terminal-flag marginal. The largest aligned amplitude error across the main sweeps was `5.09e-14`. Each checkpoint also drew 256 candidate labels and independently evaluated them. Nonmonotonic probabilities arise from coherent rotation. The fixed depth schedule does not infer an optimal stopping round from the target count. Reports about 32 rounds compare a measured point on that schedule.

The warm figures average two reruns using an already allocated state and plan. Cold GPU sweep time includes first execution but excludes the separately timed initial preparation, contraction planning and measurement diagnostics. The 20-bit runs took 131–210 ms for initial tensor preparation and 319–341 ms for planning, before model loading and compilation were counted. The execution pool peaked at 144 MiB with the extra state and sampling workspace. This pool measure differs from device-wide memory use. The 240-gate synovial oracle took about four times as long as the 50-gate persistent oracle at identical width and round count. The diffusion contraction and its estimated FLOPs were the same at that width. Oracle complexity and launch overhead join exponential state width as scaling barriers. [18-bit measurements](results/search-synovial18.json) · [Persistent 20-bit measurements](results/search-persistent20.json) · [Synovial 20-bit measurements](results/search-synovial20.json)

Measured Schmidt ranks above `1e-10` at 32 rounds were 6 and 16 on the two balanced cuts of persistent fibroblast, and 9 and 33 on those of synovial 20. The cuts use contiguous wires and even-versus-odd wire indices. Ranks were stable at rounds 1, 32 and 256 on those cuts. Entropy varied with the amplified probability. The discarded squared weight of a hypothetical rank-16 truncation on the synovial even-versus-odd cut was about `0.00291` at 32 rounds. No truncation was used. The full-state contraction scales as a function of the `2^n` boundary state even when particular bipartitions have modest rank. [Persistent Schmidt diagnostics](results/entangle-persistent20.json) · [Synovial Schmidt diagnostics](results/entangle-synovial20.json)

## Classical comparison

At 32 rounds the 18-bit circuit used 32 phase-oracle calls plus terminal verification. Uniform classical sampling needed **9,121 draws** to match its 99.09% success. Without replacement it needed **8,964**. At 33 draws either classical strategy had about 1.69% success. The persistent 20-bit case achieved 96.37% at the same quantum query budget, against 686 IID draws or 685 distinct draws for matched success. These counts distinguish a phase oracle from a classical draw and do not equate their execution cost. Quantum candidates are scored under the same initial-state distribution. [Matched comparisons](results/search-synovial18.json) · [Persistent matched comparisons](results/search-persistent20.json)

The structure-aware CPU witness search used the same original equations and folded DAG. Solving synovial 18 after folding took 0.11 ms and independently replaying the witness took 6.37 ms. Vectorized exact counting over the DAG took 5.28 ms. For persistent fibroblast 20, these timings were 0.18 ms, 6.15 ms and 45.7 ms respectively. GPU contraction planning alone exceeded those times. High-prior cases often overshot. At 32 rounds in the 12-bit case, two classical draws exceeded the measured amplified probability. The work establishes a query-count gain over unstructured sampling on some of the larger tasks. Optimized classical solvers retain the end-to-end advantage on this panel.

## Expanded probability estimation

The 12-bit and persistent 20-bit predicates were tested with 256 blocks of 32 shots per depth. A GPU reversible readout computes the flag and samples its Born marginal. Independent CPU pseudorandom uniforms are uploaded for sampling. CUDA performs the probability reduction and sampling comparison. The first attempted CUDA RNG call lacked a cuRAND library in the tensor environment, so the run uses this explicit sampling route without adding a system dependency. The finite-grid likelihood and exact simultaneous binomial inverse sets follow the previous estimator. A joint pass requires point error within the target, a nominal 95% set that contains truth, and a set span at most twice the target error. [Estimator reference](https://arxiv.org/abs/1904.10246) · [Archived sampling error](results/sampling-initial.log)

| Case and target error | Method | Predicate calls per block | Joint passes | 95% interval for joint pass rate |
|---|---|---:|---:|---:|
| Fibroblast 12, 0.04 | Quantum | 352 | 236/256 | 88.19–95.16% |
| Fibroblast 12, 0.04 | Monte Carlo | 352 | 210/256 | 76.77–86.53% |
| Fibroblast 12, 0.04 | Monte Carlo | 576 | 248/256 | 93.94–98.64% |
| Fibroblast 12, 0.04 | Monte Carlo | 704 | 244/256 | 91.96–97.55% |
| Persistent fibroblast 20, 0.003 | Quantum | 1,184 | 241/256 | 90.52–96.68% |
| Persistent fibroblast 20, 0.003 | Monte Carlo | 1,184 | 0/256 | 0–1.43% |
| Persistent fibroblast 20, 0.003 | Monte Carlo | 2,368 | 130/256 | 44.48–57.06% |
| Persistent fibroblast 20, 0.003 | Monte Carlo | 4,736 | 241/256 | 90.52–96.68% |

The 20-bit exact probability is `0.00482940673828125`. Its simulation used depths `(0, 1, 2, 4, 8, 16)`. Each block charges 992 phase-oracle applications, no separate inverse calls and 192 state preparations and terminal computations. Each depth was simulated once and sampled repeatedly from its ideal Born marginal. The shot accounting charges preparation and evolution for every virtual shot. Equal observed joint reliability at 1,184 quantum calls and 4,736 classical draws establishes a fourfold difference at those tested budgets. The reliability interval includes values below 95%, and the experiment had no prospective noninferiority margin. Quantum timing included about 146 ms for the six GPU preparation, evolution and sampling calls, 228 ms for fitting and separate context preparation and planning. Monte Carlo sampling and evaluation of all three budgets took 175 ms, before interval construction. Exact folded enumeration was faster. [12-bit shots and intervals](results/estimate-fibroblast12.json) · [20-bit shots and intervals](results/estimate-persistent20.json)

## Large-model provenance and regression

The strict direct cuStateVec runner reproduced the archived initial state and two updates of the 1,076-variable model. The two updates used 380 GPU circuits for all 853 dynamic rules, with zero CPU rule fallback. All **367 regression tests passed**. [Direct replay](results/direct-smoke.json)

The author-distributed iMC1010v1 rule table has **1,010 unique K-12 locus identifiers and 583 distinct loci with explicit rule cells**. The other 427 have blank rule cells. The independent primary dynamical study identifies the same 583-gene domain, distinguishes 103 transcription-factor products and 96 external metabolites, and specifies how conditions and internal fluxes enter two synchronous reductions. The workbook and locus fingerprint are pinned. This milestone verifies the candidate's gene count and provenance. Executable conversion under either of the study's two conventions remains unverified in ATLANTIS. The yeast iMH805 reconstruction also has 750 published metabolic gene identities, but a separate integration study reports 436 Boolean rules and this pilot did not certify a 500-rule yeast import. [iMC1010 provenance record](results/provenance-imc1010.json) · [Original reconstruction](https://doi.org/10.1038/nature02456) · [583-gene dynamical study](https://doi.org/10.1186/1752-0509-2-21) · [iMH805 reconstruction](https://doi.org/10.1101/gr.4083206) · [Yeast rule count](https://doi.org/10.1093/bioinformatics/btq702)

[Reproduction commands](REPRODUCTION.md) · [Raw experimental records](results)
