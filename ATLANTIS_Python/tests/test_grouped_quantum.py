import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector

from atlantis.expressions import from_expressions
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.grouped import grouped_circuit, grouped_plan, period_oracle
from atlantis.quantum.ross.modular import Module, circuit_for


def test_shared_product_uncomputes_scratch():
    net = QuantumNetwork(from_expressions(dict(a='a & b', b='a & b', c='a & b')))
    module = Module((0, 1), (0, 1, 2))
    actual = Statevector.from_instruction(grouped_circuit(net, module)).data
    expected = Statevector.from_instruction(circuit_for(net, module)).data
    np.testing.assert_allclose(actual[:len(expected)], expected, atol=1e-12)
    np.testing.assert_allclose(actual[len(expected):], 0, atol=1e-12)


def test_group_plan_bounds_and_partition():
    net = QuantumNetwork(from_expressions(dict(a='a & b ^ c', b='a & b', c='b | c')))
    groups = grouped_plan(net, max_width=5)
    assert sorted(g for m in groups for g in m.outputs) == [0, 1, 2]
    assert len(groups) < 3
    assert max(m.width for m in groups) <= 5


@pytest.mark.parametrize('period,excluded', [(1, ()), (2, ()), (2, (3, 0))])
def test_controlled_phase_and_cleanup(period, excluded):
    net = QuantumNetwork(from_expressions(dict(a='a ^ (b & c)', b='b', c='c')))
    oracle = period_oracle(net, period, excluded)
    state = np.zeros(2**(oracle.num_qubits+1), complex)
    # Non-product complex amplitudes on the input and control.
    rng = np.random.default_rng(9)
    values = rng.normal(size=16)+1j*rng.normal(size=16)
    state[:16] = values/np.linalg.norm(values)
    expected = state.copy()
    for x in range(net.size):
        first = net.step(x)
        marked = first == x if period == 1 else first != x and net.step(first) == x
        if marked and x not in excluded:
            expected[2*x+1] *= -1
    circuit = QuantumCircuit(oracle.num_qubits+1)
    circuit.append(oracle.to_gate().control(), range(circuit.num_qubits))
    actual = Statevector(state).evolve(circuit)
    np.testing.assert_allclose(actual.data, expected, atol=1e-10)
    np.testing.assert_allclose(actual.evolve(circuit.inverse()).data, state, atol=1e-10)
