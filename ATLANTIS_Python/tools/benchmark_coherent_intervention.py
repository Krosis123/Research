"""Run a bounded, independently scored GPU coherent intervention experiment."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter

import numpy as np
from qiskit import ClassicalRegister, transpile

from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import _device, _local_gpu_backend, _timed_statevectors
from atlantis.quantum.intervention import compile_intervention, compile_two_tick_checkpoint, pulse_cone
from tools.benchmark_direct_scaling import case_safe_export


MODEL_SHA = "9880ebd5389094125c1612290283cfc6a9ba51f2bfb0fb18e6f096ecce232bb2"
APOPTOSIS = (
    "v_BAD_Fibroblast___Mitochondrion", "v_AKT2_phosphorylated", "v_CASP8_Fibroblast___Cytoplasm",
    "v_Apoptosome_complex", "v_FADD_Fibroblast___Cytoplasm", "v_CFLAR_Fibroblast___Cytoplasm_active",
    "v_BCL2L11_Fibroblast___Cytoplasm_active", "v_BCL2L11_Fibroblast___Cytoplasm",
)


@contextmanager
def load_case(model, name, n):
    with TemporaryDirectory() as folder:
        executable = Path(folder)/"model.bnet"
        aliases, fingerprint = case_safe_export(model, executable)
        if fingerprint != MODEL_SHA:
            raise ValueError("The biological case requires the pinned multicellular RA export")
        inverse = {node: symbol for symbol, node in aliases.items()}
        base_network = load_bnet(executable)
        held = dict.fromkeys(base_network.metadata["external_inputs"], 0)
        if name == "apoptosis":
            if n not in (4, 6, 8):
                raise ValueError("The registered fibroblast intervention panel uses 4, 6 or 8 sites")
            held[inverse["v_MIR192_rna"]] = 1
            target_name, target_value, ticks = "v_apoptosis_fibroblast_phenotype", 1, 2
        else:
            target_name, target_value, ticks = "v_inflammation_signal_phenotype", 0, 1
        network = load_bnet(executable, inputs=held)
        index = {aliases[symbol]: i for i, symbol in enumerate(network.names)}
        target = index[target_name]
        if name == "apoptosis":
            candidates = [index[site] for site in APOPTOSIS[:n]]
            initial_ones = [site for site in (APOPTOSIS[1], APOPTOSIS[5]) if site in APOPTOSIS[:n]]
        else:
            candidates = list(network.rules[target].sources[:n])
            initial_ones = [aliases[network.names[i]] for i in candidates]
        if len(candidates) != n:
            raise ValueError("Requested size exceeds the published readout support")
        background = np.zeros(network.n, dtype=np.uint8)
        for name_fixed, bit in held.items():
            background[network.names.index(name_fixed)] = bit
        for site in initial_ones:
            background[index[site]] = 1
        yield network, target, candidates, background, ticks, target_value, dict(
            model_sha256=fingerprint, target=target_name, target_value=target_value, ticks=ticks,
            candidates=[aliases[network.names[i]] for i in candidates],
            initially_on_sites=initial_ones, fixed_input_count=len(held),
            nonzero_fixed_inputs=[aliases[symbol] for symbol, bit in held.items() if bit])


def reference(network, target, sites, history, ticks, wanted, labels):
    """Evaluate the unmodified source equations with an independent array interpreter."""
    sites = {node: place for place, node in enumerate(sites)}
    fixed = {network.names.index(name): bit for name, bit in network.clamped.items()}

    @lru_cache(None)
    def value(step, node):
        if node in fixed or not step:
            return (np.bitwise_xor((labels >> sites[node]) & 1, int(history[node])).astype(bool)
                    if node in sites and node not in fixed else bool(history[node]))
        rule = network.rules[node]
        operands = []
        for op, first, *rest in rule.instructions:
            if op == "constant":
                item = bool(first)
            elif op == "input":
                item = value(step-1, first)
            elif op == "!":
                item = np.logical_not(operands[first])
            else:
                other = operands[rest[0]]
                left = operands[first]
                item = (np.logical_and(left, other) if op == "&" else
                        np.logical_or(left, other) if op == "|" else np.logical_xor(left, other))
            operands.append(item)
        return operands[rule.result]

    matched = np.asarray(value(ticks, target)) == bool(wanted)
    return np.broadcast_to(matched, labels.shape)


def structural_witness(rule, n, target_value):
    """Find one witness using partial formula evaluation with early pruning."""
    path = [-1]*n
    branches = 0

    def partial():
        values = []
        for op, left, *rest in rule.instructions:
            if op == "constant":
                value = left
            elif op == "input":
                value = path[left]
            elif op == "!":
                value = -1 if values[left] == -1 else 1-values[left]
            else:
                a, b = values[left], values[rest[0]]
                if op == "|" and 1 in (a, b):
                    value = 1
                elif op == "&" and 0 in (a, b):
                    value = 0
                else:
                    value = -1 if -1 in (a, b) else (a ^ b if op == "^" else a if op == "&" else b)
            values.append(value)
        return values[rule.result]

    def descend(depth):
        nonlocal branches
        branches += 1
        if branches > 250000:
            raise ValueError("Structural baseline exhausted its partial-evaluation budget")
        result = partial()
        if result == target_value:
            return sum((bit == 1) << i for i, bit in enumerate(path))
        if result != -1 or depth == n:
            return None
        for bit in (0, 1):
            path[depth] = bit
            witness = descend(depth+1)
            if witness is not None:
                return witness
        path[depth] = -1
        return None

    witness = descend(0)
    return dict(witness=witness, partial_evaluations=branches)


def dense_shots(circuits, shots, budget, seed):
    backend = _local_gpu_backend(budget)
    started = perf_counter()
    job = backend.run(circuits, shots=shots, memory=True, seed_simulator=seed)
    try:
        result = job.result(timeout=100)
    except TimeoutError:
        job.cancel()
        raise
    rows = result.results
    if (not result.success or len(rows) != len(circuits) or any(
            item.metadata.get("device") != "GPU" or item.metadata.get("cuStateVec_enable") is not True for item in rows)):
        raise RuntimeError("A probability experiment did not verify GPU cuStateVec execution")
    return [result.get_memory(i) for i in range(len(circuits))], dict(
        wall_seconds=perf_counter()-started, circuits=len(circuits), shots_per_circuit=shots,
        metadata=[{k: item.metadata.get(k) for k in ("device", "cuStateVec_enable", "num_qubits",
                                                     "measure_sampling", "required_memory_mb", "time_taken")}
                  for item in rows])


def tensor_state(compiled, backend, budget, rails, hyper):
    import cupy as cp
    import cuquantum
    from cuquantum.tensornet import NetworkOptions
    from cuquantum.tensornet.experimental import MPSConfig, NetworkState, TNConfig

    extent = 1 << (compiled.num_qubits//2)
    if backend == "mps":
        extents = [1 << min(i, compiled.num_qubits-i) for i in range(compiled.num_qubits+1)]
        if 96*sum(a*b for a, b in zip(extents, extents[1:])) > budget*1024**2:
            raise ValueError("Conservative exact MPS payload and workspace exceeded the GPU memory budget")
    config = MPSConfig(mpo_application="exact", max_extent=extent) if backend == "mps" else TNConfig(num_hyper_samples=hyper)
    with cp.cuda.Device(0):
        pool = cp.cuda.MemoryPool()
        pool.set_limit(size=budget*1024**2)
        with cp.cuda.using_allocator(pool.malloc):
            options = NetworkOptions(device_id=0, memory_limit=budget*1024**2)
            with NetworkState.from_circuit(compiled, dtype="complex128", backend="cupy", config=config,
                                           options=options) as state:
                fixed = {i: 0 for i in range(compiled.num_qubits) if i not in rails}
                projected, norm = state.compute_batched_amplitudes(fixed, return_norm=True)
                if not isinstance(projected, cp.ndarray) or projected.device.id != 0:
                    raise RuntimeError("Expected an actual CUDA state tensor")
                norm = complex(norm.item() if hasattr(norm, "item") else norm)
                if abs(norm.imag) > 1e-10:
                    raise RuntimeError("State norm is not real")
                data = cp.asnumpy(projected).ravel(order="F")
                bonds = ([int(a.shape[-1]) for a in state.compute_output_state()[:-1]] if backend == "mps" else None)
            del projected
        reserved = pool.total_bytes()
        pool.free_all_blocks()
    return data, norm.real, dict(device="GPU", cuda_device=0, version=cuquantum.__version__,
                                 pool_reserved_bytes=reserved, stored_bonds=bonds, hyper_samples=hyper)


def quantum_metrics(circuit):
    return dict(width=circuit.num_qubits, gates=circuit.size(), depth=circuit.depth(),
                two_qubit=sum(len(item.qubits) == 2 for item in circuit.data))


def execute(circuit, backend, budget, rails, hyper):
    started = perf_counter()
    compiled = transpile(circuit, basis_gates=["u", "cx"], optimization_level=1, seed_transpiler=19)
    compilation = perf_counter()-started
    if compiled.size() > 200000:
        raise ValueError("Basis compilation exceeds the 200,000-gate guard")
    metrics = quantum_metrics(compiled)
    started = perf_counter()
    if backend == "dense":
        if compiled.num_qubits > 22 or 48*(1 << compiled.num_qubits) > budget*1024**2:
            raise ValueError("Dense full-vector verification exceeds width or memory admission")
        simulator = _local_gpu_backend(budget)
        compiled.save_statevector()
        stats = dict(circuits=0, budget=1, gpu_seconds=0.)
        result = _timed_statevectors(simulator, [compiled], lambda: 100., stats)
        data = np.asarray(result.get_statevector())
        labels = np.arange(1 << len(rails))
        physical = ((labels[:, None] >> np.arange(len(rails))) & 1) @ (1 << np.asarray(rails))
        norm = float(np.vdot(data, data).real)
        return data[physical], norm, dict(metrics, compilation_seconds=compilation,
                                          gpu_readback_seconds=perf_counter()-started, metadata=stats["metadata"])
    data, norm, meta = tensor_state(compiled, backend, budget, rails, hyper)
    return data, norm, dict(metrics, compilation_seconds=compilation, gpu_readback_seconds=perf_counter()-started,
                            metadata=meta)


def audit(actual, norm, expected):
    phase = np.angle(np.vdot(expected, actual))
    error = float(np.max(np.abs(actual-expected*np.exp(1j*phase))))
    leakage = abs(norm-float(np.vdot(actual, actual).real))
    if not np.isfinite(error+norm+leakage) or error > 1e-9 or abs(norm-1) > 1e-9 or leakage > 1e-10:
        raise RuntimeError(f"The coherent state failed parity or scratch cleanup: {error=}, {leakage=}, {norm=}")
    return dict(amplitude_error=error, scratch_probability_residual=leakage, norm=norm)


def monitor_gpu(stop, samples):
    while not stop.wait(.15):
        row = _device()
        if row:
            samples.append(row)


def run(args):
    device = _device()
    if not device or device["free_mib"] < 1:
        raise RuntimeError("NVIDIA memory telemetry is unavailable")
    budget = min(4096, device["free_mib"])
    with load_case(args.model, args.case, args.bits) as (network, target, candidates, base, ticks, value, case):
        run_start = perf_counter()
        reduced = pulse_cone(network, target, candidates, base, ticks)
        if args.strategy == "checkpoint":
            if ticks != 2:
                raise ValueError("The checkpoint comparison requires a two-tick workload")
            oracle = compile_two_tick_checkpoint(network, target, candidates, base, target_value=value)
        else:
            oracle = compile_intervention(reduced, args.bits, target_value=value, strategy=args.strategy)
        construction = perf_counter()-run_start
        if oracle.essential_inputs != args.bits:
            raise ValueError("Some candidate bits are structurally redundant")
        data = dict(case, backend=args.backend, requested_strategy=args.strategy, lowering=oracle.strategy,
                    symbolic_nodes=oracle.symbolic_nodes, construction_seconds=construction, search_bits=args.bits,
                    total_wires=oracle.compute.num_qubits, scratch_wires=len(oracle.work)+1, rounds=args.rounds,
                    memory_budget_mib=budget, device=device["name"],
                    oracle=quantum_metrics(transpile(oracle.phase(), basis_gates=["u", "cx"], optimization_level=1,
                                                       seed_transpiler=19)), state_preparation_hadamards=args.bits,
                    forward=quantum_metrics(oracle.compute), marking_z=1,
                    uncompute=quantum_metrics(oracle.compute.inverse()))
        if args.plan:
            compiled = transpile(oracle.amplified(args.rounds), basis_gates=["u", "cx"], optimization_level=1,
                                 seed_transpiler=19)
            return dict(data, status="plan_only", search=quantum_metrics(compiled))
        if args.layout:
            from tools.probe_wide_biological_coherence import route

            return dict(data, status="layout_only", abstract_layout=route(oracle.amplified(args.rounds)))
        if args.backend == "dense" and (oracle.compute.num_qubits > 22
                                         or 48*(1 << oracle.compute.num_qubits) > budget*1024**2):
            return dict(data, status="resource_rejected", reason="Dense full-vector width or memory admission")
        stop, samples = Event(), [device]
        observer = Thread(target=monitor_gpu, args=(stop, samples), daemon=True)
        observer.start()
        try:
            # Generate and run both circuits before the reference enumerates any labels.
            phase = oracle.amplified(0)
            phase.compose(oracle.phase(), inplace=True)
            after_phase, phase_norm, phase_run = execute(phase, args.backend, budget, oracle.search, args.hyper)
            search = oracle.amplified(args.rounds)
            amplitudes, norm, search_run = execute(search, args.backend, budget, oracle.search, args.hyper)
            if args.shots:
                if args.backend != "dense":
                    raise ValueError("Requested GPU shot validation uses the dense Aer lane")
                search.add_register(ClassicalRegister(args.bits))
                search.measure(oracle.search, range(args.bits))
                compiled = transpile(search, basis_gates=["u", "cx"], optimization_level=1, seed_transpiler=19)
                samples_gpu, shot_metrics = dense_shots([compiled], args.shots, budget, 64120)
        except ValueError as error:
            return dict(data, status="resource_rejected", reason=str(error))
        finally:
            stop.set()
            observer.join(timeout=3.5)

        labels = np.arange(1 << args.bits)
        started = perf_counter()
        truth = reference(network, target, candidates, base, ticks, value, labels)
        enumeration_seconds = perf_counter()-started
        influence = [bool(np.any(truth != truth[labels ^ (1 << bit)])) for bit in range(args.bits)]
        if not all(influence):
            raise RuntimeError("A candidate is not an essential intervention in the verified target")
        started = perf_counter()
        classical = structural_witness(reduced, args.bits, value)
        classical["wall_seconds"] = perf_counter()-started
        if classical["witness"] is None or not truth[classical["witness"]]:
            raise RuntimeError("Classical structured search disagreed with the original equations")
        positives = int(truth.sum())
        p = positives/len(labels)
        if not 0 < p < 1:
            raise ValueError("The benchmark requires a nonconstant predicate")
        theta = np.arcsin(np.sqrt(p))
        phi = (2*args.rounds+1)*theta
        expected = np.where(truth, np.sin(phi)/np.sqrt(positives), np.cos(phi)/np.sqrt(len(labels)-positives))
        phase_run.update(audit(after_phase, phase_norm, (1-2*truth.astype(np.int8))/np.sqrt(len(labels))))
        search_run.update(audit(amplitudes, norm, expected))
        native_calls = 2*args.rounds+1  # include one terminal classical or quantum predicate evaluation
        distinct_miss = (np.prod([(len(labels)-positives-i)/(len(labels)-i) for i in range(native_calls)])
                         if native_calls <= len(labels)-positives else 0.)
        data.update(status="passed", marked=positives, prior_probability=p,
                    predicate_truth_sha256=sha256(np.packbits(truth).tobytes()).hexdigest(),
                    output_probability=float(np.sum(np.abs(amplitudes[truth])**2)),
                    ideal_probability=float(np.sin(phi)**2),
                    matched_uniform_probability=float(-np.expm1(native_calls*np.log1p(-p))),
                    matched_distinct_probability=float(1-distinct_miss),
                    phase_oracle_invocations=args.rounds, forward_and_inverse_calls=2*args.rounds,
                    terminal_predicate_evaluations=1, comparable_predicate_calls=native_calls,
                    classical_exact_enumeration_seconds=enumeration_seconds, classical_exact_inputs=len(labels),
                    classical_structural=classical, phase_check=phase_run, search=search_run,
                    sampled_peak_device_mib=max(s["used_mib"] for s in samples),
                    sampled_peak_utilization=max(s["utilization"] for s in samples))
        if args.shots:
            labels_gpu = np.array([int(label, 2) for label in samples_gpu[0]])
            data.update(gpu_shots=shot_metrics, verified_gpu_hits=int(truth[labels_gpu].sum()),
                        gpu_measured_labels=labels_gpu.tolist())
        return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--case", choices=("apoptosis", "inflammation"), required=True)
    parser.add_argument("--bits", type=int, choices=(4, 6, 8, 12, 16, 18, 20), required=True)
    parser.add_argument("--backend", choices=("dense", "tensor", "mps"), default="dense")
    parser.add_argument("--strategy", choices=("adaptive", "native", "checkpoint"), default="adaptive")
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--hyper", type=int)
    parser.add_argument("--shots", type=int, choices=(0, 256), default=0)
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--layout", action="store_true")
    args = parser.parse_args()
    data = run(args)
    args.output.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({key: data.get(key) for key in ("status", "target", "search_bits", "total_wires", "reason",
                                                     "output_probability")}), flush=True)


if __name__ == "__main__":
    main()
