"""Compare exact and truncated Aer CPU MPS probabilities on two small circuits."""

import json
import math
import resource
import re
import subprocess
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Statevector
from qiskit_aer import AerSimulator

from atlantis.io import load_network
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.circuits import search_circuit


def compare(circuit, measured_modes, bond_cap):
    started = perf_counter()
    compiled = transpile(circuit, basis_gates=['u', 'cx'], optimization_level=0)
    compilation_s = perf_counter() - started
    expected = Statevector.from_instruction(compiled).probabilities(measured_modes)
    compiled.save_statevector()
    backend = AerSimulator(method='matrix_product_state', device='CPU', max_parallel_threads=2,
                           matrix_product_state_max_bond_dimension=bond_cap,
                           matrix_product_state_truncation_threshold=0, mps_log_data=True)
    started = perf_counter()
    result = backend.run(compiled, shots=1).result(timeout=30)
    elapsed = perf_counter() - started
    if not result.success:
        raise RuntimeError(result.status)
    actual = result.get_statevector().probabilities(measured_modes)
    rare = [i for i, p in enumerate(expected) if 1e-12 < p <= 0.07]
    error = float(np.max(abs(expected - actual)))
    if bond_cap is None and error > 1e-10:
        raise RuntimeError('Uncapped MPS probability mismatch')
    metadata = result.results[0].metadata
    log = metadata.pop('MPS_log_data', '')
    bonds = [list(map(int, field.split())) for field in re.findall(r'BD=\[([\d ]+)\]', log)]
    discarded = [float(value) for value in re.findall(r'discarded_value=([\d.eE+-]+)', log)]
    return dict(compilation_s=compilation_s, qubits=compiled.num_qubits, bond_cap=bond_cap,
                truncation_threshold=0, execution_s=elapsed, max_probability_error=error,
                process_max_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
                rare_outcomes={format(i, f'0{len(measured_modes)}b'):[float(expected[i]), float(actual[i])]
                               for i in rare}, probabilities=actual.tolist(), metadata=metadata,
                logged_max_bond=max(map(max, bonds), default=None), logged_bond_maxima=list(map(max, bonds)),
                logged_discarded_values=discarded)


def main():
    if len(sys.argv) == 1:
        # Aer accumulates native MPS log entries within a process.
        results = {case: [json.loads(subprocess.check_output(
            [sys.executable, __file__, case, str(cap)], timeout=30)) for cap in (None, 1, 2)]
            for case in ('weak_entanglement', 'rossini4')}
        print(json.dumps(results, indent=2))
        return
    _, case, cap = sys.argv
    bond_cap = None if cap == 'None' else int(cap)
    weak = QuantumCircuit(2)
    weak.ry(2 * math.asin(math.sqrt(0.001)), 0)
    weak.cx(0, 1)
    fixture = Path(__file__).resolve().parents[1] / 'examples/quantum/rossini4.json'
    rossini, _ = search_circuit(QuantumNetwork(load_network(fixture)), 3, [], 0)
    rossini.remove_final_measurements()
    circuit, modes = (weak, [0, 1]) if case == 'weak_entanglement' else (rossini, [15, 14, 13, 12])
    print(json.dumps(compare(circuit, modes, bond_cap)))


if __name__ == '__main__':
    main()
