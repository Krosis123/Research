"""Validate and profile reversible scratch schedules with bounded GPU runs."""

import argparse
import json
import math
import subprocess
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import numpy as np
from qiskit import transpile

from atlantis.expressions import from_expressions
from atlantis.io import load_network
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.adaptive import discover
from atlantis.quantum.ross.circuits import gene_qubit, search_circuit, time_evolution
from atlantis.quantum.ross.factored import shared_layer_evolution
from atlantis.quantum.ross.lifetime import measured_frontier, schedule_evolution
from atlantis.quantum.tensornet import terminal_measurements, tensornet_counts
from benchmark_factored import basin_statistics, truth, verify
from benchmark_grn_ordering import gpu_marginal


def emit(**row):
    print(json.dumps(row), flush=True)


def benchmark(args, network, net, oracle, trace):
    states, terminal = truth(network, 2)
    verify(oracle, net, states, terminal)
    circuit, _ = search_circuit(net, 2, [], 0, evolution=lambda *_: oracle)
    started = perf_counter()
    compiled = transpile(circuit, basis_gates=['u', 'cx'], optimization_level=0)
    compilation_s = perf_counter()-started
    profile = dict(qubits=compiled.num_qubits, peak_scratch=trace['peak_scratch'],
                   cx=compiled.count_ops().get('cx', 0), depth=compiled.depth(),
                   compilation_s=compilation_s)
    emit(kind='compile', **profile, trace=trace, verified_inputs=len(states))
    if args.mode == 'audit':
        return
    unitary, modes = terminal_measurements(compiled)
    if args.native:
        unitary = oracle.copy_empty_like()
        unitary.h(range(net.n))
        unitary.compose(oracle, inplace=True)
        modes = tuple(unitary.num_qubits-net.n+gene_qubit(net, 0, g) for g in range(net.n))
    width = min(net.n, 4) if net.n > 5 else net.n
    labels = terminal[:, :width] @ (1 << np.arange(width-1, -1, -1))
    expected = np.bincount(labels, minlength=1 << width)/len(states)
    if args.mode == 'statevector':
        if 48*2**compiled.num_qubits > 4096*1024**2:
            emit(kind='dense_budget_skip', **profile)
            return
        from qiskit_aer import AerSimulator

        simulator = AerSimulator(method='statevector', device='GPU', cuStateVec_enable=True,
                                 max_memory_mb=4096, max_parallel_threads=2)
        rows = []
        for repeat in range(3):
            started = perf_counter()
            result = simulator.run(compiled, shots=4096, seed_simulator=args.seed+repeat).result(timeout=30)
            elapsed = perf_counter()-started
            if not result.success:
                raise RuntimeError(result.status)
            meta = result.results[0].metadata
            if meta.get('device') != 'GPU' or meta.get('cuStateVec_enable') is not True:
                raise RuntimeError('Expected GPU statevector execution with cuStateVec')
            marginal = np.zeros(len(expected))
            for bits, count in result.get_counts().items():
                marginal[int(bits[:width], 2)] += count/4096
            error = float(np.max(abs(marginal-expected)))
            if error > math.sqrt(math.log(2*len(expected)/0.01)/(2*4096)) or np.any(marginal[expected == 0]):
                raise RuntimeError(f'Incorrect sampled marginal: {error}')
            row = dict(profile, backend='statevector', runtime_s=elapsed)
            rows.append(row)
            emit(kind='statevector', repeat=repeat, profile=row, max_probability_error=error, metadata=meta)
        emit(kind='profile_frontier', profiles={'statevector': measured_frontier(rows, 'statevector')})
        return
    results = []
    for repeat in range(3 if args.mode == 'marginal' else 0):
        smi = ['/usr/lib/wsl/lib/nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits']
        baseline = subprocess.check_output(smi, text=True).splitlines()[0]
        monitor = subprocess.Popen(smi+['--loop-ms=100'], stdout=subprocess.PIPE, text=True)
        try:
            for backend, method in [('contraction', 'contraction')] + (
                [('mps', 'mps_uncapped')] if unitary.num_qubits <= 16 else []
            ):
                result = gpu_marginal(unitary, modes[:width], method, expected)
                row = dict(profile, backend=backend, runtime_s=result['execution_s'],
                           pool_bytes=result['pool_reserved_bytes'],
                           max_bond=max(result['final_bonds'], default=0))
                results.append(row)
                emit(kind='marginal', repeat=repeat, outputs=width, result=result, profile=row)
        finally:
            monitor.terminate()
            values = [int(line) for line in monitor.communicate(timeout=5)[0].splitlines() if line.isdigit()]
        emit(kind='memory', repeat=repeat, baseline_mib=int(baseline),
             sampled_peak_mib=max(values, default=None), samples=len(values))
    if results:
        # Each method represents this one schedule. Repetitions remain visible in raw output.
        emit(kind='profile_frontier', profiles={m: measured_frontier(results, m)
                                               for m in ('contraction', 'mps')})
    if args.mode == 'samples':
        counts, metadata = tensornet_counts(circuit, 256, seed=args.seed, max_memory_mb=1024)
        support = {''.join(map(str, row)) for row in terminal}
        if set(counts)-support:
            raise RuntimeError('Unexpected terminal sample')
        emit(kind='samples', seed=args.seed, counts=counts, metadata=metadata,
             **basin_statistics(network, terminal, counts))


