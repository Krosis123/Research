"""Solution-independent cohort preparation and reversible point loading."""
from dataclasses import dataclass
from hashlib import sha256
from math import asin, sqrt

import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit.library import RYGate

MAX_ROWS = 10_000


def cohort_rows(network, size, seed, rows=None):
    """Prepare or validate only the initial-state records, retaining order and duplicates."""
    from .bnet_engine import _encoding

    if rows is not None and size is not None:
        raise ValueError("Choose a generated sample size or an explicit cohort")
    validate, draw = _encoding(network)
    if rows is None:
        if type(size) is not int or not 1 <= size <= MAX_ROWS:
            raise ValueError(f"Sample size must be 1–{MAX_ROWS:,}")
        return draw(np.random.default_rng(seed), size)
    rows = np.asarray(rows)
    if (rows.ndim != 2 or rows.shape[1] != network.n or not 1 <= len(rows) <= MAX_ROWS
            or not np.all((rows == 0) | (rows == 1))):
        raise ValueError("Cohort must contain legal binary rows in model order")
    for name, bit in network.clamped.items():
        if np.any(rows[:, network.index(name)] != bit):
            raise ValueError(f"Cohort conflicts with fixed input {name}")
    return validate(rows.astype(np.uint8, copy=True))


def cohort_digest(rows):
    return sha256(np.ascontiguousarray(rows).tobytes()).hexdigest()


@dataclass(frozen=True)
class AffineCohort:
    matrix: np.ndarray
    offset: np.ndarray
    rows: np.ndarray
    rank: int
    distinct: int
    mixing: tuple


