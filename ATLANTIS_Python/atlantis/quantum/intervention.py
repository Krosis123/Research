"""Exact coherent pulse-intervention oracles for synchronous BNET cones."""
from dataclasses import dataclass
from functools import lru_cache
from math import pi

from qiskit import QuantumCircuit

from ..bnet import BnetRule
from .reversible_bnet import anf_lowering, select, _connected


@dataclass
class ReducedRule:
    instructions: list
    result: int
    sources: tuple

    anf = BnetRule.anf


def pulse_cone(network, target, candidates, background, ticks):
    """Substitute x(0)=background XOR pulses into the original time-unrolled rules."""
    if not 1 <= ticks <= 3 or not 1 <= len(candidates) <= 20 or len(set(candidates)) != len(candidates):
        raise ValueError("Use distinct pulse sites, up to twenty search bits and three ticks")
    if any(not 0 <= i < network.n for i in (target, *candidates)):
        raise ValueError("Pulse or target index is outside the network")
    if len(background) != network.n or any(value not in (0, 1) for value in background):
        raise ValueError("Background must contain one bit per component")
    clamped = {network.names.index(name): bit for name, bit in network.clamped.items()}
    if any(background[i] != bit for i, bit in clamped.items()) or set(candidates) & clamped.keys():
        raise ValueError("Interventions and background must respect the fixed external inputs")
    variables = {node: position for position, node in enumerate(candidates)}
    nodes = [("constant", 0), ("constant", 1)]
    lookup = {node: i for i, node in enumerate(nodes)}

    def intern(node):
        if node not in lookup:
            if len(nodes) >= 12000:
                raise ValueError("Conditioned symbolic cone exceeded its 12,000-node guard")
            lookup[node] = len(nodes)
            nodes.append(node)
        return lookup[node]

    def negate(i):
        op, arg = nodes[i][:2]
        if op == "constant":
            return 1-arg
        return arg if op == "!" else intern(("!", i))

    def combine(op, a, b):
        a, b = sorted((a, b))
        if a == b:
            return 0 if op == "^" else a
        if a < 2:
            if op == "&":
                return b if a else 0
            if op == "|":
                return 1 if a else b
            return negate(b) if a else b
        return intern((op, a, b))

    @lru_cache(None)
    def at(tick, index):
        if index in clamped:
            return int(clamped[index])
        if tick == 0:
            if index not in variables:
                return int(background[index])
            position = variables[index]
            value = intern(("input", position))
            return negate(value) if background[index] else value
        rule = network.rules[index]
        if rule is None:
            raise ValueError("An input is missing its original explicit clamp")
        values = []
        for op, left, *rest in rule.instructions:
            if op == "constant":
                value = left
            elif op == "input":
                value = at(tick-1, left)
            elif op == "!":
                value = negate(values[left])
            else:
                value = combine(op, values[left], values[rest[0]])
            values.append(value)
        return values[rule.result]

    root = at(ticks, target)
    connected = _connected(root, nodes)
    positions = {key: i for i, key in enumerate(sorted(connected))}
    reduced = []
    for key in positions:
        op, *args = nodes[key]
        reduced.append((op, *args) if op in {"constant", "input"} else (op, *(positions[a] for a in args)))
    sources = tuple(sorted(arg for op, arg, *_ in reduced if op == "input"))
    return ReducedRule(reduced, positions[root], sources)


def controlled_x(circuit, controls, target, scratch):
    """Toggle the target using a reversible AND chain and clean reusable work wires."""
    if len(controls) < 3 or len(scratch) < len(controls)-2:
        return circuit.mcx(list(controls), target) if controls else circuit.x(target)
    compute = circuit.copy_empty_like()
    carry = controls[0]
    for control, wire in zip(controls[1:-1], scratch[:len(controls)-2], strict=True):
        compute.ccx(carry, control, wire)
        carry = wire
    circuit.compose(compute, inplace=True)
    circuit.ccx(carry, controls[-1], target)
    circuit.compose(compute.inverse(), inplace=True)


@dataclass
class InterventionOracle:
    compute: QuantumCircuit
    search: tuple
    work: tuple
    output: int
    strategy: str
    symbolic_nodes: int
    essential_inputs: int

    def phase(self):
        circuit = self.compute.copy()
        circuit.z(self.output)
        circuit.compose(self.compute.inverse(), inplace=True)
        return circuit

    def amplified(self, rounds, *, measure_flag=False):
        if not 0 <= rounds <= 8:
            raise ValueError("Use at most eight amplification rounds per circuit")
        circuit = self.compute.copy_empty_like()
        circuit.h(self.search)
        if rounds:
            reflection = self.phase()
            # Conjugate the last target of the controlled-X by H to obtain controlled-Z.
            mark = circuit.copy_empty_like()
            mark.h(self.search[-1])
            controlled_x(mark, self.search[:-1], self.search[-1], self.work)
            mark.h(self.search[-1])
            diffuser = circuit.copy_empty_like()
            diffuser.h(self.search)
            diffuser.x(self.search)
            diffuser.compose(mark, inplace=True)
            diffuser.x(self.search)
            diffuser.h(self.search)
            diffuser.global_phase = pi
            for _ in range(rounds):
                circuit.compose(reflection, inplace=True)
                circuit.compose(diffuser, inplace=True)
        if measure_flag:
            from qiskit import ClassicalRegister

            circuit.compose(self.compute, inplace=True)
            circuit.add_register(ClassicalRegister(1))
            circuit.measure(self.output, 0)
        return circuit


