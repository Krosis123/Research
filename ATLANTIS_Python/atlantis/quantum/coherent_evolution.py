"""Clean, bounded reversible evolution of an explicitly conditioned Boolean network."""
from dataclasses import dataclass
from math import pi

from qiskit import QuantumCircuit

from ..bnet import BnetRule
from ..model import TruthRule
from .reversible_bnet import Lowering
from .ross.circuits import phase_basis_state
from .ross.factored import _emit_terms
from .ross.general_period import trajectory_writer, update_plan


METHODS = ("shared", "checkpoint", "history")
MAX_GATES = 50_000


@dataclass(frozen=True)
class Evolution:
    circuit: QuantumCircuit
    inputs: tuple
    outputs: tuple
    input_genes: tuple
    genes: tuple
    horizon: int
    method: str
    layers: tuple

    @property
    def scratch(self):
        return self.circuit.num_qubits - len(self.inputs) - len(self.outputs)

    def phase(self, target, value=1):
        """Mark a terminal phenotype and explicitly erase the terminal register."""
        bit = self.outputs[self.genes.index(target)]
        if value not in (0, 1):
            raise ValueError("The terminal phenotype value must be Boolean")
        oracle = self.circuit.copy()
        if value == 0:
            oracle.x(bit)
        oracle.z(bit)
        if value == 0:
            oracle.x(bit)
        oracle.compose(self.circuit.inverse(), inplace=True)
        return oracle

    def grover(self, target, value, rounds, *, kickback=False):
        if type(rounds) is not int or not 0 <= rounds <= 256:
            raise ValueError("Use an integer round count from 0 through 256")
        if not self.inputs:
            raise ValueError("Search requires a nonempty independent input register")
        if kickback:
            if self.genes != (target,) or value not in (0, 1):
                raise ValueError("Kickback requires one selected Boolean terminal readout")
            phase = self.circuit.copy()
            phase.global_phase += pi*(1-value)
        else:
            phase = self.phase(target, value)
        diffuser = phase.copy_empty_like()
        diffuser.h(self.inputs)
        phase_basis_state(diffuser, list(self.inputs), "0"*len(self.inputs), pi)
        diffuser.h(self.inputs)
        diffuser.global_phase += pi
        if rounds*(phase.size()+diffuser.size()) > MAX_GATES:
            raise ValueError("Grover circuit exceeds the native operation budget")
        circuit = phase.copy_empty_like()
        circuit.h(self.inputs)
        if kickback and rounds:
            circuit.x(self.outputs[0])
            circuit.h(self.outputs[0])
        for _ in range(rounds):
            circuit.compose(phase, inplace=True)
            circuit.compose(diffuser, inplace=True)
        if kickback and rounds:
            circuit.h(self.outputs[0])
            circuit.x(self.outputs[0])
        return circuit


def shared_writer(network, dynamic, readouts, horizon, max_wires, layout, trim_initial):
    """Alias identities and repeated ANF nodes across times. Never expand a child ANF."""
    n = len(dynamic)
    zero, one = -1, -2
    held = {network.index(name): bit for name, bit in network.clamped.items()}
    base = {}
    truth = None
    for i in dynamic:
        rule = network.rules[i]
        if isinstance(rule, BnetRule):
            sources, masks = rule.sources, rule.anf(fixed=held)
        else:
            # An authored local TruthRule is an input specification. No trajectory is evaluated.
            from .adapter import QuantumNetwork
            if truth is None:
                truth = QuantumNetwork(network)
            adapted = truth.rules[i]
            sources, masks = adapted.inputs, adapted.anf_terms
        base[i] = tuple(tuple(source for j, source in enumerate(sources) if mask & (1 << j))
                        for mask in masks)

    interned, nodes = {}, {}
    snapshot = {**{i: one if bit else zero for i, bit in held.items()},
                **dict(zip(dynamic, range(n), strict=True))}
    layers = []
    for _ in range(horizon):
        following = snapshot.copy()
        count = len(nodes)
        for gene, terms in base.items():
            polynomial = set()
            for term in terms:
                children = {snapshot[j] for j in term}
                if zero not in children:
                    polynomial.symmetric_difference_update((tuple(sorted(children-{one})),))
            if not polynomial:
                node = zero
            elif polynomial == {()}:
                node = one
            elif len(polynomial) == 1 and len(next(iter(polynomial))) == 1:
                node = next(iter(polynomial))[0]
            else:
                key = tuple(sorted(polynomial))
                if key not in interned:
                    interned[key] = n+len(nodes)
                    nodes[interned[key]] = key
                node = interned[key]
            following[gene] = node
        layers.append(len(nodes)-count)
        snapshot = following

    roots = tuple(snapshot[gene] for gene in readouts)
    needed, sources = set(), {i for i in roots if 0 <= i < n}
    pending = [i for node in roots if node in nodes for term in nodes[node] for i in term]
    while pending:
        node = pending.pop()
        if node < n:
            sources.add(node)
        elif node not in needed:
            needed.add(node)
            pending.extend(i for term in nodes[node] for i in term)
    all_initial = readouts == dynamic and not trim_initial
    selected = tuple(range(n)) if all_initial else tuple(sorted(sources))
    count = len(selected)+len(roots)
    width = count+len(needed)
    if width > max_wires:
        raise ValueError(f"Shared history requires {width} wires ({len(needed)} scratch)")
    work = 2*sum(len(nodes[node]) for node in needed)
    work += sum(len(nodes[root]) if root in nodes and root not in needed else 1 for root in roots)
    if work > MAX_GATES:
        raise ValueError("Shared trajectory exceeds the native operation budget")
    if all_initial:
        inputs, outputs = registers(n, layout)
    else:
        inputs, outputs = tuple(range(len(selected))), tuple(range(len(selected), count))
    wires = {**dict(zip(selected, inputs, strict=True)), **dict(zip(sorted(needed), range(count, width), strict=True))}
    compute = QuantumCircuit(width)
    for node in sorted(needed):
        _emit_terms(compute, [frozenset(term) for term in nodes[node]], wires, wires[node])
    circuit = compute.copy()
    for root, target in zip(roots, outputs, strict=True):
        if root in wires:
            circuit.cx(wires[root], target)
        elif root == one:
            circuit.x(target)
        elif root != zero:
            _emit_terms(circuit, [frozenset(term) for term in nodes[root]], wires, target)
    circuit.compose(compute.inverse(), inplace=True)
    return circuit, inputs, outputs, tuple(layers), tuple(dynamic[i] for i in selected)


