"""Bounded classical basin counts for comparison with a completed quantum run."""
from collections import Counter
from types import SimpleNamespace

import numpy as np

from ..analysis import checkpoint
from ..basin_trajectories import batch_cycles, canonical
from ..io import network_from_dict
from ..states import all_states


def basin_reference(result, progress=None, cancel=None):
    network = network_from_dict(result['network'])
    network.require_resolved_rules()
    horizon = 256
    free = [i for i, name in enumerate(network.names) if name not in network.clamped]
    # Admit at most 4096 starts and bound total state history across all batches.
    capacity = max(1, min(4096, (16*1024**2)//(network.n*horizon)))
    states = 1 << len(free)
    exhaustive = states <= capacity
    seed = [result.get('parameters', {}).get('seed', 42), 0xB451]
    if exhaustive:
        bits = all_states(len(free)) if free else np.empty((1, 0), dtype=np.uint8)
    else:
        bits = np.random.default_rng(np.random.SeedSequence(seed)).integers(
            0, 2, size=(min(512, capacity), len(free)), dtype=np.uint8)
    starts = np.zeros((len(bits), network.n), dtype=np.uint8)
    starts[:, free] = bits

    def step(rows):
        checkpoint(None, cancel, 0, '')
        return network.step(rows)

    proxy = SimpleNamespace(step=step, names=network.names, clamped=network.clamped)
    hits = Counter()
    for offset in range(0, len(starts), 128):
        checkpoint(progress, cancel, offset/len(starts), 'Evaluating classical basin reference')
        cycles, _ = batch_cycles(proxy, starts[offset:offset+128], horizon)
        hits.update(cycles)
    unresolved = hits.pop(None, 0)
    reported = {
        canonical(np.asarray([[int(bit) for bit in row] for row in cycle], dtype=np.uint8))
        for cycle in result['cycles']
    }
    attractors = []
    for cycle, count in sorted(hits.items(), key=lambda item: (-item[1], item[0])):
        rows = [np.unpackbits(np.frombuffer(bytes.fromhex(row), dtype=np.uint8), count=network.n)
                for row in cycle]
        attractors.append(dict(cycle=[''.join(map(str, row)) for row in rows], period=len(cycle),
                               sampled_starts=count, share=count/len(starts), reported_in_quantum_run=cycle in reported))
    return dict(starts=len(starts), unresolved=unresolved, exhaustive=exhaustive, horizon=horizon,
                distribution='uniform over unfixed Boolean variables', seed=None if exhaustive else seed,
                attractors=attractors)
