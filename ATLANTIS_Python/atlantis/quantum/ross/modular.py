"""Exact synchronous Boolean dynamics using measured reversible local maps."""
from dataclasses import dataclass

import networkx as nx
import numpy as np

from .circuits import append_rule


def supports(net):
    return tuple(frozenset(source for j, source in enumerate(rule.inputs)
                           if any(term & (1 << j) for term in rule.anf_terms))
                 for rule in net.rules)


def graph_from_supports(dependencies):
    graph = nx.DiGraph()
    graph.add_nodes_from(range(len(dependencies)))
    graph.add_edges_from((source, target) for target, sources in enumerate(dependencies)
                         for source in sorted(sources))
    return graph


@dataclass(frozen=True)
class Module:
    inputs: tuple
    outputs: tuple

    @property
    def width(self):
        return len(self.inputs) + len(self.outputs)


def plan(net, max_width=16):
    dependencies = supports(net)

    def group(outputs):
        return Module(tuple(sorted(set().union(*(dependencies[g] for g in outputs)))), outputs)

    modules = []
    for component in sorted(map(sorted, nx.strongly_connected_components(graph_from_supports(dependencies)))):
        block = group(tuple(component))
        modules.extend([block] if block.width <= max_width else [group((g,)) for g in component])
    if any(module.width > max_width for module in modules):
        raise ValueError('A single rule exceeds the module width limit')
    return tuple(modules)


def circuit_for(net, module):
    """Prepare a coherent uniform local input with a retained input register."""
    from qiskit import QuantumCircuit

    n = len(module.inputs)
    circuit = QuantumCircuit(module.width)
    wires = {source: i for i, source in enumerate(module.inputs)}
    for i in range(n):
        circuit.h(i)
    for i, gene in enumerate(module.outputs):
        rule = net.rules[gene]
        # Inactive wires never appear in any ANF term.
        append_rule(circuit, rule, [wires.get(source) for source in rule.inputs], n+i)
    return circuit


def decode_joint(probabilities, module, atol=1e-9):
    """Validate a deterministic conditional output at every uniform input label."""
    inputs = 1 << len(module.inputs)
    outputs = 1 << len(module.outputs)
    joint = np.asarray(probabilities).reshape(outputs, inputs)
    labels = joint.argmax(axis=0)
    reference = np.zeros_like(joint)
    reference[labels, np.arange(inputs)] = 1 / inputs
    if not np.all(np.isfinite(joint)) or np.abs(joint-reference).sum() > atol:
        raise ValueError('Invalid local input-output probability distribution')
    return labels


def classical_labels(net, module):
    """Evaluate local ANF directly for a matched classical decomposition baseline."""
    inputs = np.arange(1 << len(module.inputs))
    wires = {source: i for i, source in enumerate(module.inputs)}
    labels = np.zeros(len(inputs), dtype=int)
    for i, gene in enumerate(module.outputs):
        rule = net.rules[gene]
        for term in rule.anf_terms:
            mask = sum(1 << wires[source] for j, source in enumerate(rule.inputs) if term & (1 << j))
            labels ^= ((inputs & mask == mask).astype(int) << i)
    return labels


def step(states, modules, tables):
    """Update all modules from the same old state and preserve joint trajectories."""
    result = np.empty_like(states)
    for module, table in zip(modules, tables, strict=True):
        labels = states[:, module.inputs] @ (1 << np.arange(len(module.inputs)))
        local = table[labels]
        result[:, module.outputs] = (local[:, None] >> np.arange(len(module.outputs))) & 1
    return result
