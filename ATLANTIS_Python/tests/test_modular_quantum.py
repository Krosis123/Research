import numpy as np
import pytest
from qiskit.quantum_info import Statevector

from atlantis.expressions import from_expressions
from atlantis.model import decimal_to_binary
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.modular import circuit_for, classical_labels, decode_joint, plan, step


def fixture():
    # a drives both branches but changes every tick. b and c form a feedback loop.
    return from_expressions({'a': '~a', 'b': 'c ^ a', 'c': 'b', 'd': 'a', 'e': '0'})


@pytest.mark.parametrize('width', [3, 16])
def test_joint_transitions_and_temporal_boundaries(width):
    network = fixture()
    net = QuantumNetwork(network)
    modules = plan(net, width)
    tables = [decode_joint(Statevector.from_instruction(circuit_for(net, m)).probabilities(), m)
              for m in modules]
    for module, table in zip(modules, tables):
        np.testing.assert_array_equal(table, classical_labels(net, module))
    states = decimal_to_binary(np.arange(net.size), net.n)
    # Non-product law with a rare correlated initial state.
    correlated = states[[0, 31]]
    ideal = correlated.copy()
    actual = correlated.copy()
    for _ in range(6):
        np.testing.assert_array_equal(step(states, modules, tables), network.step(states))
        actual = step(actual, modules, tables)
        ideal = network.step(ideal)
        np.testing.assert_array_equal(actual, ideal)


def test_invalid_local_law_and_width():
    net = QuantumNetwork(fixture())
    with pytest.raises(ValueError, match='width limit'):
        plan(net, 1)
    module = plan(net)[0]
    with pytest.raises(ValueError, match='probability'):
        decode_joint(np.full(2**module.width, 0.25), module)


def test_clamps_and_independent_components():
    network = from_expressions({'a': 'a', 'b': 'a & b', 'c': '~c'})
    network.clamped['a'] = 0
    net = QuantumNetwork(network)
    modules = plan(net)
    assert [m.inputs for m in modules] == [(), (), (2,)]
    tables = [decode_joint(Statevector.from_instruction(circuit_for(net, m)).probabilities(), m)
              for m in modules]
    states = decimal_to_binary(np.arange(net.size), net.n)
    np.testing.assert_array_equal(step(states, modules, tables), network.step(states))
