"""Bounded Phase 4E structural and hybrid benchmarks."""
import argparse
import json
from pathlib import Path
import subprocess
from time import perf_counter

import networkx as nx
import numpy as np
from qiskit import transpile

from atlantis.expressions import from_expressions
from atlantis.io import load_network, load_rules
from atlantis.model import binary_to_decimal, decimal_to_binary
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.circuits import search_circuit
from atlantis.quantum.ross.modular import (
    circuit_for, classical_labels, decode_joint, graph_from_supports, plan, step, supports,
)
from atlantis.quantum.ross.dependency import cone_evolution


def fixture(name):
    base = Path(__file__).resolve().parents[1] / 'examples'
    if name == 'correlated':
        return from_expressions({'a': '~a', 'b': 'c ^ a', 'c': 'b', 'd': 'a', 'e': '0'})
    if name in ('case3', 'case4'):
        root = base / f'Case Study {name[-1]}' / 'Input Files/Network Details'
        return load_rules(root/'Node List.txt', root/'Boolean logic for nodes', allow_missing=True)
    if name == 'mcf7':
        return load_network(base/'Case Study 2/Input Files/Network files/DNA Damge OFF/Control_MCF7 (0).txt')
    return load_network(base/'quantum'/f'{name}.json')


def structural(network, net):
    if net is None:
        # Recorded topology for unresolved imports. Missing rules can hide edges.
        deps = tuple(frozenset(rule.sources if rule else (i,)) for i, rule in enumerate(network.rules))
    else:
        deps = supports(net)
    graph = graph_from_supports(deps)
    components = sorted(map(sorted, nx.strongly_connected_components(graph)))
    dag = nx.condensation(graph, components)
    boundary = [(u, v) for u, v in graph.edges if dag.graph['mapping'][u] != dag.graph['mapping'][v]]
    # Greedy feedback vertex set upper bound, including self-loops.
    residual = graph.copy()
    feedback = []
    while True:
        cyclic = [c for c in nx.strongly_connected_components(residual)
                  if len(c) > 1 or residual.has_edge(next(iter(c)), next(iter(c)))]
        if not cyclic:
            break
        for component in cyclic:
            core = residual.subgraph(component)
            node = max(component, key=lambda g: (core.in_degree(g)*core.out_degree(g), -g))
            feedback.append(node)
            residual.remove_node(node)
    cones = tuple(frozenset((g,)) for g in graph)
    growth = {}
    for h in range(1, 9):
        cones = tuple(frozenset().union(*(cones[g] for g in sources)) for sources in deps)
        if h in (1, 2, 4, 8):
            growth[h] = dict(max=max(map(len, cones)), mean=float(np.mean(list(map(len, cones)))))
    widths = [len(c)+len(set().union(*(deps[g] for g in c))) for c in components]
    incoming = [len(set().union(*(deps[g] for g in c)).difference(c)) for c in components]
    return dict(scc_sizes=sorted(map(len, components), reverse=True), cross_edges=len(boundary),
                condensation_edges=dag.number_of_edges(), boundary_sources=len({u for u, v in boundary}),
                max_scc_boundary=max(incoming), max_scc_width=max(widths),
                fvs_upper_bound=len(feedback), fvs_genes=[network.names[g] for g in sorted(feedback)],
                articulation_genes=[network.names[g] for g in sorted(nx.articulation_points(graph.to_undirected()))],
                fixed_targets=[network.names[g] for g, sources in enumerate(deps) if not sources],
                hard_clamps=network.clamped, cone_growth=growth)


