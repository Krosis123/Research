"""Validate the ATLANTIS GPU tensor-network path against Rossini4 ground truth."""

import json
import math
import resource
import sys
from pathlib import Path
from time import perf_counter

import cupy as cp
import numpy as np
from cuquantum.tensornet import NetworkOptions
from cuquantum.tensornet.experimental import MPSConfig, NetworkState, TNConfig
from qiskit import QuantumCircuit, transpile

from atlantis.io import load_network
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.engine import Settings, run
from atlantis.quantum.ross.circuits import qiskit_counts, search_circuit
from atlantis.quantum.tensornet import terminal_measurements, tensornet_counts


def main():
    network = load_network(Path(__file__).resolve().parents[1] / 'examples/quantum/rossini4.json')
    states = np.asarray([list(format(index, '04b')) for index in range(16)], dtype=np.uint8)
    for _ in range(3):
        states = network.step(states)
    labels = np.asarray([int(''.join(map(str, bits)), 2) for bits in states])
    expected = np.bincount(labels, minlength=16) / 16
    circuit, _ = search_circuit(QuantumNetwork(network), 3, [], 0)
    if sys.argv[1:] == ['--mps']:
        weak = QuantumCircuit(2, 2)
        weak.ry(2 * math.asin(math.sqrt(0.001)), 0)
        weak.cx(0, 1)
        weak.measure([0, 1], [0, 1])
        print(json.dumps({name: validate_gpu_mps(qc, truth) for name, qc, truth in (
            ('weak_entanglement', weak, np.asarray([0.999, 0, 0, 0.001])),
            ('rossini4', circuit, expected),
        )}, indent=2))
        return
    unitary, modes = terminal_measurements(circuit)
    started = perf_counter()
    with NetworkState.from_circuit(unitary, backend='cupy', dtype='complex128', config=TNConfig(),
                                   options=NetworkOptions(device_id=0, memory_limit='1 GiB')) as state:
        diagonal = state.compute_reduced_density_matrix(modes, diagonal=True)
        if not isinstance(diagonal, cp.ndarray) or diagonal.device.id != 0:
            raise RuntimeError('Expected the tensor-network marginal on CUDA device 0')
        probabilities = cp.asnumpy(diagonal).real.flatten()
    exact_error = float(np.max(abs(probabilities - expected)))
    if exact_error > 1e-10:
        raise RuntimeError(f'Tensor-network exact marginal error {exact_error}')
    marginal_s = perf_counter() - started
    shots = 8192
    methods = {}
    for name, executor in (('statevector_cpu', qiskit_counts), ('tensornet_gpu', tensornet_counts)):
        counts, metadata = executor(circuit, shots, seed=42, max_memory_mb=4096)
        observed = np.asarray([counts.get(format(index, '04b'), 0) / shots for index in range(16)])
        error = float(np.max(abs(observed - expected)))
        if error > 0.025:
            raise RuntimeError(f'{name} empirical marginal error {error}')
        methods[name] = dict(counts=counts, metadata=metadata, max_empirical_error=error)
    discovery = run(network, Settings(engine='cuquantum_tn', max_memory_mib=4096))
    if sorted(discovery['cycles']) != [[format(index, '04b')] for index in np.flatnonzero(expected)]:
        raise RuntimeError('Unexpected GPU tensor-network attractors')
    if discovery['status'] != 'complete_classically_certified':
        raise RuntimeError(discovery['status'])
    print(json.dumps(dict(genes=4, qubits=circuit.num_qubits, exact_marginal_gpu_s=marginal_s,
                          expected=expected.tolist(), gpu_marginal=probabilities.tolist(),
                          max_exact_error=exact_error, sampling=methods,
                          gpu_device=cp.cuda.runtime.getDeviceProperties(0)['name'].decode(),
                          process_max_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
                          discovery={key: discovery[key] for key in ('status', 'cycles', 'history')}), indent=2))


def validate_gpu_mps(circuit, expected):
    unitary, modes = terminal_measurements(transpile(circuit, basis_gates=['u', 'cx'], optimization_level=0))
    results = []
    for cap in (None, 1, 2):
        started = perf_counter()
        config = MPSConfig(max_extent=cap, mpo_application='exact')
        with NetworkState.from_circuit(unitary, backend='cupy', config=config,
                                       options=NetworkOptions(device_id=0, memory_limit='1 GiB')) as state:
            diagonal = cp.asnumpy(state.compute_reduced_density_matrix(modes, diagonal=True)).real.flatten()
            final_bonds = [int(tensor.shape[-1]) for tensor in state.compute_output_state()[:-1]]
        norm_squared = float(diagonal.sum())
        probabilities = diagonal / norm_squared
        error = float(np.max(abs(probabilities - expected)))
        if cap is None and error > 1e-10:
            raise RuntimeError(f'GPU MPS exact marginal error {error}')
        results.append(dict(bond_cap=cap, final_bonds=final_bonds, retained_norm_squared=norm_squared,
                            max_probability_error=error, probabilities=probabilities.tolist(),
                            expected=expected.tolist(), execution_s=perf_counter()-started,
                            process_max_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024))
    return results


if __name__ == '__main__':
    main()
