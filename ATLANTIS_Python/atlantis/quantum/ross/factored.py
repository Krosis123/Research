"""Experimental exact factoring and clean multi-output synthesis."""

from collections import Counter
from itertools import combinations
from time import monotonic

from qiskit import QuantumCircuit, transpile

from .circuits import append_rule, gene_qubit, time_evolution
from .dependency import Limits, analyze_cones
from .model import Rule
from .reversible import direct_evolution, pebbled_evolution


def _monomials(rule):
    return {frozenset(source for i, source in enumerate(rule.inputs) if term & (1 << i))
            for term in rule.anf_terms}


def _emit_terms(circuit, terms, wires, target):
    inputs = sorted(set().union(*terms))
    masks = [sum(1 << j for j, key in enumerate(inputs) if key in term) for term in terms]
    append_rule(circuit, Rule('', tuple(inputs), (), tuple(sorted(masks))),
                [wires[key] for key in inputs], target)


def factored_evolution(net, horizon, *, max_shared=8, limits=Limits()):
    """Factor repeated positive pairs across terminal parity expressions."""
    if type(max_shared) is not int or not 0 <= max_shared <= 16:
        raise ValueError('Shared-pair limit must be between zero and 16')
    deadline = monotonic() + limits.seconds
    analysis = analyze_cones(net, horizon, limits)
    if None in analysis.rules:
        raise ValueError('Unresolved dependency cones')
    outputs = [_monomials(rule) for rule in analysis.rules]
    if sum(2 ** len(term) for terms in outputs for term in terms) > limits.gate_units:
        raise ValueError('Factoring input exceeds the gate-work limit')
    shared = []
    for index in range(max_shared):
        scores = Counter()
        for terms in outputs:
            for term in terms:
                weight = 2 ** (len(term) - 1) if len(term) >= 2 else 0
                for pair in combinations(sorted(term), 2):
                    scores[pair] += weight
        if not scores or monotonic() >= deadline:
            break
        pair = min(scores, key=lambda key: (-scores[key], key))
        if scores[pair] <= 8:
            break
        shared.append(pair)
        common = frozenset(pair)
        node = {net.n+index}
        outputs = [{(term-common) | node if common <= term else term for term in terms}
                   for terms in outputs]
    circuit = QuantumCircuit(2*net.n+len(shared), name='factored_terminal')
    wires = {g: gene_qubit(net, 0, g) for g in range(net.n)}
    for index, (a, b) in enumerate(shared):
        wires[net.n+index] = net.n+index
        circuit.ccx(wires[a], wires[b], wires[net.n+index])
    for gene, terms in enumerate(outputs):
        _emit_terms(circuit, terms, wires, circuit.num_qubits-net.n+gene_qubit(net, 0, gene))
    for index, (a, b) in reversed(list(enumerate(shared))):
        circuit.ccx(wires[a], wires[b], wires[net.n+index])
    return circuit


def shared_layer_evolution(net, horizon, *, max_shared=32):
    """Compute referenced layer-one functions once and clean them after use."""
    if horizon != 2 or type(max_shared) is not int or not 0 <= max_shared <= 32:
        raise ValueError('Shared-layer synthesis supports horizon two and at most 32 scratch wires')
    if net.n > 32 or sum(len(r.anf_terms) for r in net.rules) > 4096:
        raise ValueError('Shared-layer input exceeds the synthesis limit')
    outputs = _layer_outputs(net)
    used = {fn for terms in outputs for term in terms for fn in term}
    nodes = sorted((fn for fn in used if len(fn) != 1 or len(next(iter(fn))) != 1),
                   key=lambda fn: tuple(sorted(tuple(sorted(term)) for term in fn)))
    if len(nodes) > max_shared:
        raise ValueError('Shared-layer workspace exceeds the scratch limit')
    circuit = QuantumCircuit(2*net.n+len(nodes), name='shared_layer_terminal')
    inputs = {g: gene_qubit(net, 0, g) for g in range(net.n)}
    compute = QuantumCircuit(net.n+len(nodes), name='compute_layer')
    wires = {fn: inputs[next(iter(next(iter(fn))))] for fn in used if fn not in nodes}
    for index, fn in enumerate(nodes):
        wires[fn] = net.n+index
        _emit_terms(compute, fn, inputs, net.n+index)
    if nodes:
        circuit.compose(compute, range(compute.num_qubits), inplace=True)
    ids = {fn: i for i, fn in enumerate(wires)}
    indexed = {ids[fn]: wire for fn, wire in wires.items()}
    for gene, terms in enumerate(outputs):
        _emit_terms(circuit, {frozenset(ids[fn] for fn in term) for term in terms}, indexed,
                    circuit.num_qubits-net.n+gene_qubit(net, 0, gene))
    if nodes:
        circuit.compose(compute.inverse(), range(compute.num_qubits), inplace=True)
    return circuit


