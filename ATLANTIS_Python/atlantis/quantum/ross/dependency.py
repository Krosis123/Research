"""Bounded exact terminal synthesis on the time-unrolled regulatory graph."""

from dataclasses import dataclass
from functools import lru_cache
from time import monotonic

from qiskit import QuantumCircuit

from .circuits import append_rule, gene_qubit, time_evolution
from .model import Rule
from .reversible import direct_evolution, pebbled_evolution


@dataclass(frozen=True)
class Limits:
    cone_width: int = 10
    entries: int = 16384
    seconds: float = 2.0
    gate_units: int = 100000
    memory_mib: int = 4096


@dataclass(frozen=True)
class ConeAnalysis:
    structural: tuple
    rules: tuple
    entries: int


def analyze_cones(net, horizon, limits=Limits()):
    """Return structural support and proven functional ANFs, with None for unresolved cones."""
    if type(horizon) is not int or not 1 <= horizon <= 16:
        raise ValueError('Dependency synthesis supports horizons 1–16')
    if not 0 <= limits.cone_width <= 16 or not 1 <= limits.entries <= 1048576:
        raise ValueError('Invalid local truth-table limits')
    if not 0 < limits.seconds <= 30:
        raise ValueError('Invalid synthesis time limit')
    deadline = monotonic() + limits.seconds
    initial = tuple(frozenset((g,)) for g in range(net.n))
    structural = initial
    current = tuple(Rule('', (g,), (), (1,)) for g in range(net.n))
    entries = 0
    for _ in range(horizon):
        next_structural = []
        following = []
        for rule in net.rules:
            active = {j for term in rule.anf_terms for j in range(term.bit_length()) if term & (1 << j)}
            next_structural.append(frozenset().union(*(structural[rule.inputs[j]] for j in active)))
            # Simplify constants before deciding whether an unresolved child is needed.
            terms = set()
            for term in rule.anf_terms:
                reduced = term
                for j in active:
                    child = current[rule.inputs[j]]
                    if term & (1 << j) and child is not None and not child.inputs:
                        if not child.anf_terms:
                            break
                        reduced ^= 1 << j
                else:
                    terms.symmetric_difference_update((reduced,))
            positions = {j for j in active if any(term & (1 << j) for term in terms)}
            children = {j: current[rule.inputs[j]] for j in positions}
            if None in children.values() or monotonic() >= deadline:
                following.append(None)
                continue
            support = tuple(sorted({g for child in children.values() for g in child.inputs}))
            size = 1 << len(support)
            if len(support) > limits.cone_width or entries + size > limits.entries:
                following.append(None)
                continue
            projections = {j: tuple(support.index(g) for g in child.inputs)
                           for j, child in children.items()}
            values = []
            for mask in range(size):
                if monotonic() >= deadline:
                    break
                local = 0
                for j, child in children.items():
                    projected = sum(((mask >> k) & 1) << i for i, k in enumerate(projections[j]))
                    parity = sum(projected & t == t for t in child.anf_terms) & 1
                    local |= parity << j
                values.append(sum(local & term == term for term in terms) & 1)
            entries += len(values)
            if len(values) != size:
                following.append(None)
                continue
            for j in range(len(support)):
                for mask in range(size):
                    if mask & (1 << j):
                        values[mask] ^= values[mask ^ (1 << j)]
            anf = [i for i, value in enumerate(values) if value]
            used = tuple(j for j in range(len(support)) if any(t & (1 << j) for t in anf))
            compact = tuple(sum(((t >> j) & 1) << i for i, j in enumerate(used)) for t in anf)
            following.append(Rule('', tuple(support[j] for j in used), (), compact))
        structural, current = tuple(next_structural), tuple(following)
    return ConeAnalysis(structural, current, entries)


def _cost(rules):
    # Degree-weighted proxy for decomposition work, not a target-specific gate count.
    return sum(2 ** term.bit_count() for rule in rules if rule is not None for term in rule.anf_terms)


def _emit(net, rules, circuit):
    for gene, rule in enumerate(rules):
        if rule is not None:
            inputs = [gene_qubit(net, 0, source) for source in rule.inputs]
            append_rule(circuit, rule, inputs, circuit.num_qubits-net.n+gene_qubit(net, 0, gene))


def cone_evolution(net, horizon, *, limits=Limits()):
    analysis = analyze_cones(net, horizon, limits)
    if None in analysis.rules or _cost(analysis.rules) > limits.gate_units:
        raise ValueError('Exact dependency-cone synthesis exceeded its limits')
    circuit = QuantumCircuit(2*net.n, name='dependency_terminal')
    _emit(net, analysis.rules, circuit)
    return circuit


def _mixed(net, horizon, analysis):
    bridge = pebbled_evolution(net, horizon).to_gate()
    width = bridge.num_qubits
    circuit = QuantumCircuit(width+net.n, name='mixed_terminal')
    _emit(net, analysis.rules, circuit)
    circuit.append(bridge, range(width))
    for gene, rule in enumerate(analysis.rules):
        if rule is None:
            bit = gene_qubit(net, 0, gene)
            circuit.cx(width-net.n+bit, width+bit)
    circuit.append(bridge.inverse(), range(width))
    return circuit


def select_evolution(net, horizon, *, limits=Limits(), precision_qubits=0, retain_history=False):
    """Choose an exact builder by memory eligibility, estimated work, then width."""
    if type(precision_qubits) is not int or not 0 <= precision_qubits <= 10:
        raise ValueError('Invalid precision register width')
    analysis = analyze_cones(net, horizon, limits)
    n = net.n
    step_cost = _cost(net.rules)

    @lru_cache(None)
    def calls(t):
        return 1 if t == 1 else 2*calls(t//2)+calls(t-t//2)

    pebble_width = n*(2+(horizon-1).bit_length())
    choices = {'history': (n*(horizon+1), step_cost*horizon),
               'pebbled': (pebble_width, step_cost*calls(horizon))}
    unresolved = analysis.rules.count(None)
    if not unresolved:
        choices['cone'] = (2*n, _cost(analysis.rules))
    elif unresolved < n:
        choices['mixed'] = (pebble_width+n, 2*step_cost*calls(horizon)+unresolved+_cost(analysis.rules))
    if n <= 8 and (1 << n)*n <= limits.entries:
        # Worst-case degree-weighted ANF bound, with one global input sweep.
        choices['global'] = (2*n, n*3**n)
    feasible = {name: p for name, p in choices.items()
                if p[1] <= limits.gate_units
                and 48*(1 << (p[0]+precision_qubits)) <= min(4096, limits.memory_mib)*1024**2
                and (not retain_history or name == 'history')}
    if not feasible:
        raise ValueError('No exact compiler fits the configured gate and dense memory estimates')
    method = min(feasible, key=lambda name: (feasible[name][1], feasible[name][0]))
    if method == 'history':
        circuit = time_evolution(net, horizon)
    elif method == 'pebbled':
        circuit = pebbled_evolution(net, horizon)
    elif method == 'global':
        circuit = direct_evolution(net, horizon)
    elif method == 'mixed':
        circuit = _mixed(net, horizon, analysis)
    else:
        circuit = QuantumCircuit(feasible[method][0], name=f'{method}_terminal')
        _emit(net, analysis.rules, circuit)
    return circuit, method, choices
