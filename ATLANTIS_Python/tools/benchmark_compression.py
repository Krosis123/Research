"""Run one bounded GPU Schmidt-budget experiment per process (see checkpoint)."""
import argparse
import json
import math
from pathlib import Path
from time import perf_counter

import cupy as cp
import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Statevector
from qiskit.transpiler import CouplingMap

from atlantis.io import load_network
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.circuits import search_circuit
from atlantis.quantum.tensornet import terminal_measurements
from compression_pilot import BudgetExceeded, simulate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('fixture')
    parser.add_argument('policy', choices=['adaptive', 'threshold', 'fixed_cap', 'exact'])
    parser.add_argument('--cap', type=int, choices=[2, 32, 64, 128])
    args = parser.parse_args()
    pool = cp.get_default_memory_pool()
    pool.set_limit(size=512*1024**2)
    if cp.cuda.runtime.memGetInfo()[0] < 1024**3:
        raise RuntimeError('Insufficient GPU headroom')
    budget = .00001
    cycles = set()
    if args.fixture == 'rare':
        circuit = QuantumCircuit(3, 2)
        circuit.ry(2*math.asin(.01), 0)
        circuit.cx(0, 1)
        circuit.h(2)
        circuit.cx(2, 1)
        circuit.cx(2, 1)
        circuit.measure([0, 1], [0, 1])
        analytic = np.array([.9999, 0, 0, .0001])
    else:
        network = load_network(Path(__file__).resolve().parents[1]/'examples/quantum'/(args.fixture+'.json'))
        horizon = 1 if network.n == 15 else 2
        circuit, _ = search_circuit(QuantumNetwork(network), horizon, [], 0)
        states = np.array([list(format(i, f'0{network.n}b')) for i in range(2**network.n)], dtype=int)
        terminal = states
        for _ in range(horizon):
            terminal = network.step(terminal)
        width = min(network.n, 5)
        labels = terminal[:, :width] @ (1 << np.arange(width-1, -1, -1))
        analytic = np.bincount(labels, minlength=1 << width)/len(states)
        if width == network.n:
            successor = network.step(states) @ (1 << np.arange(width-1, -1, -1))
            for state in range(len(states)):
                visited = []
                while state not in visited:
                    visited.append(state)
                    state = successor[state]
                cycles.add(tuple(sorted(visited[visited.index(state):])))
    compiled = transpile(circuit, basis_gates=['u', 'cx'], coupling_map=CouplingMap.from_line(circuit.num_qubits),
                         initial_layout=list(range(circuit.num_qubits)), routing_method='basic',
                         optimization_level=0, seed_transpiler=31)
    unitary, modes = terminal_measurements(compiled)
    modes = modes[:int(math.log2(len(analytic)))]
    row = dict(fixture=args.fixture, policy=args.policy, budget=budget, qubits=unitary.num_qubits,
               cx=unitary.count_ops().get('cx', 0), gpu=cp.cuda.runtime.getDeviceProperties(0)['name'].decode(),
               precision='complex128', measured_modes=modes)
    if unitary.num_qubits <= 16:
        ref = Statevector.from_instruction(unitary).probabilities(list(reversed(modes)))
        np.testing.assert_allclose(ref, analytic, atol=1e-11, rtol=0)
        row['reference'] = 'statevector and independent analytic distribution'
    else:
        row['reference'] = 'classical exact terminal marginal'
    cap = args.cap or (2 if args.policy == 'fixed_cap' else 32)
    started = perf_counter()
    try:
        p, info = simulate(unitary, modes, policy=args.policy, budget=budget, cap=cap,
                           cutoff=.001, xp=cp)
    except BudgetExceeded as exc:
        row.update(status='rejected', reason=str(exc), seconds=perf_counter()-started)
    else:
        history = info.pop('history')
        p = np.asarray(p)
        tv = float(sum(abs(p-analytic))/2)
        if tv > info['trace_bound_estimate']+1e-9:
            raise AssertionError((tv, info))
        rare = [cycle for cycle in cycles if 0 < sum(analytic[list(cycle)]) <= .1]
        row.update(info, status='accepted' if info['within_truncation_budget'] else 'rejected',
                   tv=tv, max_error=float(max(abs(p-analytic))), probabilities=p.tolist(),
                   ideal=analytic.tolist(), cycles=[dict(states=list(map(int,c)), exact=float(sum(analytic[list(c)])),
                   approximate=float(sum(p[list(c)]))) for c in sorted(cycles)],
                   rare_cycles=len(rare), missed_rare_cycles=sum(float(sum(p[list(c)])) < 1e-12 for c in rare),
                   max_norm_drift=max(abs(h[2]) for h in history))
    row.update(cap=cap, pool_reserved_end=pool.total_bytes())
    print(json.dumps(row))


if __name__ == '__main__':
    main()
