"""Bounded CPU-only audit of periodic feedback reconstruction and oracle costs."""
import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter
from urllib.request import urlopen

import networkx as nx
import numpy as np

from atlantis.feedback import Reconstruction, canonical_cycle, conditioned_graphs, cycle_packing, exact_cycles, feedback_vertices
from atlantis.model import decimal_to_binary
from feedback_resources import resource_estimates
from benchmark_modular import fixture


def load(name):
    if name == 'bbm242':
        from benchmark_external_grn import URL, import_model

        with urlopen(URL, timeout=15) as response:
            raw = response.read(128*1024+1)
        expected = '7f0904497ce3dc84fc055c9a5e58a44d34ef278ddf7a6e3233eab38667d8b54b'
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError('Pinned model hash mismatch')
        return import_model(raw)
    return fixture(name)


def audit(name, model, held_value):
    assumed = model.metadata.get('assumed_identity_rules', [])
    external = model.metadata.get('external_inputs', [])
    held = {} if held_value is None else dict.fromkeys(assumed+external, held_value)
    graph, witnesses, fixed = conditioned_graphs(model, held)
    feedback, order, exact = feedback_vertices(graph)
    residual = graph.subgraph(order)
    if not nx.is_directed_acyclic_graph(residual):
        raise AssertionError('Feedback set failed DAG verification')
    # Only witnessed functional edges may support a lower bound on the model.
    packing = cycle_packing(witnesses)
    minimum = len(feedback) if exact and (graph.edges == witnesses.edges or len(packing) == len(feedback)) else None
    row = dict(fixture=name, variables=model.n, graph_vertices=len(graph),
               dynamic_variables=sum(model.rules[g] is not None for g in graph), external_inputs=external,
               assumed_identity_rules=assumed, held_value=held_value, model_clamps=model.clamped,
               largest_scc=max(map(len, nx.strongly_connected_components(graph)), default=0),
               feedback=[model.names[g] for g in feedback], fvs_size=len(feedback),
               exact_minimum=minimum, witnessed_lower_bound=minimum if minimum is not None else len(packing),
               disjoint_cycle_witnesses=[[model.names[g] for g in cycle] for cycle in packing],
               edges=len(graph.edges), witnessed_edges=len(witnesses.edges),
               dag_nodes=len(residual), dag_edges=len(residual.edges), dag_depth_edges=nx.dag_longest_path_length(residual),
               trace_widths=[p*len(feedback) for p in range(1, 5)])
    return row, Reconstruction(model, feedback, order, fixed)


def exhaustive(model):
    """Independent full-state functional-graph traversal."""
    states = decimal_to_binary(np.arange(1 << model.n), model.n)
    successor = model.step(states) @ (1 << np.arange(model.n-1, -1, -1))
    done = set()
    cycles = {p: set() for p in range(1, 5)}
    for x in range(len(states)):
        current = x
        trail = {}
        path = []
        while current not in done and current not in trail:
            trail[current] = len(path)
            path.append(current)
            current = int(successor[current])
        if current in trail:
            orbit = path[trail[current]:]
            if len(orbit) in cycles:
                cycles[len(orbit)].add(canonical_cycle(states[orbit]))
        done.update(path)
    return cycles


def compare(row, plan):
    if plan.network.n == 15:
        existing = Path(__file__).resolve().parents[1]/'docs/GPU_MODULAR_RESULTS.jsonl'
        saved = next(r['basins'] for line in existing.read_text(encoding='utf-8').splitlines()
                     if (r := json.loads(line)).get('fixture') == 'budding-yeast-taoma15' and 'basins' in r)
        expected = {p: set() for p in range(1, 5)}
        for item in saved:
            expected[len(item['cycle'])].add(canonical_cycle(decimal_to_binary(item['cycle'], 15)))
        row['reference'] = 'saved exhaustive yeast basins'
    else:
        started = perf_counter()
        expected = exhaustive(plan.network)
        row['exhaustive_s'] = perf_counter()-started
        row['reference'] = 'full-state functional graph'
    row['exhaustive_states'] = 1 << plan.network.n
    row['periods'] = []
    for p, truth in expected.items():
        started = perf_counter()
        cycles, consistent = exact_cycles(plan, p)
        if cycles != truth:
            raise AssertionError(f'Feedback reconstruction differs at p={p}')
        row['periods'].append(dict(period=p, traces=1 << (p*len(plan.feedback)), consistent=consistent,
                                   exact_cycles=len(cycles), seconds=perf_counter()-started))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', choices=['rossini4', 'giacomantonio5', 'budding-yeast-taoma15', 'case3', 'bbm242'])
    parser.add_argument('--held', type=int, choices=[0, 1], default=0)
    parser.add_argument('--unconditioned', action='store_true')
    parser.add_argument('--structure-only', action='store_true')
    args = parser.parse_args()
    row, plan = audit(args.fixture, load(args.fixture), None if args.unconditioned else args.held)
    if not args.structure_only:
        row['resources'] = resource_estimates(plan)
        if plan.network.n <= 15:
            compare(row, plan)
        elif args.fixture == 'bbm242':
            row['bounded_counts'] = []
            for p in (1, 2):
                if p*len(plan.feedback) <= 12:
                    started = perf_counter()
                    cycles, consistent = exact_cycles(plan, p, max_trace_bits=12)
                    for cycle in cycles:
                        states = np.array(cycle, dtype=np.uint8)
                        np.testing.assert_array_equal(plan.network.step(states), np.roll(states, -1, axis=0))
                    row['bounded_counts'].append(dict(period=p, traces=1 << (p*len(plan.feedback)),
                                                      consistent=consistent, exact_cycles=len(cycles),
                                                      seconds=perf_counter()-started))
    print(json.dumps(row))


if __name__ == '__main__':
    main()
