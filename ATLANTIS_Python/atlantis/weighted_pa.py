"""Weighted stochastic PA on classical NVIDIA CUDA, separate from circuit discovery."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import numpy as np

from .analysis import (checkpoint, evolve_probabilities, node_on_probabilities,
                       state_space_pruning, validate_weighted_pa)
from .io import parse_rows, weighted_from_rows
from .model import Network, boolean_states
from .states import all_states
from .tison import decode

MAX_STATES = 4096
MAX_NODES = 128
MIB = 1024**2


def weighted_network(data, filename):
    """Read original ATLANTIS matrices or the official TISON weighted edge list."""
    name = Path(filename).stem
    rows = parse_rows(decode(data))
    if not rows:
        raise ValueError("Weighted file is empty")
    if rows[-1] == ["Weight Based"]:
        separators = [i for i, row in enumerate(rows) if not any(row)]
        if len(separators) != 3 or separators[-1] != len(rows)-2:
            raise ValueError("Malformed TISON weighted sections")
        first, second, third = separators
        nodes = rows[:first]
        if not 1 <= len(nodes) <= MAX_NODES or any(len(row) != 2 or not row[0] for row in nodes):
            raise ValueError("TISON weighted nodes require a name and basal value")
        names, basal = zip(*nodes)
        index = {node: i for i, node in enumerate(names)}
        if len(index) != len(names):
            raise ValueError("Repeated weighted node")
        weights = np.zeros((len(nodes), len(nodes)))
        seen = set()
        for row in rows[first+1:second]:
            if len(row) != 3 or row[0] not in index or row[2] not in index:
                raise ValueError("Weighted edges use source,weight,target with declared nodes")
            source, weight, target = row
            edge = index[source], index[target]
            if edge in seen:
                raise ValueError("Repeated weighted edge")
            seen.add(edge)
            weights[edge] = float(weight)
        for row in rows[second+1:third]:
            if len(row) not in (4, 5) or row[0] not in index or not all(np.isfinite(float(x)) for x in row[1:-1]):
                raise ValueError("Invalid TISON weighted drawing metadata")
        net = Network(list(names), weights, np.asarray(basal, dtype=float), name=name)
        format_name = "tison_weighted"
    else:
        count = len(rows[0]) - 1
        if (not 1 <= count <= MAX_NODES or not rows[0]
                or len(rows) < count+2 or any(len(row) != count+1 for row in rows[1:count+1])
                or [row[0] for row in rows[1:count+1]] != rows[0][1:]):
            raise ValueError("Expected an ATLANTIS weighted matrix with matching row and column names")
        net = weighted_from_rows(rows, name)
        format_name = "atlantis_weighted"
    net.metadata["source"] = {"format": format_name, "sha256": sha256(data).hexdigest()}
    return net


@dataclass(frozen=True)
class WeightedGPUResult:
    states: np.ndarray
    probabilities: np.ndarray
    iterations: int
    converged: bool
    residual: float
    runtime_seconds: float
    pool_reserved_bytes: int
    transition: np.ndarray | None = None


def weighted_cuda(network, states=None, *, noise=5., degradation=.001, max_steps=1000,
                  error=1e-8, prune=False, memory_mib=128, progress=None, cancel=None,
                  return_transition=False):
    """Assemble transition products and evolve the probability vector in GPU FP64."""
    started = perf_counter()
    validate_weighted_pa(network, noise, degradation)
    if not 1 <= max_steps <= 2000 or error < 0 or not np.isfinite(error):
        raise ValueError("Invalid weighted PA iteration or precision setting")
    if not 1 <= network.n <= MAX_NODES:
        raise ValueError(f"Weighted PA supports at most {MAX_NODES} nodes")
    if states is None:
        if 1 << network.n > MAX_STATES:
            raise MemoryError(f"Full state space exceeds {MAX_STATES} states. Supply an explicit state CSV.")
        states = all_states(network.n)
    states = boolean_states(states, network.n)
    if not 1 <= len(states) <= MAX_STATES:
        raise MemoryError(f"Weighted PA requires 1–{MAX_STATES} input states")
    if len(np.unique(states, axis=0)) != len(states):
        raise ValueError("Weighted PA state rows must be distinct")
    if prune:
        states = state_space_pruning(network, states)
    count = len(states)
    allocation = 8 * count**2 + 9 * count * network.n + 64 * count + 2 * MIB
    if allocation > memory_mib * MIB:
        raise MemoryError("Weighted PA transition and workspace exceed the requested GPU budget")
    checkpoint(progress, cancel, .05, "Computing weighted node probabilities")
    on = node_on_probabilities(network, states, noise, degradation)
    if not np.isfinite(on).all():
        raise ValueError("Weighted node probabilities are nonfinite")
    import cupy as cp

    if cp.cuda.runtime.getDeviceCount() != 1:
        raise RuntimeError("Weighted PA requires exactly one visible NVIDIA GPU")
    with cp.cuda.Device(0):
        pool = cp.cuda.MemoryPool()
        pool.set_limit(size=memory_mib * MIB)
        kernel = cp.ElementwiseKernel(
            "raw uint8 states, raw float64 on, int32 n, int32 count",
            "float64 probability",
            """
            const long long from = (i / count) * n;
            const long long to = (i % count) * n;
            double product = 1.0;
            for (int node = 0; node < n; ++node) {
                const double p = on[from + node];
                product *= states[to + node] ? p : 1.0 - p;
            }
            probability = product;
            """, "atlantis_weighted_transition",
        )
        try:
            with cp.cuda.using_allocator(pool.malloc):
                # Matrix orientation is T[source, destination].
                gpu_states, gpu_on = cp.asarray(states), cp.asarray(on)
                transition = kernel(gpu_states, gpu_on, np.int32(network.n), np.int32(count),
                                    size=count**2).reshape(count, count)
                sums = transition.sum(axis=1)
                if bool(cp.any(sums > 1 + 1e-12)):
                    raise ValueError("Weighted transition rows exceed probability one")
                checkpoint(progress, cancel, .25, "GPU transition matrix assembled")
                last_progress = 0.

                def update(fraction, message):
                    nonlocal last_progress
                    if fraction - last_progress >= .025 or fraction == 1.:
                        last_progress = fraction
                        checkpoint(progress, None, .25 + .7 * fraction, message)

                probabilities, steps, converged = evolve_probabilities(
                    transition, sums, max_steps, error, update, cancel, array=cp)
                residual = float(cp.max(cp.abs(transition.T @ probabilities - probabilities * sums)))
                result = cp.asnumpy(probabilities)
                matrix = cp.asnumpy(transition) if return_transition else None
                if (not np.isfinite(result).all() or np.any(result < -1e-12)
                        or not np.isclose(result.sum(), 1, atol=1e-11, rtol=0)):
                    raise RuntimeError("Weighted PA failed probability conservation or nonnegativity")
        except cp.cuda.memory.OutOfMemoryError as error:
            raise MemoryError("GPU allocation exceeded the weighted PA budget") from error
        elapsed = perf_counter() - started
        return WeightedGPUResult(states, result, steps, converged, residual, elapsed, pool.total_bytes(), matrix)
