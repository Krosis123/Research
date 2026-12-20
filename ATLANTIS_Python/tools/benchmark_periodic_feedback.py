"""Bounded CPU/GPU comparison of coherent periodic feedback-trace search."""
import argparse
from collections import Counter
import json
from math import asin, sin, sqrt
import resource
from time import perf_counter
from types import SimpleNamespace

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit_aer import AerSimulator

from atlantis.quantum.ross.circuits import phase_basis_state
from atlantis.quantum.ross.feedback_oracle import (
    feedback_phase, feedback_trace_residuals, reconstruct_trace_candidate,
)
from atlantis.quantum.ross.unknown_search import search
from benchmark_feedback_oracle import DOCS, compiled_profile, saved_plan
from benchmark_modular import gpu_profile


def independent_labels(plan, period):
    n = period*len(plan.feedback)
    labels = np.arange(1 << n)
    traces = ((labels[:, None] >> np.arange(n)) & 1).reshape(len(labels), period, len(plan.feedback))
    states = plan.extend(traces)
    updated = plan.network.step(states.reshape(-1, plan.network.n)).reshape(states.shape)
    valid = (updated == np.roll(states, -1, axis=1)).all(axis=(1, 2))
    for t in range(1, period):
        valid &= (states[:, 0] != states[:, t]).any(axis=1)
    return set(labels[valid].tolist())


class GpuSearch:
    def __init__(self, residuals, period, share, cached, native):
        self.residuals = residuals
        self.period = period
        self.n = len(residuals)
        self.width = feedback_phase(residuals, period=period, share=share).num_qubits
        self.share = share
        self.cached = cached
        self.native = native
        self.cache = {}
        self.iterates = {}
        self.records = []
        self.backend = AerSimulator(method='statevector', device='GPU', cuStateVec_enable=True,
                                   max_memory_mb=4096, max_parallel_threads=2)
        if 48*(1 << self.width) > 4*1024**3:
            raise ValueError('Dense working memory estimate exceeds 4 GiB')

    def propose(self, rounds, excluded, rng):
        key = (rounds, excluded if rounds else ())
        if self.cached and key in self.cache:
            return int(rng.choice(1 << self.n, p=self.cache[key]))
        wall = perf_counter()
        compile_s = 0.
        build_s = 0.
        if rounds and (not self.cached or excluded not in self.iterates):
            start = perf_counter()
            iterate = feedback_phase(self.residuals, excluded, period=self.period, share=self.share)
            wires = list(reversed(range(self.n)))
            iterate.h(wires)
            phase_basis_state(iterate, wires, '0'*self.n, np.pi)
            iterate.h(wires)
            build_s = perf_counter()-start
            start = perf_counter()
            basis = dict(backend=self.backend) if self.native else dict(basis_gates=['u', 'cx'])
            compiled = transpile(iterate, optimization_level=0, seed_transpiler=17,
                                 qubits_initially_zero=False, **basis)
            compile_s = perf_counter()-start
            self.iterates[excluded] = compiled
        start = perf_counter()
        circuit = QuantumCircuit(self.width if rounds else self.n)
        circuit.h(range(self.n))
        if rounds:
            iterate = self.iterates[excluded]
            if iterate.size()*rounds > 750_000:
                raise RuntimeError('Proposal exceeds the compiled gate cap')
            for _ in range(rounds):
                circuit.compose(iterate, inplace=True)
        circuit.save_statevector()
        build_s += perf_counter()-start
        start = perf_counter()
        result = self.backend.run(circuit, shots=1).result(timeout=70)
        execution_s = perf_counter()-start
        if not result.success:
            raise RuntimeError(result.status)
        meta = result.results[0].metadata
        if meta.get('device') != 'GPU' or meta.get('cuStateVec_enable') is not True:
            raise RuntimeError('Required cuStateVec GPU metadata missing')
        joint = np.abs(np.asarray(result.get_statevector()))**2
        joint = joint.reshape(-1, 1 << self.n)
        leakage = float(joint[1:].sum())
        if leakage > 1e-11:
            raise AssertionError(f'Ancillary leakage: {leakage:.6g}')
        p = joint[0] / joint[0].sum()
        row = dict(rounds=rounds, exclusions=list(key[1]), device=meta['device'], custatevec=True,
                   width=circuit.num_qubits, operations=dict(circuit.count_ops()), cx=circuit.count_ops().get('cx', 0), depth=circuit.depth(),
                   construction_s=build_s, compilation_s=compile_s, execution_s=execution_s,
                   wall_s=perf_counter()-wall, scratch_leakage=leakage)
        self.records.append((p, row))
        if self.cached:
            self.cache[key] = p
        return int(rng.choice(1 << self.n, p=p))