def affine_cohort(network, size, seed, *, mix=False):
    """Draw A and b before any network evolution, on the legal Boolean product domain."""
    if type(size) is not int or not 1 <= size <= MAX_ROWS:
        raise ValueError(f"Sample size must be 1-{MAX_ROWS:,}")
    if network.metadata.get("threshold_groups"):
        raise ValueError("Affine generation requires a Boolean product domain; use the legal table loader for threshold groups")
    free = [i for i, name in enumerate(network.names) if name not in network.clamped]
    k = (size-1).bit_length()
    rng = np.random.default_rng(seed)
    matrix = rng.integers(0, 2, size=(len(free), k), dtype=np.uint8)
    offset = rng.integers(0, 2, size=len(free), dtype=np.uint8)
    bits = ((np.arange(size)[:, None] >> np.arange(k)) & 1).astype(np.uint8)
    rows = np.zeros((size, network.n), dtype=np.uint8)
    values = ((bits @ matrix.T) & 1) ^ offset
    for name, bit in network.clamped.items():
        rows[:, network.index(name)] = bit

    # Pivot rows form a projection that distinguishes exactly the same configurations.
    basis = {}
    independent = []
    for i, row in enumerate(matrix):
        mask = sum(int(bit) << j for j, bit in enumerate(row))
        while mask:
            pivot = mask.bit_length()-1
            if pivot not in basis:
                basis[pivot] = mask
                independent.append(i)
                break
            mask ^= basis[pivot]
    rank = len(independent)
    distinct = (1 << rank) if size == 1 << k else len(np.unique(values[:, independent], axis=0))
    mixing = []
    if mix:
        if len(free) < 3:
            raise ValueError("Nonlinear mixing needs at least three varying bits")
        mixer = np.random.default_rng(np.random.SeedSequence([seed, 1]))
        for _ in range(3):
            order = mixer.permutation(len(free))
            for a, b, target in order[:len(free)//3*3].reshape(-1, 3):
                values[:, target] ^= values[:, a] & values[:, b]
                mixing.append((int(a), int(b), int(target)))
    rows[:, free] = values
    return AffineCohort(matrix, offset, rows, rank, distinct, tuple(mixing))


def load_affine(width, indices, targets, cohort):
    """Write the affine image, optionally followed by a reversible output permutation."""
    circuit = QuantumCircuit(width)
    for j in np.flatnonzero(cohort.offset):
        circuit.x(targets[j])
    # Cyclic matching layers keep each control and target distinct within a layer.
    span = max(len(indices), len(targets))
    edges = sorted(np.argwhere(cohort.matrix), key=lambda edge: int(edge.sum()) % span)
    for target, index in edges:
        circuit.cx(indices[index], targets[target])
    for a, b, target in cohort.mixing:
        circuit.ccx(targets[a], targets[b], targets[target])
    return circuit


def prepare_index(width, wires, size):
    """Prepare the equal superposition of indices [0, size), with no invalid labels."""
    circuit = QuantumCircuit(width)
    if not 1 <= size <= 1 << len(wires):
        raise ValueError("Index register is too small for the cohort")

    def mix(controls, target, angle):
        if controls:
            circuit.append(RYGate(angle).control(len(controls), annotated=False), (*controls, target))
        else:
            circuit.ry(angle, target)

    def prepare(remaining, count, controls):
        if not remaining:
            return
        if count == 1 << len(remaining):
            for wire in remaining:
                if controls:
                    mix(controls, wire, np.pi/2)
                else:
                    circuit.h(wire)
            return
        *rest, top = remaining
        half = 1 << len(rest)
        if count <= half:
            prepare(rest, count, controls)
            return
        right = count-half
        mix(controls, top, 2*asin(sqrt(right/count)))
        circuit.x(top)
        prepare(rest, half, (*controls, top))
        circuit.x(top)
        prepare(rest, right, (*controls, top))

    prepare(wires, size, ())
    return circuit


def load_points(width, indices, targets, rows, selector, scratch, toggle, *, max_gates):
    """Compile a reversible XOR lookup from the ordered starting records."""
    circuit = QuantumCircuit(width)
    # A common constant XOR baseline is exact on every index, including padded labels.
    baseline = np.count_nonzero(rows, axis=0) > len(rows)//2
    differences = np.bitwise_xor(rows, baseline)
    changed = np.flatnonzero(np.any(differences, axis=1)).tolist()
    k = len(indices)
    zeros_by_row = {i: tuple(q for bit, q in enumerate(indices) if not (i >> bit) & 1)
                    for i in changed}
    ladder = max(1, 2*k-3)
    point_cost = sum(2*(len(zeros)+ladder) for zeros in zeros_by_row.values())
    prefixes = [{i >> shift for i in changed} for shift in reversed(range(k))]
    trie_cost = sum(2+2*(prefix % 2 == 0) for level in prefixes for prefix in level)
    use_trie = k > 0 and trie_cost < point_cost
    estimated = int(np.count_nonzero(baseline)+np.count_nonzero(differences))
    estimated += trie_cost if use_trie else point_cost
    if estimated > max_gates:
        raise ValueError(f"Reversible cohort loader requires {estimated:,} native gates, above {max_gates:,}")
    for q, bit in zip(targets, baseline, strict=True):
        if bit:
            circuit.x(q)

    def write_row(i, control):
        for target in np.flatnonzero(differences[i]):
            circuit.cx(control, targets[target])

    rails = (selector, *scratch)

    def visit(level, parent, prefix):
        wire = indices[k-1-level]
        control = rails[level]
        for bit in (0, 1):
            child = 2*prefix+bit
            if child not in prefixes[level]:
                continue
            if not bit:
                circuit.x(wire)
            controls = (wire,) if parent is None else (parent, wire)
            toggle(circuit, controls, control, ())
            if level+1 == k:
                write_row(child, control)
            else:
                visit(level+1, control, child)
            toggle(circuit, controls, control, ())
            if not bit:
                circuit.x(wire)

    if use_trie:
        visit(0, None, 0)
    else:
        for i, zeros in zeros_by_row.items():
            if zeros:
                circuit.x(zeros)
            toggle(circuit, indices, selector, scratch)
            write_row(i, selector)
            toggle(circuit, indices, selector, scratch)
            if zeros:
                circuit.x(zeros)
    return circuit
