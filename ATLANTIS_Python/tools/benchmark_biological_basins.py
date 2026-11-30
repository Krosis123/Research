"""Bounded synchronous CPU basin sampling with explicit input conditioning."""
import argparse
from collections import Counter
import json
from time import perf_counter
from urllib.request import urlopen

import numpy as np

from atlantis.analysis import find_cycle
from atlantis.model import decimal_to_binary


def canonical(rows):
    keys = tuple(np.packbits(state).tobytes().hex() for state in rows)
    i = keys.index(min(keys))
    return keys[i:]+keys[:i]


def batch_cycles(network, starts, horizon):
    """Track each path separately while vectorizing synchronous transitions."""
    starts = starts.copy()
    for label, value in network.clamped.items():
        starts[:, network.names.index(label)] = value
    history = [[state.copy()] for state in starts]
    seen = [{state.tobytes(): 0} for state in starts]
    cycles = [None]*len(starts)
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
        active = active[continuing]
        current = following[continuing]
    return cycles, updates


def load_model(name):
    from benchmark_modular import fixture

    if name == 'bbm242':
        from benchmark_external_grn import URL, import_model

        with urlopen(URL, timeout=20) as source:
            raw = source.read(128*1024+1)
        if len(raw) > 128*1024:
            raise ValueError('External model size limit exceeded')
        model = import_model(raw)
        return model, model.metadata['external_inputs']
    if name == 'case3':
        model = fixture(name)
        return model, model.metadata['assumed_identity_rules']
    return fixture('budding-yeast-taoma15'), []


def pilot(name):
    model, held = load_model(name)
    columns = [model.names.index(name) for name in held]
    horizon = 64
    size = 96
    rows = []
    for seed in (17, 31, 53, 71):
        rng = np.random.default_rng(seed)
        starts = rng.integers(0, 2, size=(size, model.n), dtype=np.uint8)
        starts[:, columns] = 0
        started = perf_counter()
        cycles, updates = batch_cycles(model, starts, horizon)
        batch_s = perf_counter()-started
        started = perf_counter()
        for i in (0, 1, 2, 3):
            reference = find_cycle(model, starts[i], horizon)
            assert cycles[i] == (None if reference is None else canonical(reference))
        reference_s = perf_counter()-started
        counts = Counter(cycles)
        unresolved = counts.pop(None, 0)
        rows.append(dict(seed=seed, starts=size, updates=updates, batch_s=batch_s,
                         scalar_check_s=reference_s, unresolved=unresolved,
                         cycles=[dict(cycle=cycle, observations=count) for cycle, count in sorted(counts.items())]))
    pooled = Counter()
    n = size*len(rows)
    for row in rows:
        pooled.update({item['cycle']: item['observations'] for item in row['cycles']})
    return dict(fixture=name, mode='cpu_basin_sampling', variables=model.n,
                held_inputs=held, held_value=0, horizon=horizon, runs=rows, starts=n,
                unresolved=sum(row['unresolved'] for row in rows),
                cycles=[dict(cycle=cycle, observations=k, observed_mass=k/n) for cycle, k in sorted(pooled.items())])


def guided_yeast():
    from benchmark_unknown_search import wilson

    # Evaluate the rare basin against the saved exhaustive reference identity.
    # The policies only see starts sampled so far.
    model, _ = load_model('yeast')
    # Use the saved identity from the hybrid run to avoid hand-coded labels.
    from pathlib import Path
    path = Path(__file__).resolve().parents[1]/'docs/GPU_MODULAR_RESULTS.jsonl'
    for line in path.read_text(encoding='utf-8').splitlines():
        row = json.loads(line)
        if row.get('fixture') == 'budding-yeast-taoma15' and row.get('basins'):
            rare = min(row['basins'], key=lambda record: record['mass'])
            target = canonical(decimal_to_binary(rare['cycle'], model.n))
            break
    else:
        raise ValueError('Saved exact yeast reference missing')

    methods = {}
    for method in ('uniform', 'without_replacement', 'hamming_guided'):
        trials = []
        for seed in range(400, 432):
            rng = np.random.default_rng(seed)
            started = perf_counter()
            pool = rng.integers(0, 2, size=(16, 8, model.n), dtype=np.uint8)
            if method == 'uniform':
                starts = pool[:, 0]
            elif method == 'without_replacement':
                starts = decimal_to_binary(rng.choice(1 << model.n, size=16, replace=False), model.n)
            else:
                starts = np.empty((16, model.n), dtype=np.uint8)
                starts[0] = pool[0, 0]
                for i in range(1, 16):
                    distances = (pool[i, :, None, :] != starts[:i]).sum(axis=-1).min(axis=1)
                    starts[i] = pool[i, int(np.argmax(distances))]
            generation_s = perf_counter()-started
            started = perf_counter()
            cycles, updates = batch_cycles(model, starts, 32)
            elapsed = perf_counter()-started
            trials.append(dict(seed=seed, hit=target in cycles, target_count=cycles.count(target),
                               unresolved=cycles.count(None), updates=updates,
                               proposal_generation_s=generation_s, simulation_s=elapsed))
        hits = sum(row['hit'] for row in trials)
        methods[method] = dict(hits=hits, wilson95=wilson(hits, len(trials)), trials=trials)
    return dict(fixture='yeast', mode='cpu_guided_control', starts_per_trial=16,
                target=target, exact_target_mass=rare['mass'], methods=methods)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', choices=['case3', 'bbm242', 'yeast-guided'])
    args = parser.parse_args()
    row = guided_yeast() if args.fixture == 'yeast-guided' else pilot(args.fixture)
    print(json.dumps(row))


if __name__ == '__main__':
    main()
