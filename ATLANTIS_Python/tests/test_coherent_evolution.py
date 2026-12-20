import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector

from atlantis.bnet import load_bnet
from atlantis.quantum.coherent_evolution import compile_evolution
from tools.benchmark_coherent_evolution import full_check, grover_verify, preparation


@pytest.fixture
def network(tmp_path):
    path = tmp_path/"cycle.bnet"
    path.write_text("A, (B & C) | E\nB, A ^ B\nC, B\n", encoding="utf-8")
    return load_bnet(path, inputs={"E": 0})


@pytest.mark.parametrize("method", ["shared", "history", "checkpoint"])
def test_clean_xor_evolution_preserves_phases_and_arbitrary_destination(network, method):
    evolution = compile_evolution(network, 4, method=method)
    prepared = preparation(evolution)
    actual = Statevector.from_instruction(prepared.compose(evolution.circuit)).data
    checked = full_check(actual, network, evolution)
    assert checked["off_support_weight"] < 1e-13
    assert checked["amplitude_error"] < 1e-13
    assert checked["entanglement_entropy_bits"] > 0
    dirty = prepared.copy()
    dirty.x(list(evolution.outputs[::2]))
    original = Statevector.from_instruction(dirty).data
    with_output = dirty.compose(evolution.circuit).compose(evolution.circuit.inverse())
    np.testing.assert_allclose(Statevector.from_instruction(with_output).data, original, atol=1e-13)
    displaced = prepared.compose(evolution.circuit)
    displaced.x(list(evolution.outputs[::2]))
    displaced.compose(evolution.circuit, inplace=True)
    np.testing.assert_allclose(Statevector.from_instruction(displaced).data, original, atol=1e-13)


def test_multistep_phase_oracle_interferes_and_amplifies(network):
    evolution = compile_evolution(network, 2)
    circuit = preparation(evolution)
    circuit.compose(evolution.phase("A"), inplace=True)
    circuit.h(list(evolution.inputs))
    checked = full_check(Statevector.from_instruction(circuit).data, network, evolution, interference=True)
    assert checked["amplitude_error"] < 1e-13
    compact = compile_evolution(network, 2, readouts=("A",))
    for value in (0, 1):
        circuit = compact.grover("A", value, 3, kickback=True)
        assert isinstance(circuit, QuantumCircuit)
        assert not {"measure", "reset"} & circuit.count_ops().keys()
        measured = grover_verify(Statevector.from_instruction(circuit).data, network, compact, "A", value, 3)
        assert 0 < measured["marked_count"] < 1 << len(compact.inputs)
        assert measured["probability_error"] < 1e-13
        assert measured["off_support_weight"] < 1e-13


def test_selected_terminal_keeps_only_its_initial_dependencies(network):
    evolution = compile_evolution(network, 1, readouts=("C",))
    assert evolution.input_genes == ("B",)
    assert evolution.genes == ("C",)
    assert evolution.circuit.num_qubits == 2
    state = Statevector.from_instruction(preparation(evolution).compose(evolution.circuit)).data
    assert full_check(state, network, evolution)["amplitude_error"] < 1e-13
