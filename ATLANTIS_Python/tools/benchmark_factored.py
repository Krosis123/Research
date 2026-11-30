"""Phase 4C.2 compile audit and bounded GPU contraction experiments."""

import argparse
import json
from functools import partial
from pathlib import Path

import numpy as np
from qiskit import transpile

from atlantis.io import load_network
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.circuits import gene_qubit, search_circuit, time_evolution
from atlantis.quantum.ross.dependency import Limits, analyze_cones, cone_evolution
from atlantis.quantum.ross.factored import factored_evolution, pareto_evolutions, shared_layer_evolution
from atlantis.quantum.ross.reversible import direct_evolution, pebbled_evolution
from atlantis.quantum.tensornet import terminal_measurements
from benchmark_grn_ordering import gpu_marginal


LIMITS = Limits(cone_width=11, entries=32768, seconds=8)


def builders():
    return dict(history=time_evolution, global_direct=direct_evolution,
                cone=partial(cone_evolution, limits=LIMITS), pebbled=pebbled_evolution,
                factored=partial(factored_evolution, limits=LIMITS), shared=shared_layer_evolution)


def truth(network, horizon):
    states = np.asarray([list(format(i, f'0{network.n}b')) for i in range(1 << network.n)], dtype=np.uint8)
    terminal = states
    for _ in range(horizon):
        terminal = network.step(terminal)
    return states, terminal


def verify(circuit, net, states, terminal):
    bits = np.zeros((len(states), circuit.num_qubits), dtype=bool)
    wires = [gene_qubit(net, 0, g) for g in range(net.n)]
    bits[:, wires] = states
    for item in circuit.data:
        if item.operation.name not in ('x', 'cx', 'ccx', 'mcx'):
            raise RuntimeError(f'Unverified permutation gate {item.operation.name}')
        indices = [circuit.find_bit(q).index for q in item.qubits]
        bits[:, indices[-1]] ^= bits[:, indices[:-1]].all(axis=1)
    np.testing.assert_array_equal(bits[:, wires], states)
    np.testing.assert_array_equal(bits[:, circuit.num_qubits-1:circuit.num_qubits-net.n-1:-1], terminal)
    if bits[:, net.n:-net.n].any():
        raise RuntimeError('Workspace was not cleaned')


def basin_statistics(network, terminal, counts):
    cycles = {}
    for row in np.unique(terminal, axis=0):
        state = ''.join(map(str, row))
        path = []
        current = state
        while current not in path:
            path.append(current)
            current = ''.join(map(str, network.step([[int(bit) for bit in current]])[0]))
        cycle = path[path.index(current):]
        index = cycle.index(min(cycle))
        cycles[state] = tuple(cycle[index:]+cycle[:index])
    expected = {}
    observed = {}
    for row in terminal:
        label = ','.join(cycles[''.join(map(str, row))])
        expected[label] = expected.get(label, 0)+1
    discovered = set()
    for state, count in counts.items():
        cycle = cycles[state]
        label = ','.join(cycle)
        observed[label] = observed.get(label, 0)+count
        if state in cycle:
            discovered.add(label)
    return dict(expected_basin_counts=expected, observed_basin_counts=observed,
                observed_on_cycle=sorted(discovered),
                max_basin_probability_error=max(abs(n/len(terminal)-observed.get(k, 0)/sum(counts.values()))
                                                for k,n in expected.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', choices=('rossini4', 'giacomantonio5', 'budding-yeast-taoma15'))
    parser.add_argument('horizon', type=int, choices=(1, 2))
    parser.add_argument('method', choices=('audit', *builders()))
    parser.add_argument('--samples', action='store_true')
    parser.add_argument('--samples-only', action='store_true')
    args = parser.parse_args()
    network = load_network(Path(__file__).resolve().parents[1] / f'examples/quantum/{args.fixture}.json')
    net = QuantumNetwork(network)
    states, terminal = truth(network, args.horizon)
    alternatives = builders()
    if args.method == 'audit':
        for name, builder in alternatives.items():
            builder.__name__ = name
        frontier, rows = pareto_evolutions(net, args.horizon, builders=tuple(alternatives.values()), dense=False)
        analysis = analyze_cones(net, args.horizon, LIMITS)
        rules = [r for r in analysis.rules if r is not None]
        terms = [frozenset(g for j,g in enumerate(r.inputs) if t & (1 << j)) for r in rules for t in r.anf_terms]
        for name in ('factored', 'shared'):
            if name == 'shared' and args.horizon != 2:
                continue
            verify(alternatives[name](net, args.horizon), net, states, terminal)
        for row in rows:
            if 'width' not in row:
                continue
            search, _ = search_circuit(net, args.horizon, [], 0, evolution=alternatives[row['method']])
            measured = transpile(search, basis_gates=['u', 'cx'], optimization_level=0)
            row.update(search_cx=measured.count_ops().get('cx', 0), search_depth=measured.depth())
        print(json.dumps(dict(fixture=args.fixture, horizon=args.horizon, candidates=rows,
                              frontier=list(frontier), exact_inputs=len(states), cone_terms=len(terms),
                              unique_terms=len(set(terms)), terms_degree_3_plus=sum(len(t)>=3 for t in terms))))
        return
    circuit, _ = search_circuit(net, args.horizon, [], 0, evolution=alternatives[args.method])
    compiled = transpile(circuit, basis_gates=['u', 'cx'], optimization_level=0)
    unitary, modes = terminal_measurements(compiled)
    size = min(4, net.n) if net.n > 5 else net.n
    labels = terminal[:, :size] @ (1 << np.arange(size-1, -1, -1))
    expected = np.bincount(labels, minlength=1 << size)/len(states)
    for repetition in range(0 if args.samples_only else 3):
        row = gpu_marginal(unitary, modes[:size], 'contraction', expected)
        if unitary.num_qubits <= 16:
            mps = gpu_marginal(unitary, modes[:size], 'mps_uncapped', expected)
            row['mps'] = mps
        row.update(fixture=args.fixture, horizon=args.horizon, builder=args.method, repetition=repetition,
                   qubits=unitary.num_qubits, outputs=size, expected=expected.tolist(),
                   rare_error=max((abs(a-b) for a,b in zip(expected,row['probabilities']) if 0<a<=1/16), default=None))
        print(json.dumps(row), flush=True)
    if args.samples or args.samples_only:
        from atlantis.quantum.tensornet import tensornet_counts

        counts, metadata = tensornet_counts(circuit, 1024, seed=31)
        labels = terminal @ (1 << np.arange(net.n-1, -1, -1))
        support = set(labels)
        if any(int(bits, 2) not in support for bits in counts):
            raise RuntimeError('Sampled terminal state outside the independent reference support')
        print(json.dumps(dict(fixture=args.fixture, horizon=args.horizon, builder=args.method,
                              full_terminal_samples=counts, metadata=metadata,
                              **basin_statistics(network, terminal, counts))), flush=True)


if __name__ == '__main__':
    main()
