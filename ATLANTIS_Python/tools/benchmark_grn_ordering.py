"""Bounded GPU comparison of wire permutations on existing GRN search circuits."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from qiskit import transpile
from qiskit.quantum_info import Statevector
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, reverse_cuthill_mckee

from atlantis.expressions import from_expressions
from atlantis.io import load_network
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.circuits import gene_qubit, search_circuit
from atlantis.quantum.tensornet import terminal_measurements


def wire_orders(net, horizon):
    directed = np.zeros((net.n, net.n), dtype=bool)
    for target, rule in enumerate(net.rules):
        for index, source in enumerate(rule.inputs):
            if any(term & (1 << index) for term in rule.anf_terms):
                directed[source, target] = True
    np.fill_diagonal(directed, False)
    adjacency = directed | directed.T
    degree = adjacency.sum(axis=0)
    interaction = []
    remaining = set(range(net.n))
    while remaining:
        gene = min(remaining, key=lambda g: (-sum(adjacency[g, i] for i in interaction), -degree[g], g))
        interaction.append(gene)
        remaining.remove(gene)
    count, labels = connected_components(csr_matrix(directed), directed=True, connection='strong')
    components = {label: [g for g in interaction if labels[g] == label] for label in range(count)}
    predecessors = {label: {int(labels[g]) for g in range(net.n) if labels[g] != label
                            and any(directed[g, t] for t in genes)} for label, genes in components.items()}
    scc = []
    while predecessors:
        label = min((label for label, parents in predecessors.items() if not parents), key=lambda x: min(components[x]))
        scc.extend(components[label])
        del predecessors[label]
        for parents in predecessors.values():
            parents.discard(label)

    steps = range(horizon + 1)
    genes = range(net.n)
    width = net.n * (horizon + 1)

    def gene_major(order):
        return [gene_qubit(net, step, int(gene)) for gene in order for step in steps]

    orders = {
        'baseline': list(range(width)),
        'time_major': [gene_qubit(net, step, gene) for step in steps for gene in genes],
        'gene_major': gene_major(genes),
        'regulatory_graph': gene_major(interaction),
        'scc': gene_major(scc),
        'rcm': gene_major(reverse_cuthill_mckee(csr_matrix(adjacency), symmetric_mode=True)),
    }
    orders.update({f'random_{seed}': np.random.default_rng(seed).permutation(width).tolist() for seed in (17, 41, 73)})
    return orders


def reordered(circuit, order):
    if sorted(order) != list(range(circuit.num_qubits)):
        raise ValueError('Wire order must be a complete permutation')
    old_to_new = np.argsort(order).tolist()
    return circuit.copy_empty_like().compose(circuit, qubits=old_to_new)


def gpu_marginal(unitary, modes, method, expected, *, logger=None):
    import cupy as cp
    from cuquantum.tensornet import NetworkOptions
    from cuquantum.tensornet.experimental import MPSConfig, NetworkState, TNConfig

    config = TNConfig() if method == 'contraction' else MPSConfig(
        max_extent=4 if method == 'mps_cap4' else None, mpo_application='exact')
    pool = cp.cuda.MemoryPool()
    budget = 1024**3
    pool.set_limit(size=budget)
    started = perf_counter()
    with cp.cuda.using_allocator(pool.malloc), NetworkState.from_circuit(
        unitary, backend='cupy', dtype='complex128', config=config,
        options=NetworkOptions(device_id=0, memory_limit=budget, logger=logger),
    ) as state:
        marginal = state.compute_reduced_density_matrix(modes, diagonal=True)
        if not isinstance(marginal, cp.ndarray) or marginal.device.id != 0:
            raise RuntimeError('Expected a GPU marginal on CUDA device 0')
        probabilities = cp.asnumpy(marginal).real.flatten()
        tensors = state.compute_output_state() if method != 'contraction' else ()
        bonds = [int(tensor.shape[-1]) for tensor in tensors[:-1]]
        retained = float(probabilities.sum())
        if not np.isfinite(retained) or retained <= 0:
            raise RuntimeError(f'Invalid marginal norm: {retained}')
        probabilities /= retained
        error = float(np.max(abs(probabilities - expected)))
        if method != 'mps_cap4' and error > 1e-10:
            raise RuntimeError(f'{method} mismatch: {error}')
        return dict(method=method, device_id=0, execution_s=perf_counter()-started,
                    pool_reserved_bytes=pool.total_bytes(), retained_norm_squared=retained,
                    final_bonds=bonds, mps_tensor_bytes=sum(t.nbytes for t in tensors),
                    max_probability_error=error, probabilities=probabilities.tolist())


def benchmark(network, output):
    net = QuantumNetwork(network)
    horizon = 3
    original, _ = search_circuit(net, horizon, [], 0)
    original = transpile(original, basis_gates=['u', 'cx'], optimization_level=0)
    original_unitary, modes = terminal_measurements(original)
    expected = Statevector.from_instruction(original_unitary).probabilities(tuple(reversed(modes)))
    states = np.array([list(format(i, f'0{net.n}b')) for i in range(net.size)], dtype=np.uint8)
    for _ in range(horizon):
        states = network.step(states)
    terminal = np.bincount([int(''.join(map(str, row)), 2) for row in states], minlength=net.size) / net.size
    np.testing.assert_allclose(expected, terminal, atol=1e-10, rtol=0)
    for name, order in wire_orders(net, horizon).items():
        circuit = reordered(original, order)
        if reordered(circuit, np.argsort(order).tolist()) != original:
            raise RuntimeError(f'Inverse permutation changed the circuit for {name}')
        unitary, modes = terminal_measurements(circuit)
        spans = [abs(circuit.find_bit(item.qubits[0]).index - circuit.find_bit(item.qubits[1]).index)
                 for item in circuit.data if item.operation.name == 'cx']
        for method in ('contraction', 'mps_uncapped', 'mps_cap4'):
            row = gpu_marginal(unitary, modes, method, expected)
            row.update(network=network.name, ordering=name, order_new_to_old=order,
                       classical_measurement_modes=modes, genes=net.n, circuit_qubits=circuit.num_qubits,
                       cx_total_span=sum(spans), cx_count=len(spans), expected_probabilities=terminal.tolist())
            output.write(json.dumps(row) + '\n')
            output.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    rossini = load_network(Path(__file__).resolve().parents[1] / 'examples/quantum/rossini4.json')
    modular = from_expressions({'A': 'B', 'B': 'A AND B', 'C': 'B OR D', 'D': 'C AND D'}, 'modular_control')
    with args.output.open('x', encoding='utf-8') as output:
        for network in (rossini, modular):
            benchmark(network, output)


if __name__ == '__main__':
    main()
