import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector

from atlantis.quantum.ross.circuits import counting_circuit, search_circuit
from atlantis.quantum.ross.dependency import cone_evolution
from atlantis.quantum.ross.factored import factored_evolution, pareto_evolutions, shared_layer_evolution
from atlantis.quantum.ross.lifetime import schedule_evolution
from atlantis.quantum.ross.model import Network
from atlantis.quantum.ross.reversible import direct_evolution, pebbled_evolution
from atlantis.quantum.tensornet import terminal_measurements


def scheduled(net, horizon):
    return schedule_evolution(net, horizon, capacity=1)[0]


@pytest.mark.parametrize('compiler', [direct_evolution, pebbled_evolution, cone_evolution, factored_evolution])
@pytest.mark.parametrize('horizon', [1, 2, 3, 4, 5])
def test_clean_coherent_terminal_xor(compiler, horizon):
    net = Network.create('noninvertible', {'a': 'a & b', 'b': '~a'})
    circuit = compiler(net, horizon)
    shift = circuit.num_qubits - net.n
    rng = np.random.default_rng(7)
    inputs = rng.normal(size=16) + 1j * rng.normal(size=16)
    inputs /= np.linalg.norm(inputs)
    initial = np.zeros(1 << circuit.num_qubits, complex)
    expected = initial.copy()
    for x in range(4):
        fx = x
        for _ in range(horizon):
            fx = net.step(fx)
        for y in range(4):
            initial[x | y << shift] = inputs[4*x+y]
            expected[x | (y ^ fx) << shift] = inputs[4*x+y]
    actual = Statevector(initial).evolve(circuit)
    np.testing.assert_allclose(actual.data, expected, atol=1e-12, rtol=0)
    np.testing.assert_allclose(actual.evolve(circuit.inverse()).data, initial, atol=1e-12, rtol=0)


@pytest.mark.parametrize('compiler,horizon', [(direct_evolution, 4), (pebbled_evolution, 4),
    (cone_evolution, 4), (factored_evolution, 4), (shared_layer_evolution, 2), (scheduled, 2)])
def test_suppression_and_controlled_qpe(compiler, horizon):
    net = Network.create('noninvertible', {'a': 'a & b', 'b': 'b'})

    def probabilities(circuit):
        unitary, modes = terminal_measurements(circuit)
        return Statevector.from_instruction(unitary).probabilities(tuple(reversed(modes)))

    baseline, _ = search_circuit(net, horizon, ['00'], 2)
    compact, _ = search_circuit(net, horizon, ['00'], 2, evolution=compiler)
    np.testing.assert_allclose(probabilities(compact), probabilities(baseline), atol=1e-12, rtol=0)
    baseline = counting_circuit(net, horizon, ['00'], 2)
    compact = counting_circuit(net, horizon, ['00'], 2, evolution=compiler)
    np.testing.assert_allclose(probabilities(compact), probabilities(baseline), atol=1e-12, rtol=0)
    baseline_state, compact_state = (Statevector.from_instruction(
        circuit.remove_final_measurements(inplace=False)).data for circuit in (baseline, compact))
    active_size = 1 << (2 + net.n)
    np.testing.assert_allclose(compact_state[:active_size], baseline_state[:active_size], atol=1e-12, rtol=0)
    np.testing.assert_allclose(compact_state[active_size:], 0, atol=1e-12, rtol=0)
    np.testing.assert_allclose(baseline_state[active_size:], 0, atol=1e-12, rtol=0)


@pytest.mark.parametrize('compiler', [factored_evolution, shared_layer_evolution])
def test_nontrivial_shared_workspace_is_uncomputed(compiler):
    net = Network.create('shared', dict(a='a & b & c', b='a & b & c', c='a & b & c'))
    circuit = compiler(net, 2)
    assert circuit.num_qubits > 2*net.n
    shift = circuit.num_qubits-net.n
    vector = np.zeros(1 << circuit.num_qubits, complex)
    expected = vector.copy()
    for x in range(net.size):
        vector[x] = 1j**x / np.sqrt(net.size)
        expected[x | (net.step(net.step(x)) << shift)] = vector[x]
    final = Statevector(vector).evolve(circuit)
    np.testing.assert_allclose(final.data, expected, atol=1e-12)
    np.testing.assert_allclose(final.evolve(circuit.inverse()).data, vector, atol=1e-12)
    controlled = QuantumCircuit(circuit.num_qubits+1)
    controlled.append(circuit.to_gate().control(), [circuit.num_qubits, *range(circuit.num_qubits)])
    superposition = Statevector(np.concatenate([vector, vector])/np.sqrt(2))
    np.testing.assert_allclose(superposition.evolve(controlled).data,
                               np.concatenate([vector, expected])/np.sqrt(2), atol=1e-12)


def test_pareto_selector_enforces_compiled_cx_limit():
    net = Network.create('shared', dict(a='a & b & c', b='a & b & c', c='a & b & c'))
    builders = (factored_evolution, shared_layer_evolution)
    frontier, rows = pareto_evolutions(net, 2, builders=builders, max_cx=0)
    assert not frontier
    assert all(row['cx'] > 0 and not row['eligible'] for row in rows)
    frontier, rows = pareto_evolutions(net, 2, builders=builders)
    assert frontier and all(row['eligible'] for row in rows)
