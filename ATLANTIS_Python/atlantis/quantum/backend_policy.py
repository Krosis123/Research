"""Admission for ideal GPU circuits with explicitly requested readout semantics."""
from dataclasses import dataclass

from .sparse_statevector import MIB, admit_sparse, sparse_program


BACKENDS = {
    "full_vector": ("dense",),
    "exact_support": ("sparse",),
    "selected_amplitudes": ("tensor", "mps"),
    "observables": ("tensor", "mps"),
    "samples": ("sparse", "dense", "tensor", "mps"),
}


@dataclass(frozen=True)
class BackendDecision:
    backend: str
    readout: str
    estimated_bytes: int | None


def worst_case_mps_bytes(width):
    extents = [1 << min(cut, width-cut) for cut in range(width+1)]
    return 96*sum(left*right for left, right in zip(extents, extents[1:]))


def select_exact_backend(circuit, readout, memory_mib, *, requested="auto"):
    """Preserve the readout and exactness contract when admitting a backend."""
    if readout not in BACKENDS or not 1 <= memory_mib <= 4096:
        raise ValueError("Unsupported exact readout or GPU working memory")
    supported = BACKENDS[readout]
    if requested != "auto" and requested not in supported:
        raise ValueError(f"{requested} cannot provide the requested {readout} readout under this policy")
    candidates = supported if requested == "auto" else (requested,)
    width = circuit.num_qubits
    failures = []
    for backend in candidates:
        try:
            if backend == "sparse":
                program = sparse_program(circuit)
                admit_sparse(program, memory_mib)
                required = program.estimated_bytes
            elif backend == "dense":
                required = 48*(1 << width)
            elif backend == "mps":
                required = worst_case_mps_bytes(width)
            else:
                required = None  # The contraction planner admits its workspace.
            if required is not None and required > memory_mib*MIB:
                raise ValueError(f"requires an estimated {required} bytes")
            return BackendDecision(backend, readout, required)
        except ValueError as error:
            failures.append(f"{backend}: {error}")
    raise ValueError("; ".join(failures))
