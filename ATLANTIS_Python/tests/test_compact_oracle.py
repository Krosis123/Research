import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector

from atlantis.expressions import from_expressions
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.compact import compact_oracle
from atlantis.quantum.ross.grouped import amplify, period_oracle


@pytest.mark.parametrize('period', [1, 2])
@pytest.mark.parametrize('excluded', [(), (0, 3)])
def test_coherent_control_inverse_and_phase(period, excluded):
    net = QuantumNetwork(from_expressions({'a': 'a ^ (b & c)', 'b': 'b', 'c': 'c'}))
    compact = compact_oracle(net, period, excluded, block_size=2)
    old = period_oracle(net, period, excluded)
    rng = np.random.default_rng(81)
    inputs = rng.normal(size=16) + 1j*rng.normal(size=16)
    inputs /= np.linalg.norm(inputs)
    for oracle in (compact, old):
        state = np.zeros(1 << (oracle.num_qubits+1), complex)
        state[:16] = inputs
        expected = state.copy()
        for x in range(net.size):
            first = net.step(x)
            marked = x == first if period == 1 else x != first and net.step(first) == x
            if marked and x not in excluded:
                expected[2*x+1] *= -1
        controlled = QuantumCircuit(oracle.num_qubits+1)
        controlled.append(oracle.to_gate().control(), range(controlled.num_qubits))
        actual = Statevector(state).evolve(controlled)
        np.testing.assert_allclose(actual.data, expected, atol=1e-10)
        np.testing.assert_allclose(actual.evolve(controlled.inverse()).data, state, atol=1e-10)
        amplified = Statevector.from_instruction(amplify(oracle, net.n, 2)).probabilities()
        if oracle is compact:
            proposal = amplified[:net.size]
        else:
            np.testing.assert_allclose(amplified[:net.size], proposal, atol=1e-10)
        assert amplified[net.size:].sum() < 1e-12


def test_yeast_sized_fixed_point_register():
    net = QuantumNetwork(from_expressions({f'a{i}': f'a{i}' for i in range(15)}))
    assert compact_oracle(net, 1, block_size=4).num_qubits == 23
