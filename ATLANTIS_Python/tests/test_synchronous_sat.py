import networkx as nx
import numpy as np
import pytest

pytest.importorskip('z3')

from atlantis.expressions import from_expressions
from atlantis.feedback import Reconstruction, canonical_cycle, conditioned_graphs, feedback_vertices
from atlantis.model import Network, TruthRule, decimal_to_binary
from atlantis.synchronous_sat import enumerate_cycles


def exhaustive(network, period, fixed):
    found = set()
    for start in decimal_to_binary(np.arange(1 << network.n), network.n):
        if any(start[g] != bit for g, bit in fixed.items()):
            continue
        path = [start]
        for _ in range(period):
            path.append(network.step(path[-1])[0])
        if np.array_equal(path[0], path[-1]) and len(np.unique(path[:-1], axis=0)) == period:
            found.add(canonical_cycle(path[:-1]))
    return found


@pytest.mark.parametrize('period', [1, 2, 3, 4])
def test_full_and_reduced_sat(period):
    models = [
        from_expressions({'a': '~a', 'b': 'a ^ b', 'c': 'c', 'd': 'a | b'}),
        from_expressions({'a': '~a & b', 'b': '~a & ~b'}),
        Network(['e', 'b', 'c'], rules=[None, TruthRule([0, 1], [0, 1, 1, 0]), TruthRule([1], [0, 1])],
                metadata={'external_inputs': ['e']}),
    ]
    for net in models:
        held = {'e': 1} if 'e' in net.names else {}
        graph, _, fixed = conditioned_graphs(net, held)
        feedback, order, _ = feedback_vertices(graph)
        assert nx.is_directed_acyclic_graph(graph.subgraph(order))
        plan = Reconstruction(net, feedback, order, fixed)
        expected = exhaustive(net, period, fixed)
        for representation in (None, plan):
            row = enumerate_cycles(net, period, fixed, plan=representation)
            assert set(row['cycles']) == expected
            assert row['status'] == ('exhausted' if expected else 'unsat')


def test_cap_is_not_exhaustion():
    net = from_expressions({'a': 'a', 'b': 'b'})
    row = enumerate_cycles(net, 1, {}, cap=1)
    assert row['status'] == 'witness_cap'
    assert len(row['cycles']) == 1

def test_expired_deadline_is_not_unsat():
    net = from_expressions({'a': 'a'})
    row = enumerate_cycles(net, 1, {}, seconds=1e-12)
    assert row['status'] == 'timeout'
    assert row['checks'] == 0
