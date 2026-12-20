"""Shared exact synchronous batch trajectory tracing."""
import numpy as np


def canonical(rows):
    keys = tuple(np.packbits(state).tobytes().hex() for state in rows)
    i = keys.index(min(keys))
    return keys[i:]+keys[:i]


def batch_cycles(network, starts, horizon):
    """Track each path separately while vectorizing synchronous transitions."""
    cycles, updates, _ = batch_cycle_details(network, starts, horizon)
    return cycles, updates


def batch_cycle_details(network, starts, horizon):
    """Also report transient lengths for resolved paths, or None when censored."""
    starts = starts.copy()
    for label, value in network.clamped.items():
        starts[:, network.names.index(label)] = value
    history = [[state.copy()] for state in starts]
    seen = [{state.tobytes(): 0} for state in starts]
    cycles = [None]*len(starts)
    entries = [None]*len(starts)
    active = np.arange(len(starts))
    current = starts
    updates = 0
    for _ in range(horizon):
        if not len(active):
            break
        following = network.step(current)
        updates += len(active)
        continuing = []
        for i, state in enumerate(following):
            label = active[i]
            key = state.tobytes()
            first = seen[label].get(key)
            if first is None:
                continuing.append(i)
                seen[label][key] = len(history[label])
                history[label].append(state.copy())
            else:
                cycles[label] = canonical(history[label][first:])
                entries[label] = first
        active = active[continuing]
        current = following[continuing]
    return cycles, updates, entries
