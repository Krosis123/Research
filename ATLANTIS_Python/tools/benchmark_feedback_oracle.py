"""Measure fixed-point feedback oracles and bounded unknown-count GPU search."""
from collections import Counter
from hashlib import sha256
import argparse
import json
from math import asin, sin, sqrt
from pathlib import Path
import resource
from time import perf_counter
import tracemalloc
from types import SimpleNamespace

import networkx as nx
import numpy as np
from qiskit import transpile

from atlantis.feedback import Reconstruction, conditioned_graphs
from atlantis.quantum.ross.feedback_oracle import feedback_phase, fixed_point_residuals, reconstruct_candidate
from atlantis.quantum.ross.grouped import amplify
from atlantis.quantum.ross.unknown_search import search
from audit_feedback import load
from benchmark_modular import gpu_profile, quantum_joint

DOCS = Path(__file__).resolve().parents[1] / 'docs'


def saved_plan(name):
    model = load(name)
    saved = next(row for line in (DOCS/'GPU_FEEDBACK_STRUCTURE_RESULTS.jsonl').read_text().splitlines()
                 if (row := json.loads(line))['fixture'] == name and row['held_value'] == 0)
    held = dict.fromkeys(saved['external_inputs']+saved['assumed_identity_rules'], 0)
    graph, _, fixed = conditioned_graphs(model, held)
    feedback = tuple(model.names.index(g) for g in saved['feedback'])
    order = tuple(nx.topological_sort(graph.subgraph(set(graph)-set(feedback))))
    return Reconstruction(model, feedback, order, fixed)


def compiled_profile(oracle, *, qubits_initially_zero=True):
    tracemalloc.start()
    started = perf_counter()
    try:
        compiled = transpile(oracle, basis_gates=['u', 'cx'], optimization_level=0, seed_transpiler=17, qubits_initially_zero=qubits_initially_zero)
        duration = perf_counter()-started
        _, python_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return dict(wires=compiled.num_qubits, cx=compiled.count_ops().get('cx', 0),
                gates=compiled.size(), depth=compiled.depth(), compile_s=duration,
                python_compile_peak_bytes=python_peak)


def run_trials(plan, residuals, cached):
    n = len(plan.feedback)
    size = 1 << n
    cache = {}
    circuits = []
    validation_s = 0.
    verification_calls = 0
    discovered = {}
    trials = []

    def verify(label):
        nonlocal validation_s, verification_calls
        started = perf_counter()
        state = reconstruct_candidate(plan, label)
        validation_s += perf_counter()-started
        verification_calls += 1
        if state is None:
            return None, 1
        discovered[label] = ''.join(map(str, state))
        return (label,), 1

    def propose(rounds, excluded, rng):
        key = (rounds, excluded if rounds else ())
        if not cached or key not in cache:
            started = perf_counter()
            qc = amplify(feedback_phase(residuals, key[1]), n, rounds)
            construction_s = perf_counter()-started
            raw, profile = quantum_joint(qc, 'statevector')
            leakage = float(raw[size:].sum())
            if leakage > 1e-12:
                raise AssertionError('Feedback oracle workspace leakage')
            p = raw[:size]/raw[:size].sum()
            profile.update(rounds=rounds, exclusions=list(key[1]), construction_s=construction_s,
                           leakage=leakage)
            circuits.append((p, profile))
            if cached:
                cache[key] = p
        else:
            p = cache[key]
        return int(rng.choice(size, p=p))

    started = perf_counter()
    for seed in (401, 403, 409):
        before = perf_counter()
        result = search(SimpleNamespace(n=n), 1, propose, np.random.default_rng(seed),
                        proposal_budget=12, oracle_budget=40, candidate_verifier=verify)
        trials.append(dict(seed=seed, solutions=[cycle[0] for cycle in result.cycles],
                           events=result.events, oracle_queries=result.oracle_queries,
                           verification_steps=result.verification_steps, stop=result.exhausted,
                           seconds=perf_counter()-before))
    return dict(cached=cached, wall_s=perf_counter()-started, verification_s=validation_s,
                verification_calls=verification_calls, discoveries=discovered, trials=trials), circuits


def compare_probability(records, marked, size):
    for measured, profile in records:
        active = marked.difference(profile['exclusions'])
        count = len(active)
        if count in (0, size):
            expected = np.full(size, 1/size)
        else:
            hit = sin((2*profile['rounds']+1)*asin(sqrt(count/size)))**2
            expected = np.full(size, (1-hit)/(size-count))
            expected[sorted(active)] = hit/count
        np.testing.assert_allclose(measured, expected, atol=1e-10, rtol=0)
        profile['max_probability_error'] = float(max(abs(measured-expected)))


def benchmark(name):
    start = perf_counter()
    plan = saved_plan(name)
    plan_s = perf_counter()-start
    start = perf_counter()
    residuals, products = fixed_point_residuals(plan)
    synthesis_s = perf_counter()-start
    oracle = feedback_phase(residuals)
    n = len(residuals)
    shared = feedback_phase(residuals, share=True)
    row = dict(fixture=name, variables=plan.network.n, feedback_bits=n, feedback_names=[plan.network.names[g] for g in plan.feedback],
               reconstruction_plan_s=plan_s, symbolic_synthesis_s=synthesis_s, monomial_products=products,
               terms=dict(sorted(Counter(len(t) for poly in residuals for t in poly).items())),
               direct=compiled_profile(oracle), shared=compiled_profile(shared))
    row['direct']['ancillas'] = oracle.num_qubits-n
    row['shared']['ancillas'] = shared.num_qubits-n

    records = []
    row['campaigns'] = []
    for caching in (True, False):
        campaign, measured = run_trials(plan, residuals, caching)
        records.append(measured)
        row['campaigns'].append(campaign)

    # Reference enumeration follows discovery and only feeds validation.
    start = perf_counter()
    labels = np.arange(1 << n)
    traces = ((labels[:, None] >> np.arange(n)) & 1).reshape(len(labels), 1, n)
    states = plan.extend(traces)[:, 0, :]
    valid = (states == plan.network.step(states)).all(axis=1)
    row['cpu_feedback_enumeration_s'] = perf_counter()-start
    marked = set(labels[valid].tolist())
    row['cpu_feedback_labels'] = sorted(marked)
    row['fixed_point_hashes'] = [sha256(bytes(state)).hexdigest() for state in states[valid]]
    for measured, campaign in zip(records, row['campaigns'], strict=True):
        compare_probability(measured, marked, len(labels))
        campaign['gpu_circuits'] = [profile for _, profile in measured]

    if name == 'budding-yeast-taoma15':
        # Reuse Phase 5C measurement instead of resimulating the 23-wire oracle.
        prior = next(entry for line in (DOCS/'GPU_COMPACT_SEARCH_RESULTS.jsonl').read_text().splitlines()
                     if (entry := json.loads(line))['fixture'] == 'yeast' and entry['mode'] == 'search')
        row['prior_full_compact'] = prior['resources']['compact']
        from atlantis.model import decimal_to_binary

        start = perf_counter()
        full = decimal_to_binary(np.arange(1 << plan.network.n), plan.network.n)
        exact = full[(full == plan.network.step(full)).all(axis=1)]
        row['cpu_full_states_s'] = perf_counter()-start
        assert {tuple(x) for x in exact} == {tuple(x) for x in states[valid]}
    row['peak_process_rss_mib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', choices=['rossini4', 'giacomantonio5', 'budding-yeast-taoma15', 'bbm242'])
    args = parser.parse_args()
    print(json.dumps(gpu_profile(lambda: benchmark(args.fixture))))


if __name__ == '__main__':
    main()
