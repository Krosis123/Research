"""Resource admission and terminal sampling for coherent recurrence circuits."""
from importlib.util import find_spec

import numpy as np

from .backend_policy import worst_case_mps_bytes
from .ross.circuits import qiskit_counts
from .sparse_statevector import MIB

BACKENDS = ("auto", "dense", "sparse", "mps", "tensor")
MAX_SPARSE_VISITS = 12_000_000
MAX_DENSE_VISITS = 256_000_000
MAX_ELEMENTARY = 150_000
MAX_MPS_WIRES = 20
MAX_MPS_CAMPAIGN_GATES = 100_000
MAX_TENSOR_WIRES = 22
MAX_TENSOR_GATES = 2000


def choose_backend(unitary, input_wires, memory_mib, requested, attempts, elementary_gates):
    """Admit the largest configured attempt before executing any proposal."""
    width = unitary.num_qubits
    support = 1 << input_wires
    # A conservative allowance for two Python dictionaries, contributions and sampling arrays.
    dense = 48 * (1 << width)
    sparse = 512 * support
    mps = worst_case_mps_bytes(width)
    has_aer = find_spec("qiskit_aer") is not None
    has_tensor = find_spec("cupy") is not None and find_spec("cuquantum") is not None
    budget = memory_mib * MIB
    visits = support * unitary.size() * attempts
    dense_visits = (1 << width) * elementary_gates * attempts
    dense_reason = (f'campaign bound {dense_visits:,} basis visits exceeds {MAX_DENSE_VISITS:,}'
                    if has_aer else 'requires Qiskit Aer')
    estimates = {
        "dense": (dense, has_aer and dense_visits <= MAX_DENSE_VISITS, dense_reason),
        "sparse": (sparse, visits <= MAX_SPARSE_VISITS,
                   f"campaign bound {visits:,} support visits exceeds {MAX_SPARSE_VISITS:,}"),
        "mps": (mps, has_aer and width <= MAX_MPS_WIRES and elementary_gates*attempts <= MAX_MPS_CAMPAIGN_GATES,
                f"requires Aer and at most {MAX_MPS_WIRES} wires and "
                f"{MAX_MPS_CAMPAIGN_GATES:,} elementary gates across the campaign"),
        "tensor": (None, has_tensor and width <= MAX_TENSOR_WIRES and elementary_gates <= MAX_TENSOR_GATES,
                   f"requires CuPy/cuTensorNet and at most {MAX_TENSOR_WIRES} wires and "
                   f"{MAX_TENSOR_GATES:,} elementary gates"),
    }
    candidates = ("dense", "sparse", "mps", "tensor") if requested == "auto" else (requested,)
    decisions = {}
    for backend, (needed, available, reason) in estimates.items():
        if available and needed is not None and needed > budget:
            available, reason = False, f"estimated {needed:,} bytes exceeds {budget:,} bytes"
        decisions[backend] = {"estimated_bytes": needed, "admitted": available,
                              "reason": None if available else reason}
    selected = next((backend for backend in candidates if decisions[backend]["admitted"]), None)
    return selected, decisions, visits


def sparse_sample(circuit, support_limit, rng):
    """Execute the recurrence gate set and draw one terminal Born sample."""
    amplitudes = {0: 1.0 + 0.0j}
    for item in circuit.data:
        gate = item.operation
        masks = [1 << circuit.find_bit(qubit).index for qubit in item.qubits]
        target = masks[-1]
        control = sum(masks[:-1])
        if gate.name in ("x", "cx", "ccx"):
            amplitudes = {
                label ^ target if label & control == control else label: value
                for label, value in amplitudes.items()
            }
        elif gate.name == "z":
            amplitudes = {label: -value if label & target else value
                          for label, value in amplitudes.items()}
        elif gate.name in ("h", "ry", "cry"):
            if gate.name == "h":
                h = 1 / np.sqrt(2)
                low, high = (h, h), (h, -h)
            else:
                half = float(gate.params[0]) / 2
                c, s = np.cos(half), np.sin(half)
                low, high = (c, -s), (s, c)
            updated = {}
            for label, value in amplitudes.items():
                if label & control != control:
                    updated[label] = updated.get(label, 0) + value
                    continue
                one = int(bool(label & target))
                zero_label = label & ~target
                updated[zero_label] = updated.get(zero_label, 0) + low[one] * value
                one_label = zero_label | target
                updated[one_label] = updated.get(one_label, 0) + high[one] * value
            amplitudes = {label: value for label, value in updated.items() if value != 0}
        else:
            raise ValueError(f"Sparse recurrence execution does not support {gate.name}")
        if len(amplitudes) > support_limit:
            raise RuntimeError("Live sparse support exceeded the admitted recurrence bound")
    # The circuit's global phase cancels in terminal probabilities.
    labels = tuple(amplitudes)
    weights = np.array([abs(value)**2 for value in amplitudes.values()])
    norm = weights.sum()
    if not np.isclose(norm, 1, rtol=0, atol=1e-9):
        raise RuntimeError(f"Output sparse state lost normalization ({norm})")
    return labels[int(rng.choice(len(labels), p=weights / norm))]


def sample(circuit, backend, input_wires, memory_mib, rng):
    if backend == "sparse":
        return sparse_sample(circuit, 1 << input_wires, rng)
    measured = circuit.copy()
    measured.measure_all(add_bits=True)
    seed = int(rng.integers(1, 1 << 31))
    if backend == "tensor":
        from .tensornet import tensornet_counts

        counts, _ = tensornet_counts(measured, 1, seed=seed, max_memory_mb=memory_mib,
                                    max_gates=MAX_ELEMENTARY + circuit.num_qubits + 1)
    else:
        method = "matrix_product_state" if backend == "mps" else "statevector"
        counts, _ = qiskit_counts(measured, 1, method=method, seed=seed, max_memory_mb=memory_mib,
                                 max_gates=MAX_ELEMENTARY + circuit.num_qubits + 1,
                                 mps_truncation_threshold=0.0)
    return int(next(iter(counts)), 2)
