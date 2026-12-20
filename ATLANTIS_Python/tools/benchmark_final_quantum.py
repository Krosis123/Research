"""Final bounded exact GPU optimization and search experiments."""
import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
from threading import Event, Thread
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit, transpile

from atlantis.quantum.adaptive_search import adaptive_search, fixed_point_circuit
from atlantis.quantum.backend_policy import MIB, select_exact_backend
from atlantis.quantum.bnet_engine import _device, _local_gpu_backend, _timed_statevectors
from atlantis.quantum.coherent_evolution import METHODS, compile_evolution
from atlantis.quantum.sparse_statevector import run_sparse, sparse_program
from tools.benchmark_coherent_evolution import ROOT, bits, fixture, original_evolution, preparation
from tools.benchmark_coherent_intervention import monitor_gpu
from tools.resume_direct_gpu import atomic_save


TOL = 1e-9


def exact_support(args, network, evolution, budget):
    writer = evolution.circuit
    touched = {writer.find_bit(q).index for step in writer.data for q in step.qubits}
    active = [i for i, wire in enumerate(evolution.inputs) if not args.factor_idle or wire in touched]
    idle = [i for i in range(len(evolution.inputs)) if i not in active]
    rails = [evolution.inputs[i] for i in active]
    phase_rails = [evolution.inputs[i] for i in active if not i % 2]
    circuit = writer.copy_empty_like()
    if rails:
        circuit.h(rails)
    if phase_rails:
        circuit.s(phase_rails)
    circuit.compose(writer, inplace=True)
    decision = select_exact_backend(circuit, "exact_support", budget)
    started = perf_counter()
    program = sparse_program(circuit)
    compile_seconds = perf_counter()-started
    indices, amplitudes, metadata = run_sparse(program, budget, shots=256)

    # All following logic is independent validation of the terminal CUDA result.
    started = perf_counter()
    labels = np.arange(program.support, dtype=np.int64)
    reference = replace(evolution, input_genes=tuple(evolution.input_genes[i] for i in active))
    expected_outputs = original_evolution(network, labels, reference)
    initial = bits(labels, len(active))
    expected_indices = np.zeros_like(indices)
    for col, wire in zip(initial.T, rails, strict=True):
        expected_indices[:, wire//64] |= col.astype(np.uint64) << (wire%64)
    for col, wire in zip(expected_outputs.T, evolution.outputs, strict=True):
        expected_indices[:, wire//64] |= col.astype(np.uint64) << (wire%64)
    expected_amplitudes = (1j**initial[:, [j for j,i in enumerate(active) if not i%2]].sum(axis=1)
                           / np.sqrt(len(labels)))
    overlap = np.vdot(expected_amplitudes, amplitudes)
    phase = np.exp(1j*np.angle(overlap))
    amplitude_error = float(np.max(abs(amplitudes-phase*expected_amplitudes)))
    if not np.array_equal(indices, expected_indices) or amplitude_error > TOL or abs(metadata["norm"]-1) > TOL:
        raise RuntimeError("CUDA sparse amplitudes, basis indices or norm differ from the reference")
    probabilities = abs(amplitudes)**2
    outputs = expected_outputs @ (1 << np.arange(len(evolution.outputs), dtype=np.int64))
    _, inverse = np.unique(outputs, return_inverse=True)
    masses = np.bincount(inverse, weights=probabilities)
    weights = masses[masses > 0]
    phase_verification = None
    if args.factor_idle:
        # Carry a phenotype phase through the same writer and its inverse.
        # The readout identity is selected using terminal verification data.
        position = int(np.argmin(abs(expected_outputs.mean(axis=0)-.5)))
        phase_circuit = circuit.copy()
        phase_circuit.z(evolution.outputs[position])
        phase_circuit.compose(writer.inverse(), inplace=True)
        phase_indices, phase_values, phase_meta = run_sparse(sparse_program(phase_circuit), budget, repeats=1)
        input_only = np.zeros_like(indices)
        for col, wire in zip(initial.T, rails, strict=True):
            input_only[:, wire//64] |= col.astype(np.uint64) << (wire%64)
        expected_phase = expected_amplitudes*(1-2*expected_outputs[:, position].astype(int))
        phase_error = float(np.max(abs(phase_values-expected_phase)))
        if phase_error > TOL or not np.array_equal(phase_indices, input_only):
            raise RuntimeError("The full-support phenotype phase or inverse returned an incorrect state")
        phase_verification = dict(readout_column=position, support=len(labels), amplitude_error=phase_error,
                                  norm=phase_meta["norm"], off_input_support_weight=0.)
    return dict(decision=asdict(decision), metadata=metadata, compiler_seconds=compile_seconds,
                verifier_seconds=perf_counter()-started, initial_active=len(active),
                exact_spectators=[{"wire": evolution.inputs[i], "phase": "i" if i%2 == 0 else "1"} for i in idle],
                complete_support_checked=len(labels), valid_basis_indices=len(labels), scratch_leakage=0.,
                amplitude_error=amplitude_error, overlap=[float(overlap.real), float(overlap.imag)],
                fidelity=float(abs(overlap)**2), output_one_marginals=(probabilities @ expected_outputs).tolist(),
                input_output_schmidt_rank=len(weights), input_output_entropy_bits=float(-sum(weights*np.log2(weights))),
                phase_verification=phase_verification,
                sampled_distinct_indices=len(set(metadata["terminal_sample_indices"])))


def selected_observables(network, evolution, budget):
    import cupy as cp
    from cuquantum.tensornet import CircuitToEinsum, Network, NetworkOptions

    writer = evolution.circuit
    used = {writer.find_bit(q).index for step in writer.data for q in step.qubits}
    detached = [q for q in evolution.inputs[::2] if q not in used]
    if not detached:
        raise ValueError("The chosen wide case needs a phase-prepared spectator")
    circuit = preparation(evolution).compose(writer)
    physical = transpile(circuit, basis_gates=["u", "cx"], optimization_level=1, seed_transpiler=19)
    decision = select_exact_backend(physical, "observables", budget)
    width = physical.num_qubits
    scratch = sorted(set(range(width))-set(evolution.inputs)-set(evolution.outputs))
    # Probe a readout with a nontrivial marginal, a spectator Y, and two scratch wires.
    check_labels = np.arange(256, dtype=np.int64)*16843009
    reference = original_evolution(network, check_labels, evolution)
    output = int(np.argmin(abs(reference.mean(axis=0)-.5)))
    axes = [(evolution.outputs[output], "Z"), (detached[0], "Y"), (scratch[0], "Z"), (scratch[-1], "Z")]
    pool = cp.cuda.MemoryPool()
    pool.set_limit(size=budget*MIB)
    selected = {}
    with cp.cuda.Device(0), cp.cuda.using_allocator(pool.malloc):
        options = NetworkOptions(device_id=0, memory_limit=budget*MIB)
        converter = CircuitToEinsum(physical, dtype="complex128", backend=cp)
        for wire, axis in axes:
            started = perf_counter()
            expression, operands = converter.expectation({physical.qubits[wire]: axis}, lightcone=True)
            with Network(expression, *operands, options=options) as contraction:
                _, plan = contraction.contract_path(optimize={"samples": 4})
                record = dict(operands=len(operands), planning_seconds=perf_counter()-started,
                              flops=float(plan.opt_cost), slices=int(plan.num_slices))
                selected[f"{axis}{wire}"] = record
                if plan.opt_cost > 3e12:
                    record["status"] = "rejected by FLOP guard"
                    continue
                started = perf_counter()
                value = contraction.contract()
                cp.cuda.get_current_stream().synchronize()
                record.update(status="passed", value=float(complex(value).real), seconds=perf_counter()-started)
    if any(abs(selected[f"{axis}{wire}"].get("value", 1.)-1) > TOL for wire, axis in axes[1:]):
        raise RuntimeError("Phase-sensitive spectator or scratch Pauli check failed")
    if selected[f"Y{detached[0]}"]["status"] != "passed":
        raise ValueError("The spectator phase observable exceeded the contraction guard")
    output_z = selected[f"Z{evolution.outputs[output]}"].get("value")
    return dict(device="GPU", decision=asdict(decision), observables=selected,
                terminal_output_marginal=(1-output_z)/2 if output_z is not None else None,
                marginal_output_column=output, pool_reserved_bytes=pool.total_bytes())


def contraction_profile(args, network, evolution, budget, row):
    import cupy as cp
    from cuquantum.tensornet import CircuitToEinsum, Network, NetworkOptions, QiskitParserOptions

    circuit = preparation(evolution).compose(evolution.circuit)
    if not args.native:
        circuit = transpile(circuit, basis_gates=["u", "cx"], optimization_level=1, seed_transpiler=19)
    decision = select_exact_backend(circuit, "selected_amplitudes", budget)
    reference = original_evolution(network, np.array([0]), evolution)[0]
    label = ["0"]*circuit.num_qubits
    for wire, value in zip(evolution.outputs, reference, strict=True):
        label[wire] = str(value)
    pool = cp.cuda.MemoryPool()
    pool.set_limit(size=budget*MIB)
    row.update(decision=asdict(decision), native=args.native, requested_min_slices=args.slices,
               contraction_gates=circuit.size())
    atomic_save(args.output, dict(row, status="building tensors"))
    with cp.cuda.Device(0), cp.cuda.using_allocator(pool.malloc):
        started = perf_counter()
        parser = QiskitParserOptions(check_diagonal=True)
        converter = CircuitToEinsum(circuit, dtype="complex128", backend=cp, options=parser)
        expression, operands = converter.amplitude("".join(label))
        cp.cuda.get_current_stream().synchronize()
        row.update(tensor_build_seconds=perf_counter()-started, operands=len(operands))
        atomic_save(args.output, dict(row, status="planning"))
        with Network(expression, *operands, options=NetworkOptions(device_id=0, memory_limit=budget*MIB)) as contraction:
            started = perf_counter()
            _, info = contraction.contract_path(optimize={"samples": args.path_samples,
                                                          "slicing": {"min_slices": args.slices}})
            row.update(planning_seconds=perf_counter()-started, flops=float(info.opt_cost), slices=int(info.num_slices),
                       largest_intermediate_elements=int(info.largest_intermediate),
                       largest_intermediate_bytes=16*int(info.largest_intermediate))
            if info.opt_cost > 3e12:
                raise ValueError("Selected contraction exceeds the 3e12 FLOP execution guard")
            atomic_save(args.output, dict(row, status="contracting"))
            started = perf_counter()
            answer = contraction.contract(release_workspace=False)
            cp.cuda.get_current_stream().synchronize()
            row.update(device="GPU", contraction_seconds=perf_counter()-started,
                       pool_reserved_bytes=pool.total_bytes(), amplitude_error=abs(complex(answer)-2**(-len(evolution.inputs)/2)))
    if row["amplitude_error"] > TOL:
        raise RuntimeError("Explicit cuTensorNet path produced an incorrect amplitude")


def search_experiment(network, args, budget):
    evolution = compile_evolution(network, 2, readouts=("SBF",))
    backend = _local_gpu_backend(budget)
    results = {}
    for method in ("bbht", "fixed-point"):
        circuits, trials = {}, []
        compile_seconds = gpu_seconds = verification_seconds = 0.
        gate_calls = {}
        shot_number = 0

        def measure(attempt):
            nonlocal compile_seconds, gpu_seconds, shot_number
            if attempt.depth not in circuits:
                started = perf_counter()
                if method == "bbht":
                    base = evolution.grover("SBF", 1, attempt.depth, kickback=True)
                else:
                    base = fixed_point_circuit(evolution, "SBF", 1, attempt.depth)
                circuit = QuantumCircuit(base.num_qubits, len(evolution.inputs))
                circuit.compose(base, inplace=True)
                circuit.measure(list(evolution.inputs), range(len(evolution.inputs)))
                circuits[attempt.depth] = transpile(circuit, backend=backend, optimization_level=0, num_processes=1)
                gate_calls[attempt.depth] = circuits[attempt.depth].size()-len(evolution.inputs)
                compile_seconds += perf_counter()-started
            stats = dict(circuits=0, budget=1, gpu_seconds=0.)
            backend.set_options(seed_simulator=900_000+128*trial+shot_number)
            shot_number += 1
            outcome = _timed_statevectors(backend, [circuits[attempt.depth]], lambda: 40., stats)
            gpu_seconds += stats["gpu_seconds"]
            return int(next(iter(outcome.get_counts())), 2)

        def verify(label):
            nonlocal verification_seconds
            start = perf_counter()
            result = original_evolution(network, np.array([label]), evolution)[0, 0]
            verification_seconds += perf_counter()-start
            return result

        started = perf_counter()
        for trial in range(args.trials):
            shot_number = 0
            trials.append(adaptive_search(method, len(evolution.inputs), measure, verify,
                np.random.default_rng(8000+trial), call_budget=60, attempt_budget=12))
        calls = sum(t["oracle_calls"] for t in trials)
        verifications = sum(t["verifications"] for t in trials)
        results[method] = dict(traces=trials, successes=sum(t["success"] for t in trials),
            oracle_calls=calls, coherent_writer_calls=calls*(1 if method == "bbht" else 2),
            verification_calls=verifications, verification_model_updates=2*verifications, estimation_calls=0,
            gpu_experiments=verifications, compiled_gates_by_depth=gate_calls, compilation_seconds=compile_seconds,
            gpu_job_seconds=gpu_seconds, verification_seconds=verification_seconds, wall_seconds=perf_counter()-started)
    reference = original_evolution(network, np.arange(1 << len(evolution.inputs)), evolution)
    fraction = float(reference.mean())
    marked = reference[:, 0].astype(bool)
    labels = np.arange(len(marked))
    indices = bits(labels, len(evolution.inputs)) @ (1 << np.asarray(evolution.inputs))
    curve = []
    for level in range(4):
        circuit = fixed_point_circuit(evolution, "SBF", 1, level)
        circuit.save_statevector()
        circuit = transpile(circuit, backend=backend, optimization_level=0, num_processes=1)
        stats = dict(circuits=0, budget=1, gpu_seconds=0.)
        measured = _timed_statevectors(backend, [circuit], lambda: 40., stats)
        state = np.asarray(measured.get_statevector())
        probability = float(np.sum(abs(state[indices[marked]])**2))
        theoretical = 1-(1-fraction)**(3**level)
        cleanup_error = abs(float(np.vdot(state, state).real)-float(np.sum(abs(state[indices])**2)))
        if abs(probability-theoretical) > TOL or cleanup_error > TOL:
            raise RuntimeError("GPU fixed-point success or scratch cleanup failed parity")
        curve.append(dict(level=level, coherent_oracle_calls=(3**level-1)//2,
                          measured=probability, reference=theoretical, cleanup_error=cleanup_error,
                          gpu_seconds=stats["gpu_seconds"]))
    return dict(search_wires=len(evolution.inputs), total_wires=evolution.circuit.num_qubits,
                marked_fraction_verifier_only=fraction, device="GPU", methods=results, verification_curve=curve,
                trials_per_method=args.trials, oracle_call_budget_per_trial=60, preparation_attempt_budget=12)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("sparse", "observables", "contraction", "adaptive"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--history", type=Path, default=ROOT/"docs/biological-gpu-scaling/results/ra1076-trajectory.json")
    parser.add_argument("--horizon", type=int, choices=(1, 2, 4, 8, 16), default=4)
    parser.add_argument("--method", choices=METHODS, default="shared")
    parser.add_argument("--factor-idle", action="store_true")
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--slices", type=int, choices=(1, 16), default=1)
    parser.add_argument("--path-samples", type=int, choices=(4, 16), default=4)
    parser.add_argument("--trials", type=int, choices=(16, 32, 64), default=32)
    args = parser.parse_args()
    if args.task == "adaptive" and args.model is not None:
        parser.error("Adaptive pilot uses the pinned yeast SBF predicate")
    args.width, args.boundary, args.scope_strategy = 32, 16, "feedback"
    device = _device()
    if device is None:
        raise RuntimeError("A visible NVIDIA device is required")
    budget = min(4096, device["free_mib"])
    row = dict(task=args.task, horizon=2 if args.task == "adaptive" else args.horizon, method=args.method,
               memory_mib=budget, baseline=device)
    stop, samples = Event(), [device]
    watcher = Thread(target=monitor_gpu, args=(stop, samples), daemon=True)
    watcher.start()
    start = perf_counter()
    try:
        network, source = fixture(args)
        row["source"] = source
        if args.task == "adaptive":
            row.update(search_experiment(network, args, budget))
        else:
            evolution = compile_evolution(network, args.horizon, method=args.method)
            row.update(wires=evolution.circuit.num_qubits, scratch=evolution.scratch,
                       gates=evolution.circuit.size(), depth=evolution.circuit.depth(),
                       unique_nodes_per_tick=evolution.layers)
            if args.task == "sparse":
                row.update(exact_support(args, network, evolution, budget))
            elif args.task == "observables":
                row.update(selected_observables(network, evolution, budget))
            else:
                contraction_profile(args, network, evolution, budget, row)
        row["status"] = "passed"
    except ValueError as error:
        row.update(status="rejected", reason=str(error))
    except Exception as error:
        row.update(status="failed", reason=f"{type(error).__name__}: {error}")
    finally:
        stop.set()
        watcher.join(timeout=4)
    row.update(wall_seconds=perf_counter()-start, device_peak_mib=max(s["used_mib"] for s in samples),
               peak_utilization=max(s["utilization"] for s in samples))
    atomic_save(args.output, row)
    print(json.dumps({k: row[k] for k in ("task", "status", "horizon", "wires", "reason") if k in row}), flush=True)


if __name__ == "__main__":
    main()
