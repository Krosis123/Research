"""Bounded dependency-cone experiments using independent classical references."""

import argparse
import itertools
import json
import math
import tracemalloc
from pathlib import Path
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit, transpile

from atlantis.expressions import from_expressions
from atlantis.io import load_network
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.circuits import search_circuit
from atlantis.quantum.ross.dependency import Limits, _cost, _emit, analyze_cones, select_evolution
from atlantis.quantum.tensornet import terminal_measurements
from benchmark_grn_ordering import gpu_marginal


def reference(network, horizon, structural):
    if network.n <= 5:
        genes = tuple(range(network.n))
    else:
        eligible = [pair for pair in itertools.combinations(range(network.n), 2)
                    if len(structural[pair[0]] | structural[pair[1]]) <= 12]
        genes = max(eligible, key=lambda p: len(structural[p[0]] | structural[p[1]]), default=())
    if not genes:
        return (), None, 0
    cone = sorted(set().union(*(structural[g] for g in genes)))
    states = np.zeros((1 << len(cone), network.n), dtype=np.uint8)
    for i, gene in enumerate(cone):
        states[:, gene] = (np.arange(len(states)) >> i) & 1
    for _ in range(horizon):
        states = network.step(states)
    labels = states[:, genes] @ (1 << np.arange(len(genes)-1, -1, -1))
    return genes, np.bincount(labels, minlength=1 << len(genes))/len(states), len(states)


def run_case(network, horizon, backend, limits):
    net = QuantumNetwork(network)
    tracemalloc.start()
    start = perf_counter()
    analysis = analyze_cones(net, horizon, limits)
    preprocessing = perf_counter()-start
    widths = [len(cone) for cone in analysis.structural]
    functional = [len(rule.inputs) if rule is not None else None for rule in analysis.rules]
    row = dict(network=network.name, genes=net.n, horizon=horizon, structural_widths=widths,
               functional_widths=functional, truth_table_entries=analysis.entries, preprocessing_s=preprocessing,
               preprocessing_python_peak_bytes=tracemalloc.get_traced_memory()[1])
    tracemalloc.stop()
    try:
        selected, method, estimates = select_evolution(net, horizon, limits=limits)
        row.update(adaptive_method=method, adaptive_width=selected.num_qubits, estimated_width_gate_units=estimates)
    except ValueError as error:
        row['adaptive_error'] = str(error)
    if None in analysis.rules or _cost(analysis.rules) > limits.gate_units:
        row['status'] = 'cone_budget_skip'
        return row
    start = perf_counter()
    oracle = QuantumCircuit(2*net.n)
    _emit(net, analysis.rules, oracle)
    search, _ = search_circuit(net, horizon, [], 0, evolution=lambda *_: oracle)
    row['construction_s'] = perf_counter()-start
    start = perf_counter()
    compiled = transpile(search, basis_gates=['u', 'cx'], optimization_level=0)
    row.update(transpilation_s=perf_counter()-start, logical_qubits=compiled.num_qubits,
               ancillas=compiled.num_ancillas, depth=compiled.depth(), gate_counts=dict(compiled.count_ops()))
    if backend == 'compile':
        row['status'] = 'compiled_only'
        return row
    genes, expected, entries = reference(network, horizon, analysis.structural)
    row.update(reference_genes=genes, independent_reference_entries=entries)
    if not genes:
        row['status'] = 'independent_reference_budget_skip'
        return row
    row['expected'] = expected.tolist()
    if backend == 'tensor':
        unitary, modes = terminal_measurements(compiled)
        row['runs'] = [gpu_marginal(unitary, tuple(modes[g] for g in genes), 'contraction', expected)]
        if compiled.num_qubits <= 10:
            row['runs'].append(gpu_marginal(unitary, tuple(modes[g] for g in genes), 'mps_uncapped', expected))
    else:
        if 48 * 2**compiled.num_qubits > 4096*1024**2:
            row['status'] = 'dense_memory_skip'
            return row
        from qiskit_aer import AerSimulator

        start = perf_counter()
        result = AerSimulator(method='statevector', device='GPU', cuStateVec_enable=True,
                              max_memory_mb=4096, max_parallel_threads=2).run(
                                  compiled, shots=4096, seed_simulator=31).result(timeout=30)
        elapsed = perf_counter()-start
        metadata = result.results[0].metadata
        if not result.success or metadata.get('device') != 'GPU' or metadata.get('cuStateVec_enable') is not True:
            raise RuntimeError(f'Unverified GPU statevector: {result.status}')
        counts = np.zeros(len(expected))
        for bits, count in result.get_counts().items():
            counts[int(''.join(bits[g] for g in genes), 2)] += count
        actual = counts / 4096
        error = float(np.max(abs(expected-actual)))
        if error > math.sqrt(math.log(2*len(expected)/0.01)/(2*4096)) or np.any(actual[expected == 0]):
            raise RuntimeError(f'Statevector marginal failed: {error}')
        row['runs'] = [dict(method='statevector_gpu', execution_s=elapsed, metadata=metadata,
                            probabilities=actual.tolist(), max_probability_error=error)]
    for run in row['runs']:
        run['rare_probability_error'] = max((abs(p-q) for p,q in zip(expected,run['probabilities'])
                                            if 0<p<=1/16), default=None)
    row['status'] = 'pass'
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('backend', choices=('tensor', 'statevector', 'compile'))
    parser.add_argument('output', type=Path)
    parser.add_argument('--yeast-followup', action='store_true')
    args = parser.parse_args()
    examples = Path(__file__).resolve().parents[1] / 'examples/quantum'
    fixtures = [load_network(examples / name) for name in
                ('rossini4.json', 'giacomantonio5.json', 'budding-yeast-taoma15.json')]
    perturbed = fixtures[-1].copy()
    perturbed.name = 'Yeast Whi5 clamped to 0'
    perturbed.clamped['Whi5'] = 0
    fixtures.append(perturbed)
    for n in (12, 20, 30):
        group = 3 if n == 12 else n
        fixtures.append(from_expressions({f'g{i}': f'g{i//group*group+(i+1)%group}'
                                          for i in range(n)}, f'sparse_{n}'))
    fixtures.append(from_expressions({f'g{i}': ' XOR '.join(f'g{j}' for j in range(10))
                                      for i in range(10)}, 'dense_10'))
    horizons = (1, 3, 5)
    limits = Limits(cone_width=8)
    if args.yeast_followup:
        fixtures = fixtures[2:4]
        horizons = (2, 3)
        limits = Limits(cone_width=11, entries=32768, seconds=8)
    with args.output.open('x', encoding='utf-8') as output:
        for network in fixtures:
            for horizon in horizons:
                row = run_case(network, horizon, args.backend, limits)
                output.write(json.dumps(row)+'\n')
                output.flush()


if __name__ == '__main__':
    main()
