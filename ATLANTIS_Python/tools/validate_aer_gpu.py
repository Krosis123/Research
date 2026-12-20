"""Bounded WSL2 Aer statevector validation for ATLANTIS Phase 2A."""

import argparse
import json
import math
import platform
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit_aer import AerSimulator

from atlantis.io import load_network
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.engine import Settings, run
from atlantis.quantum.ross.circuits import search_circuit


MEMORY_MIB = 4096
SHOTS = 8192
ATOL = 1e-10
ALPHA = 0.01


def fail_unless(condition, message):
    if not condition:
        raise RuntimeError(message)


def execute(backend, circuit, shots, seed):
    fail_unless(circuit.num_qubits <= 16 and circuit.size() <= 2048, 'Smoke-test circuit limit')
    result = backend.run(circuit, shots=shots, seed_simulator=seed).result(timeout=30)
    fail_unless(result.success, str(result.status))
    metadata = result.results[0].metadata
    fail_unless(metadata.get('device') == backend.options.device, str(metadata))
    fail_unless(metadata.get('method') == 'statevector', str(metadata))
    if backend.options.device == 'GPU':
        fail_unless(metadata.get('cuStateVec_enable') is True, str(metadata))
    return result, metadata


def probability_error(counts, expected, shots):
    fail_unless(sum(counts.values()) == shots, 'Incomplete shots')
    fail_unless(set(counts) <= set(expected), f'Unexpected outcomes {counts}')
    return max(abs(counts.get(key, 0) / shots - prob) for key, prob in expected.items())


def compare(circuit, expected, cpu, gpu):
    measured = transpile(circuit, basis_gates=['u', 'cx'], optimization_level=0)
    unitary = measured.remove_final_measurements(inplace=False)
    unitary.save_statevector()
    vectors = []
    counts = []
    records = {}
    measurement_map = [
        (measured.find_bit(item.qubits[0]).index, measured.find_bit(item.clbits[0]).index)
        for item in measured.data if item.operation.name == 'measure'
    ]
    # Bonferroni across four comparisons, two devices and up to 16 bins each.
    tolerance = math.sqrt(math.log(2 * 4 * 2 * 16 / ALPHA) / (2 * SHOTS))
    for device_index, backend in enumerate((cpu, gpu)):
        device = backend.options.device
        state, state_metadata = execute(backend, unitary, 1, 71 + device_index)
        samples, count_metadata = execute(backend, measured, SHOTS, 91 + device_index)
        vector = np.asarray(state.get_statevector())
        marginal = Counter()
        for index, prob in enumerate(abs(vector) ** 2):
            bits = sum(((index >> qubit) & 1) << bit for qubit, bit in measurement_map)
            marginal[format(bits, f'0{measured.num_clbits}b')] += float(prob)
        exact_error = max(abs(marginal[k] - expected.get(k, 0)) for k in marginal.keys() | expected.keys())
        histogram = samples.get_counts()
        shot_error = probability_error(histogram, expected, SHOTS)
        fail_unless(exact_error <= ATOL and shot_error <= tolerance, f'{device} probability mismatch')
        vectors.append(vector)
        counts.append(histogram)
        records[device] = dict(counts=histogram, marginal=marginal, marginal_error=exact_error,
                               shot_error=shot_error, state_metadata=state_metadata,
                               measurement_metadata=count_metadata)
    overlap = np.vdot(*vectors)
    amplitude_error = float(np.max(abs(vectors[0] - vectors[1] * np.exp(-1j * np.angle(overlap)))))
    pair_error = max(abs(counts[0].get(k, 0) - counts[1].get(k, 0)) / SHOTS for k in expected)
    fail_unless(amplitude_error <= ATOL and pair_error <= 2 * tolerance, 'CPU/GPU parity failed')
    return dict(qubits=circuit.num_qubits, depth=measured.depth(), expected=expected,
                amplitude_error=amplitude_error, cpu_gpu_shot_error=pair_error,
                shot_tolerance=tolerance, devices=records)


def toy_circuits():
    bell = QuantumCircuit(2, 2)
    bell.h(0)
    bell.cx(0, 1)
    bell.measure(range(2), range(2))
    ghz = QuantumCircuit(3, 3)
    ghz.h(0)
    ghz.cx(0, 1)
    ghz.cx(1, 2)
    ghz.measure(range(3), range(3))
    interference = QuantumCircuit(1, 1)
    interference.h(0)
    interference.p(math.pi / 3, 0)
    interference.h(0)
    interference.measure(0, 0)
    return (
        ('bell', bell, {'00': 0.5, '11': 0.5}),
        ('ghz', ghz, {'000': 0.5, '111': 0.5}),
        ('interference', interference, {'0': 0.75, '1': 0.25}),
    )


