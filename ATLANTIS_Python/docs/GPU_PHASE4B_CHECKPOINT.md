# Phase 4B reversible compiler checkpoint

**30 November 2026 · Base `5cdb9dd`**

## Register and gate audit

For `n` genes and horizon `T ≥ 1`, the existing reversible evolution has `n(T+1)` wires. The first `n` hold the input, the last `n` hold the terminal state, and `n(T−1)` hold intermediate history. Search marks the terminal wires and diffuses the input wires. It measures the terminal wires into `n` classical bits. Counting uses the same quantum registers plus `p` precision wires, which also serve as controls and are measured into `p` classical bits. The widths are independent of Boolean fan-in at the logical circuit level. There are no dedicated oracle flag, per-rule temporary, or measurement qubits in these builders. History is working storage even when Qiskit reports zero `AncillaQubit` objects. A different transpiler or hardware target may introduce routing or synthesis overhead.

If `G` is the decomposed cost of one reversible update, forward evolution costs `TG`. `G` depends on ANF term count, degree and multi-control decomposition. For `J` suppression iterations, evolution is invoked `2J+1` times, alongside `J` diffusers and `J` sets of exclusion markers. QPE applies `2^p−1` controlled Grover iterations, each containing forward and inverse evolution, controlled terminal markers and a controlled diffuser. Its final inverse QFT adds `O(p²)` logical gates. The dense double-precision state alone costs `16·2^q` bytes for either width `q`.

## Implemented alternatives and correctness

