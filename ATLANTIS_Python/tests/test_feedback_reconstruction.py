import networkx as nx
import numpy as np
import pytest

from atlantis.expressions import from_expressions
from atlantis.feedback import Reconstruction, conditioned_graphs, exact_cycles, feedback_vertices
from atlantis.model import Network, TruthRule, decimal_to_binary


def reference(network, fixed, period):
    """Enumerate complete states and verify their first return directly."""
    result = set()
    for state in decimal_to_binary(np.arange(1 << network.n), network.n):
        if any(state[g] != bit for g, bit in fixed.items()):
            continue
        states = [tuple(state)]
        current = state
        for t in range(1, period+1):
            current = network.step(current)[0]
            if np.array_equal(current, state):
                if t == period:
                    result.add(min(tuple(states[i:]+states[:i]) for i in range(period)))
                break
            states.append(tuple(current))
    return result


@pytest.mark.parametrize('seed', range(8))
def test_random_truth_tables(seed):
    rng = np.random.default_rng(seed)
    rules = []
    for _ in range(5):
        sources = sorted(rng.choice(5, 2, replace=False).tolist())
        rules.append(TruthRule(sources, rng.integers(0, 2, size=4)))
    net = Network(list('abcde'), rules=rules)
    graph, witnessed, fixed = conditioned_graphs(net)
    assert graph.edges == witnessed.edges
    feedback, order, exact = feedback_vertices(graph)
    assert exact and nx.is_directed_acyclic_graph(graph.subgraph(order))
    plan = Reconstruction(net, feedback, order, fixed)
    for p in range(1, 5):
        assert exact_cycles(plan, p)[0] == reference(net, fixed, p)


def test_disconnected_controls_fixed_input_and_rotations():
    net = from_expressions(dict(a='~a', b='a', c='c', d='c & e', e='e'))
    net.clamped['e'] = 0
    graph, _, fixed = conditioned_graphs(net)
    feedback, order, exact = feedback_vertices(graph)
    assert feedback == (0, 2) and exact
    assert graph.in_degree(3) == 0  # d becomes constant when e is fixed.
    plan = Reconstruction(net, feedback, order, fixed)
    cycles, consistent = exact_cycles(plan, 2)
    assert len(cycles) == 2 and consistent == 4
    assert cycles == reference(net, fixed, 2)
    assert exact_cycles(plan, 4) == (set(), 4)
    _, valid = plan.reconstruct([[[0, 0], [0, 0]]])
    assert not valid[0]


def test_fixed_external_and_empty_feedback():
    net = Network(['external', 'output'], rules=[None, TruthRule([0], [0, 1])],
                  metadata={'external_inputs': ['external']})
    graph, _, fixed = conditioned_graphs(net, {'external': 1})
    feedback, order, exact = feedback_vertices(graph)
    assert feedback == () and exact
    plan = Reconstruction(net, feedback, order, fixed)
    assert exact_cycles(plan, 1) == ({((1, 1),)}, 1)
    assert exact_cycles(plan, 3) == (set(), 1)
    with pytest.raises(ValueError, match='Only identity'):
        conditioned_graphs(net, {'output': 0})


def test_heuristic_fvs_and_trace_limit():
    graph = nx.DiGraph((g, (g+1) % 16) for g in range(16))
    feedback, order, exact = feedback_vertices(graph)
    assert len(feedback) == 1 and not exact
    assert nx.is_directed_acyclic_graph(graph.subgraph(order))
    net = from_expressions(dict(a='a', b='b'))
    with pytest.raises(ValueError, match='configured limit'):
        exact_cycles(Reconstruction(net, (0, 1), (), {}), 4, max_trace_bits=7)
