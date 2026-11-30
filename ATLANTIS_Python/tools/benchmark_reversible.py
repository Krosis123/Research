"""Bounded Phase 4B comparison on the existing GPU environments."""

import argparse
import json
import math
import subprocess
from collections import Counter
from pathlib import Path
from time import perf_counter

import numpy as np
from qiskit import transpile

from atlantis.expressions import from_expressions
from atlantis.io import load_network
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.circuits import search_circuit, time_evolution
from atlantis.quantum.ross.reversible import direct_evolution, pebbled_evolution
from atlantis.quantum.tensornet import terminal_measurements
from benchmark_grn_ordering import gpu_marginal


def logical_gates(circuit):
    counts = Counter()
    for item in circuit.data:
        operation = item.operation
        if operation.num_qubits <= 2 or operation.name in ('ccx', 'rccx', 'mcx', 'rcccx'):
            counts[operation.name] += 1
        else:
            counts.update(logical_gates(operation.definition))
    return counts


def benchmark(network, horizon, compiler, backend):
    net = QuantumNetwork(network)
    start = perf_counter()
    evolution = (time_evolution(net, horizon, relative=True) if compiler is None
                 else compiler(net, horizon))
    circuit, _ = search_circuit(net, horizon, [], 0, evolution=lambda *_: evolution)
    synthesis_s = perf_counter() - start
    gates = logical_gates(circuit)
    start = perf_counter()
    compiled = transpile(circuit, basis_gates=['u', 'cx'], optimization_level=0)
    compilation_s = perf_counter() - start
    unitary, modes = terminal_measurements(compiled)
    states = np.asarray([list(net.as_bits(i)) for i in range(net.size)], dtype=np.uint8)
    for _ in range(horizon):
        states = network.step(states)
    terminal = np.bincount([int(''.join(map(str, row)), 2) for row in states], minlength=net.size)
    expected = terminal / net.size
    row = dict(network=network.name, genes=net.n, horizon=horizon,
               compiler=compiler.__name__ if compiler else 'baseline', qubits=circuit.num_qubits,
               history_qubits=(horizon-1)*net.n if compiler is None else 0,
               temporary_qubits=circuit.num_qubits-2*net.n if compiler is pebbled_evolution else 0,
               synthesis_s=synthesis_s, compilation_s=compilation_s, depth=compiled.depth(),
               one_qubit=compiled.count_ops().get('u', 0), two_qubit=compiled.count_ops().get('cx', 0),
               toffoli=gates['ccx']+gates['rccx'], higher_controlled=gates['mcx']+gates['rcccx'],
               expected=expected.tolist(), runs=[])
    if backend == 'tensor':
        methods = ('contraction', 'mps_uncapped') if row['qubits'] <= 16 else ('contraction',)
        for method in methods:
            measurement = gpu_marginal(unitary, modes, method, expected)
            measurement['rare_probability_error'] = max((abs(p-q) for p,q in zip(expected, measurement['probabilities'])
                                                         if 0<p<=1/16), default=None)
            row['runs'].append(measurement)
        if len(methods) == 1:
            row['runs'].append(dict(method='mps_uncapped', status='runtime_preflight_skip'))
    else:
        from qiskit_aer import AerSimulator

        if 3 * 16 * 2**row['qubits'] > 4 * 1024**3:
            row['runs'].append(dict(method='statevector_gpu', status='budget_skip'))
            return row
        smi = ['/usr/lib/wsl/lib/nvidia-smi', '--format=csv,noheader,nounits']
        free = int(subprocess.check_output(smi+['--query-gpu=memory.free'], text=True).splitlines()[0])
        if 3 * 16 * 2**row['qubits'] > free * 1024**2:
            row['runs'].append(dict(method='statevector_gpu', status='available_memory_skip'))
            return row
        baseline = int(subprocess.check_output(smi+['--query-gpu=memory.used'], text=True).splitlines()[0])
        monitor = subprocess.Popen(smi+['--query-gpu=memory.used', '--loop-ms=100'], stdout=subprocess.PIPE, text=True)
        try:
            start = perf_counter()
            result = AerSimulator(method='statevector', device='GPU', cuStateVec_enable=True, max_memory_mb=4096
                                  ).run(compiled, shots=4096, seed_simulator=29).result(timeout=30)
            elapsed = perf_counter() - start
        finally:
            monitor.terminate()
            samples = [int(line) for line in monitor.communicate(timeout=5)[0].splitlines() if line.isdigit()]
        if not result.success:
            raise RuntimeError(result.status)
        metadata = result.results[0].metadata
        if metadata.get('device') != 'GPU' or metadata.get('cuStateVec_enable') is not True:
            raise RuntimeError('Expected GPU statevector execution with cuStateVec')
        counts = result.get_counts()
        actual = np.asarray([counts.get(net.as_bits(i), 0)/4096 for i in range(net.size)])
        error = float(np.max(abs(actual-expected)))
        if error > math.sqrt(math.log(2*net.size/0.01)/(2*4096)) or np.any(actual[expected==0]):
            raise RuntimeError(f'GPU probability check failed: {error}')
        row['runs'].append(dict(method='statevector_gpu', execution_s=elapsed, device=metadata['device'],
                                simulated_qubits=metadata['num_qubits'], max_sample_error=error, counts=counts,
                                gpu_baseline_mib=baseline, gpu_peak_sample_mib=max(samples, default=None),
                                gpu_memory_samples=len(samples)))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('backend', choices=('tensor', 'statevector'))
    parser.add_argument('output', type=Path)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    examples = Path(__file__).resolve().parents[1] / 'examples/quantum'
    fixtures = [from_expressions({'A':'A AND B', 'B':'B'}, 'synthetic'),
                load_network(examples / 'rossini4.json'), load_network(examples / 'giacomantonio5.json')]
    completed = set()
    if args.resume:
        with args.output.open(encoding='utf-8') as previous:
            for line in previous:
                row = json.loads(line)
                completed.add((row['network'], row['horizon'], row['compiler']))
    with args.output.open('a' if args.resume else 'x', encoding='utf-8') as output:
        for network in fixtures:
            for horizon in (1, 3, 4, 5):
                for compiler in (None, direct_evolution, pebbled_evolution):
                    key = (network.name, horizon, compiler.__name__ if compiler else 'baseline')
                    if key in completed:
                        continue
                    output.write(json.dumps(benchmark(network, horizon, compiler, args.backend))+'\n')
                    output.flush()


if __name__ == '__main__':
    main()