def quantum_joint(circuit, engine, expected=None, *, max_wires=20):
    if circuit.num_qubits > min(max_wires, 25):
        raise ValueError('Pilot circuit exceeds the configured wire limit')
    started = perf_counter()
    padded = engine in ('contraction', 'mps_uncapped') and circuit.num_qubits == 1
    if padded:
        from qiskit import QuantumCircuit

        expanded = QuantumCircuit(2)
        expanded.compose(circuit, [0], inplace=True)
        expanded.x(1)
        expanded.x(1)
        circuit = expanded
        expected = np.pad(expected, (0, len(expected)))
    if engine == 'adaptive':
        from qiskit.transpiler import CouplingMap

        compiled = transpile(circuit, basis_gates=['u', 'cx'], optimization_level=0,
                             coupling_map=CouplingMap.from_line(circuit.num_qubits),
                             initial_layout=list(range(circuit.num_qubits)), routing_method='basic')
    else:
        compiled = transpile(circuit, basis_gates=['u', 'cx'], optimization_level=0)
    compilation = perf_counter()-started
    started = perf_counter()
    if engine in ('contraction', 'mps_uncapped'):
        from benchmark_grn_ordering import gpu_marginal

        meta = gpu_marginal(compiled, tuple(reversed(range(compiled.num_qubits))), engine, expected)
        probabilities = np.asarray(meta.pop('probabilities'))
        if padded:
            probabilities = probabilities[:len(probabilities)//2]
        meta['padded_wire'] = padded
    elif engine == 'adaptive':
        import cupy as cp
        from compression_pilot import simulate

        if compiled.num_qubits > 5:
            raise ValueError('Adaptive full-joint diagnostics limited to five wires')
        cp.get_default_memory_pool().set_limit(size=512*1024**2)
        modes = tuple(reversed(compiled.layout.final_index_layout()))
        values, trace = simulate(compiled, modes,
                                 policy='adaptive', budget=1e-5, cap=32, xp=cp)
        probabilities = np.asarray(values)
        meta = {key: trace[key] for key in ('peak_rank', 'trace_bound_estimate')}
        if not trace['within_truncation_budget']:
            raise ValueError('Adaptive truncation budget exceeded')
    else:
        from qiskit_aer import AerSimulator

        backend = AerSimulator(method='statevector', device='GPU', cuStateVec_enable=True,
                               max_memory_mb=4096, max_parallel_threads=2)
        compiled.save_statevector()
        result = backend.run(compiled, shots=1).result(timeout=30)
        if not result.success:
            raise RuntimeError(result.status)
        data = result.results[0].metadata
        if data.get('device') != 'GPU' or not data.get('cuStateVec_enable'):
            raise RuntimeError('GPU cuStateVec metadata required')
        probabilities = result.get_statevector().probabilities()
        meta = {'device': data['device'], 'method': data['method'], 'custatevec': data['cuStateVec_enable']}
    return probabilities, dict(meta, seconds=perf_counter()-started, compilation_s=compilation,
                               width=compiled.num_qubits, cx=compiled.count_ops().get('cx', 0))


def basins(successor, weights):
    identities = {}
    for start in range(len(successor)):
        trail = {}
        node = start
        while node not in identities and node not in trail:
            trail[node] = len(trail)
            node = int(successor[node])
        if node in identities:
            cycle = identities[node]
        else:
            path = list(trail)[trail[node]:]
            shift = path.index(min(path))
            cycle = tuple(path[shift:]+path[:shift])
        identities.update((node, cycle) for node in trail)
    masses = {}
    for node, mass in enumerate(weights):
        if mass > 0:
            cycle = identities[node]
            masses[cycle] = masses.get(cycle, 0)+float(mass)
    return [{'cycle': c, 'mass': m} for c, m in sorted(masses.items())]


def benchmark(network, net, engine, name, *, group_width=None, classical_targets=()):
    start = perf_counter()
    if group_width is None:
        modules = plan(net)
    else:
        from atlantis.quantum.ross.grouped import grouped_circuit, grouped_plan

        modules = grouped_plan(net, group_width)
    cpu_columns = set(classical_targets)
    if cpu_columns:
        from atlantis.quantum.ross.modular import Module, supports

        deps = supports(net)
        kept = []
        for module in modules:
            outputs = tuple(g for g in module.outputs if g not in cpu_columns)
            if outputs:
                inputs = tuple(sorted(set().union(*(deps[g] for g in outputs))))
                kept.append(Module(inputs, outputs))
        modules = kept
    planning = perf_counter()-start
    start = perf_counter()
    classical = [classical_labels(net, m) for m in modules]
    classical_s = perf_counter()-start
    tables, timings = [], []
    start = perf_counter()
    for module, reference in zip(modules, classical, strict=True):
        count = len(reference)
        expected = np.zeros(1 << module.width)
        expected[reference * count + np.arange(count)] = 1/count
        if group_width is None:
            circuit = circuit_for(net, module)
        else:
            circuit = grouped_circuit(net, module, group_width)
        expected = np.pad(expected, (0, (1 << circuit.num_qubits)-len(expected)))
        probabilities, profile = quantum_joint(circuit, engine, expected)
        if np.abs(probabilities-expected).sum() > 1e-9:
            raise ValueError('Module probability or scratch mismatch')
        table = decode_joint(probabilities[:1 << module.width], module)
        np.testing.assert_array_equal(table, reference)
        timings.append(dict(profile, max_joint_error=float(max(abs(probabilities-expected))),
                            input_count=count, outputs=module.outputs,
                            external_inputs=len(set(module.inputs)-set(module.outputs))))
        tables.append(table)
    quantum_s = perf_counter()-start

    exhaustive = net.n <= 15
    if exhaustive:
        states = decimal_to_binary(np.arange(net.size), net.n)
    else:
        states = np.random.default_rng(41).integers(0, 2, (128, net.n), dtype=np.uint8)
    horizon = 4
    def update_hybrid(states, tables):
        result = step(states, modules, tables)
        for g in classical_targets:
            rule = network.rules[g]
            result[:, g] = states[:, g] if rule is None else rule.evaluate(states)
        return result

    runs = []
    for update in (network.step, lambda x: update_hybrid(x, classical), lambda x: update_hybrid(x, tables)):
        start = perf_counter()
        path = [states]
        for _ in range(horizon):
            path.append(update(path[-1]))
        runs.append((path, perf_counter()-start))
    for paths, _ in runs[1:]:
        np.testing.assert_array_equal(paths, runs[0][0])
    row = dict(engine=engine, genes=net.n, horizon=horizon, exhaustive=exhaustive,
               trajectories=len(states), planning_s=planning, classical_tables_s=classical_s,
               quantum_tables_s=quantum_s, full_cpu_s=runs[0][1], local_cpu_s=runs[1][1],
               orchestration_s=runs[2][1], modules=timings)
    if exhaustive:
        weights = np.full(net.size, 1/net.size)
        if name == 'correlated':
            weights[:] = 0
            weights[[0, -1]] = [.9999, .0001]
        start = perf_counter()
        expected = basins(binary_to_decimal(runs[0][0][1]), weights)
        row['basins'] = basins(binary_to_decimal(runs[2][0][1]), weights)
        assert row['basins'] == expected
        row['basin_error'] = 0.0
        row['cycle_validation_s'] = perf_counter()-start
        labels = binary_to_decimal(runs[2][0][-1])
        terminal = np.bincount(labels, weights, minlength=net.size)
        if net.n <= 5 and engine == 'statevector' and group_width is None:
            circuit, _ = search_circuit(net, horizon, [], 0, evolution=cone_evolution)
            p, profile = quantum_joint(circuit.remove_final_measurements(inplace=False), engine)
            joint = p.reshape(net.size, net.size)
            exact = np.zeros_like(joint)
            exact[labels, np.arange(net.size)] = 1/net.size
            np.testing.assert_allclose(joint, exact, atol=1e-10, rtol=0)
            marginal = joint @ (weights*net.size)
            np.testing.assert_allclose(marginal, terminal, atol=1e-10, rtol=0)
            row['monolithic'] = dict(profile, horizon=horizon,
                max_joint_error=float(max(abs(p-exact.ravel()))),
                max_terminal_error=float(max(abs(marginal-terminal))))
        row['terminal_support'] = int(np.count_nonzero(terminal))
    return row


def gpu_profile(run):
    smi = ['/usr/lib/wsl/lib/nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits']
    baseline = int(subprocess.check_output(smi+['-i', '0'], text=True).strip())
    monitor = subprocess.Popen(smi+['-i', '0', '--loop-ms=100'], stdout=subprocess.PIPE, text=True)
    try:
        row = run()
    finally:
        monitor.terminate()
        values = [int(value) for value in monitor.communicate(timeout=5)[0].split() if value.isdigit()]
    return dict(row, gpu_baseline_mib=baseline, gpu_sampled_peak_mib=max(values, default=None),
                gpu_memory_samples=len(values))


def main():
    import resource

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture')
    parser.add_argument('mode', choices=['structure', 'statevector', 'contraction', 'mps_uncapped', 'adaptive'])
    parser.add_argument('--group-width', type=int, choices=[12, 14, 16])
    args = parser.parse_args()
    overall = perf_counter()
    network = fixture(args.fixture)
    start = perf_counter()
    try:
        net = QuantumNetwork(network)
    except ValueError as exc:
        if args.mode != 'structure' or network.rules is None:
            raise
        net = None
        blocker = str(exc)
    row = dict(fixture=args.fixture, genes=network.n, model=network.name,
               translation_s=perf_counter()-start,
               assumed_identity_rules=network.metadata.get('assumed_identity_rules', []))
    if args.mode == 'structure':
        row.update(structural(network, net), anfs_available=net is not None,
                   unresolved_rules=network.metadata.get('unspecified_rules', []))
        if net is None:
            row['blocker'] = blocker
    else:
        row.update(gpu_profile(lambda: benchmark(network, net, args.mode, args.fixture,
                                                 group_width=args.group_width)))
        if args.group_width is not None:
            row['group_width'] = args.group_width
    row['end_to_end_s'] = perf_counter()-overall
    row['process_peak_rss_mib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    print(json.dumps(row))


if __name__ == '__main__':
    main()
