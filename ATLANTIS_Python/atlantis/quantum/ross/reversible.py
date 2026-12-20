"""Experimental exact terminal evolution with clean workspace."""

from qiskit import QuantumCircuit

from .circuits import append_rule, gene_qubit
from .model import Rule


def direct_evolution(net, horizon):
    """Synthesize F**horizon from bounded truth tables using the ANF transform."""
    if type(horizon) is not int or not 1 <= horizon <= 16 or not 1 <= net.n <= 8:
        raise ValueError('Direct synthesis is limited to 1–8 genes and horizons 1–16')
    terminal = []
    for start in range(net.size):
        state = start
        for _ in range(horizon):
            state = net.step(state)
        terminal.append(state)
    circuit = QuantumCircuit(2 * net.n, name='direct_terminal')
    inputs = tuple(reversed(range(net.n)))
    for gene in range(net.n):
        bit = gene_qubit(net, 0, gene)
        values = [(state >> bit) & 1 for state in terminal]
        for wire in range(net.n):
            for mask in range(net.size):
                if mask & (1 << wire):
                    values[mask] ^= values[mask ^ (1 << wire)]
        rule = Rule('', inputs, (), tuple(i for i, value in enumerate(values) if value))
        append_rule(circuit, rule, list(range(net.n)), net.n + bit)
    return circuit


def pebbled_evolution(net, horizon):
    """Compute a midpoint, bridge to the output, then uncompute the midpoint."""
    if type(horizon) is not int or not 1 <= horizon <= 16:
        raise ValueError('Pebbled synthesis is limited to horizons 1–16')
    leaf = QuantumCircuit(2 * net.n, name='update')
    for gene, rule in enumerate(net.rules):
        inputs = [gene_qubit(net, 0, source) for source in rule.inputs]
        append_rule(leaf, rule, inputs, gene_qubit(net, 1, gene))

    def bridge(steps):
        if steps == 1:
            return leaf.to_gate()
        registers = 2 + (steps - 1).bit_length()
        circuit = QuantumCircuit(registers * net.n, name=f'bridge_{steps}')
        first = list(range(net.n))
        middle = list(range(net.n, 2 * net.n))
        output = list(range((registers - 1) * net.n, registers * net.n))
        scratch = list(range(2 * net.n, (registers - 1) * net.n))
        left = bridge(steps // 2)
        right = bridge(steps - steps // 2)
        left_wires = first + scratch[:left.num_qubits - 2 * net.n] + middle
        right_wires = middle + scratch[:right.num_qubits - 2 * net.n] + output
        circuit.append(left, left_wires)
        circuit.append(right, right_wires)
        circuit.append(left.inverse(), left_wires)
        return circuit.to_gate()

    operation = bridge(horizon)
    result = QuantumCircuit(operation.num_qubits, name='pebbled_terminal')
    result.append(operation, range(operation.num_qubits))
    return result