def signed_disjunction(rule):
    """Recognize an OR of literals directly from source expression nodes."""
    literals = {}
    pending = [rule.result]
    while pending:
        op, left, *rest = rule.instructions[pending.pop()]
        if op == "|":
            pending.extend((left, rest[0]))
            continue
        inverted = op == "!"
        if inverted:
            op, left, *_ = rule.instructions[left]
        if op != "input" or left in literals:
            return None
        literals[left] = inverted
    return literals


def compile_intervention(rule, search_bits, *, target_value=1, strategy="adaptive", width_limit=40):
    """XOR the success flag, with no use of outcome labels or a truth table."""
    if target_value not in (0, 1) or strategy not in {"adaptive", "native"} or search_bits < 1:
        raise ValueError("Invalid intervention compilation parameters")
    disjunction = signed_disjunction(rule)
    if disjunction and len(disjunction) == search_bits:
        if strategy == "adaptive":
            scratch = tuple(range(2, 2*search_bits-2, 2)) if search_bits >= 3 else ()
            search = tuple(i for i in range(search_bits+len(scratch)) if i not in scratch)
        else:
            search, scratch = tuple(range(search_bits)), ()
        output = search_bits+len(scratch)
        if output+1 > width_limit:
            raise ValueError("Compiled circuit exceeds the admitted width bound")
        circuit = QuantumCircuit(output+1)
        negative_controls = [search[i] for i, inverted in disjunction.items() if not inverted]
        if negative_controls:
            circuit.x(negative_controls)
        if target_value:
            circuit.x(output)
        controlled_x(circuit, search, output, scratch)
        if negative_controls:
            circuit.x(negative_controls)
        return InterventionOracle(circuit, search, scratch, output,
                                  "clean OR ladder" if scratch else "native OR", len(rule.instructions), search_bits)
    try:
        anf = anf_lowering(rule.sources, rule.anf(max_products=100000))
    except ValueError:
        anf = None
    if strategy == "native":
        if anf is None:
            raise ValueError("ANF expansion exceeded the native strategy guard")
        lowering = anf
    else:
        lowering, _ = select(rule, {}, width_limit, anf)
    if lowering is None or search_bits+1+lowering.scratch > width_limit:
        raise ValueError("No reversible lowering fits the admitted width bound")
    search = tuple(range(search_bits))
    output = search_bits
    work = tuple(range(search_bits+1, search_bits+1+lowering.scratch))
    circuit = QuantumCircuit(search_bits+1+lowering.scratch)
    lowering.append(circuit, (*lowering.inputs, output, *work))
    if not target_value:
        circuit.x(output)
    return InterventionOracle(circuit, search, work, output, lowering.strategy, len(rule.instructions), len(lowering.inputs))


def compile_two_tick_checkpoint(network, target, candidates, background, *, target_value=1, width_limit=40):
    """Compute the live first-tick parents, evaluate the flag, and erase the checkpoint."""
    next_background = [int(network.clamped.get(name, 0)) for name in network.names]
    live = []
    first_oracles = []
    for parent in network.rules[target].sources:
        first = pulse_cone(network, parent, candidates, background, 1)
        if not first.sources:
            op, value = first.instructions[first.result]
            if op != "constant":
                raise ValueError("A fixed first-tick parent did not simplify to a constant")
            next_background[parent] = value
        else:
            live.append(parent)
            first_oracles.append(compile_intervention(first, len(candidates), width_limit=width_limit))
    if not live:
        raise ValueError("The target is constant after the first-tick conditioning")
    second = pulse_cone(network, target, live, next_background, 1)
    second_oracle = compile_intervention(second, len(live), target_value=target_value, width_limit=width_limit)
    if second_oracle.essential_inputs != len(live):
        raise ValueError("Checkpoint contains an unused intermediate register")
    inputs = tuple(range(len(candidates)))
    checkpoint = tuple(range(len(inputs), len(inputs)+len(live)))
    output = len(inputs)+len(live)
    working = max(len(oracle.work) for oracle in [*first_oracles, second_oracle])
    if output+1+working > width_limit:
        raise ValueError("The two-tick checkpoint exceeds the width guard")
    scratch = tuple(range(output+1, output+1+working))
    prepare = QuantumCircuit(output+1+working)

    def append(outer, oracle, controls, flag):
        wires = [None]*oracle.compute.num_qubits
        wires[oracle.output] = flag
        for i, wire in zip(oracle.search, controls, strict=True):
            wires[i] = wire
        for i, wire in zip(oracle.work, scratch[:len(oracle.work)], strict=True):
            wires[i] = wire
        outer.compose(oracle.compute, qubits=wires, inplace=True)

    for oracle, wire in zip(first_oracles, checkpoint, strict=True):
        append(prepare, oracle, inputs, wire)
    predicate = prepare.copy()
    append(predicate, second_oracle, checkpoint, output)
    predicate.compose(prepare.inverse(), inplace=True)
    cone = pulse_cone(network, target, candidates, background, 2)
    return InterventionOracle(predicate, inputs, (*checkpoint, *scratch), output, "two-tick checkpoint",
                              len(cone.instructions), len(cone.sources))
