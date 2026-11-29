"""Run an isolated, sequential ATLANTIS simulator pilot under WSL2."""

import argparse
import json
import math
import os
import resource
import signal
import subprocess
import sys
from pathlib import Path
from time import monotonic


BUDGET = 4096
SHOTS = 2048
NVIDIA_SMI = '/usr/lib/wsl/lib/nvidia-smi'
MODES = ('cpu', 'gpu', 'tn', 'mps_cpu', 'mps_gpu')
CHAIN_WIDTHS = (5, 10, 16, 20, 24, 26, 28, 32)


def make_circuit(family, width):
    import numpy as np
    from qiskit import QuantumCircuit

    if family == 'rossini4':
        from atlantis.io import load_network
        from atlantis.quantum.adapter import QuantumNetwork
        from atlantis.quantum.ross.circuits import search_circuit

        fixture = Path(__file__).resolve().parents[1] / 'examples/quantum/rossini4.json'
        circuit, _ = search_circuit(QuantumNetwork(load_network(fixture)), 3, [], 0)
        return circuit, {'0000': 11/16, '0011': 2/16, '1011': 1/16, '1101': 1/16, '1111': 1/16}
    circuit = QuantumCircuit(width, width)
    if family in ('chain', 'chain_capped'):
        circuit.ry(2 * math.asin(math.sqrt(1/32)), 0)
        for index in range(width - 1):
            circuit.cx(index, index + 1)
        exact = {'0' * width: 31/32, '1' * width: 1/32}
    else:
        from qiskit.quantum_info import Statevector

        rng = np.random.default_rng(73)
        for layer in range(6):
            for index in range(width):
                circuit.ry(float(rng.uniform(-math.pi, math.pi)), index)
            pairs = rng.permutation(width).reshape(-1, 2)
            for start, end in pairs:
                circuit.cx(int(start), int(end))
        exact = Statevector.from_instruction(circuit).probabilities_dict()
    circuit.measure(range(width), range(width))
    return circuit, exact


def worker(mode, family, width):
    import psutil

    from atlantis.quantum.ross.circuits import qiskit_counts
    from atlantis.quantum.tensornet import tensornet_counts

    circuit, exact = make_circuit(family, width)
    gpu = mode in ('gpu', 'tn', 'mps_gpu')
    estimate_mib = 3 * 16 * 2**width / 1024**2
    if mode in ('cpu', 'gpu'):
        available_mib = (int(subprocess.check_output([NVIDIA_SMI, '--query-gpu=memory.free',
                             '--format=csv,noheader,nounits'], text=True).splitlines()[0])
                         if gpu else psutil.virtual_memory().available / 1024**2)
        if estimate_mib > min(BUDGET, available_mib):
            print(json.dumps(dict(status='skipped', backend=mode, family=family, qubits=width,
                                  reason='3x statevector estimate exceeds available memory',
                                  estimate_mib=estimate_mib, available_mib=available_mib)))
            return
    monitor = None
    if gpu:
        baseline = int(subprocess.check_output([NVIDIA_SMI, '--query-gpu=memory.used',
                                                '--format=csv,noheader,nounits'], text=True).splitlines()[0])
        monitor = subprocess.Popen([NVIDIA_SMI, '--query-gpu=memory.used', '--format=csv,noheader,nounits',
                                    '--loop-ms=100'], stdout=subprocess.PIPE, text=True)
    try:
        options = dict(seed=73, max_memory_mb=BUDGET, max_depth=4096, max_gates=4096)
        if mode in ('tn', 'mps_gpu'):
            counts, metadata = tensornet_counts(circuit, SHOTS, mps=mode=='mps_gpu',
                                                mps_max_bond_dimension=2 if family=='chain_capped' else None,
                                                **options)
        else:
            counts, metadata = qiskit_counts(circuit, SHOTS, device='GPU' if gpu else 'CPU',
                                            method='matrix_product_state' if mode=='mps_cpu' else 'statevector', **options)
    finally:
        if monitor is not None:
            monitor.terminate()
            samples = [int(line) for line in monitor.communicate(timeout=5)[0].splitlines() if line.isdigit()]
    error = max(abs(counts.get(bits, 0)/SHOTS - exact.get(bits, 0)) for bits in counts.keys() | exact.keys())
    tolerance = math.sqrt(math.log(2 * max(len(exact), 1) / 0.01) / (2 * SHOTS))
    rare = {bits: [float(probability), counts.get(bits, 0)/SHOTS] for bits, probability in exact.items()
            if family!='scrambled' and 1e-12 < probability <= 1/16}
    result = dict(status='pass' if error<=tolerance else 'probability_mismatch', backend=mode,
                  family=family, qubits=width, genes=4 if family=='rossini4' else None,
                  evolution_history_qubits=12 if family=='rossini4' else 0,
                  shots=SHOTS, max_empirical_probability_error=float(error), error_tolerance=tolerance,
                  rare_probabilities=rare, peak_process_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                  gpu_baseline_mib=baseline if gpu else None, gpu_peak_sample_mib=max(samples) if gpu and samples else None,
                  gpu_memory_samples=len(samples) if gpu else 0, metadata=metadata)
    if family=='rossini4':
        result['attractors_observed'] = sorted(bits for bits in counts if bits in exact)
    print(json.dumps(result))


