"""Width-bounded grouping and coherent short-period marking."""
from collections import Counter
from math import pi

import networkx as nx
from qiskit import QuantumCircuit

from .circuits import phase_basis_state
from .factored import _emit_terms, _monomials
from .modular import Module, graph_from_supports, supports


def grouped_plan(net, max_width=16, max_outputs=4):
    """Group inside SCCs using first/second-tick overlap and boundary size."""
    deps = supports(net)
    graph = graph_from_supports(deps)
    separators = set(nx.articulation_points(graph.to_undirected()))
    cones = tuple(s | frozenset().union(*(deps[g] for g in s)) for s in deps)
    modules = []
    for component in sorted(map(sorted, nx.strongly_connected_components(graph))):
        remaining = set(component)
        while remaining:
            first = min(remaining, key=lambda g: (-len(deps[g]), g))
            pending = [first]
            inputs = deps[first]
            if len(inputs)+1 > max_width:
                raise ValueError('A single rule exceeds the module width limit')
            remaining.remove(first)
            while len(pending) < max_outputs:
                candidates = [g for g in remaining if len(inputs | deps[g])+len(pending)+1 <= max_width
                              and any(deps[g] & deps[h] for h in pending)]
                if not candidates:
                    break
                def score(g):
                    combined = inputs | deps[g]
                    members = set(pending) | {g}
                    overlap = max(len(cones[g] & cones[h]) for h in pending)
                    return (-len(inputs & deps[g]), len(combined-members),
                            len((combined-members) & separators), -overlap, g)
                next_gene = min(candidates, key=score)
                pending.append(next_gene)
                inputs |= deps[next_gene]
                remaining.remove(next_gene)
            modules.append(Module(tuple(sorted(inputs)), tuple(sorted(pending))))
    return tuple(modules)


def shared_terms(net, module):
    counts = Counter(term for g in module.outputs for term in _monomials(net.rules[g]) if len(term) >= 2)
    return sorted((term for term, count in counts.items() if count >= 3),
                  key=lambda term: tuple(sorted(term)))


def append_group(circuit, net, module, wires, targets, scratch=None):
    """XOR the group into separate targets. A clean scratch may be reused."""
    terms = [_monomials(net.rules[g]) for g in module.outputs]
    for term in shared_terms(net, module) if scratch is not None else ():
        _emit_terms(circuit, [term], wires, scratch)
        for output, target in zip(terms, targets, strict=True):
            if term in output:
                circuit.cx(scratch, target)
                output.remove(term)
        _emit_terms(circuit, [term], wires, scratch)
    for output, target in zip(terms, targets, strict=True):
        _emit_terms(circuit, output, wires, target)


def grouped_circuit(net, module, max_width=16):
    scratch = bool(module.width < max_width and shared_terms(net, module))
    circuit = QuantumCircuit(module.width+scratch)
    for i in range(len(module.inputs)):
        circuit.h(i)
    wires = {gene: wire for wire, gene in enumerate(module.inputs)}
    append_group(circuit, net, module, wires, range(len(module.inputs), module.width),
                 module.width if scratch else None)
    return circuit


def period_oracle(net, period, excluded=()):
    """Clean phase oracle for exact period one or two on the input register."""
    if period not in (1, 2) or net.n > (10 if period == 1 else 5):
        raise ValueError('Pilot supports up to ten genes for period one and five for period two')
    if any(not 0 <= label < net.size for label in excluded) or len(set(excluded)) != len(excluded):
        raise ValueError('Invalid excluded state labels')
    n = net.n
    modules = grouped_plan(net)
    scratch = n*(period+1)
    circuit = QuantumCircuit(scratch+period+1, name=f'period_{period}')
    inputs = list(reversed(range(n)))  # gene order, MSB first
    compute = circuit.copy_empty_like()
    for tick in range(period):
        wires = {gene: tick*n+wire for gene, wire in enumerate(inputs)}
        for module in modules:
            append_group(compute, net, module, wires,
                         [(tick+1)*n+inputs[g] for g in module.outputs], scratch)
    markers = circuit.copy_empty_like()
    flags = list(range(scratch+1, scratch+period+1))
    for tick, flag in enumerate(flags, 1):
        block = list(range(tick*n, (tick+1)*n))
        for q, target in zip(range(n), block):
            markers.cx(q, target)
        markers.x(block)
        markers.mcx(block, flag)
        markers.x(block)
        for q, target in zip(range(n), block):
            markers.cx(q, target)
    circuit.compose(compute, inplace=True)
    circuit.compose(markers, inplace=True)
    flag_bits = '1' if period == 1 else '01'
    phase_basis_state(circuit, flags, flag_bits, pi)
    for label in excluded:
        phase_basis_state(circuit, inputs+flags, net.as_bits(label)+flag_bits, pi)
    circuit.compose(markers.inverse(), inplace=True)
    circuit.compose(compute.inverse(), inplace=True)
    return circuit


def grover_search(net, period, rounds, excluded=()):
    return amplify(period_oracle(net, period, excluded), net.n, rounds)


def amplify(oracle, genes, rounds):
    circuit = oracle.copy_empty_like()
    inputs = list(reversed(range(genes)))
    circuit.h(inputs)
    for _ in range(rounds):
        circuit.compose(oracle, inplace=True)
        circuit.h(inputs)
        phase_basis_state(circuit, inputs, '0'*genes, pi)
        circuit.h(inputs)
    return circuit
