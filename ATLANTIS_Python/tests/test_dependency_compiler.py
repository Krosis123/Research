import numpy as np
import pytest
from qiskit.quantum_info import Statevector

from atlantis.expressions import from_expressions
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.dependency import Limits, _mixed, analyze_cones, cone_evolution, select_evolution
from atlantis.quantum.ross.circuits import search_circuit
from atlantis.quantum.ross.model import Network, exact_truth
from atlantis.quantum.tensornet import terminal_measurements


def test_feedback_constants_and_functional_support():
    network = from_expressions({'a': 'b AND c', 'b': 'a', 'c': '0'}, 'feedback')
    net = QuantumNetwork(network)
    for horizon in (1, 2, 3, 4):
        analysis = analyze_cones(net, horizon)
        states = np.asarray([list(format(i, '03b')) for i in range(8)], dtype=np.uint8)
        expected = states
        for _ in range(horizon):
            expected = network.step(expected)
        for gene, rule in enumerate(analysis.rules):
            influential = {j for j in range(3) if any(
                expected[i, gene] != expected[i ^ (1 << (2-j)), gene] for i in range(8))}
            assert set(rule.inputs) == influential
            assert influential <= analysis.structural[gene]
            for i, row in enumerate(states):
                mask = sum(int(row[j]) << k for k, j in enumerate(rule.inputs))
                assert sum(mask & term == term for term in rule.anf_terms) % 2 == expected[i, gene]


def test_mixed_clean_mapping_and_bounded_fallback():
    net = Network.create('mixed', {'a': 'a & b', 'b': 'b', 'c': '0'})
    limits = Limits(cone_width=1)
    analysis = analyze_cones(net, 2, limits)
    assert analysis.rules[0] is None
    with pytest.raises(ValueError, match='exceeded'):
        cone_evolution(net, 2, limits=limits)
    gate = _mixed(net, 2, analysis)
    initial = np.zeros(1 << gate.num_qubits, complex)
    expected = initial.copy()
    shift = gate.num_qubits-net.n
    for i in range(net.size):
        initial[i] = 1j**i / np.sqrt(net.size)
        expected[i | net.step(net.step(i)) << shift] = initial[i]
    np.testing.assert_allclose(Statevector(initial).evolve(gate).data, expected, atol=1e-12)
    _, method, choices = select_evolution(net, 2, limits=limits, retain_history=True)
    assert method == 'history' and 'mixed' in choices
    with pytest.raises(ValueError, match='No exact compiler'):
        select_evolution(net, 2, limits=Limits(memory_mib=0))


def test_sparse_local_compiler_avoids_global_table():
    net = Network.create('sparse', {f'g{i}': f'g{(i+1)%20}' for i in range(20)})
    analysis = analyze_cones(net, 5)
    assert analysis.entries == 200
    assert cone_evolution(net, 5).num_qubits == 40


def test_suppression_preserves_complete_cyclic_attractor_labels():
    net = Network.create('cycles', {'a': '~a', 'b': 'b'})
    truth = exact_truth(net)
    cycle = truth.attractors[0]
    circuit, _ = search_circuit(net, 3, [net.as_bits(x) for x in cycle], truth.basin_sizes[cycle],
                                evolution=cone_evolution)
    unitary, modes = terminal_measurements(circuit)
    expected = np.zeros(4)
    expected[list(truth.attractors[1])] = 0.5
    actual = Statevector.from_instruction(unitary).probabilities(tuple(reversed(modes)))
    np.testing.assert_allclose(actual, expected, atol=1e-12, rtol=0)