- **Direct ANF synthesis** compiles the composed terminal function `F^T` into a clean XOR oracle `(x,y) → (x,y ⊕ F^T(x))` using `2n` wires, or `2n+p` with QPE. Enumerating `2^n` input states and applying the Boolean Möbius transform is classical compiler work. Circuit execution is quantum. Both preprocessing and synthesized term count can grow exponentially. The experimental implementation caps input width at eight genes and horizon at 16.
- **Recursive reversible pebbling** computes a midpoint, bridges from the midpoint into the output, then uncomputes the midpoint. It reuses scratch across child calls and uses `n(2+ceil(log₂ T))` wires, plus `p` for QPE. The update-call recurrence is `L(1)=1` and `L(T)=2L(floor(T/2))+L(ceil(T/2))`. For powers of two it is `3^log₂ T`. This is a bounded application of an established reversible space-time trade-off. [Bennett, 1989](https://doi.org/10.1137/0218053)
- **Compute-mark-uncompute** is retained in suppression and QPE. Both builders can use the experimental terminal oracles and still use the production history pipeline by default. Computing the midpoint into a fresh register and reversing its computation avoids overwriting information when `F` is many-to-one. For the same reason, a two-register rolling overwrite with no clean-up proof was ruled out analytically.

Tests used complex coherent superpositions over all inputs and dirty output targets on a noninvertible control. They checked output XOR, preservation of complex amplitudes, zeroed scratch, and inversion. Suppression matched the production terminal marginal. QPE matched the production complex amplitudes on the input and precision registers and had zero amplitude outside that clean-workspace subspace. The targeted regression run passed 24 tests, and the 10 compiler cases passed after adding the stronger QPE amplitude assertion.

A two-gene, horizon-4 GPU smoke check covered all three compilers for suppression and two-bit QPE. Suppression widths were 10, 4 and 8. QPE widths were 12, 6 and 10. Each 4,096-shot histogram had support `01` and `11`, with maximum deviation from probability `0.5` of `0.0120`. An initial same-seed histogram equality check failed for QPE despite passing exact complex-state parity. The rerun compared each histogram to the exact probabilities using independent seeds and a `0.028` absolute tolerance. The full regression suite passed 199 tests with 16 existing Qt/Matplotlib deprecation warnings.

The compiler reuses the existing ANF cube simplification and exact controlled-X synthesis. Direct composition removes irrelevant terms from the terminal expressions. Physical fixed-gene removal would require an input and measurement contract for retained and omitted genes. Shared subexpression materialization, selective dependency-aware allocation beyond recursive midpoint reuse, and SCC-local scheduling were evaluated as design options only. A useful next experiment is to synthesize composed functions on bounded dependency cones with a truth-table and gate-cost limit, then use pebbling when support grows. SCC cuts require proof that cross-component inputs are available coherently at the right time. Shared terms should be materialized only when saved gates justify their ancillas and uncomputation. No novelty claim is made.

## Measured trade-offs

The synthetic control, four-gene Rossini4 and five-gene Giacomantonio fixture were each tested at horizons 1, 3, 4 and 5 with all three compilers. The timed benchmark measured unsuppressed search. The raw logs give synthesis and transpilation time separately, compiled depth and one-/two-qubit gate counts, logical Toffoli-family and higher-control counts, exact marginals and GPU timings. Peak statevector VRAM is sampled device-wide, including background usage. Small calls can finish between samples. Tensor memory is allocator-pool reservation, which has a different meaning from device-wide peak. The tensor experiment limited its workspace and pool to 1 GiB under the 4 GiB session ceiling.

| Fixture at horizon 5 | Compiler | Width | CX | Depth | GPU statevector | GPU contraction | Tensor pool |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rossini4 | Baseline | 24 | 60 | 83 | 260 ms | 121 ms | 32.2 MiB |
| Rossini4 | Direct | 8 | 100 | 217 | 27 ms | 177 ms | 32.2 MiB |
| Rossini4 | Pebbled | 20 | 264 | 307 | 40 ms | 1.33 s | 66.4 MiB |
| Giacomantonio5 | Baseline | 30 | 180 | 290 | Budget skip | 424 ms | 40.3 MiB |
| Giacomantonio5 | Direct | 10 | 62 | 132 | 24 ms | 115 ms | 32.1 MiB |
| Giacomantonio5 | Pebbled | 25 | 624 | 1,181 | 1.13 s | 821 ms | 88.9 MiB |

Exact contraction and uncapped MPS errors were at most `1.70e-14` over all terminal outcomes and `1.20e-14` on probabilities at or below `1/16`. Mapping those outcomes to their exact cycles reproduced all five Rossini4 basin sizes `11, 2, 1, 1, 1` out of 16 and Giacomantonio5's basin sizes `28, 4` out of 32. Observed basin probability errors were at most `1.70e-14` and `5.36e-15` respectively. Aer confirmed GPU and cuStateVec in the completed statevector rows. It simulated eight active wires for Giacomantonio5's 10-wire direct horizon-5 circuit. The 25-wire pebbling run used all 25, with a sampled device-wide peak of 1,838 MiB from a 1,292 MiB baseline.

The first tensor run was stopped while uncapped MPS was working on the 20-wire Rossini4 horizon-5 pebbling case. The remaining cases were resumed with uncapped MPS restricted to 16 wires. Previously completed rows, including some single-run MPS observations at 20 wires, were retained. At Rossini4 horizon 4, the baseline, direct and pebbled paths reported final max MPS bonds of 64, 16 and 256. These are allocated final extents. A narrower pebbled circuit can cost more to contract and can use more workspace. Timings are exploratory single runs.

For these horizon-5 measurements, direct synthesis is the best measured width/gate/time choice on Giacomantonio5. On Rossini4, baseline and direct both remain on the trade-off frontier because the baseline has fewer gates and lower contraction time. Pebbling expands the set of feasible statevector cases when the baseline exceeds the budget, but had higher gate and contraction costs here. The 30-wire Giacomantonio5 baseline still ran on exact GPU contraction. The width reduction therefore enabled this **five-gene** case on the full statevector backend. Evidence for larger biological GRNs remains open. The 15-gene fixture lies outside the direct compiler bounds and begins with at least 30 wires in the current two-register contract, which already exceeds the dense statevector allowance.

## Reproduction and stop point

Run the standalone benchmark from `ATLANTIS_Python` in WSL2 with `PYTHONPATH=.` and `CUDA_VISIBLE_DEVICES=0`. Use the tensor venv with `timeout 140s ... tools/benchmark_reversible.py tensor NEW_OUTPUT.jsonl`, and the Aer GPU venv with `timeout 120s ... tools/benchmark_reversible.py statevector NEW_OUTPUT.jsonl`. The runner accepts `--resume` for existing rows after an interruption. The production compiler and ordering remain the defaults. Phase 4C is pending. The previous oversized-history blocker still applies to the designated remote branch.

[Tensor and MPS results](GPU_REVERSIBLE_TENSOR.jsonl) · [GPU statevector results](GPU_REVERSIBLE_STATEVECTOR.jsonl) · [Benchmark runner](../tools/benchmark_reversible.py)