def registers(count, layout):
    if layout == "paired":
        return tuple(range(0, 2*count, 2)), tuple(range(1, 2*count, 2))
    return tuple(range(count)), tuple(range(count, 2*count))


def compile_evolution(network, horizon, *, method="shared", max_wires=256, layout="paired",
                      readouts=None, trim_initial=False):
    """Return a clean XOR writer, including for nonzero destination registers."""
    if type(horizon) is not int or not 1 <= horizon <= 16:
        raise ValueError("Evolution requires an integer horizon from 1 through 16")
    if method not in METHODS or layout not in ("paired", "registers") or not 2 <= max_wires <= 512:
        raise ValueError("Unknown evolution method, layout or invalid wire budget")
    if network.weights is not None or network.metadata.get("threshold_groups"):
        raise ValueError("Use explicit Boolean rules on an unrestricted binary domain")
    network.require_resolved_rules()
    dynamic = tuple(i for i, name in enumerate(network.names) if name not in network.clamped)
    if not 1 <= len(dynamic) <= 32:
        raise ValueError("Evolution admits 1 through 32 dynamic variables")
    if any(not isinstance(network.rules[i], (BnetRule, TruthRule)) for i in dynamic):
        raise ValueError("Every dynamic variable needs a BNET or authored Boolean rule")
    terminal = dynamic if readouts is None else tuple(network.index(name) for name in readouts)
    if not terminal or len(set(terminal)) != len(terminal) or set(terminal)-set(dynamic):
        raise ValueError("Readouts must be distinct dynamic variables")
    if (terminal != dynamic or trim_initial) and method != "shared":
        raise ValueError("Selective registers require shared evolution")
    if method == "shared":
        circuit, inputs, outputs, layers, active = shared_writer(
            network, dynamic, terminal, horizon, max_wires, layout, trim_initial,
        )
    else:
        dynamic, writers, scratch = update_plan(network, "adaptive")
        mid = horizon-1 if method == "history" else (horizon-1).bit_length()
        count = len(dynamic)
        width = (2+mid)*count+scratch
        if width > max_wires:
            raise ValueError(f"{method} requires {width} wires ({width-2*count} scratch)")
        update_size = sum(len(w.gates) if isinstance(w, Lowering) else len(w.anf_terms) for w in writers)
        calls = 2*horizon-1 if method == "history" else 3**mid
        if update_size*calls > MAX_GATES:
            raise ValueError("Checkpoint exceeds the native operation budget")
        inputs, outputs = registers(count, layout)
        pool = [tuple(range(j*count, (j+1)*count)) for j in range(2, 2+mid)]
        circuit = QuantumCircuit(width)
        work = list(range(width-scratch, width))
        writer = trajectory_writer(dynamic, writers, work, full_history=method == "history")
        writer(circuit, inputs, outputs, pool, horizon)
        layers = ()
        active = dynamic
    if circuit.size() > MAX_GATES:
        raise ValueError("Evolution exceeds the native operation budget")
    circuit.name = f"evolution_{method}_{horizon}"
    return Evolution(circuit, inputs, outputs, tuple(network.names[i] for i in active), tuple(network.names[i] for i in terminal),
                     horizon, method, layers)
