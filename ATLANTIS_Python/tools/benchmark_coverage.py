"""Fresh classical audits for frozen computational and quantum discovery sets."""
import argparse
from collections import Counter
import json
from time import perf_counter

import numpy as np

from atlantis.basin_trajectories import canonical
from atlantis.coverage import Stratum, audit, repeated_audit, upper_binomial, verify_proposals
from atlantis.expressions import from_expressions
from atlantis.model import decimal_to_binary
from audit_feedback import load
from benchmark_feedback_oracle import DOCS


def saved(name):
    return [json.loads(line) for line in (DOCS/name).read_text().splitlines()]


def uniform_draw(network, constraints=None):
    constraints = dict(network.clamped) | dict(constraints or {})
    columns = [(network.names.index(g), bit) for g, bit in constraints.items()]

    def draw(rng, size):
        rows = rng.integers(0, 2, size=(size, network.n), dtype=np.uint8)
        for g, bit in columns:
            rows[:, g] = bit
        return rows
    return draw


def fixed_artifact(fixture):
    row = next(r for r in saved('GPU_FEEDBACK_ORACLE_RESULTS.jsonl') if r['fixture'] == fixture)
    campaign = row['campaigns'][0]
    return [[[int(x) for x in label]] for label in campaign['discoveries'].values()], {
        'source': 'Phase 6B.2 cached', 'wall_s': campaign['wall_s'],
        'verification_s': campaign['verification_s'], 'circuits': len(campaign['gpu_circuits']),
    }


def yeast_cycles():
    row = next(r for r in saved('GPU_PERIODIC_FEEDBACK_RESULTS.jsonl')
               if r['fixture'] == 'budding-yeast-taoma15' and r['mode'] == 'cached')
    cycles = [[[int(bit) for bit in state] for state in cycle['states']]
              for cycle in row['discovered']]
    return cycles, dict(source='Phase 6B.3 cached', wall_s=row['campaign_wall_s'],
                        verification_s=row['candidate_validation_s'], circuits=len(row['circuits']),
                        logical_queries=row['oracle_queries'])


def sampled_artifact(fixture, width):
    row = next(r for r in saved('GPU_BIOLOGICAL_BASIN_RESULTS.jsonl') if r.get('fixture') == fixture)
    return [[np.unpackbits(np.frombuffer(bytes.fromhex(state), dtype=np.uint8))[:width].tolist()
             for state in cycle['cycle']] for cycle in row['cycles']], row['held_inputs']


def add_experiment(results, network, cycles, strata, seed, horizon, *, name, delta=.05,
                   fixed=None, exact=None, source=None):
    row = audit(network, cycles, strata, np.random.default_rng(seed),
                horizon=horizon, delta=delta, fixed=fixed)
    row.update(name=name, seed=seed, exact_undiscovered=exact, discovery_source=source)
    ordinary = sum(s['trajectory_s']+s['drawing_s'] for s in row['strata'])
    row['ordinary_sampling_s'] = ordinary
    row['certification_overhead_s'] = max(0., row['wall_s']-ordinary)
    results.append(row)