def discovery(args, net, oracle):
    started = perf_counter()
    calls = 0

    def executor(circuit, shots, **options):
        nonlocal calls
        calls += 1
        emit(kind='search_start', call=calls, shots=shots, operations=dict(circuit.count_ops()))
        counts, info = tensornet_counts(circuit, shots, **options)
        emit(kind='search_complete', call=calls, counts=counts, metadata=info)
        return counts, info

    result = discover(net, T=2, engine='cuquantum_tn', counting_mode='exact',
                      shots=128, counting_precision=3, counting_shots=128,
                      seed=args.seed, rng=np.random.default_rng(args.seed), max_rounds=3, search_retries=1,
                      stop_policy='classical_audit', circuit_executor=executor,
                      evolution=lambda *_: oracle, execution_options=dict(max_memory_mb=1024))
    row = asdict(result)
    row['cycles'] = sorted([list(map(net.as_bits, cycle)) for cycle in result.cycles])
    emit(kind='discovery_result', total_s=perf_counter()-started, result=row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', choices=('rossini4', 'giacomantonio5', 'budding-yeast-taoma15',
                                           'sparse', 'dense', 'dense_nonlinear'))
    parser.add_argument('mode', choices=('audit', 'marginal', 'samples', 'discovery', 'statevector'))
    parser.add_argument('--capacity', type=int)
    parser.add_argument('--in-order', action='store_true')
    parser.add_argument('--hybrid', action='store_true')
    parser.add_argument('--seed', type=int, default=31)
    parser.add_argument('--native', action='store_true', help='Use native reversible gates for exact marginal runs')
    parser.add_argument('--baseline-history', action='store_true', help='Use the original history builder for discovery')
    parser.add_argument('--shared-discovery', action='store_true', help='Use the previous shared-layer oracle for discovery')
    args = parser.parse_args()
    if ((args.native and args.mode != 'marginal')
            or ((args.baseline_history or args.shared_discovery) and args.mode != 'discovery')
            or (args.baseline_history and args.shared_discovery)):
        parser.error('Native gates are for marginals and alternate builders are for discovery')
    if args.fixture in ('sparse', 'dense', 'dense_nonlinear'):
        if args.fixture == 'dense_nonlinear':
            rules = {f'g{i}': ' XOR '.join(f'(g{j} AND g{(j+i+1)%8})' for j in range(7))
                     for i in range(8)}
        else:
            rules = {f'g{i}': (f'g{(i+1)%8}' if args.fixture == 'sparse' else
                               ' XOR '.join(f'g{j}' for j in range(8))) for i in range(8)}
        network = from_expressions(rules, args.fixture)
    else:
        path = Path(__file__).resolve().parents[1] / 'examples/quantum' / (args.fixture+'.json')
        network = load_network(path)
    net = QuantumNetwork(network)
    started = perf_counter()
    if args.baseline_history:
        oracle, trace = time_evolution(net, 2, relative=True), {}
    elif args.shared_discovery:
        oracle, trace = shared_layer_evolution(net, 2), {}
    else:
        oracle, trace = schedule_evolution(net, 2, capacity=args.capacity, greedy=not args.in_order,
                                           hybrid=args.hybrid)
    emit(kind='configuration', fixture=args.fixture, seed=args.seed, capacity=args.capacity,
         greedy=not args.in_order, hybrid=args.hybrid, native=args.native,
         baseline_history=args.baseline_history, shared_discovery=args.shared_discovery,
         scheduling_s=perf_counter()-started)
    if args.mode == 'discovery':
        discovery(args, net, oracle)
    else:
        benchmark(args, network, net, oracle, trace)


if __name__ == '__main__':
    main()
