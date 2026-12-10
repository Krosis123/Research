# Source-code reading roadmap

Read downward through the stages. For each simulator, trace a concrete prepared basis label and then trace the same rule on a superposition.

| Stage | File and entry point | What to inspect |
|---|---|---|
| Model contract | [model.py](../../atlantis/model.py) · `Network.step` | Previous-state semantics, clamps, authored truth rules and independent CPU replay. |
| Parsing | [bnet.py](../../atlantis/bnet.py) · `load_bnet`, `BnetRule.anf` | Explicit external inputs, expression indexing and bounded symbolic normal form. |
| General compilation | [expressions.py](../../atlantis/expressions.py) · `ExpressionRule` | Expression instructions, Boolean operations and symbolic representation. |
| Model provenance | [imc1010.py](../../atlantis/imc1010.py) · `RegulatoryModel` | Workbook parsing, normalized rules and typed metabolic boundary atoms. |
| Application entry | [bnet_cli.py](../../atlantis/bnet_cli.py) · `main` | User semantics, timing and memory limits, terminal output reporting. |
| Quantum adapter | [adapter.py](../../atlantis/quantum/adapter.py) · `QuantumNetwork` | Local ANF conversion, bit order and clamp handling. |
| Gate primitives | [ross/circuits.py](../../atlantis/quantum/ross/circuits.py) · `append_rule`, `phase_basis_state`, `counting_circuit` | Reversible XOR, controlled phase and counting measurement. |
| Rule lowering | [reversible_bnet.py](../../atlantis/quantum/reversible_bnet.py) · `select`, `factored`, `decision` | Gate-control programs, common subexpressions, BDD and scratch tradeoffs. |
| Local grouping | [ross/grouped.py](../../atlantis/quantum/ross/grouped.py) · `grouped_plan`, `grouped_circuit` | Shared input supports, controlled gates and joint terminal measurements. |
| Table comparison | [ross/modular.py](../../atlantis/quantum/ross/modular.py) · `decode_joint`, `step` | Conditional table decoding and classical composition in an explicit mode. |
| Direct GPU path | [bnet_engine.py](../../atlantis/quantum/bnet_engine.py) · `_plan`, `_prepare_hybrid`, `_timed_statevectors`, `run_bnet` | Batches, GPU/cuStateVec metadata checks, evaluation provenance and strict rejection. |
| Replays | [resume_direct_gpu.py](../../tools/resume_direct_gpu.py) · `advance`, `audit_history`, `certify_cycle` | Checkpointed trajectories, fresh GPU updates and independent period comparison. |
| Reference compilers | [ross/reversible.py](../../atlantis/quantum/ross/reversible.py) · `direct_evolution`, `pebbled_evolution` | Historical bounded truth-derived terminal synthesis and its reversible alternative. |
| Factoring | [ross/dependency.py](../../atlantis/quantum/ross/dependency.py) · `analyze_cones` · [ross/factored.py](../../atlantis/quantum/ross/factored.py) · `factored_evolution` | Cone limits and cancellation, pairs shared across terminal expressions. |
| Ancilla scheduling | [ross/lifetime.py](../../atlantis/quantum/ross/lifetime.py) · `schedule_evolution` | Horizon-two liveness, clean allocation and recycling. |
| Compiled trajectories | [coherent_evolution.py](../../atlantis/quantum/coherent_evolution.py) · `shared_writer`, `compile_evolution` | Time-linked dependencies, clean terminal XOR and exact support trimming. |
| Reversible checkpoint | [ross/general_period.py](../../atlantis/quantum/ross/general_period.py) · `update_plan`, `trajectory_writer` | Per-rule writer bank, full history and recursive bridging. |
| Feedback and phase | [feedback.py](../../atlantis/feedback.py) · `Reconstruction`, `feedback_vertices` · [ross/feedback_oracle.py](../../atlantis/quantum/ross/feedback_oracle.py) · `feedback_phase` | Conditioned dependency graph, periodic feedback labels and reversible consistency tests. |
| Exact period reduction | [ross/reduced_trace.py](../../atlantis/quantum/ross/reduced_trace.py) · `reduce_trace`, `reduced_phase` | Affine/substitution reduction, residual resources and bounded synthesis. |
| Rare-basin predicates | [ross/terminal_oracle.py](../../atlantis/quantum/ross/terminal_oracle.py) · `symbolic_terminal`, `checkpoint_terminal` | Terminal exclusion and periodic-return witnesses. |
| Unknown-count searches | [ross/unknown_search.py](../../atlantis/quantum/ross/unknown_search.py) · `search` · [adaptive_search.py](../../atlantis/quantum/adaptive_search.py) · `adaptive_search`, `fixed_point_circuit` | Older periodic discovery policy, new terminal-predicate BBHT and π/3 schedules. |
| Legacy counting and reference | [ross/adaptive.py](../../atlantis/quantum/ross/adaptive.py) · `discover` · [ross/reference.py](../../atlantis/quantum/ross/reference.py) · `qpe_estimate` | Exact classical count, analytic ideal mode, executed QPE and stopping criteria. |
| Product oracle and search | [product_oracle.py](../../atlantis/quantum/product_oracle.py) · `ProductOracle` · [product_gpu.py](../../atlantis/quantum/product_gpu.py) · `ProductSearch`, `product_search` | Symbolic phase gates, device-resident amplitudes and reusable diffusion contraction. |
| Intervention circuits | [intervention.py](../../atlantis/quantum/intervention.py) · `pulse_predicate`, `compile_intervention` | Conditioned source rules, terminal phenotype flags and phase kickback. |
| Dense and tensor backends | [engine.py](../../atlantis/quantum/engine.py) · `preflight`, `run` · [tensornet.py](../../atlantis/quantum/tensornet.py) · `tensornet_counts` | Explicit engine dispatch, shot bit order and exact/approximate MPS parameters. |
| Exact selection | [backend_policy.py](../../atlantis/quantum/backend_policy.py) · `select_exact_backend` | Readout contracts and conservative memory guards. |
| Sparse executor | [sparse_statevector.py](../../atlantis/quantum/sparse_statevector.py) · `sparse_program`, `run_sparse` | Gate validation, packed basis words, phase shifts, CUDA synchronization and terminal sampling. |
| QAE experiment | [benchmark_scalable_intervention.py](../../tools/benchmark_scalable_intervention.py) · `amplitude_estimation` | GPU flag samples, likelihood grid, confidence coverage and cost accounting. |
| Statistical audit | [coverage.py](../../atlantis/coverage.py) · `verify_proposals`, `audit`, `repeated_audit` · [basin_trajectories.py](../../atlantis/basin_trajectories.py) · `canonical` | Candidate replay, confidence semantics and stable cycle identity. |
| Hardware boundary | [hardware.py](../../atlantis/quantum/hardware.py) · `run_hardware` · [ibm.py](../../atlantis/quantum/ibm.py) · `IBMAccount` | Separate confirmed provider execution and configuration. |
| Reproduction | [benchmark_final_quantum.py](../../tools/benchmark_final_quantum.py) · `exact_support`, `selected_observables`, `contraction_profile`, `search_experiment` | Exact simulation, independent verification and saved experiment records. |

Start the tests with [test_coherent_evolution.py](../../tests/test_coherent_evolution.py) for phase, cleanup and destination XOR. Read [test_final_quantum.py](../../tests/test_final_quantum.py) for open controls, wire-word boundaries, fixed-point parity and budgets. [test_bnet_engine.py](../../tests/test_bnet_engine.py) covers strict direct mode selection, grouping and rejected fallback. Then use the smallest GPU replay before running wider workloads. [Reproduction commands](REPRODUCTION.md)