def yeast_experiments():
    model = load('budding-yeast-taoma15')
    fixed, fixed_source = fixed_artifact('budding-yeast-taoma15')
    periodic, periodic_source = yeast_cycles()
    exact_ref = next(r['basins'] for r in saved('GPU_MODULAR_RESULTS.jsonl')
                     if r.get('fixture') == 'budding-yeast-taoma15' and 'basins' in r)
    masses = {canonical(decimal_to_binary(d['cycle'], model.n)): d['mass'] for d in exact_ref}
    all_cycles = fixed+periodic
    assert set(map(canonical, all_cycles)) == set(masses)
    rows = []
    for i, (name, discovered, provenance) in enumerate([
        ('fixed only', fixed, [fixed_source]), ('periodic only', periodic, [periodic_source]),
        ('combined quantum artifacts', all_cycles, [fixed_source, periodic_source]),
    ]):
        actual = 1-sum(masses[canonical(c)] for c in discovered)
        for stratified in (False, True):
            strata = ([Stratum(f'Whi5={bit}', .5, 600, .5, uniform_draw(model, {'Whi5': bit}))
                       for bit in (0, 1)] if stratified else
                      [Stratum('uniform over starts', 1, 1200, 1, uniform_draw(model))])
            add_experiment(rows, model, discovered, strata, 6020+2*i+stratified, 64,
                           name=name+(' stratified' if stratified else ' uniform'),
                           delta=.05/8, exact=actual, source=provenance)
    # Correlated law: Whi5 and SBF always equal, joint mixture with known weights.
    all_starts = decimal_to_binary(np.arange(1 << model.n), model.n)
    terminal = all_starts
    for _ in range(14):
        terminal = model.step(terminal)
    labels = {tuple(state) for cycle in all_cycles for state in cycle}
    assert all(tuple(state) in labels for state in terminal)
    known = {tuple(state) for cycle in fixed for state in cycle}
    failure = np.array([tuple(state) not in known for state in terminal])
    samplers = [uniform_draw(model, {'Whi5': bit, 'SBF': bit}) for bit in (0, 1)]
    weights = [.7, .3]
    actual = sum(w*float(failure[(all_starts[:, 0] == bit) & (all_starts[:, 1] == bit)].mean())
                 for bit, w in enumerate(weights))

    def mixture(rng, count):
        indices = rng.choice(2, size=count, p=weights)
        batch = np.empty((count, model.n), dtype=np.uint8)
        for bit in (0, 1):
            mask = indices == bit
            batch[mask] = samplers[bit](rng, int(mask.sum()))
        return batch

    add_experiment(rows, model, fixed, [Stratum('joint 00/11 mixture', 1, 1200, 1, mixture)],
                   6026, 64, name='correlated mixture', delta=.05/8, exact=actual, source=[fixed_source])
    add_experiment(rows, model, fixed,
                   [Stratum(f'joint {bit}{bit}', weight, 600, .5, samplers[bit])
                    for bit, weight in enumerate(weights)], 6027, 64, name='correlated stratified',
                   delta=.05/8, exact=actual, source=[fixed_source])
    audit_plan = [(64, [Stratum('uniform', 1, 600, 1, uniform_draw(model))])]*3
    discoveries = [periodic[:1], periodic, all_cycles]
    repeated = repeated_audit(model, lambda previous: discoveries[len(previous)], audit_plan,
                              np.random.default_rng(6028), target=.99)
    return dict(fixture='yeast', rows=rows, repeated=repeated)


def large_experiments(fixture):
    model = load(fixture)
    expanded, names = sampled_artifact(fixture, model.n)
    conditioning = dict.fromkeys(names, 0)
    draw = uniform_draw(model, conditioning)
    rows = []
    if fixture == 'case3':
        for i, horizon in enumerate((32, 64, 128)):
            add_experiment(rows, model, expanded, [Stratum('uniform conditional', 1, 512, 1, draw)],
                           6060+i, horizon, name=f'prior CPU discovery h={horizon}', delta=.05/3,
                           fixed=conditioning, source='Phase 5D CPU discovery cycles only')
    else:
        fixed, provenance = fixed_artifact(fixture)
        add_experiment(rows, model, fixed, [Stratum('uniform conditional', 1, 1200, 1, draw)],
                       6070, 96, name='quantum fixed point only', delta=.025, fixed=conditioning,
                       source=[provenance])
        add_experiment(rows, model, fixed+expanded, [Stratum('uniform conditional', 1, 4000, 1, draw)],
                       6071, 96, name='quantum fixed point and prior CPU cycles', delta=.025,
                       fixed=conditioning, source=[provenance, 'Phase 5D CPU discovery cycles only'])
        for row in rows:
            row['target_passed'] = {str(t): row['coverage_lower'] >= t for t in (.99, .999)}
    return dict(fixture=fixture, rows=rows)


