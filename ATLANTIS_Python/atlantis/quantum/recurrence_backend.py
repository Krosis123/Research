"""Resource admission and terminal sampling for coherent recurrence circuits."""
from importlib.util import find_spec

from qiskit import ClassicalRegister

from .backend_policy import worst_case_mps_bytes
from .recurrence_sparse import sparse_sample, workspace_bytes
from .ross.circuits import qiskit_counts
from .sparse_statevector import MIB

BACKENDS = ("auto", "dense", "sparse", "mps", "tensor")
MAX_SPARSE_VISITS = 1_500_000_000
MAX_DENSE_VISITS = 256_000_000
MAX_ELEMENTARY = 150_000
MAX_MPS_WIRES = 20
MAX_MPS_CAMPAIGN_GATES = 100_000
MAX_TENSOR_WIRES = 22
MAX_TENSOR_GATES = 2000


def choose_backend(unitary, input_wires, memory_mib, requested, attempts, elementary_gates,
                   campaign_native_gates, *, sparse_budget=MAX_SPARSE_VISITS, sparse_only=False, visit_bound=None):
    """Admit the largest configured attempt before executing any proposal."""
    width = unitary.num_qubits
    support = 1 << input_wires
    sparse = workspace_bytes(width, input_wires)
    visits = support * campaign_native_gates if visit_bound is None else visit_bound
    budget = memory_mib * MIB
    if sparse_only:
        reason = None
        if sparse > budget:
            reason = f"estimated {sparse:,} bytes exceeds {budget:,} bytes"
        elif visits > sparse_budget:
            reason = f"campaign bound {visits:,} support visits exceeds {sparse_budget:,}"
        decisions = {"sparse": dict(estimated_bytes=sparse, admitted=reason is None, reason=reason)}
        return ("sparse" if reason is None else None), decisions, visits
    dense = 48 * (1 << width)
    mps = worst_case_mps_bytes(width)
    has_aer = find_spec("qiskit_aer") is not None
    has_tensor = find_spec("cupy") is not None and find_spec("cuquantum") is not None
    dense_visits = (1 << width) * elementary_gates * attempts
    dense_reason = (f'campaign bound {dense_visits:,} basis visits exceeds {MAX_DENSE_VISITS:,}'
                    if has_aer else 'requires Qiskit Aer')
    estimates = {
        "dense": (dense, has_aer and dense_visits <= MAX_DENSE_VISITS, dense_reason),
        "sparse": (sparse, visits <= sparse_budget,
                   f"campaign bound {visits:,} support visits exceeds {sparse_budget:,}"),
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


def sample(circuit, backend, input_wires, memory_mib, rng, readout):
    """Sample the same selected quantum wires on every backend."""
    stats = {}
    if backend == "sparse":
        full_label = sparse_sample(circuit, 1 << input_wires, rng, stats=stats)
        mask = sum(1 << wire for wire in readout)
        return full_label & mask, stats
    measured = circuit.copy()
    measured.add_register(ClassicalRegister(len(readout), "witness"))
    measured.measure(readout, range(len(readout)))
    seed = int(rng.integers(1, 1 << 31))
    if backend == "tensor":
        from .tensornet import tensornet_counts

        counts, stats = tensornet_counts(measured, 1, seed=seed, max_memory_mb=memory_mib,
                                        max_gates=MAX_ELEMENTARY + len(readout))
    else:
        method = "matrix_product_state" if backend == "mps" else "statevector"
        counts, stats = qiskit_counts(measured, 1, method=method, seed=seed, max_memory_mb=memory_mib,
                                     max_gates=MAX_ELEMENTARY + len(readout), mps_truncation_threshold=0.0)
    label = int(next(iter(counts)), 2)
    return sum(((label >> bit) & 1) << wire for bit, wire in enumerate(readout)), stats