def _layer_outputs(net):
    functions = [_monomials(rule) for rule in net.rules]
    outputs = []
    for rule in functions:
        terms = set()
        for term in rule:
            children = [functions[g] for g in term]
            if all(children):
                reduced = frozenset(frozenset(child) for child in children if child != {frozenset()})
                terms.symmetric_difference_update((reduced,))
        outputs.append(terms)
    return outputs


def pareto_evolutions(net, horizon, *, builders=None, memory_mib=4096, dense=True,
                      seconds=10, max_cx=25000, precision_qubits=0):
    """Return measured compilation candidates and their width/CX/depth frontier."""
    if not 1 <= horizon <= 16 or not 1 <= memory_mib <= 4096 or not 0 < seconds <= 30 or not 0 <= precision_qubits <= 10:
        raise ValueError('Invalid compiler selection limits')
    if net.n > 32 or sum(len(rule.anf_terms) for rule in net.rules) > 4096 or not 0 <= max_cx <= 100000:
        raise ValueError('Compiler selection input exceeds the bounded audit limits')
    if builders is None:
        from .dependency import cone_evolution

        builders = (time_evolution, direct_evolution, cone_evolution, pebbled_evolution,
                    factored_evolution, shared_layer_evolution)
    deadline = monotonic()+seconds
    rows = []
    circuits = {}
    for builder in builders:
        if monotonic() >= deadline:
            break
        started = monotonic()
        try:
            circuit = builder(net, horizon)
        except ValueError as error:
            rows.append(dict(method=builder.__name__, reason=str(error)))
            continue
        compiled = transpile(circuit, basis_gates=['u', 'cx'], optimization_level=0)
        cx = compiled.count_ops().get('cx', 0)
        width = circuit.num_qubits
        # Layout-sensitive interaction proxy, not a contraction path estimate.
        cut_counts = [0]*max(0, width-1)
        for item in compiled.data:
            if item.operation.name == 'cx':
                a,b = sorted(compiled.find_bit(q).index for q in item.qubits)
                for cut in range(a,b):
                    cut_counts[cut] += 1
        eligible = cx <= max_cx and monotonic() <= deadline and (
            not dense or 48*2**(width+precision_qubits) <= memory_mib*1024**2)
        rows.append(dict(method=builder.__name__, width=width, cx=cx, depth=compiled.depth(),
                         scratch=width-2*net.n, peak_cx_cut=max(cut_counts, default=0),
                         compilation_s=monotonic()-started, eligible=eligible))
        if eligible:
            circuits[builder.__name__] = circuit
    keys = ('width', 'cx', 'depth', 'peak_cx_cut')
    eligible = [row for row in rows if row.get('eligible')]
    frontier = [a['method'] for a in eligible if not any(
        all(b[k] <= a[k] for k in keys) and any(b[k] < a[k] for k in keys) for b in eligible)]
    return {name: circuits[name] for name in frontier}, rows
