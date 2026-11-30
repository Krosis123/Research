# Phase 4C.3 register lifetime and uncomputation

**30 November 2026 · Base `41ee735`**

## Scheduler and lifetime model

The experiment keeps the exact two-transition terminal interface `(x,y) → (x,y XOR F²(x))`. Each first-layer function is a DAG node that reads the immutable input. Edges connect those nodes to the terminal outputs that consume them. Identical functions share a node, constants are folded, and identity functions alias input wires. The audit logs the normalized functions, each output's scratch dependencies, output order, and every compute and inverse event.

Gene-order and greedy schedules allocate the smallest available physical slot. The greedy traversal prefers outputs requiring fewer new functions. A function is uncomputed after its last remaining use. Under an explicit cap the scheduler may evict a function that is outside the current output support, choosing the lowest remaining use count, then recompute it later. Both operations use exact reversible XOR. A live node cannot be cleaned while required by the current output, and the input must remain available to undo its computation. Functions reading other scratch would require another dependency rule. There are no reset or discard operations.

The hybrid candidate emits proven affine terminal outputs directly and uses shared layers for the remaining outputs. The yeast hybrid identified no eligible affine outputs. These strategies implement bounded horizon-two storage and recomputation. The existing recursive pebble builder remains the longer-horizon comparator. Extending the lifetime scheduler beyond two steps requires tracking live upstream scratch used to invert a downstream computation.

The backend-specific Pareto selector accepts measured profiles for the same workload. It compares width, peak live scratch, CX, depth, compilation cost and observed time. Tensor and MPS profiles include allocator reservations, and MPS also includes bond extent. Statevector admission includes a 3× dense double-precision allowance. Missing measurements prevent ranking for that backend. The scheduler distinguishes width `2n + allocated slots` from live scratch and from allocator reservations or device-wide memory. Event intervals are indexed by scheduler actions, not compiled gate ticks. Production defaults remain in place.

## Compile audit

| Yeast horizon 2 | Logical wires | Workspace | CX | Depth |
| --- | ---: | ---: | ---: | ---: |
| Existing full history | 45 | 15 retained history | 1,408 | 2,313 |
| Existing local terminal ANF | 30 | 0 | 10,859 | 24,187 |
| Existing factored ANF | 38 | 8 clean scratch | 7,034 | 13,777 |
| Existing recursive pebbling | 45 | 15 clean scratch | 2,172 | 3,202 |
| Existing shared layer | 44 | 14 clean scratch | 2,170 | 3,607 |
| Gene-order last use | 38 | 8 clean scratch | 2,128 | 3,591 |
| Greedy last use | 37 | 7 clean scratch | 2,136 | 3,521 |
| Greedy, capacity five | 35 | 5 clean scratch | 2,920 | 5,022 |

The two uncapped schedules computed each of the 14 functions once. The cap-five schedule computed 17 functions including three recomputations. Longest scratch lifetimes were 38, 33 and 39 scheduler events for gene order, greedy and cap five respectively. Earlier cleanup can lower the simultaneous footprint even when one retained function has a long lifetime. Greedy and capped variants trade depth, gates and width. Their measured transpilation times were about 53 and 35 ms in the compile audit. The inherited comparator rows came from Phase 4C.2.

The scheduled Rossini4 and Giacomantonio5 circuits used 11/72 and 14/168 logical wires/CX respectively. An eight-gene sparse permutation needed no scratch. The dense parity control collapsed to constants at step two because its identical parity outputs cancel in even parity. The separate eight-gene nonlinear dense control used eight scratch wires, 24 total wires and 795 CX. The scheduler was deliberately scoped to horizon two. It reuses earlier horizon-one and horizon-three evidence. No suitable 20–30-gene fixture was identified in the existing quantum benchmark set.

Independent `Network.step` enumeration checked every input and clean workspace for each compile audit, including all 32,768 inputs for the yeast schedules. Tests checked complex amplitudes on dirty outputs, inverse behavior, slot separation, suppression and controlled QPE. All **225 tests passed**, with 16 existing Qt/Matplotlib deprecation warnings.

## GPU results

Three exact marginal runs per small fixture validated Rossini4 and Giacomantonio5. Contraction maximum errors were `1.11e-16` and `5.55e-17`, and uncapped MPS errors were `3.55e-15` and `9.99e-15`. Median contraction times were 110 and 363 ms. Median MPS times were 770 ms and 7.12 s, with maximum final extents 32 and 128. The MPS times differed substantially from contraction even on these small fixtures. The log includes allocator reservations and sampled device-wide peaks. Device samples include unrelated GPU activity and can miss short peaks. Allocator reservations are not an allocation peak or a workspace-only measurement.

