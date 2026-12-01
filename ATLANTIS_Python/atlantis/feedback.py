"""Exact periodic reconstruction for input-conditioned synchronous Boolean networks."""
from dataclasses import dataclass
from itertools import combinations

import networkx as nx
import numpy as np

from .expressions import ExpressionRule


def evaluate_rule(network, gene, states):
    rule = network.rules[gene]
    if rule is None:
        return states[..., gene]
    flat = states.reshape(-1, network.n)
    if isinstance(rule, ExpressionRule):
        result = np.broadcast_to(rule.evaluate(flat), (len(flat),))
    else:
        labels = flat[:, rule.sources] @ (1 << np.arange(len(rule.sources)-1, -1, -1))
        result = rule.outputs[labels]
    return result.reshape(states.shape[:-1])


def conditioned_graphs(network, held=None):
    """Return a conservative dependency graph and a graph of witnessed edges."""
    network.require_resolved_rules()
    if network.weights is not None:
        raise ValueError('Feedback pilot requires rule-based models')
    held = {} if held is None else dict(held)
    if any(name not in network.names or bit not in (0, 1) for name, bit in held.items()):
        raise ValueError('Invalid held input')
    if any(value != network.clamped.get(name, value) for name, value in held.items()):
        raise ValueError('Held inputs conflict with model clamps')
    for name in held.keys()-network.clamped.keys():
        if network.rules[network.names.index(name)] is not None:
            raise ValueError('Only identity inputs or model clamps may be held')
    fixed = {network.names.index(name): value for name, value in (held | network.clamped).items()}
    graph = nx.DiGraph()
    graph.add_nodes_from(g for g in range(network.n) if g not in fixed)
    witnessed = graph.copy()
    rng = np.random.default_rng(19)
    for gene in graph:
        rule = network.rules[gene]
        sources = [i for i in (rule.sources if rule is not None else [gene]) if i not in fixed]
        exact = len(sources) <= 12
        count = 1 << len(sources) if exact else 64
        states = np.zeros((count, network.n), dtype=np.uint8)
        for i, bit in fixed.items():
            states[:, i] = bit
        if exact:
            states[:, sources] = (np.arange(count)[:, None] >> np.arange(len(sources))) & 1
        else:
            states[:, sources] = rng.integers(0, 2, size=(count, len(sources)), dtype=np.uint8)
        values = evaluate_rule(network, gene, states)
        for bit, source in enumerate(sources):
            if exact:
                alternate = values[np.arange(count) ^ (1 << bit)]
            else:
                states[:, source] ^= 1
                alternate = evaluate_rule(network, gene, states)
                states[:, source] ^= 1
            essential = np.any(values != alternate)
            if essential:
                witnessed.add_edge(source, gene)
            if essential or not exact:
                graph.add_edge(source, gene)
    return graph, witnessed, fixed


def cycle_packing(graph):
    """Greedy vertex-disjoint directed cycles give a lower bound."""
    remaining = graph.copy()
    cycles = []
    while True:
        try:
            edges = nx.find_cycle(remaining)
        except nx.NetworkXNoCycle:
            return cycles
        cycle = tuple(edge[0] for edge in edges)
        cycles.append(cycle)
        remaining.remove_nodes_from(cycle)


def feedback_vertices(graph, exact_limit=15):
    """Return a verified FVS and an exact minimum only for bounded search."""
    selected = set()
    exact = True
    for component in nx.strongly_connected_components(graph):
        block = graph.subgraph(component).copy()
        loops = set(nx.nodes_with_selfloops(block))
        selected.update(loops)
        block.remove_nodes_from(loops)
        if nx.is_directed_acyclic_graph(block):
            continue
        nodes = sorted(block)
        if len(nodes) <= exact_limit:
            found = next(subset for k in range(1, len(nodes)+1)
                         for subset in combinations(nodes, k)
                         if nx.is_directed_acyclic_graph(block.subgraph(set(nodes)-set(subset))))
            selected.update(found)
            continue
        exact = False
        while not nx.is_directed_acyclic_graph(block):
            cyclic = [c for c in nx.strongly_connected_components(block) if len(c) > 1]
            for component in cyclic:
                core = block.subgraph(component)
                node = max(component, key=lambda g: (core.in_degree(g)*core.out_degree(g), -g))
                block.remove_node(node)
                selected.add(node)
    order = tuple(nx.topological_sort(graph.subgraph(set(graph)-selected)))
    return tuple(sorted(selected)), order, exact


@dataclass(frozen=True)
class Reconstruction:
    network: object
    feedback: tuple
    order: tuple
    fixed: dict

    def extend(self, traces):
        """Extend candidates without checking their feedback equations."""
        traces = np.asarray(traces)
        if (traces.ndim != 3 or traces.shape[-1] != len(self.feedback)
                or not 1 <= traces.shape[1] <= 4 or np.any((traces != 0) & (traces != 1))):
            raise ValueError('Expected binary batch by period by feedback traces')
        states = np.zeros((*traces.shape[:2], self.network.n), dtype=np.uint8)
        states[..., self.feedback] = traces
        for g, value in self.fixed.items():
            states[..., g] = value
        for g in self.order:
            states[..., g] = np.roll(evaluate_rule(self.network, g, states), 1, axis=1)
        return states

    def reconstruct(self, traces):
        """Return reconstructed states and a mask satisfying every omitted equation."""
        states = self.extend(traces)
        valid = np.ones(len(states), dtype=bool)
        for g in self.feedback:
            valid &= np.all(np.roll(evaluate_rule(self.network, g, states), 1, axis=1)
                            == states[..., g], axis=1)
        return states, valid


def canonical_cycle(states):
    rows = tuple(tuple(map(int, state)) for state in states)
    smallest = min(rows)
    i = rows.index(smallest)
    return rows[i:]+rows[:i]


def exact_cycles(plan, period, *, max_trace_bits=20):
    """Enumerate trace assignments in bounded batches and deduplicate rotations."""
    width = period*len(plan.feedback)
    if not 1 <= period <= 4 or width > max_trace_bits or width > 20:
        raise ValueError('Feedback trace enumeration exceeds its configured limit')
    cycles = set()
    consistent = 0
    for start in range(0, 1 << width, 4096):
        labels = np.arange(start, min(start+4096, 1 << width))
        traces = ((labels[:, None] >> np.arange(width)) & 1).reshape(len(labels), period, len(plan.feedback))
        states, valid = plan.reconstruct(traces)
        consistent += int(valid.sum())
        for rows in states[valid]:
            if any(np.array_equal(rows[0], rows[t]) for t in range(1, period)):
                continue
            cycles.add(canonical_cycle(rows))
    return cycles, consistent
