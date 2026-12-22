# What determines the cost of synchronous Boolean attractor search?

The same-host original ATLANTIS comparison and the four original case-study replications are incorporated in the [replication addendum](../atlantis-tison-replication/MANUSCRIPT_UPDATE.md).

## Abstract

We compare complete fixed-point and bounded-period enumeration, trajectory simulation, rare-basin sampling, statistical estimation and coherent evolution as different operational tasks. The same-host study pairs original regulatory equations and fixed inputs across vector enumeration, Z3, feedback reduction, clingo, AEON, native CUDA, CubeWalkers and simulated quantum circuits. Independent solvers agree on 165 complete model-period witness sets. Synthetic controls with identical node counts show markedly different enumeration costs. Coherent amplification increases discovery probability on rare synthetic basins at a fixed proposal cap, with substantial added phase-oracle work and cold GPU latency. Exact sparse circuit simulation supports a 16-step biological coherent evolution with complete occupied-support verification. Across these workloads, the evidence supports quantum resource and proposal gains under stated assumptions. It establishes no practical quantum advantage.

## Introduction

An attractor solver may enumerate the terminal dynamics of every initial state, output period-bounded witnesses, count fixed points symbolically, or sample a distribution over verified cycles. These objectives should not share a single speedup metric. Recent symbolic fixed-point counting handles cases far beyond the capacity of explicit output. Classical structural reduction, synchronous SAT and answer-set encodings predate this study. White-box oracle methods also weaken any inference from a comparison against blind search alone. [Related work and software coverage](LITERATURE.md)

## Models and protocol

We benchmark archived small fixtures, seven pinned BBM sources and synthetic controls spanning diverse dependency graphs. The software records regulated variables, clamps, edges, in-degree, SCC sizes, verified feedback cuts, ANF statistics, bounded canalization and temporal cones. Counts of biological genes require separate provenance. Repeat seeds on deterministic controls may generate identical equations, so fingerprints bound the effective model diversity. Larger, independent biological and threshold-valid trajectory experiments are inherited with their original sampling laws and timing labels. [Registry](registry.json) · [Protocol](PROTOCOL.md) · [Reproducibility](REPRODUCE.md)

## Exact search and correctness

The shared definition is the least period of the synchronous map with every orbit represented once up to cyclic rotation. Vector enumeration, full and feedback SAT, ground ASP, and symbolic fixed points give independent checks with different resource costs. Explicit witness validity, termination of an exact search, and statistical or numerical evidence are reported separately. The phase-expanded feedback construction shrinks the input trace where a small cut exists. Reduced traces still require consistent reconstruction and can grow expensive after synthesis. [Derivations](METHODS.md) · [Exact benchmark tables](results/exact-summary.csv)

## Comparative results

Broad differences in completion emerge within one size class. For example, the 4,000-variable modular control is censored under its output or time limits while three equally wide controls complete. FVS extraction and symbolic reconstruction can dominate solving on local graphs with high residual expression cost. The observed ratios do not justify a universal classifier. The strong classical count-only result from AEON on larger biological cases illustrates the cost of the requested output representation.

A direct quantum trajectory run uses real gates and device-qualified cuStateVec execution. Classical state assembly composes the locally evaluated regulatory outputs. Packing reduces repeated local circuit work, but cold classical trajectory implementations remain faster on the matched biological cases. Some warm, larger ensembles benefit from conventional CUDA. Provenance and metric scope determine which conclusions transfer to a different application.

A synthetic basin with mass 1/4,096 supports a measurable amplified-proposal improvement while optimized classical computation remains far cheaper. Confidence sets can narrow at matched conceptual predicate count, but estimation also pays circuit preparation, application and readback. Report confidence and finite-horizon constraints along with tolerance. A rare basin can be absent even when a statistically valid lower coverage bound is high. [Rare and estimation evidence](results/summary.json) · [Statistical audit](../GPU_PHASE6C_CHECKPOINT.md)

Exact tensor and sparse backends admit coherent circuits outside dense memory. A sparse reversible permutation circuit cost is governed by occupied support and gate count, with the caveat that general interference can expand support. The 240-wire yeast writer has 15 active input wires and 32,768 occupied amplitudes. Guarded exact MPS and historical truncated MPS are different experiments. The latter previously assigned 0.079% to an event whose reference probability was 23.633%, illustrating a rare-event accuracy failure. [Engineering audit](../final-quantum-audit/README.md) · [Approximation audit](../ADVERSARIAL_NOVELTY_AUDIT.md)

## Limitations and publication position

The study has one GPU host, bounded periods, output limits and mixed repetition depths. The held-out BBM panel explores a fixed external-input scenario per model. New quantum exact-period time-to-first probes use a fixed one-round schedule and a finite proposal cap. They do not compete for enumeration completeness. The older six primary resource wins among 16 positive cases all used zero Grover rounds. The older five-case QiGA pilot and the present capability review do not constitute exhaustive state-of-the-art coverage. There is no externally validated general resource or performance predictor.

A legitimate contribution is a verifiable benchmark separating solver endpoints and demonstrating where classical preprocessing, quantum compilation and state representation determine outcomes. Published structural elimination, SAT and amplification techniques should receive credit. The data support a comparative reproducibility paper centered on trade-offs and failure regimes. They do not support a theorem novelty or physical advantage claim. Independent reproduction and review of the exact endpoint definitions should precede any external submission.
