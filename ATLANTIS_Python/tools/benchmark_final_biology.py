"""Final conditioned biological replay, compilation and fresh coverage audits."""
import argparse
from collections import Counter
import json
import platform
from time import perf_counter
import tracemalloc

import numpy as np
from qiskit import transpile
from qiskit import __version__ as qiskit_version

from atlantis.basin_trajectories import batch_cycle_details
from atlantis.coverage import Stratum, audit, verify_proposals
from atlantis.quantum.ross.feedback_oracle import feedback_phase, feedback_trace_residuals
from benchmark_competitive import decode_cycle, draws, raw, saved_plan


def audit_set(network, held, candidates, draw, *, seed, horizon, m, delta, name, source, discovery_s):
    result = audit(network, candidates, [Stratum('uniform conditional', 1, m, 1, draw)],
                   np.random.default_rng(seed), horizon=horizon, delta=delta, fixed=held)
    result.update(name=name, source=source, seed=seed, discovery_s=discovery_s,
                  measured_total_s=discovery_s+result['wall_s'],
                  targets={str(t): result['coverage_lower'] >= t for t in (.99, .999)})
    return result


def trace_population(network, starts, horizon):
    cycles, entries = [], []
    updates = 0
    for offset in range(0, len(starts), 128):
        batch, work, transient = batch_cycle_details(network, starts[offset:offset+128], horizon)
        cycles.extend(batch)
        entries.extend(transient)
        updates += work
    return cycles, entries, updates


def summary(cycles, entries, horizon, updates):
    counts = Counter(cycles)
    unresolved = counts.pop(None, 0)
    entry_hist = Counter(t for t in entries if t is not None)
    period_hist = Counter(len(c) for c in counts)
    return dict(samples=len(cycles), horizon=horizon, unresolved=unresolved, updates=updates,
                cycle_period_histogram=dict(sorted(period_hist.items())),
                transient_histogram=dict(sorted(entry_hist.items())),
                recurrence_max=max((t+len(c) for c, t in zip(cycles, entries) if c is not None), default=None),
                observed_cycles=[dict(states=c, frequency=k) for c, k in sorted(counts.items())])


def discover(network, draw, size, seed, horizon):
    tick = perf_counter()
    cycles, entries, updates = trace_population(network, draw(np.random.default_rng(seed), size), horizon)
    discovery_s = perf_counter()-tick
    result = summary(cycles, entries, horizon, updates)
    result.update(seed=seed, seconds=discovery_s)
    return result, [decode_cycle(c['states'], network.n) for c in result['observed_cycles']]


def period_four_profile(plan):
    started = perf_counter()
    residuals, work = feedback_trace_residuals(plan, 4)
    symbolic_s = perf_counter()-started
    views = []
    for shared in (False, True):
        started = perf_counter()
        oracle = feedback_phase(residuals, period=4, share=shared)
        construct_s = perf_counter()-started
        tracemalloc.start()
        started = perf_counter()
        try:
            circ = transpile(oracle, basis_gates=['u', 'cx'], optimization_level=0,
                             seed_transpiler=17, qubits_initially_zero=False)
            compile_s = perf_counter()-started
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        width = circ.num_qubits
        crossing_counts = np.zeros(width-1, dtype=int)
        for item in circ.data:
            if item.operation.name == 'cx':
                a, b = sorted(circ.find_bit(q).index for q in item.qubits)
                crossing_counts[a:b] += 1
        views.append(dict(shared=shared, wires=width, ancillas=width-len(residuals),
                          cx=circ.count_ops().get('cx', 0), gates=circ.size(), depth=circ.depth(),
                          max_cx_crossings=int(crossing_counts.max()), construction_s=construct_s,
                          compile_s=compile_s, compile_python_peak_bytes=peak,
                          statevector_bytes=16*(1 << width), working_estimate_bytes=48*(1 << width),
                          dense_eligible=48*(1 << width) <= 4*1024**3))
    return dict(period=4, trace_bits=len(residuals), terms=sum(map(len, residuals)),
                degree_counts=dict(Counter(len(t) for poly in residuals for t in poly)),
                max_single_residual_support=max(len(set().union(*poly)) for poly in residuals),
                monomial_products=work, symbolic_s=symbolic_s, views=views,
                scope='oracle compilation only, no SAT witness used and no GPU simulation')