def validate_atlantis(cpu, gpu):
    fixture = Path(__file__).resolve().parents[1] / 'examples/quantum/rossini4.json'
    network = load_network(fixture)
    horizon = 3
    terminal = np.asarray([list(format(i, '04b')) for i in range(16)], dtype=np.uint8)
    for _ in range(horizon):
        terminal = network.step(terminal)
    basins = Counter(''.join(map(str, row)) for row in terminal)
    fail_unless(np.array_equal(network.step(terminal), terminal), 'Fixture horizon must reach fixed points')
    expected = {state: size / 16 for state, size in basins.items()}
    circuit, _ = search_circuit(QuantumNetwork(network), horizon, [], 0)
    comparison = compare(circuit, expected, cpu, gpu)

    def executor(qc, shots, *, method, seed, max_depth, max_gates, max_memory_mb,
                 noise_probability):
        fail_unless(method == 'statevector' and not noise_probability, 'Expected ideal statevector')
        fail_unless(max_memory_mb == MEMORY_MIB, 'Unexpected memory budget')
        compiled = transpile(qc, basis_gates=['u', 'cx'], optimization_level=0, seed_transpiler=seed)
        fail_unless(compiled.depth() <= max_depth and compiled.size() <= max_gates, 'Compilation budget')
        result, metadata = execute(gpu, compiled, shots, seed)
        return result.get_counts(), dict(compiled_depth=compiled.depth(), compiled_size=compiled.size(),
                                         compiled_2q_count=compiled.count_ops().get('cx', 0),
                                         aer_metadata=metadata)

    settings = Settings(T=horizon, engine='aer', shots=256, max_rounds=6,
                        max_memory_mib=MEMORY_MIB, timeout_seconds=60)
    runs = {}
    for device, injected in (('CPU', None), ('GPU', executor)):
        result = run(network, settings, circuit_executor=injected)
        fail_unless(sorted(result['cycles']) == [[key] for key in sorted(basins)], f'{device} attractors')
        fail_unless(result['status'] == 'complete_classically_certified', f'{device} coverage')
        runs[device] = dict(status=result['status'], cycles=result['cycles'], history=result['history'])
    return dict(comparison=comparison, classical_basin_sizes=basins, discovery=runs)


def gpu_activity_probe(gpu):
    circuit = QuantumCircuit(16)
    for _ in range(24):
        for qubit in range(16):
            circuit.ry(0.23, qubit)
        for qubit in range(15):
            circuit.cx(qubit, qubit + 1)
    circuit.save_statevector()
    utc_started = datetime.now(UTC).isoformat()
    started = monotonic()
    runs = 0
    while runs < 120 and monotonic() - started < 6:
        _, metadata = execute(gpu, circuit, 1, 111)
        runs += 1
    return dict(runs=runs, elapsed_seconds=monotonic() - started, metadata=metadata,
                utc_started=utc_started, utc_finished=datetime.now(UTC).isoformat())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--activity-probe', action='store_true', help='Run bounded utilization probe only')
    args = parser.parse_args()
    common = dict(method='statevector', precision='double', max_memory_mb=MEMORY_MIB,
                  max_parallel_threads=2, fusion_enable=False)
    cpu = AerSimulator(device='CPU', **common)
    devices = cpu.available_devices()
    fail_unless('GPU' in devices, f'Aer GPU unavailable: {devices}')
    gpu = AerSimulator(device='GPU', cuStateVec_enable=True, **common)
    report = dict(python=platform.python_version(), aer_version=gpu.configuration().backend_version,
                  available_devices=devices, gpu_options=dict(gpu.options), seed_state=[71, 72],
                  seed_shots=[91, 92], shots=SHOTS, alpha=ALPHA, amplitude_atol=ATOL)
    if args.activity_probe:
        report['activity_probe'] = gpu_activity_probe(gpu)
    else:
        report['toy_circuits'] = {name: compare(circuit, truth, cpu, gpu)
                                  for name, circuit, truth in toy_circuits()}
        report['atlantis'] = validate_atlantis(cpu, gpu)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
