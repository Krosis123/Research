"""Shared exact synchronous batch trajectory tracing."""
from hashlib import sha256

import numpy as np


def canonical(rows):
    keys = tuple(np.packbits(state).tobytes().hex() for state in rows)
    i = keys.index(min(keys))
    return keys[i:]+keys[:i]


def attractor_id(rows):
    """Stable cycle label across rotations, sort orders and cohort prefixes."""
    states = np.asarray(rows, dtype=np.uint8)
    key = f"{states.shape[1]}:" + ":".join(canonical(states))
    return "A-" + sha256(key.encode("ascii")).hexdigest()[:10]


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

def archived_cycle_details(network, starts, horizon, step, stop_errors):
    """Trace a supplied cohort with bounded bit-packed state history."""
    history = np.empty((horizon+1, len(starts), (starts.shape[1]+7)//8), dtype=np.uint8)
    history[0] = np.packbits(starts, axis=1)
    cycles = [None]*len(starts)
    entries = [None]*len(starts)
    active = np.arange(len(starts))
    current = starts
    updates = ticks = 0
    stopped = None
    for tick in range(1, horizon+1):
        if not len(active):
            break
        try:
            following = step(current)
        except stop_errors as error:
            stopped = str(error)
            break
        updates += len(active)
        ticks = tick
        encoded = np.packbits(following, axis=1)
        first = np.full(len(active), -1)
        for prior in range(tick):
            repeated = (first < 0) & np.all(history[prior, active] == encoded, axis=1)
            first[repeated] = prior
        for row in np.flatnonzero(first >= 0):
            label = active[row]
            at = int(first[row])
            keys = tuple(state.tobytes().hex() for state in history[at:tick, label])
            offset = keys.index(min(keys))
            cycles[label] = keys[offset:]+keys[:offset]
            entries[label] = at
        history[tick, active] = encoded
        active = active[first < 0]
        current = following[first < 0]
    return cycles, updates, entries, ticks, stopped