For yeast, both the 37-wire and 35-wire compiled `u,cx` circuits reached the 65-second deadline before the first exact four-output marginal completed. The scheduled seed-31 full-register sampling also reached its 65-second deadline. Seed 73 was stopped after launch because it uses the same contraction structure. This is a failure to produce a validated result within the budget. It does not establish an out-of-memory failure. In a separate oracle compile audit, peak CX cut counts were 1,052 (greedy), 1,420 (cap five) and 1,028 (shared layer). The greedy and shared cut counts are close despite very different measured runtime feasibility. A single wire-cut proxy does not explain the contraction cost.

The 37-wire native-gate version completed one four-output contraction in 40.34 seconds with maximum absolute error `9.44e-16`. The trace reported 872,423,936 bytes of device scratch, with 875,492,864 bytes reserved by CuPy. The device-wide sampled peak was 2,850 MiB from a 1,820 MiB baseline. A second repetition did not finish before the run's 55-second deadline. This successful marginal used considerably more memory and time than the prior 44-wire shared-layer benchmark. It does not validate the complete terminal joint distribution.

Three cuStateVec runs of the 11-wire Rossini4 schedule used seeds 31–33 and 4,096 shots per seed. Maximum absolute sampled probability error was 0.01050. The yeast schedules still exceed the dense statevector budget. Uncapped yeast MPS and longer-horizon GPU profiling remain unmeasured.

## End-to-end discovery

The scheduled version entered the actual ATLANTIS discovery loop with an empty set of known attractors. Its first search did not complete by the 110-second process deadline. Counting mode was exact classical terminal enumeration, and the engine was configured to apply genuine quantum suppression after discoveries. QPE was tested separately on small models. Classical truth was computed independently and was not supplied to the loop.

The full-history comparator also timed out on its first search at 110 seconds. The existing 44-wire shared-layer compiler completed the first search in 50.21 seconds, returning 128 shots over 94 terminal labels and reserving 540,292,608 bytes. Independent replay of the completed counts identified the fixed point once and one period-two cycle three times. The other 124 shots were transient under the pipeline's on-cycle criterion. Replaying the same seeded candidate selection recovered the period-two cycle `100000011000000 → 100001100111111`. The live pipeline entered round two and submitted a suppression circuit using the forward and inverse shared oracle. That call had no completed result at the 95-second process deadline. First-round basin estimates from replaying all sampled labels were 84, 29 and 15 out of 128 (maximum absolute error 0.01944). These estimates include transients. There was no complete discovery or validated suppression result for yeast.

Independent ground truth has one fixed point and two period-two cycles. Basin sizes are 21,626, 6,787 and 4,355 out of 32,768. The maximum transient is 13. At horizon two only **1,804 of 32,768** starts have reached any attractor state. The existing horizon-coverage audit cannot certify completeness at this horizon, even if all three identities are found. A basin estimate from classically replaying sampled transients has a different meaning from the fraction on a cycle at horizon two.

## Reproduction and stop

From `ATLANTIS_Python` in WSL2, use the existing tensor venv with `PYTHONPATH=.` and `CUDA_VISIBLE_DEVICES=0`. Run `tools/benchmark_lifetime.py budding-yeast-taoma15 audit` for independent exhaustive verification. Use `marginal`, `marginal --capacity 5`, or `marginal --native` for the measured Yeast contraction cases, under their 65-/55-second timeouts. Use `discovery`, `discovery --baseline-history`, or `discovery --shared-discovery` for the bounded pipeline attempts. The statevector smoke test uses the Aer GPU venv and `tools/benchmark_lifetime.py rossini4 statevector`.

The next direction is to group cleanup by tensor locality and benchmark against the existing layer-wise uncompute, using actual workspace traces and wall time alongside width. End-to-end certification also needs a horizon that reaches the attractors, or a separately justified completeness criterion. Phase 4D remains pending.

The original Phase 4C.3 results were recorded at `80fde39`. The published branch `gpu-quantum-research` restored the implementation at `61bd7a7` and passed 75 targeted tests in the publish worktree. The benchmark runner and result files were transferred from the original worktree with matching SHA-256 hashes. All 76 result rows parsed successfully. The earlier archive blocker does not apply to this publish branch.

[Compile and dependency audit](GPU_LIFETIME_AUDIT.jsonl) · [Tensor and device-memory runs](GPU_LIFETIME_TENSOR.jsonl) · [Statevector runs](GPU_LIFETIME_STATEVECTOR.jsonl) · [Discovery logs](GPU_LIFETIME_DISCOVERY.jsonl)
