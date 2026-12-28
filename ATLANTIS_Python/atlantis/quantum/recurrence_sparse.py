"""Packed sparse execution for coherent circuits with clean start-register mixing."""
from time import perf_counter

import numpy as np
from qiskit.circuit import ControlledGate


def workspace_bytes(width, input_wires):
    """Conservatively bound simulator arrays, including gate and sampling temporaries."""
    words = (width+63)//64
    return (8*words+160) * (1 << input_wires)


def apply_mixer(boundary, basis, gate, wires):
    """Apply a one-wire mixing gate within the supported boundary subspace."""
    target = 1 << wires[-1]
    if gate.name == "h":
        low, high = (1, 1), (1, -1)
        scale = 1 / np.sqrt(2)
    else:
        half = float(gate.params[0]) / 2
        c, s = np.cos(half), np.sin(half)
        low, high = (c, -s), (s, c)
        scale = 1
    control = sum(1 << wire for wire in wires[:-1])
    lower = basis[(basis & (target | control)) == control]
    upper = lower | target
    a, b = boundary[lower], boundary[upper]
    boundary[lower] = scale*(low[0]*a+low[1]*b)
    boundary[upper] = scale*(high[0]*a+high[1]*b)


def apply_monomial(labels, amplitudes, name, wires, enabled):
    """Apply one reversible permutation or phase using packed multiword labels."""
    word, offset = divmod(wires[-1], 64)
    mask = np.uint64(1 << offset)
    enabled.fill(True)
    for control in wires[:-1]:
        control_word, control_offset = divmod(control, 64)
        np.logical_and(enabled, (labels[control_word] & np.uint64(1 << control_offset)) != 0,
                       out=enabled)
    if name == "z":
        np.negative(amplitudes, where=(labels[word] & mask) != 0, out=amplitudes)
    else:
        np.bitwise_xor(labels[word], mask, out=labels[word], where=enabled)


def sparse_sample(circuit, support_limit, rng, *, stats=None, time_limit=60, shots=1):
    """Propagate gate amplitudes exactly up to floating-point error and sample a basis label."""
    if type(shots) is not int or not 1 <= shots <= 4096:
        raise ValueError("Use 1-4096 terminal shots")
    if support_limit < 1 or support_limit & (support_limit-1):
        raise ValueError("Sparse boundary size must be a positive power of two")
    started = perf_counter()
    words = (circuit.num_qubits+63)//64
    basis = np.arange(support_limit, dtype=np.intp)
    boundary = np.zeros(support_limit, dtype=np.complex128)
    boundary[0] = 1
    labels = amplitudes = enabled = None
    visits = peak = boundary_peak = 0
    for item in circuit.data:
        if perf_counter()-started > time_limit:
            raise RuntimeError(f"Sparse attempt exceeded its {time_limit:g}-second CPU execution limit "
                               f"after {visits:,} support visits")
        gate = item.operation
        wires = tuple(circuit.find_bit(qubit).index for qubit in item.qubits)
        rotation = (isinstance(gate, ControlledGate) and gate.base_gate.name == "ry"
                    and gate.ctrl_state == (1 << gate.num_ctrl_qubits)-1)
        if gate.name in ("h", "ry") or rotation:
            if any((1 << wire) >= support_limit for wire in wires):
                raise ValueError("Sparse mixing is supported only on the start register")
            if labels is not None:
                if np.any(labels[1:]) or np.any(labels[0] >= support_limit):
                    raise RuntimeError("Sparse mixing encountered nonzero workspace")
                boundary.fill(0)
                boundary[labels[0].astype(np.intp)] = amplitudes
                labels = amplitudes = enabled = None
            apply_mixer(boundary, basis, gate, wires)
            visits += support_limit
            boundary_peak = max(boundary_peak, int(np.count_nonzero(boundary)))
        elif gate.name in ("x", "cx", "ccx", "z"):
            if labels is None:
                active = np.flatnonzero(boundary)
                labels = np.zeros((words, len(active)), dtype=np.uint64)
                labels[0] = active
                amplitudes = boundary[active]
                enabled = np.empty(len(active), dtype=np.bool_)
                peak = max(peak, len(active))
            apply_monomial(labels, amplitudes, gate.name, wires, enabled)
            visits += len(amplitudes)
        else:
            raise ValueError(f"Sparse recurrence execution does not support {gate.name}")

    # Global phase cancels in terminal probabilities. Indices stay distinct under permutations.
    values = boundary if labels is None else amplitudes
    weights = np.abs(values)**2
    norm = float(weights.sum())
    if not np.isclose(norm, 1, rtol=0, atol=1e-9):
        raise RuntimeError(f"Output sparse state lost normalization ({norm})")
    draws = rng.choice(len(weights), size=None if shots == 1 else shots, p=weights / norm)
    if stats is not None:
        stats.update(support_visits=visits, seconds=perf_counter()-started,
                     peak_live_entries=max(1, peak, boundary_peak), norm=norm,
                     array_bytes_bound=workspace_bytes(circuit.num_qubits, support_limit.bit_length()-1))
    def decode(row):
        if labels is None:
            return int(row)
        return sum(int(value) << (64*word) for word, value in enumerate(labels[:, row]))

    return decode(draws) if shots == 1 else tuple(map(decode, draws))
