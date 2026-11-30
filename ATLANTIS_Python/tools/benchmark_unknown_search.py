"""Run one bounded unknown-count experiment with matched classical proposals."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
from math import asin, sin, sqrt
import resource
from time import perf_counter

import networkx as nx
import numpy as np

from atlantis.expressions import from_expressions
from atlantis.model import decimal_to_binary
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.grouped import grover_search
from atlantis.quantum.ross.modular import graph_from_supports, supports
from atlantis.quantum.ross.unknown_search import search
from benchmark_grouped_search import reference
from benchmark_modular import basins, fixture, gpu_profile, quantum_joint


def load_fixture(name):
    if name == 'rossini4':
        return fixture(name), 1
    if name == 'period2':
        return from_expressions({'a': '~a & b & c & d', 'b': 'b', 'c': 'c', 'd': 'd', 'e': 'e'}), 2
    if name == 'rare-shift10':
        genes = list('abcdefghij')
        return from_expressions(dict(zip(genes, [' & '.join(genes), *genes[:-1]]))), 1
    genes = list('abcdefg')
    if name == 'two-sinks':
        return from_expressions(dict.fromkeys(genes, ' & '.join(genes))), 1
    return from_expressions(dict(zip(genes, ['0', *genes[:-1]]))), 1


class GPUProposals:
    def __init__(self, net, period, *, builder=grover_search, max_wires=22):
        self.net, self.period = net, period
        self.cache = {}
        self.builder = builder
        self.max_wires = max_wires

    def __call__(self, rounds, excluded, rng):
        key = (rounds, excluded if rounds else ())
        if key not in self.cache:
            started = perf_counter()
            circuit = self.builder(self.net, self.period, *key)
            build_s = perf_counter()-started
            data, row = quantum_joint(circuit, 'statevector', max_wires=self.max_wires)
            p = data[:self.net.size]
            leakage = float(data[self.net.size:].sum())
            if leakage > 1e-12:
                raise ValueError('Coherent workspace leakage')
            row.update(build_s=build_s, workspace_leakage=leakage, rounds=key[0], excluded=key[1])
            self.cache[key] = (p/p.sum(), row)
        return int(rng.choice(self.net.size, p=self.cache[key][0]))

    def validate(self, marked):
        for p, row in self.cache.values():
            active = marked.copy()
            for label in row['excluded']:
                active[label] = False
            count = int(active.sum())
            expected = np.full(self.net.size, 1/self.net.size)
            if 0 < count < self.net.size:
                theta = asin(sqrt(count/self.net.size))
                hit = sin((2*row['rounds']+1)*theta)**2
                expected = np.where(active, hit/count, (1-hit)/(self.net.size-count))
            error = float(max(abs(p-expected)))
            if error > 1e-10:
                raise AssertionError('GPU joint law differs from ideal Grover law')
            row['max_probability_error'] = error


def stratification(graph, n):
    components = sorted(nx.strongly_connected_components(graph), key=lambda s: (-len(s), min(s)))
    representatives = [min(s, key=lambda g: (-graph.degree(g), g))
                       for s in components if len(s) > 1 or graph.has_edge(next(iter(s)), next(iter(s)))]
    pivots = [n-1-g for g in representatives[:3]]
    free = [i for i in range(n) if i not in pivots]
    return pivots, free


def baseline_proposal(method, size, rng, pivots, free):
    if method == 'uniform':
        return lambda _r, _x, rng: rng.integers(size)
    if method == 'without_replacement':
        labels = iter(rng.permutation(size))
        return lambda *_: next(labels)
    strata = iter(())

    def proposal(_r, _x, rng):
        nonlocal strata
        pattern = next(strata, None)
        if pattern is None:
            strata = iter(rng.permutation(1 << len(pivots)))
            pattern = next(strata)
        fixed = sum(((int(pattern) >> i) & 1) << bit for i, bit in enumerate(pivots))
        filling = int(rng.integers(1 << len(free)))
        return fixed | sum(((filling >> i) & 1) << bit for i, bit in enumerate(free))
    return proposal


def structural_fixed_points(network, graph):
    """Enumerate component-local assignments in condensation order."""
    condensation = nx.condensation(graph)
    partial = np.zeros((1, network.n), dtype=np.uint8)
    updates = 0
    for component in nx.topological_sort(condensation):
        genes = sorted(condensation.nodes[component]['members'])
        if len(partial)*(1 << len(genes)) > 4096:
            raise ValueError('Structural enumeration cap exceeded')
        candidates = np.repeat(partial, 1 << len(genes), axis=0)
        candidates[:, genes] = np.tile(decimal_to_binary(np.arange(1 << len(genes)), len(genes)),
                                       (len(partial), 1))
        stepped = network.step(candidates)
        updates += len(candidates)
        partial = candidates[(stepped[:, genes] == candidates[:, genes]).all(axis=1)]
    weights = 1 << np.arange(network.n-1, -1, -1)
    return sorted(map(int, partial @ weights)), updates


def wilson(hits, n):
    z = 1.959963984540054
    p = hits/n
    center = (p+z*z/(2*n))/(1+z*z/n)
    half = z*sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return [max(0, center-half), min(1, center+half)]


def summarize(trials, target, n, period):
    successes = [bool(set(t['cycles']) & target) for t in trials]
    first = [next((i for i, event in enumerate(t['events'], 1) if event[3] in target), len(t['events']))
             for t in trials]
    queries = [t['oracle_queries'] for t in trials]
    steps = [t['verification_steps'] for t in trials]
    return dict(target_hits=sum(successes), target_hit_ci95=wilson(sum(successes), len(trials)),
                mean_target_recall=float(np.mean([len(set(t['cycles']) & target)/len(target) for t in trials])),
                mean_distinct=float(np.mean([len(t['cycles']) for t in trials])),
                median_first_or_stop=float(np.median(first)), mean_first_or_stop=float(np.mean(first)),
                mean_proposals=float(np.mean([len(t['events']) for t in trials])),
                mean_queries=float(np.mean(queries)), median_queries=float(np.median(queries)),
                mean_forward_calls=float(period*np.mean(queries)), mean_inverse_calls=float(period*np.mean(queries)),
                mean_candidate_updates=float(np.mean(steps)), median_candidate_updates=float(np.median(steps)),
                mean_classical_rule_evaluations=float(n*np.mean(steps)),
                stops=dict(Counter(t['exhausted'] for t in trials)))


def benchmark(name, trials, proposal_budget, oracle_budget, *, model=None, proposals=GPUProposals):
    network, period = load_fixture(name) if model is None else model
    started = perf_counter()
    net = QuantumNetwork(network)
    graph = graph_from_supports(supports(net))
    pivots, free = stratification(graph, net.n)
    pre_s = perf_counter()-started
    gpu = proposals(net, period)
    results = {}
    for method in ('bbht', 'uniform', 'without_replacement', 'scc_stratified'):
        trial_rows = []
        for seed in range(400, 400+trials):
            began = perf_counter()
            rng = np.random.default_rng(seed)
            propose = gpu if method == 'bbht' else baseline_proposal(method, net.size, rng, pivots, free)
            result = search(network, period, propose, rng, proposal_budget=proposal_budget,
                            oracle_budget=oracle_budget, randomized=method == 'bbht')
            row = asdict(result)
            row.update(seed=seed, runtime_s=perf_counter()-began)
            trial_rows.append(row)
        results[method] = dict(trials=trial_rows)

    # Evaluation is deliberately after discovery and never passed to its policy.
    started = perf_counter()
    successor, marked = reference(network, period)
    basin_list = basins(successor, np.full(net.size, 1/net.size))
    eligible = [item for item in basin_list if len(item['cycle']) == period]
    smallest = min(item['mass'] for item in eligible)
    target = {item['cycle'] for item in eligible if item['mass'] == smallest}
    reference_s = perf_counter()-started
    structural = None
    if period == 1 and net.n <= 10:
        started = perf_counter()
        fixed, calls = structural_fixed_points(network, graph)
        if fixed != np.flatnonzero(marked).tolist():
            raise AssertionError('SCC fixed-point solver mismatch')
        structural = dict(seconds=perf_counter()-started, updates=calls, rule_evaluations=calls*net.n, fixed=fixed)
    gpu.validate(marked)
    for group in results.values():
        group.update(summarize(group['trials'], target, network.n, period))
    return dict(fixture=name, period=period, genes=network.n, seeds=trials,
                proposal_budget=proposal_budget, oracle_budget=oracle_budget, marked_fraction=float(marked.mean()),
                target_cycles=sorted(target), target_basin_mass=smallest, basins=basin_list,
                scc_pivots=pivots, preprocessing_s=pre_s, evaluation_s=reference_s, structural=structural,
                gpu_circuits=[row for _, row in gpu.cache.values()], policies=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', choices=['rossini4', 'period2', 'two-sinks', 'shift', 'rare-shift10'])
    args = parser.parse_args()
    started = perf_counter()
    row = gpu_profile(lambda: benchmark(args.fixture, 32, 16, 60))
    row.update(end_to_end_s=perf_counter()-started,
               process_peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
    print(json.dumps(row))


if __name__ == '__main__':
    main()
