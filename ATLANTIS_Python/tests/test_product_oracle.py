from pathlib import Path

import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector

from atlantis.bnet import load_bnet
from atlantis.quantum.intervention import pulse_predicate
from atlantis.quantum.product_oracle import ProductOracle, product_gates


def fixture(path: Path):
    path.write_text("targets,factors\nA,A\nB,B\nC,C\nD,D\nE,E\nF,F\n"
                    "U,((A | !B) & C) ^ D\nV,((A & B & C & D & E) | F) & !U\nY,U | V\n",
                    encoding="ascii")
    network = load_bnet(path)
    sites = [network.names.index(name) for name in "ABCDEF"]
    goals = ((network.names.index("Y"), 2, 1), (network.names.index("V"), 3, 0))
    base = np.zeros(network.n, dtype=np.uint8)
    base[sites[1]] = 1
    return network, sites, goals, base


def test_mixed_polarity_phase_and_flag_preserve_amplitudes(tmp_path):
    network, sites, goals, base = fixture(tmp_path/"model.bnet")
    rule = pulse_predicate(network, goals, sites, base)
    oracle = ProductOracle.compile(rule, 6)
    labels = np.arange(64)
    current = np.repeat(base[None, :], len(labels), axis=0)
    current[:, sites] ^= ((labels[:, None] >> np.arange(6)) & 1).astype(np.uint8)
    truth = np.ones(len(labels), dtype=bool)
    for step in range(1, 4):
        current = network.step(current)
        for target, tick, wanted in goals:
            if step == tick:
                truth &= current[:, target] == wanted
    assert 0 < np.count_nonzero(truth) < len(truth)
    signed = (1-2*truth.astype(int))/8

    phase = oracle.circuit()
    circuit = QuantumCircuit(phase.num_qubits)
    circuit.h(range(6))
    phased = Statevector.from_instruction(circuit.compose(phase))
    np.testing.assert_allclose(phased.data[:64], signed, atol=1e-12, rtol=0)
    np.testing.assert_allclose(phased.data[64:], 0, atol=1e-12, rtol=0)
    tensor = np.full((2,)*6, 1/8, dtype=complex, order="F")
    for controls in oracle.tensor_indices():
        tensor[controls] *= -1
    np.testing.assert_allclose(tensor.ravel(order="F"), signed, atol=1e-12, rtol=0)

    flag = oracle.circuit(flag=True)
    prep = QuantumCircuit(flag.num_qubits)
    prep.h(range(6))
    result = Statevector.from_instruction(prep.compose(flag))
    expected = np.zeros_like(result.data)
    expected[labels+64*truth.astype(np.int64)] = 1/8
    np.testing.assert_allclose(result.data, expected, atol=1e-12, rtol=0)
    np.testing.assert_allclose(result.evolve(flag.inverse()).data, Statevector.from_instruction(prep).data,
                               atol=1e-12, rtol=0)


def test_symbolic_multiplication_has_bounded_cost(tmp_path):
    network, sites, goals, base = fixture(tmp_path/"model.bnet")
    with pytest.raises(ValueError, match="product multiplication"):
        product_gates(pulse_predicate(network, goals, sites, base), max_products=0)
