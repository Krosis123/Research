"""Run compact coherent search, or measure uncached budget-matched proposals."""
import argparse
import json
import resource
from time import perf_counter

import numpy as np
from qiskit import transpile

from atlantis.expressions import from_expressions
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.compact import compact_oracle
from atlantis.quantum.ross.grouped import amplify, period_oracle
from atlantis.quantum.ross.unknown_search import search, verify_candidate
from benchmark_modular import fixture, gpu_profile, quantum_joint
from benchmark_unknown_search import GPUProposals, benchmark, load_fixture, reference


def model_for(name):
    if name == 'yeast':
        return fixture('budding-yeast-taoma15'), 1
    if name.startswith('rare-shift') and name != 'rare-shift10':
        n = int(name.removeprefix('rare-shift'))
        genes = [f'g{i}' for i in range(n)]
        return from_expressions(dict(zip(genes, [' & '.join(genes), *genes[:-1]]))), 1
    return load_fixture(name)


def build(net, period, rounds, excluded):
    if rounds == 0:
        from qiskit import QuantumCircuit

        circuit = QuantumCircuit(net.n)
        circuit.h(range(net.n))
        return circuit
    oracle = compact_oracle(net, period, excluded, block_size=min(4, net.n))
    return amplify(oracle, net.n, rounds)


def proposal_engine(net, period):
    return GPUProposals(net, period, builder=build, max_wires=25)


def oracle_resources(net, period):
    start = perf_counter()
    compact = compact_oracle(net, period, block_size=min(4, net.n))
    build_s = perf_counter()-start
    variants = [('compact', compact, build_s)]
    if net.n <= (10 if period == 1 else 5):
        start = perf_counter()
        old = period_oracle(net, period)
        variants.append(('full_history', old, perf_counter()-start))
    result = {}
    for name, oracle, elapsed in variants:
        start = perf_counter()
        compiled = transpile(oracle, basis_gates=['u', 'cx'], optimization_level=0)
        result[name] = dict(wires=compiled.num_qubits, ancillas=compiled.num_qubits-net.n,
                            cx=compiled.count_ops().get('cx', 0), gates=compiled.size(),
                            depth=compiled.depth(), synthesis_s=elapsed,
                            compilation_s=perf_counter()-start,
                            estimated_bytes=48*(1 << compiled.num_qubits))
    return result


def budget_prefixes(row):
    target = {tuple(cycle) for cycle in row['target_cycles']}
    costs = {}
    for method, data in row['policies'].items():
        hits = dict(candidate_updates_8=0, transition_equivalents_24=0)
        for trial in data['trials']:
            for key, budget, multiplier in [('candidate_updates_8', 8, 0),
                                            ('transition_equivalents_24', 24, 4*row['period'])]:
                spent = 0
                for rounds, _, updates, cycle in trial['events']:
                    spent += rounds*multiplier+updates
                    if spent > budget:
                        break
                    if cycle in target:
                        hits[key] += 1
                        break
        costs[method] = hits
    return costs


def wall_trial(network, period, method, seed, seconds):
    net = QuantumNetwork(network)
    rng = np.random.default_rng(seed)
    start = perf_counter()
    expires = start+seconds
    elapsed = 0.
    profiles = []

    def propose(rounds, excluded, measurement_rng):
        nonlocal elapsed
        if perf_counter() >= expires:
            raise TimeoutError
        circuit_start = perf_counter()
        p, profile = quantum_joint(build(net, period, rounds, excluded), 'statevector', max_wires=25)
        elapsed += perf_counter()-circuit_start
        profiles.append(profile)
        if perf_counter() >= expires:
            raise TimeoutError
        return int(measurement_rng.choice(net.size, p=p[:net.size]/p[:net.size].sum()))

    if method == 'bbht':
        # Retain the latest budget-prefix through a callback so deadline expiry keeps progress.
        samples = []

        def record(event):
            if perf_counter() >= expires:
                raise TimeoutError
            if event[3] is not None:
                samples.append(event[3])

        try:
            search(network, period, propose, rng, proposal_budget=32, oracle_budget=60, on_event=record)
        except TimeoutError:
            pass
        cycles = samples
        launches = len(profiles)
    else:
        cycles = []
        launches = 0
        # Exact permutation or uniform draws, both bounded by the clock and the state space.
        labels = rng.permutation(net.size) if method == 'without_replacement' else rng.integers(net.size, size=net.size)
        for label in labels:
            if perf_counter() >= expires:
                break
            cycle, _ = verify_candidate(network, int(label), period)
            launches += 1
            if cycle is not None and cycle not in cycles and perf_counter() < expires:
                cycles.append(cycle)
    return dict(method=method, seed=seed, deadline_s=seconds, wall_s=perf_counter()-start,
                cycles=cycles, launches_or_draws=launches, uncached_circuit_s=elapsed, profiles=profiles)


def tensor_probe(network, net, period):
    import io
    import logging
    from math import asin, sin, sqrt
    from benchmark_grn_ordering import gpu_marginal

    _, marked = reference(network, period)
    count = int(marked.sum())
    theta = asin(sqrt(count/net.size))
    hit = sin(3*theta)**2
    p = np.where(marked, hit/count, (1-hit)/(net.size-count))
    expected = p.reshape(16, -1).sum(axis=1)
    stream = io.StringIO()
    logger = logging.Logger('phase5c_workspace', level=logging.INFO)
    logger.addHandler(logging.StreamHandler(stream))
    oracle = compact_oracle(net, period, block_size=4)
    circuit = transpile(amplify(oracle, net.n, 1), basis_gates=['u', 'cx'], optimization_level=0)
    result = gpu_marginal(circuit, tuple(range(net.n-1, net.n-5, -1)), 'contraction',
                          expected, logger=logger)
    result['workspace_log'] = [line for line in stream.getvalue().splitlines()
                               if 'workspace size' in line.lower()]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', choices=['period2', 'rare-shift10', 'rare-shift12', 'rare-shift13', 'rare-shift20', 'yeast'])
    parser.add_argument('mode', choices=['search', 'profile', 'wall', 'tensor'])
    args = parser.parse_args()
    model = model_for(args.fixture)
    net = QuantumNetwork(model[0])
    start = perf_counter()
    if args.mode == 'wall':
        row = gpu_profile(lambda: dict(trials=[wall_trial(*model, method, seed, 1.0)
            for seed in (401, 402, 403, 404) for method in ('bbht', 'uniform', 'without_replacement')]))
        _, marked = reference(*model)
        row['marked_count'] = int(marked.sum())
    elif args.mode == 'tensor':
        row = gpu_profile(lambda: tensor_probe(model[0], net, model[1]))
    elif args.mode == 'profile':
        row = {}
    else:
        trials, proposals = (2, 4) if args.fixture == 'yeast' else (16, 16)
        row = gpu_profile(lambda: benchmark(args.fixture, trials, proposals, 60,
                          model=model, proposals=proposal_engine))
        row['equal_budget_prefix_hits'] = budget_prefixes(row)
    row.update(fixture=args.fixture, mode=args.mode, genes=net.n, resources=oracle_resources(net, model[1]),
               wall_s=perf_counter()-start, peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
    print(json.dumps(row))


if __name__ == '__main__':
    main()
