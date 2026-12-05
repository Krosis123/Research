"""Independent bounded classical controls for the Phase 11A study."""
from dataclasses import dataclass
from time import perf_counter

import networkx as nx
import numpy as np

from atlantis.feedback import evaluate_rule


def bits(labels, width):
    labels = np.asarray(labels, dtype=np.int64)
    return ((labels[..., None] >> np.arange(width)) & 1).astype(np.uint8)


def encode(row):
    return sum(int(v) << i for i, v in enumerate(row))


def canonical(frames):
    rows = tuple(tuple(map(int, row)) for row in frames)
    start = rows.index(min(rows))
    return rows[start:] + rows[:start]


def divisors(period):
    return [d for d in range(1, period + 1) if period % d == 0]


@dataclass(frozen=True)
class BinaryTable:
    """Exact original-rule transition table over a declared held context."""

    dynamic: tuple
    states: np.ndarray
    successor: np.ndarray

    @classmethod
    def build(cls, network, fixed, max_bits=16):
        dynamic = tuple(g for g in range(network.n) if g not in fixed)
        if len(dynamic) > max_bits:
            raise ValueError("Full-state independent reference exceeds its width cap")
        states = np.zeros((1 << len(dynamic), network.n), dtype=np.uint8)
        states[:, dynamic] = bits(np.arange(len(states)), len(dynamic))
        for gene, bit in fixed.items():
            states[:, gene] = bit
        updated = network.step(states.copy())
        if any(np.any(updated[:, gene] != bit) for gene, bit in fixed.items()):
            raise ValueError("Fixed inputs must be preserved by the original update")
        return cls(dynamic, states, updated[:, dynamic] @ (1 << np.arange(len(dynamic))))

    def exact_period(self, period):
        labels = np.arange(len(self.states))
        first_return = np.zeros(len(labels), dtype=np.int16)
        current = labels
        for t in range(1, period + 1):
            current = self.successor[current]
            first_return[(current == labels) & (first_return == 0)] = t
        marked = np.flatnonzero(first_return == period)
        paths = {}
        for label in marked:
            if int(label) in paths:
                continue
            orbit = [int(label)]
            for _ in range(period - 1):
                orbit.append(int(self.successor[orbit[-1]]))
            cycle = canonical(self.states[orbit])
            paths.update(dict.fromkeys(orbit, cycle))
        return paths


def gf2_space(rows, width):
    """Return a particular point and nullspace basis, or None on inconsistency."""
    rows = list(rows)
    rank = 0
    pivots = []
    mask = (1 << width) - 1
    for bit in range(width):
        pivot = next((i for i in range(rank, len(rows)) if rows[i] & (1 << bit)), None)
        if pivot is None:
            continue
        rows[rank], rows[pivot] = rows[pivot], rows[rank]
        for i, value in enumerate(rows):
            if i != rank and value & (1 << bit):
                rows[i] ^= rows[rank]
        rank += 1
        pivots.append(bit)
    if any(row == 1 << width for row in rows):
        return None
    particular = sum((row >> width) << bit for row, bit in zip(rows, pivots))
    free = [bit for bit in range(width) if bit not in pivots]
    basis = tuple((1 << bit) | sum(((row >> bit) & 1) << pivot
                    for row, pivot in zip(rows, pivots)) for bit in free)
    assert all(row & mask for row in rows[:rank])
    return particular, basis


def affine_map(network, fixed, max_fanin=12):
    """Recognize affine rules exactly via bounded local truth tables."""
    dynamic = tuple(g for g in range(network.n) if g not in fixed)
    coordinate = {g: i for i, g in enumerate(dynamic)}
    rows = []
    degrees = []
    for gene in dynamic:
        rule = network.rules[gene]
        parents = tuple(g for g in ([gene] if rule is None else rule.sources) if g not in fixed)
        if len(parents) > max_fanin:
            raise ValueError("Rule support exceeds exact affine recognition cap")
        labels = np.arange(1 << len(parents))
        local = bits(labels, len(parents))
        states = np.zeros((len(labels), network.n), dtype=np.uint8)
        states[:, parents] = local
        for g, value in fixed.items():
            states[:, g] = value
        truth = np.asarray(evaluate_rule(network, gene, states), dtype=np.uint8)
        anf = truth.copy()
        for i in range(len(parents)):
            on = labels[(labels >> i) & 1 == 1]
            anf[on] ^= anf[on ^ (1 << i)]
        degree = max((int(j).bit_count() for j in np.flatnonzero(anf)), default=0)
        degrees.append(degree)
        rows.append((int(anf[0]) << len(dynamic)) |
                    sum(int(anf[1 << i]) << coordinate[g] for i, g in enumerate(parents)))
    return tuple(rows), max(degrees, default=0)


