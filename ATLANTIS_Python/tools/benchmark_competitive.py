"""Bounded Phase 6D SAT, structural and independent coverage comparisons."""
import argparse
import json
from pathlib import Path
import platform
from time import perf_counter

import networkx as nx
import numpy as np
import psutil
import z3

from atlantis.basin_trajectories import batch_cycles
from atlantis.coverage import Stratum, audit
from atlantis.expressions import from_expressions
from atlantis.feedback import (BudgetExceeded, Reconstruction, canonical_cycle, conditioned_graphs,
                              exact_cycles, feedback_vertices, residual_polynomials)
from atlantis.model import decimal_to_binary
from atlantis.quantum.ross.feedback_oracle import feedback_phase, feedback_trace_residuals
from atlantis.synchronous_sat import enumerate_cycles
from audit_feedback import exhaustive, load

DOCS = Path(__file__).resolve().parents[1]/'docs'


def raw(name):
    return [json.loads(line) for line in (DOCS/name).read_text(encoding='utf-8').splitlines()]


def saved_plan(name):
    network = load(name)
    reference = next(r for r in raw('GPU_FEEDBACK_STRUCTURE_RESULTS.jsonl')
                     if r['fixture'] == name and r['held_value'] == 0)
    held = dict.fromkeys(reference['external_inputs']+reference['assumed_identity_rules'], 0)
    start = perf_counter()
    graph, _, fixed = conditioned_graphs(network, held)
    feedback = tuple(network.names.index(g) for g in reference['feedback'])
    order = tuple(nx.topological_sort(graph.subgraph(set(graph)-set(feedback))))
    return Reconstruction(network, feedback, order, fixed), held, perf_counter()-start


def polynomial_cycles(plan, period):
    """Direct oracle-predicate evaluation by vectorized Boolean elimination."""
    width = period*len(plan.feedback)
    if width > 16:
        return dict(status='trace_cap')
    start = perf_counter()
    try:
        polys, products = residual_polynomials(plan, period)
    except BudgetExceeded as exc:
        return dict(status='symbolic_cap', reason=str(exc), construction_s=perf_counter()-start)
    construction_s = perf_counter()-start
    start = perf_counter()
    labels = np.arange(1 << width)
    hits = np.ones(len(labels), dtype=bool)
    for poly in polys:
        residual = np.zeros(len(labels), dtype=bool)
        for monomial in poly:
            residual ^= labels & monomial == monomial
        hits &= ~residual
    traces = ((labels[hits, None] >> np.arange(width)) & 1).reshape(int(hits.sum()), period, len(plan.feedback))
    states = plan.extend(traces)
    found = set()
    for rows in states:
        np.testing.assert_array_equal(plan.network.step(rows), np.roll(rows, -1, axis=0))
        if len(np.unique(rows, axis=0)) == period:
            found.add(canonical_cycle(rows))
    return dict(status='exhausted', cycles=sorted(found), traces=len(labels), products=products,
                terms=sum(map(len, polys)), construction_s=construction_s, evaluation_s=perf_counter()-start)


def sat_benchmark(name):
    plan, held, planning_s = saved_plan(name)
    network = plan.network
    reference = exhaustive(network) if network.n <= 5 else None
    if name == 'budding-yeast-taoma15':
        prior = next(r['basins'] for r in raw('GPU_MODULAR_RESULTS.jsonl')
                     if r.get('fixture') == name and 'basins' in r)
        reference = {p: set() for p in range(1, 5)}
        for item in prior:
            reference[len(item['cycle'])].add(canonical_cycle(decimal_to_binary(item['cycle'], network.n)))
    rows = []
    for p in (1, 2, 3, 4):
        poly = polynomial_cycles(plan, p)
        rows.append(dict(method='polynomial', period=p, **poly))
        for seed in (17, 31, 53):
            arms = []
            for method, reconstruction in [('full_sat', None), ('feedback_sat', plan)]:
                out = enumerate_cycles(network, p, plan.fixed, plan=reconstruction,
                                       seconds=2.5, cap=16, seed=seed)
                if reference is not None:
                    assert out['status'] in ('exhausted', 'unsat') and set(out['cycles']) == reference[p]
                if poly['status'] == 'exhausted':
                    if out['status'] in ('exhausted', 'unsat'):
                        assert set(out['cycles']) == set(poly['cycles'])
                    else:
                        assert set(out['cycles']) <= set(poly['cycles'])
                rows.append(dict(method=method, seed=seed, period=p, **out))
                arms.append(out)
            if all(arm['status'] in ('exhausted', 'unsat') for arm in arms):
                assert arms[0]['cycles'] == arms[1]['cycles']
    return dict(fixture=name, variables=network.n, held_inputs=held, fvs_size=len(plan.feedback),
                feedback_plan_s=planning_s, seed_count=3, timeout_seconds=2.5, witness_cap=16, rows=rows)


def draws(network, held):
    columns = [network.names.index(g) for g in held]

    def draw(rng, n):
        states = rng.integers(0, 2, size=(n, network.n), dtype=np.uint8)
        states[:, columns] = 0
        return states
    return draw


def decode_cycle(cycle, n):
    return [np.unpackbits(np.frombuffer(bytes.fromhex(row), np.uint8))[:n].tolist() for row in cycle]