def pilot(aer_python, tensor_python, output):
    cases = [('chain', width) for width in CHAIN_WIDTHS]
    cases += [('rossini4', 16), ('scrambled', 16)]
    started = monotonic()
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]), CUDA_VISIBLE_DEVICES='0')
    with output.open('x', encoding='utf-8') as stream:
        for family, width in cases:
            for mode in MODES:
                prefix = dict(family=family, qubits=width, backend=mode)
                estimate_mib = 3 * 16 * 2**width / 1024**2
                if mode in ('cpu', 'gpu') and estimate_mib > BUDGET:
                    row = dict(**prefix, status='skipped', reason='3x statevector estimate exceeds 4 GiB',
                               estimate_mib=estimate_mib)
                elif monotonic() - started > 255:
                    row = dict(**prefix, status='skipped', reason='pilot deadline')
                else:
                    python = tensor_python if mode in ('tn', 'mps_gpu') else aer_python
                    arguments = [python, __file__, '--worker', mode, family, str(width)]
                    process = subprocess.Popen(arguments, env=env, stdout=subprocess.PIPE,
                                               stderr=subprocess.PIPE, text=True, start_new_session=True)
                    try:
                        stdout, stderr = process.communicate(timeout=35)
                        row = json.loads(stdout) if process.returncode == 0 else dict(
                            **prefix, status='error', detail=stderr.strip()[-1600:])
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.communicate()
                        row = dict(**prefix, status='timeout', limit_s=35)
                stream.write(json.dumps(row) + '\n')
                stream.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', nargs=3, metavar=('BACKEND', 'FAMILY', 'QUBITS'))
    parser.add_argument('--aer-python', default=sys.executable)
    parser.add_argument('--tensor-python')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.worker:
        mode, family, width = args.worker
        if mode not in MODES or family not in ('chain', 'chain_capped', 'scrambled', 'rossini4'):
            parser.error('Unknown backend or circuit family')
        widths = dict(chain=CHAIN_WIDTHS, chain_capped=(24, 26, 28, 32), scrambled=(16,), rossini4=(16,))
        if not width.isdecimal() or int(width) not in widths[family]:
            parser.error('Width is outside the benchmark specification for this circuit family')
        worker(mode, family, int(width))
    elif args.output and args.tensor_python:
        pilot(args.aer_python, args.tensor_python, args.output)
    else:
        parser.error('Provide --tensor-python and --output')


if __name__ == '__main__':
    main()
