# Phase 4E | Structure-aware hybrid decomposition

Base 249ad8c. Modular implementation aa0fd11 and measured pilot c7f067e. The 17 raw rows record structural profiles and GPU experiments. [Results](GPU_MODULAR_RESULTS.jsonl)

## Structural audit

Edges point from each active input to its Boolean target, using the simplified algebraic normal form after applying hard clamps. A zero-input target becomes constant after one step. The analysis records SCC sizes, condensation edges, cross-SCC sources, undirected articulation points as candidate one-vertex separators, and a greedy feedback vertex set (FVS) upper bound including self-loops. The FVS is a feasible set, with no minimum-size claim. A cone propagates structural supports across exactly T synchronous ticks. Its support size is an upper bound because repeated substitution can cancel dependencies. The SCC width estimate uses one wire per distinct rule input and one output wire per SCC member, before any ancilla optimization. [Tarjan, *Depth-First Search and Linear Graph Algorithms*](https://epubs.siam.org/doi/abs/10.1137/0201010)

| Fixture | Genes | SCCs / largest | Cross edges / source variables | Largest incoming boundary | Greedy FVS | Max cone at T=1/2/4/8 | Largest SCC circuit width |
|---|---:|---:|---:|---:|---:|---:|---:|
| Correlated control | 5 | 4 / 2 | 2 / 1 | 1 | 2 | 2/2/2/2 | 5 |
| Rossini4 | 4 | 1 / 4 | 0 / 0 | 0 | 3 | 2/4/4/4 | 8 |
| Giacomantonio5 | 5 | 1 / 5 | 0 / 0 | 0 | 2 | 4/5/5/5 | 10 |
| Taoma yeast | 15 | 1 / 15 | 0 / 0 | 0 | 5 | 5/9/15/15 | 30 |
| Control MCF7 | 16 | 5 / 12 | 11 / 4 | 3 | 10 | 10/15/16/16 | 27 |
| Archived Case Studies 3 and 4 (each) | 201 | 48 / 154 | 91 / 52 | 20 | 88 | 13/40/119/182 | 328 |
| Large150 synthetic constant control | 150 | 150 / 1 | 0 / 0 | 0 | 0 | 0/0/0/0 | 1 |

The 201-gene rows have identical recorded graph metrics. Case Study 3 uses 17 identity assumptions for missing rule files, listed in its execution row. Biological equivalence in the pilot is to the repository import under that policy. The 150-gene fixture supplies a structural control and was excluded from execution.

## Exactness and scope

Let X(t) be the full Boolean state, let A index a block of output genes, and let S_A contain every variable used by its rules. The update is X_A(t+1) = f_A(X_S_A(t)). Build the reversible circuit U_A mapping |u>|v> to |u>|v XOR f_A(u)> with the existing ANF rule emitter. Hadamards prepare a uniform superposition on u. Terminal readout of both registers gives the joint law P(u,v) = 2^(-|S_A|) times the indicator that v=f_A(u). The decoded conditional table comes from the simulated circuit. Independent classical execution supplies the comparison only.

Classical orchestration retains joint rows and updates every block from the same previous snapshot. For any input state, each output gene sees exactly the same inputs as in the original synchronous model, so the product of deterministic block transitions gives the original transition. Induction gives equality of trajectories at every horizon. Applying the same input law gives equality of all joint output probabilities, including cross-block correlations. On the full finite state space equality of the successor maps implies equality of cycle identities and basins. The exhaustive harness derives cycles from the resulting transition tables as a classical analysis step.

Independent blocks admit factorized state distributions only under independent initialization (or a separately verified factorization). Even if independent block attractors are known, global periodic cycles depend on their relative phases. For periods p and q the product orbit has period lcm(p,q) and can split into gcd(p,q) distinct global cycles. A feed-forward SCC can evolve conditionally on the complete time-indexed trace of its inputs, preserving their joint law and correlations with its own initial state. Conditioning on each boundary's marginal, or using an upstream value updated on the same tick, can change the global dynamics. Contracting across an FVS follows the same reasoning: supply the joint FVS trajectory and starting state, evolve the remaining DAG, then enforce every omitted FVS update equation. Constant boundary conditioning is exact when the boundary is proven constant over the relevant ticks. A graph separator alone cannot establish that condition. A feed-forward graph can also generate quantum entanglement through reversible controlled operations on superposed registers.

The prototype computes classical transition laws with reversible local quantum circuits. It makes no claim of retaining phases or entanglement between blocks after decoding their joint laws. In particular, a coherent Grover suppression or controlled QPE oracle cannot be assembled by replacing intermediate wires with measured labels. Circuit cutting would require a coherent channel reconstruction and a cost analysis for its cut terms. Boundary conditioning with b free bits at each of T times can require up to 2^(bT) trace cases before consistency pruning. The prototype avoids enumerating such traces by retaining complete classical trajectories. It still faces exponential initial-state enumeration for exact basin coverage and exponential local readout in input width. [Feedback vertex sets in regulatory dynamics](https://dynamics.mi.fu-berlin.de/preprints/MochizukiFiedlerKurosawaSaito%20Regulatory2%202013-05-27.pdf) ? [Peng et al., quantum circuit cutting](https://arxiv.org/abs/1904.00102)

For approximate simulation, marginal errors or independent local shot estimators do not by themselves establish an exact conditional transition. If a local joint law has TV error B, conditioning on a uniform input of ideal mass 2^(-|S_A|) can amplify error by as much as the Phase 4D ratio bound. In the pilot, the measured probabilities had a unique dominant output in every column and the complete decoded table was independently checked. Adaptive Schmidt truncation ran only on the small control. Its accumulation is a truncation estimate in double precision, with no machine-certified bound or proof for finite-shot readout.

## GPU and CPU comparisons

Measurements are single-process observations on the RTX 4060. Local circuits were compiled with the existing reversible rule emitter. A block that exceeds 16 wires is split into individual rule outputs while all blocks retain the same previous snapshot. Small monolithic comparators used the existing dependency-cone compiler and the ATLANTIS search circuit without suppression. CuStateVec metadata was required on every Aer result. The tensor and MPS comparisons reused the existing cuTensorNet marginal runner. Device-wide memory was sampled at 100 ms and includes unrelated allocations. These samples can miss short peaks. Wall time includes initialization in the first circuit; no timing uncertainty is inferred from single runs.

| GPU statevector fixture | Calls / max wires | Total CX | Local input labels | GPU table wall seconds | CPU exact trajectories seconds | End-to-end seconds | GPU baseline / peak MiB | CPU peak RSS MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Correlated control | 4 / 5 | 5 | 13 | 0.888 | 0.000095 | 1.159 | 1707 / 1804 | 449 |
| Rossini4 | 1 / 8 | 24 | 16 | 0.264 | 0.000093 | 0.477 | 1707 / 1804 | 453 |
| Giacomantonio5 | 1 / 10 | 54 | 32 | 0.301 | 0.000193 | 0.412 | 1707 / 1726 | 454 |
| Taoma yeast | 15 / 6 | 796 | 164 | 0.377 | 0.01954 | 0.623 | 1707 / 1830 | 482 |
| Control MCF7 | 16 / 11 | 14,277 | 1,297 | 1.712 | 0.000281 | 1.922 | 1707 / 1830 | 546 |
| Archived Case Study 3 | 201 / 14 | 144,527 | 22,574 | 12.790 | 0.004073 | 14.316 | 1707 / 1835 | 739 |

Direct CPU local ANF table construction took 0.00032 s on yeast and 0.01971 s on Case Study 3. Applying the CPU local tables over the four-tick horizon took 0.01748 s and 0.00561 s respectively. The GPU work reduced simulation circuit width, while classical decomposition and direct CPU trajectories both cost less time in these experiments. Guided rare-basin sampling targets discovery from selected initial states. This pilot used uniform exhaustive inputs or explicitly defined validation inputs, so it yields no empirical comparison of guided discovery efficiency.

The correlated control used a two-point input law with weights 0.9999 and 0.0001, a shared time-varying input and a feedback SCC. Both period-four cycles and their weighted basins matched exactly. The largest discrepancy in the full four-tick input-output law across all three small monolithic comparisons was 1.94e-16. Monolithic compiled widths were 10, 8 and 10 wires for the correlated, Rossini4 and Giacomantonio5 circuits. These timings include a warmed monolithic call after local GPU execution and cannot establish a cold-start comparison.

The yeast hybrid successor map matched for all 32,768 initial states and reproduced a fixed point and two period-two cycles. Their uniform basin counts were 21,626, 6,787 and 4,355. The four-tick terminal distribution and cross-module correlations follow from row-wise equality. These basin results come from exhaustive classical cycle analysis of successors derived from GPU local tables. No yeast monolithic full-joint reference was run. Phase 4D measured a projected horizon-one marginal for a different circuit and timing scope. MCF7 and Case Study 3 used 128 seeded starts through four ticks, supplemented by local full conditional-table comparisons with maximum absolute discrepancy 6.33e-16. The 201-gene result concerns a hybrid trajectory calculation with a largest simulated quantum circuit of 14 qubits. Global attractors and basin probabilities in these larger cases remain unmeasured.

On the correlated control, GPU tensor contraction, uncapped GPU MPS and adaptive compression all reproduced the same basins. The initial tensor attempts exposed a constant-module edge case. The contraction wrapper requires an applied operand and the MPS wrapper requires at least two modes. The runner adds an idle wire with two cancelling X gates and checks the padded joint law before projecting it out. The first routed adaptive attempt failed the joint-law check because output wires were permuted. Applying the transpiler's final logical-to-physical mapping resolved it. These engines were exercised on the small control only. Shared synthesis and adaptive compiler selection remain available for future multi-output blocks. The one-tick prototype shares the existing gate emitter and directly budgets width rather than changing production compiler selection.

## Reproduction and next experiment

From ATLANTIS_Python in WSL Ubuntu, run:

```sh
CUDA_VISIBLE_DEVICES=0 PYTHONPATH=. OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 \
  timeout 100 ~/.venvs/atlantis-gpu-phase2a/bin/python tools/benchmark_modular.py case3 statevector
```

Use mode structure for any fixture. Modes contraction, mps_uncapped and adaptive use the atlantis-tensornet environment and were validated with the correlated fixture. NetworkX 3.7 was added to both isolated environments, matching the project dependency. All 231 Windows regression tests passed with the existing Graphviz binary on PATH.

The next research direction is to test multi-output groups inside the large SCC with separator-aware partitioning and shared synthesis. Compare the total number of distinct local input labels and compiled gates against per-rule execution before running GPU experiments. A temporal interface experiment should start with a small known cycle and enforce boundary-trace consistency before comparing basin probabilities. Phase 5 awaits authorization.