def coverage_benchmark(name):
    plan, held, plan_s = saved_plan(name)
    network = plan.network
    sat = next(row for row in raw('GPU_COMPETITIVE_SAT_RESULTS.jsonl') if row['fixture'] == name)
    fixed = next(row for row in raw('GPU_FEEDBACK_ORACLE_RESULTS.jsonl') if row['fixture'] == name)
    periodic = next(row for row in raw('GPU_PERIODIC_FEEDBACK_RESULTS.jsonl')
                    if row['fixture'] == name and row['mode'] == 'cached')
    quantum = [[[int(bit) for bit in row]] for row in fixed['campaigns'][0]['discoveries'].values()]
    quantum += [[[int(bit) for bit in row] for row in result['states']] for result in periodic['discovered']]
    # Use cached historical GPU discovery campaigns, fully costed as recorded.
    quantum_s = (sum(fixed[k] for k in ('reconstruction_plan_s', 'symbolic_synthesis_s'))
                 + fixed['campaigns'][0]['wall_s'] + fixed['direct']['compile_s'] + periodic['end_to_end_s']
                 - periodic['classical_seconds'])
    historical_verify = fixed['campaigns'][0]['verification_s']+periodic['candidate_validation_s']
    draw = draws(network, held)
    outputs = []
    alpha = .05/15
    for discovery_seed, solver_seed, audit_seed in ((17, 17, 9001), (31, 31, 9002), (53, 53, 9003)):
        started = perf_counter()
        starts = draw(np.random.default_rng(discovery_seed), 96)
        candidate_cycles, updates = batch_cycles(network, starts, 96)
        observed = sorted({cycle for cycle in candidate_cycles if cycle is not None and len(cycle) <= 2})
        trajectory = [decode_cycle(cycle, network.n) for cycle in observed]
        trajectory_s = perf_counter()-started
        started = perf_counter()
        fvs_cycles = [cycle for p in (1, 2) for cycle in sorted(exact_cycles(plan, p)[0])]
        fvs_s = perf_counter()-started
        sat_rows = [r for r in sat['rows'] if r['method'] == 'full_sat'
                    and r['seed'] == solver_seed and r['period'] <= 2]
        sat_cycles = [cycle for r in sat_rows for cycle in r['cycles']]
        sat_s = sum(r['wall_s'] for r in sat_rows)
        assert {canonical_cycle(c) for c in quantum} <= {canonical_cycle(c) for c in sat_cycles}
        for method, cycles, seconds, prior_verify in [
            ('trajectory', trajectory, trajectory_s, 0.),
            ('feedback_enumeration', fvs_cycles, fvs_s+plan_s, 0.),
            ('sat', sat_cycles, sat_s, sum(r['verify_s'] for r in sat_rows)),
            ('quantum_replay', quantum, quantum_s, historical_verify),
            ('combined_quantum_and_trajectory', quantum+trajectory, quantum_s+trajectory_s, historical_verify),
        ]:
            row = audit(network, cycles, [Stratum('uniform conditional', 1, 1200, 1, draw)],
                        np.random.default_rng(audit_seed), horizon=96, fixed=held, delta=alpha)
            row.update(method=method, discovery_seed=discovery_seed, audit_seed=audit_seed,
                       discovery_s=seconds, historical_or_solver_verification_s=prior_verify,
                       total_s=seconds+row['wall_s'], passed_99=row['coverage_lower'] >= .99)
            outputs.append(row)
    return dict(fixture=name, eligible_periods=[1, 2], held=held, discovery_starts=96,
                quantum_discovery_reused=True, rows=outputs)


def scaling():
    """Compile controlled synthetic feedback cores and acyclic chains."""
    from qiskit import transpile

    rows = []
    for k, length, nonlinear in ((2, 4, False), (2, 16, False), (3, 4, False),
                                (3, 4, True), (3, 16, True), (5, 4, True)):
        names = [f'z{i}' for i in range(k)]
        tail = [f'y{i}' for i in range(length)]
        rules = {g: g for g in names}
        for idx, y in enumerate(tail):
            prior = tail[idx-1] if idx else 'z0'
            rules[y] = f'({prior} ^ z1) & (z0 | z2)' if nonlinear else prior
        rules['z0'] = f'z0 ^ {tail[-1]}'
        model = from_expressions(rules)
        graph, _, fixed = conditioned_graphs(model)
        fvs, order, _ = feedback_vertices(graph)
        plan = Reconstruction(model, fvs, order, fixed)
        for period in (1, 2, 3):
            started = perf_counter()
            polynomials, products = feedback_trace_residuals(plan, period)
            synthesis = perf_counter()-started
            oracle = feedback_phase(polynomials, period=period)
            start = perf_counter()
            circ = transpile(oracle, basis_gates=['u', 'cx'], optimization_level=0,
                             qubits_initially_zero=False, seed_transpiler=17)
            rows.append(dict(variables=model.n, feedback=len(fvs), period=period, max_fanin=max(dict(graph.in_degree()).values()),
                             nonlinear=nonlinear, terms=sum(map(len, polynomials)), products=products,
                             trace_bits=len(polynomials), ancillas=circ.num_qubits-len(polynomials),
                             width=circ.num_qubits, cx=circ.count_ops().get('cx', 0), depth=circ.depth(),
                             synthesis_s=synthesis, compile_s=perf_counter()-start))
    return dict(fixture='synthetic control', rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['sat', 'coverage', 'scaling'])
    parser.add_argument('fixture', nargs='?', choices=['rossini4', 'giacomantonio5',
                        'budding-yeast-taoma15', 'case3', 'bbm242'])
    args = parser.parse_args()
    if args.mode == 'sat':
        result = sat_benchmark(args.fixture)
    elif args.mode == 'coverage':
        result = coverage_benchmark(args.fixture)
    else:
        result = scaling()
    memory = psutil.Process().memory_info()
    result.update(platform=platform.platform(), python=platform.python_version(),
                  z3=z3.get_version_string(), process_peak_working_set_bytes=getattr(memory, 'peak_wset', None),
                  mode=args.mode)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