def arthritis():
    plan, held, plan_s = saved_plan('bbm242')
    model = plan.network
    # Compile before reading any saved solution identity.
    profile = period_four_profile(plan)
    start = perf_counter()
    sat = next(r for r in raw('GPU_COMPETITIVE_SAT_RESULTS.jsonl') if r['fixture'] == 'bbm242')
    p4 = [r['cycles'] for r in sat['rows'] if r['period'] == 4 and r['method'].endswith('_sat')]
    assert len(p4) == 6 and all(cycles == p4[0] for cycles in p4) and len(p4[0]) == 2
    verified, rejected = verify_proposals(model, p4[0], fixed=held)
    assert not rejected and len(verified) == 2 and all(len(c) == 4 for c in verified)
    for cycle in p4[0]:
        rows = np.array(cycle, dtype=np.uint8)
        state = rows[0]
        for target in (*rows[1:], rows[0]):
            state = model.step(state)[0]
            np.testing.assert_array_equal(state, target)
    p4_verify_s = perf_counter()-start
    sat_rows = [r for r in sat['rows'] if r['method'] == 'full_sat' and r['seed'] == 17]
    sat_cycles = [c for r in sat_rows for c in r['cycles']]
    sat_s = sum(r['wall_s'] for r in sat_rows)

    fixed = next(r for r in raw('GPU_FEEDBACK_ORACLE_RESULTS.jsonl') if r['fixture'] == 'bbm242')
    fixed_campaign = fixed['campaigns'][0]
    quantum_fixed = [[[int(b) for b in state]] for state in fixed_campaign['discoveries'].values()]
    fixed_s = (fixed['reconstruction_plan_s']+fixed['symbolic_synthesis_s']
               +fixed['direct']['compile_s']+fixed_campaign['wall_s'])
    quantum_two = next(r for r in raw('GPU_PERIODIC_FEEDBACK_RESULTS.jsonl')
                       if r['fixture'] == 'bbm242' and r['mode'] == 'cached')
    assert not quantum_two['discovered']
    p1p2_s = fixed_s+quantum_two['end_to_end_s']-quantum_two['classical_seconds']
    draw = draws(model, held)
    trajectory, sampled = discover(model, draw, 4096, 61241, 128)
    # Cross-arm common random numbers are fresh relative to discovery.
    design = [
        ('quantum fixed', quantum_fixed, fixed_s, '6B.2 cached'),
        ('quantum periods one and two', quantum_fixed, p1p2_s, '6B.2 and 6B.3 cached'),
        ('SAT through period four', sat_cycles, sat_s, '6D full SAT seed 17'),
        ('classical trajectories', sampled, trajectory['seconds'], 'fresh CPU trajectory discovery'),
        ('combined', quantum_fixed+sat_cycles+sampled, p1p2_s+sat_s+trajectory['seconds'],
         'historical quantum and SAT plus fresh CPU trajectories'),
    ]
    audits = [audit_set(model, held, c, draw, seed=61242, horizon=128, m=6000, delta=.01,
                        name=name, source=source, discovery_s=cost)
              for name, c, cost, source in design]
    return dict(fixture='bbm242', variables=model.n, held_inputs=held, plan_s=plan_s,
                period_four_profile=profile, sat_p4_verified=verified, sat_p4_verification_s=p4_verify_s,
                trajectories=trajectory, audits=audits)


def case3():
    plan, held, plan_s = saved_plan('case3')
    model = plan.network
    draw = draws(model, held)
    prior = next(r for r in raw('GPU_BIOLOGICAL_BASIN_RESULTS.jsonl') if r['fixture'] == 'case3')
    replays = []
    for old in prior['runs']:
        starts = draw(np.random.default_rng(old['seed']), old['starts'])
        cycles, entries, work = trace_population(model, starts, 256)
        formerly_unresolved = [i for i, (c, t) in enumerate(zip(cycles, entries))
                               if c is None or t+len(c) > old.get('horizon', prior['horizon'])]
        assert len(formerly_unresolved) == old['unresolved']
        r = summary(cycles, entries, 256, work)
        r.update(seed=old['seed'], formerly_unresolved=len(formerly_unresolved),
                 recovered=sum(cycles[i] is not None for i in formerly_unresolved),
                 recovered_periods=dict(Counter(len(cycles[i]) for i in formerly_unresolved if cycles[i] is not None)))
        replays.append(r)
    trajectory, candidates = discover(model, draw, 2048, 61301, 256)
    report = audit_set(model, held, candidates, draw, seed=61302, horizon=256, m=4000, delta=.05,
                       name='fresh trajectories', source='fresh CPU discovery', discovery_s=trajectory['seconds'])
    ref = next(r for r in raw('GPU_FEEDBACK_STRUCTURE_RESULTS.jsonl')
               if r['fixture'] == 'case3' and r['held_value'] == 0)
    return dict(fixture='case3', variables=model.n, held_inputs=held, plan_s=plan_s, replays=replays,
                trajectories=trajectory, audits=[report],
                fvs_witnesses=dict(lower_bound=ref['witnessed_lower_bound'],
                                   solo_self_loops=sum(len(c) == 1 for c in ref['disjoint_cycle_witnesses']),
                                   other_disjoint_cycles=sum(len(c) > 1 for c in ref['disjoint_cycle_witnesses']),
                                   largest_scc=ref['largest_scc'], available_fvs=ref['fvs_size']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', choices=['case3', 'bbm242'])
    args = parser.parse_args()
    start = perf_counter()
    result = case3() if args.fixture == 'case3' else arthritis()
    result.update(platform=platform.platform(), python=platform.python_version(),
                  qiskit=qiskit_version, end_to_end_s=perf_counter()-start)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
