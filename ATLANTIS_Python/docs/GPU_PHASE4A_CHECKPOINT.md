# Phase 4A wire-ordering pilot

**30 November 2026 · Base `13f985c`**

Compared nine wire orderings on Rossini4 and a synthetic four-gene control with two strongly connected components. Each circuit performs three reversible updates and has 16 wires, including 12 history wires. The experiment uses the existing search circuit with no suppression rounds. It transpiles once, then permutes the wires while preserving the operation sequence and classical measurement destinations. Applying the inverse permutation reproduced the original circuit in every case. CPU statevector marginals agreed with independent enumeration of all 16 starting states.

The baseline uses the compiler's time blocks with genes indexed in reverse within each block. The time-major variant puts genes in forward order within each block. Gene-major groups each gene's history. The interaction variant greedily groups adjacent genes, the SCC variant orders components along the directed condensation graph, and RCM uses the symmetrized regulatory graph. These three graph methods group histories by gene. Random controls independently permute all wires using seeds 17, 41 and 73. One SCC and interaction ordering coincided for Rossini4 and is retained as a labeled duplicate.

## Findings

- The 54 GPU rows compared exact cuTensorNet contraction, uncapped GPU MPS and GPU MPS with bond cap 4. Maximum exact marginal errors were `1.33e-15` for contraction and `1.19e-14` for uncapped MPS. Per-outcome probabilities are saved, including rare outcomes.
- Time-major reduced the modular control's largest reported final MPS bond from 64 to 32 and final tensor storage from 338,560 to 207,488 bytes, a 39% reduction. Rossini4's corresponding metrics stayed at 64 and 338,560 bytes. Final allocated extents are backend diagnostics and can exceed the numerical Schmidt rank.
- Rossini4 RCM reduced total compiled CX wire span from 153 to 114 while increasing the largest reported final bond from 64 to 256. Every random control on both fixtures reached final extent 256. Wire span alone was a poor proxy for this MPS implementation.
- Contraction pool reservations ranged from 33,620,480 to 33,927,680 bytes across both fixtures. These runs establish no meaningful contraction-memory improvement. Pool reservations can include reuse and allocator overhead. Contraction FLOP counts and total device-memory peaks were unavailable.
- Cap 4 distorted rare probabilities. For the modular control, RCM reduced the largest absolute error over the true `1/16` outcomes from approximately `0.0625` to `0.0162`, while increasing the uncapped final bond. The largest probability error across all cap-4 rows was `0.248`. An ordering can help compression accuracy without improving the uncapped footprint.

The runner records single sequential wall-time observations, which include library work and final tensor retrieval for MPS. They are exploratory and can be affected by warm-up. The evidence supports testing wire layouts against both bond metrics and exact rare-probability error. It does not establish a generally superior ordering or justify changing the production default. Results are limited to these two small fixtures and the unsuppressed search circuit.

## Reproduce

Run from `ATLANTIS_Python` in WSL2 using the existing tensor environment. The runner applies a 1 GiB pool and contraction workspace budget and requires a fresh output path.

```bash
env PYTHONPATH=. CUDA_VISIBLE_DEVICES=0 timeout 150s \
  "$HOME/.venvs/atlantis-tensornet/bin/python" tools/benchmark_grn_ordering.py \
  "$HOME/.cache/grn-ordering-reproduction.jsonl"
```

[Runner](../tools/benchmark_grn_ordering.py) · [54 result rows](GPU_GRN_ORDERING_RESULTS.jsonl)

The prior oversized-history push blocker still applies to `origin/gpu-quantum-research`.
