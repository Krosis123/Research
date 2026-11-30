"""Validate bounded coherent search and compare candidate generation costs."""
import argparse
import json
import resource
from math import asin, floor, pi, sin, sqrt
from time import perf_counter

import numpy as np

from atlantis.expressions import from_expressions
from atlantis.model import binary_to_decimal, decimal_to_binary
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.grouped import grover_search
from benchmark_modular import basins, fixture, gpu_profile, quantum_joint


def reference(network, period):
    states = decimal_to_binary(np.arange(1 << network.n), network.n)
    successor = binary_to_decimal(network.step(states))
    fixed = successor == np.arange(len(states))
    marked = fixed if period == 1 else ~fixed & (successor[successor] == np.arange(len(states)))
    return successor, marked


def measure_round(net, period, marked, excluded):
    active = marked.copy()
    active[list(excluded)] = False
    count = int(active.sum())
    if not 0 < count < net.size:
        raise ValueError('Reference count outside nontrivial search range')
    theta = asin(sqrt(count/net.size))
    rounds = floor(pi/(4*theta))
    start = perf_counter()
    circuit = grover_search(net, period, rounds, excluded)
    build_s = perf_counter()-start
    probabilities, profile = quantum_joint(circuit, 'statevector')
    p = probabilities[:net.size]
    success = sin((2*rounds+1)*theta)**2
    expected = np.where(active, success/count, (1-success)/(net.size-count))
    np.testing.assert_allclose(p, expected, atol=1e-10, rtol=0)
    clean_error = float(probabilities[net.size:].sum())
    if clean_error > 1e-12:
        raise ValueError('Grover workspace leakage')
    p = p/p.sum()
    hit_mass = float(p[active].sum())
    return p, dict(profile, rounds=rounds, build_s=build_s, workspace_leakage=clean_error,
                   marked_count=count, marked_mass=hit_mass,
                   uniform_marked_mass=count/net.size,
                   max_probability_error=float(max(abs(p-expected))),
                   excluded=list(excluded), pass_count_per_sample=2*period*rounds,
                   expected_proposals_to_hit=1/hit_mass,
                   uniform_proposals_to_hit=net.size/count)


def find_first(network, p, period, excluded, seed):
    # Sample the verified GPU marginal on CPU. Validate live candidates with
    # the canonical Boolean step, without consulting the exhaustive reference.
    labels = np.random.default_rng(seed).choice(len(p), 256, p=p)
    transitions = 0
    for i, label in enumerate(labels, 1):
        if label in excluded:
            continue
        first = network.step(decimal_to_binary(label, network.n))
        transitions += 1
        successor = int(binary_to_decimal(first)[0])
        if period == 1:
            if successor == label:
                return i, transitions, (int(label),)
        elif successor != label:
            transitions += 1
            second = int(binary_to_decimal(network.step(first))[0])
            if second == label:
                return i, transitions, tuple(sorted((int(label), successor)))
    return 256, transitions, None


def benchmark(name):
    if name == 'rare-cycle':
        network = from_expressions({'a': '~a & b & c & d', 'b': 'b', 'c': 'c', 'd': 'd', 'e': 'e'})
        period = 2
    else:
        network = fixture(name)
        period = 1
    net = QuantumNetwork(network)
    started = perf_counter()
    successor, marked = reference(network, period)
    baseline_s = perf_counter()-started
    basin_list = basins(successor, np.full(net.size, 1/net.size))
    excluded = ()
    records = []
    for _ in range(2):
        p, record = measure_round(net, period, marked, excluded)
        trials = []
        for seed in (11, 29, 71, 97, 111, 149, 179, 191):
            q_proposals, q_steps, cycle = find_first(network, p, period, excluded, seed)
            c_proposals, c_steps, _ = find_first(network, np.full(net.size, 1/net.size), period,
                                                 excluded, seed)
            trials.append(dict(seed=seed, quantum_proposals=q_proposals, classical_proposals=c_proposals,
                               quantum_validation_steps=q_steps, classical_validation_steps=c_steps,
                               returned_cycle=cycle))
        confirmed = trials[0]['returned_cycle']
        if confirmed is None:
            raise RuntimeError('No candidate verified within the sample cap')
        records.append(dict(record, trials=trials, confirmed_cycle=confirmed))
        excluded = tuple(sorted((*excluded, *confirmed)))
    return dict(fixture=name, genes=net.n, period=period, cpu_reference_s=baseline_s,
                reference_basins=basin_list, records=records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', choices=['rossini4', 'rare-cycle'])
    args = parser.parse_args()
    started = perf_counter()
    row = gpu_profile(lambda: benchmark(args.fixture))
    row['end_to_end_s'] = perf_counter()-started
    row['process_peak_rss_mib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    print(json.dumps(row))


if __name__ == '__main__':
    main()