def affine_period(network, fixed, period, *, list_bits=12):
    began = perf_counter()
    rows, degree = affine_map(network, fixed)
    recognition = perf_counter() - began
    if degree > 1:
        return dict(status="non_affine", max_rule_degree=degree, recognition_s=recognition)
    width = len(rows)
    offset = 1 << width
    identity = tuple(1 << i for i in range(width))
    current = identity
    counts = {}
    exact = {}
    for lag in range(1, period + 1):
        combined = []
        for row in rows:
            value = row & offset
            variables = row & (offset - 1)
            while variables:
                bit = variables & -variables
                value ^= current[bit.bit_length() - 1]
                variables ^= bit
            combined.append(value)
        current = tuple(combined)
        if period % lag == 0:
            solution = gf2_space((a ^ b for a, b in zip(current, identity)), width)
            counts[lag] = 0 if solution is None else 1 << len(solution[1])
            exact[lag] = counts[lag] - sum(n for d, n in exact.items() if lag % d == 0)
    counted = perf_counter()
    candidates = None
    if not exact[period]:
        candidates = []
    elif solution is not None and len(solution[1]) <= list_bits:
        point, basis = solution
        values = [point]
        for direction in basis:
            values += [value ^ direction for value in values]
        shorter = _proper_return_systems(rows, period)
        candidates = [label for label in values if not any(
            all(((row & label).bit_count() & 1) == (row >> width) for row in system)
            for system in shorter)]
        assert len(candidates) == exact[period]
    return dict(status="exact_affine", max_rule_degree=degree, dynamic=width,
                fixed_counts=counts, exact_counts=exact, exact_points=exact[period],
                cycles=exact[period] // period, exact_labels=sorted(candidates) if candidates is not None else None,
                recognition_s=recognition, counting_s=counted-began-recognition,
                witness_filter_s=perf_counter()-counted)


def _proper_return_systems(rows, period):
    """The bounded listing path uses the original affine point dynamics."""
    width = len(rows)
    systems = []
    for lag in divisors(period)[:-1]:
        current = tuple(1 << i for i in range(width))
        for _ in range(lag):
            updated = []
            for row in rows:
                value = row & (1 << width)
                for i, old in enumerate(current):
                    if (row >> i) & 1:
                        value ^= old
                updated.append(value)
            current = tuple(updated)
        systems.append(tuple(row ^ (1 << i) for i, row in enumerate(current)))
    return systems


def projected_labels(paths, plan, period):
    """Label the same full-state witnesses in the phase-expanded coordinate order."""
    return {encode(bit for row in np.roll(cycle, shift, axis=0) for bit in row[list(plan.feedback)])
            for cycle in set(paths.values()) for shift in range(period)}


def verify_lift(table, plan, period, expected, max_bits=13):
    width = len(plan.feedback) * period
    if width > max_bits:
        return dict(status="width_guard", trace_bits=width)
    started = perf_counter()
    size = len(table.states)
    image = table.states[table.successor]
    kept = set(table.dynamic) - set(plan.feedback)
    dependencies = {
        g: tuple(j for i, j in enumerate(table.dynamic)
                 if np.any(image[:, g] != image[np.arange(size) ^ (1 << i), g]))
        for g in table.dynamic
    }
    expanded = nx.DiGraph()
    expanded.add_nodes_from((t, g) for t in range(period) for g in kept)
    for t, g in tuple(expanded):
        expanded.add_edges_from((((t-1) % period, j), (t, g)) for j in dependencies[g] if j in kept)
    labels = np.arange(1 << width)
    shape = (len(labels), period, len(plan.feedback))
    traces = bits(labels, width).reshape(shape)
    frames = np.zeros((len(labels), period, plan.network.n), dtype=np.uint8)
    frames[..., plan.feedback] = traces
    for g, bit in plan.fixed.items():
        frames[..., g] = bit
    shifts = 1 << np.arange(len(table.dynamic))
    for t, g in nx.topological_sort(expanded):
        old = frames[:, (t-1) % period, :]
        frames[:, t, g] = image[old[:, table.dynamic] @ shifts, g]
    actual_successors = image[frames[..., table.dynamic] @ shifts]
    closed = np.all(actual_successors == np.roll(frames, -1, axis=1), axis=(1, 2))
    exact = closed.copy()
    for lag in divisors(period)[:-1]:
        exact &= np.any(frames[:, 0, :] != frames[:, lag, :], axis=1)
    prior_frames, prior_closed = plan.reconstruct(traces)
    np.testing.assert_array_equal(frames, prior_frames)
    np.testing.assert_array_equal(closed, prior_closed)
    assert set(map(int, labels[exact])) == expected
    return dict(status="checked", trace_bits=width, labels=len(labels), closed=int(closed.sum()),
                exact=int(exact.sum()), seconds=perf_counter()-started)