def small_experiments(fixture):
    network = load(fixture)
    fixed, source = fixed_artifact(fixture)
    stated = (.6875 if fixture == 'rossini4' else .875)
    frequencies = {'rossini4': [(.6875, '0000'), (.125, '0011'), (.0625, '1011'),
                                  (.0625, '1101'), (.0625, '1111')],
                   'giacomantonio5': [(.875, '01001'), (.125, '10110')]}
    truth = dict((label, mass) for mass, label in frequencies[fixture])
    major = [cycle for cycle in fixed if truth[''.join(map(str, cycle[0]))] == stated]
    if len(major) != 1:
        raise AssertionError('Saved discoveries did not include the expected major cycle')
    rows = []
    for i, cycles in enumerate((major, fixed)):
        exact = 1-sum(truth[''.join(map(str, c[0]))] for c in cycles)
        add_experiment(rows, network, cycles, [Stratum('uniform', 1, 400, 1, uniform_draw(network))],
                       6080+i, 24, name=('major only' if i == 0 else 'quantum artifact'),
                       delta=.025, exact=exact, source=source)
    return dict(fixture=fixture, rows=rows)


def rare_control():
    genes = list('abcdefghij')
    network = from_expressions(dict.fromkeys(genes, ' & '.join(genes)))
    zero, one = [[[0]*len(genes)]], [[[1]*len(genes)]]
    noisy = [zero[0], zero[0], [[1, 0]+[0]*8]]  # suppressed/missed rare proposal and corrupt candidate
    verified, rejected = verify_proposals(network, noisy)
    assert rejected == 1 and len(verified) == 1
    clean = [c for c in noisy[:1]]
    rows = []
    for i, (name, candidates, truth) in enumerate([
        ('thinned proposals', clean, 2**-10), ('both verified', zero+one, 0.),
    ]):
        add_experiment(rows, network, candidates, [Stratum('uniform', 1, 3500, 1, uniform_draw(network))],
                       6090+i, 8, name=name, delta=.025, exact=truth)
    return dict(fixture='rare-control', rows=rows, rejected_corrupt_proposals=rejected,
                filtered_proposal_count=len(verified), reference='single-state all-ones basin')


def calibration():
    rng = np.random.default_rng(6217)
    reports = []
    n = 160
    trials = 100_000
    alpha = .05
    bounds = np.array([upper_binomial(k, n, alpha) for k in range(n+1)])
    for p in (.001, .01, .1, .5):
        counts = rng.binomial(n, p, size=trials)
        reports.append(dict(p=p, trials=trials, violations=int((bounds[counts] < p).sum())))
    stop = np.full(trials, -1)
    error = np.zeros(trials, dtype=bool)
    for i, p in enumerate((.18, .09, .06, .02), 1):
        lookup = np.array([upper_binomial(k, n, alpha/(2**i)) for k in range(n+1)])
        values = lookup[rng.binomial(n, p, size=trials)]
        eligible = stop == -1
        stop[eligible & (values <= .05)] = i
        error |= eligible & (values < p)
    return dict(fixture='calibration', seed=6217, samples_per_draw=n, fixed=reports,
                repeated=dict(trials=trials, violations=int(error.sum()),
                              stops=dict(Counter(map(int, stop)))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', choices=['yeast', 'case3', 'bbm242', 'rossini4',
                                           'giacomantonio5', 'rare-control', 'calibration'])
    args = parser.parse_args()
    started = perf_counter()
    fixture = args.fixture
    if fixture == 'yeast':
        result = yeast_experiments()
    elif fixture in ('case3', 'bbm242'):
        result = large_experiments(fixture)
    elif fixture == 'calibration':
        result = calibration()
    elif fixture == 'rare-control':
        result = rare_control()
    else:
        result = small_experiments(fixture)
    result['end_to_end_s'] = perf_counter()-started
    print(json.dumps(result))


if __name__ == '__main__':
    main()