def run(plan, residuals, period, share, mode, fixture, native):
    engine = GpuSearch(residuals, period, share, mode != 'uncached', native)
    verified = {}
    verify_s = 0.
    events = []
    result = None
    failure = None

    def verify(label):
        nonlocal verify_s
        start = perf_counter()
        found = reconstruct_trace_candidate(plan, label, period)
        verify_s += perf_counter()-start
        if found is None:
            return None, period
        cycle, rotations = found
        verified[rotations] = [''.join(map(str, row)) for row in cycle]
        return rotations, period

    start = perf_counter()
    try:
        if mode == 'probe':
            engine.propose(1, (), np.random.default_rng(51))
        else:
            # Caps selected before any reference enumeration. The verify callback
            # returns all rotations to the controller as the one discovered cycle.
            budget = 36 if fixture == 'budding-yeast-taoma15' else 12
            result = search(SimpleNamespace(n=len(residuals)), 2, engine.propose,
                            np.random.default_rng(401), candidate_verifier=verify,
                            proposal_budget=budget, oracle_budget=100,
                            on_event=events.append)
    except (TimeoutError, RuntimeError) as exc:
        failure = f'{type(exc).__name__}: {exc}'
    wall = perf_counter()-start
    start = perf_counter()
    marked = independent_labels(plan, period)
    reference_s = perf_counter()-start
    for probabilities, row in engine.records:
        active = marked.difference(row['exclusions'])
        count, size = len(active), len(probabilities)
        if count and count < size:
            hit = sin((2*row['rounds']+1)*asin(sqrt(count/size)))**2
            expected = np.full(size, (1-hit)/(size-count))
            expected[sorted(active)] = hit/count
        else:
            expected = np.full(size, 1/size)
        np.testing.assert_allclose(probabilities, expected, atol=1e-9, rtol=0)
        row['max_probability_error'] = float(max(abs(probabilities-expected)))
    return dict(campaign_wall_s=wall, cache_enabled=engine.cached, candidate_validation_s=verify_s,
                attempts=events, oracle_queries=len(engine.records) if mode == 'probe' else sum(event[0] for event in events),
                verification_updates=sum(event[2] for event in events),
                failure=failure, stop=None if result is None else result.exhausted,
                circuits=[row for _, row in engine.records],
                discovered=[dict(rotations=key, states=value) for key, value in verified.items()],
                classical_seconds=reference_s, classical_trace_count=1 << len(residuals),
                reference_marked=sorted(marked))


def benchmark(args):
    overall = started = perf_counter()
    plan = saved_plan(args.fixture)
    preparation_s = perf_counter()-started
    if args.mode == 'compact-profile':
        from atlantis.quantum.adapter import QuantumNetwork
        from atlantis.quantum.ross.compact import compact_oracle

        profile = dict(fixture=args.fixture, period=2, mode=args.mode, variables=plan.network.n)
        try:
            oracle = compact_oracle(QuantumNetwork(plan.network), 2, block_size=4)
            profile.update(compiled_profile(oracle, qubits_initially_zero=False),
                           ancillas=oracle.num_qubits-plan.network.n,
                           dense_working_bytes=48*(1 << oracle.num_qubits))
        except ValueError as exc:
            profile['failure'] = str(exc)
        return profile
    started = perf_counter()
    residuals, products = feedback_trace_residuals(plan, args.period)
    symbolic_s = perf_counter()-started
    profiles = {}
    for name, shared in [('direct', False), ('shared', True)]:
        qc = feedback_phase(residuals, period=args.period, share=shared)
        profiles[name] = dict(compiled_profile(qc, qubits_initially_zero=False), ancillas=qc.num_qubits-len(residuals))
    eligible = [name for name, row in profiles.items() if 48*(1 << row['wires']) <= 4*1024**3]
    chosen = min(eligible, key=lambda name: profiles[name]['cx']*(1 << profiles[name]['wires']), default=None)
    row = dict(fixture=args.fixture, variables=plan.network.n, period=args.period, mode=args.mode, native_execution=args.native,
               trace_bits=len(residuals), preparation_s=preparation_s, symbolic_s=symbolic_s,
               monomial_products=products,
               terms_by_degree=dict(Counter(len(term) for poly in residuals for term in poly)),
               profiles=profiles, chosen=chosen)
    if args.mode != 'profile':
        row.update(run(plan, residuals, 2, chosen == 'shared', args.mode, args.fixture, args.native))
    row.update(peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
               end_to_end_s=perf_counter()-overall)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', choices=['budding-yeast-taoma15', 'bbm242'])
    parser.add_argument('mode', choices=['profile', 'probe', 'cached', 'uncached', 'compact-profile'])
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--period', type=int, choices=[2, 3], default=2)
    args = parser.parse_args()
    if args.period > 2 and args.mode != 'profile':
        parser.error('Periods above two are compile-only in this pilot')
    row = benchmark(args) if args.mode in ('profile', 'compact-profile') else gpu_profile(lambda: benchmark(args))
    print(json.dumps(row))


if __name__ == '__main__':
    main()
