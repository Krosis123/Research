"""Check a connected, boundary-conditioned two-tick biological phase circuit."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import networkx as nx
import numpy as np
from qiskit import QuantumCircuit, transpile

from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import _device
from atlantis.quantum.ross.factored import _emit_terms
from tools.benchmark_direct_scaling import case_safe_export
from tools.resume_direct_gpu import unpacked


def reference_values(network, state, nodes, ticks):
    rows = np.repeat(state[None, :], 1 << len(nodes), axis=0)
    rows[:, nodes] = (np.arange(len(rows))[:, None] >> np.arange(len(nodes))) & 1
    for _ in range(ticks):
        rows[:, nodes] = np.column_stack([network.rules[target].evaluate(rows) for target in nodes])
    return rows[:, nodes]


def support(terms):
    return set().union(*terms)


def terms(rule, held):
    return [frozenset(node for bit, node in enumerate(rule.sources) if mask & (1 << bit))
            for mask in rule.anf(fixed=held)]


def compile_phase(network, state, nodes, output, ticks):
    boundary = sorted({i for j in nodes for i in network.rules[j].sources} - set(nodes))
    held = {i: int(state[i]) for i in boundary}
    final = terms(network.rules[output], held)
    active = sorted(support(final)) if ticks == 2 else []
    n = len(nodes)
    compute = QuantumCircuit(n + len(active) + 1)
    inputs = dict(zip(nodes, range(n), strict=True))
    intermediate = dict(zip(active, range(n, compute.num_qubits-1), strict=True))
    for node in active:
        _emit_terms(compute, terms(network.rules[node], held), inputs, intermediate[node])
    _emit_terms(compute, final, intermediate if ticks == 2 else inputs, compute.num_qubits-1)
    phase = compute.copy_empty_like()
    phase.h(range(n))
    phase.compose(compute, inplace=True)
    phase.z(phase.num_qubits-1)
    phase.compose(compute.inverse(), inplace=True)
    return phase, held, tuple(active)


def choose_scope(network, state, size, min_essential=1):
    graph = nx.Graph()
    for target, rule in enumerate(network.rules):
        if rule is not None:
            graph.add_edges_from((target, i) for i in rule.sources if network.rules[i] is not None and i != target)
    rng = np.random.default_rng(1507+size)
    ticks = 1 if size == 2 else 2
    hubs = sorted(graph, key=lambda node: (-graph.degree(node), node))[:80]
    seeds = list(rng.permutation(hubs))*3 + list(rng.permutation(sorted(graph))[:144])
    for begin in seeds:
        nodes = [int(begin)]
        while len(nodes) < size:
            frontier = sorted({neighbor for node in nodes for neighbor in graph[node]} - set(nodes))
            if not frontier:
                break
            if not len(nodes) % 2:
                adjacency = [node for node in frontier if graph.has_edge(nodes[0], node)]
                frontier = adjacency or frontier
            nodes.append(int(rng.choice(frontier)))
        if len(nodes) != size:
            continue
        reference = reference_values(network, state, nodes, ticks)
        labels = np.arange(len(reference))
        for position, target in enumerate(nodes):
            values = reference[:, position]
            dependencies = [i for i in range(size) if np.any(values != values[labels ^ (1 << i)])]
            if len(dependencies) < min_essential:
                continue
            half = size//2
            if size == 2 and (1-position) not in dependencies:
                continue
            if size > 2 and not (any(i < half for i in dependencies) and any(i >= half for i in dependencies)):
                continue
            phase, boundary, intermediate = compile_phase(network, state, nodes, target, ticks)
            compiled = transpile(phase, basis_gates=["u", "cx"], optimization_level=0)
            if compiled.num_qubits <= 13 and compiled.size() <= 500:
                return nodes, target, values, phase, boundary, intermediate, ticks, dependencies
    raise ValueError(f"No connected {size}-node scope with a nonconstant cross-partition output passed the guard")


def simulate(phase, values, backend):
    import cupy as cp
    import cuquantum
    from cuquantum.tensornet import NetworkOptions
    from cuquantum.tensornet.experimental import MPSConfig, NetworkState, TNConfig

    telemetry = _device()
    if not telemetry:
        raise RuntimeError("No NVIDIA device telemetry")
    budget = min(4096, telemetry["free_mib"]) * 1024**2
    if budget <= 0:
        raise RuntimeError("No admitted GPU memory")
    config = MPSConfig(mpo_application="exact") if backend == "mps" else TNConfig()
    labels = len(values)
    signs = 1-2*values.astype(np.int8)
    size = (labels-1).bit_length()
    phased = np.zeros(1 << phase.num_qubits, dtype=np.complex128)
    phased[:labels] = signs / np.sqrt(labels)
    mixed = np.zeros_like(phased)
    for output in range(labels):
        mixed[output] = sum((-1)**((i & output).bit_count()) * int(sign)
                            for i, sign in enumerate(signs)) / labels
    bipartite = phased[:labels].reshape(1 << (size//2), -1)
    reference_schmidt = int(np.linalg.matrix_rank(bipartite, tol=1e-12))
    with_h = phase.copy()
    with_h.h(range(size))
    results = []
    for task, circuit, expected in (("phase", phase, phased), ("interference", with_h, mixed)):
        began = perf_counter()
        compiled = transpile(circuit, basis_gates=["u", "cx"], optimization_level=0)
        compile_seconds = perf_counter()-began
        began = perf_counter()
        with cp.cuda.Device(0):
            pool = cp.cuda.MemoryPool()
            pool.set_limit(size=budget)
            with cp.cuda.using_allocator(pool.malloc):
                with NetworkState.from_circuit(compiled, dtype="complex128", backend="cupy",
                                               config=config, options=NetworkOptions(device_id=0,
                                                                                    memory_limit=budget)) as state:
                    vector = state.compute_state_vector()
                    if not isinstance(vector, cp.ndarray) or vector.device.id != 0:
                        raise RuntimeError("Expected a CUDA state array")
                    actual = cp.asnumpy(vector).ravel(order="F")
                    bonds = ([int(a.shape[-1]) for a in state.compute_output_state()[:-1]]
                             if backend == "mps" else None)
                del vector
            reserved = pool.total_bytes()
            pool.free_all_blocks()
        error = float(np.max(np.abs(actual-expected*np.exp(1j*np.angle(np.vdot(expected, actual))))))
        leakage = float(np.linalg.norm(actual[labels:])**2)
        if not np.isfinite(error+leakage) or error > 1e-9 or leakage > 1e-12:
            raise RuntimeError(f"{task} failed exact parity or scratch cleanup: {error=}, {leakage=}")
        results.append(dict(task=task, device="GPU", device_id=0, driver_device=telemetry["name"],
                            amplitude_error=error, scratch_leakage=leakage, depth=compiled.depth(),
                            gates=compiled.size(), cx=compiled.count_ops().get("cx", 0), stored_bonds=bonds,
                            reserved_pool_bytes=reserved, compile_seconds=compile_seconds,
                            execute_seconds=perf_counter()-began,
                            zero_outcome_probability=float(abs(actual[0])**2)))
    return dict(backend=backend, cuquantum=cuquantum.__version__, reference_schmidt_rank=reference_schmidt,
                verification=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("trajectory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--size", type=int, choices=(2, 4, 6), required=True)
    parser.add_argument("--backend", choices=("tensor", "mps"), required=True)
    parser.add_argument("--min-essential", type=int, default=1)
    parser.add_argument("--boundary-index", type=int, default=0)
    args = parser.parse_args()
    frozen = json.loads(args.trajectory.read_text(encoding="utf-8"))
    if not 1 <= args.min_essential <= args.size or not 0 <= args.boundary_index < len(frozen["history"]):
        parser.error("The dependency guard or boundary index is outside the recorded probe")
    with TemporaryDirectory() as directory:
        path = Path(directory) / args.model.name
        symbols, fingerprint = case_safe_export(args.model, path)
        identity = frozen["identity"]
        network = load_bnet(path, **identity["config"])
        if (identity["source_sha256"] != fingerprint
                or identity["executable_sha256"] != network.metadata["source"]["sha256"]):
            raise ValueError("Boundary checkpoint fingerprint differs")
        state = unpacked([frozen["history"][args.boundary_index]], network.n)[0]
        names = [symbols[name] for name in network.names]
        data = dict(nodes_requested=args.size, source_sha256=fingerprint, boundary_state_index=args.boundary_index,
                    backend=args.backend, min_essential=args.min_essential)
        try:
            nodes, output, values, phase, held, second_support, ticks, dependencies = choose_scope(
                network, state, args.size, args.min_essential)
        except ValueError as error:
            data.update(status="rejected", reason=str(error))
        else:
            data.update(status="passed", block_one=[names[i] for i in nodes[:len(nodes)//2]],
                        block_two=[names[i] for i in nodes[len(nodes)//2:]], marked_output=names[output],
                        variable_boundary={names[i]: value for i, value in held.items()},
                        ticks=ticks, intermediate_tick_support=[names[i] for i in second_support],
                        essential_phase_inputs=[names[nodes[i]] for i in dependencies], marked=int(values.sum()),
                        input_labels=len(values), wires=phase.num_qubits, **{
                            k: v for k, v in simulate(phase, values, args.backend).items() if k != "backend"})
    args.output.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(dict(size=args.size, backend=args.backend, status=data["status"],
                          reason=data.get("reason"), wires=data.get("wires"))), flush=True)


if __name__ == "__main__":
    main()
