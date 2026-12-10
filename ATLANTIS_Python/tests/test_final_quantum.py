import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector

from atlantis.bnet import load_bnet
from atlantis.quantum.adaptive_search import adaptive_search, fixed_point_circuit
from atlantis.quantum.backend_policy import select_exact_backend
from atlantis.quantum.coherent_evolution import compile_evolution
from atlantis.quantum.sparse_statevector import sparse_program


def test_sparse_compilation_preserves_open_controls_and_cross_word_indices():
    circuit = QuantumCircuit(70)
    circuit.h(65)
    circuit.cx(65, 69, ctrl_state=0)
    circuit.s(69)
    program = sparse_program(circuit)
    assert program.preparation == (65,)
    assert program.support == 2
    assert program.controls.tolist() == [[0, 2], [0, 0]]
    assert program.required.tolist() == [[0, 0], [0, 0]]
    assert program.words.tolist() == [1, -2]
    assert select_exact_backend(circuit, "exact_support", 4096).backend == "sparse"
    with pytest.raises(ValueError, match="requires an estimated"):
        select_exact_backend(circuit, "full_vector", 4096)
    circuit.h(69)
    with pytest.raises(ValueError, match="preparation prefix"):
        select_exact_backend(circuit, "exact_support", 4096)
    assert select_exact_backend(circuit, "selected_amplitudes", 4096).backend == "tensor"


@pytest.mark.parametrize("value", [0, 1])
def test_pi_over_three_cubes_failure_and_cleans_workspace(tmp_path, value):
    path = tmp_path/"and.bnet"
    path.write_text("A, A\nB, B\nC, A & B\n", encoding="utf-8")
    writer = compile_evolution(load_bnet(path), 2, readouts=("C",))
    expected = .25 if value else .75
    for level in range(4):
        circuit = fixed_point_circuit(writer, "C", value, level)
        amplitudes = Statevector.from_instruction(circuit).data
        assert np.sum(abs(amplitudes[4:])**2) < 1e-24
        marked = [3] if value else [0, 1, 2]
        assert np.sum(abs(amplitudes[marked])**2) == pytest.approx(1-(1-expected)**(3**level), abs=1e-12)


@pytest.mark.parametrize("method", ["bbht", "fixed-point"])
def test_search_verifies_samples_and_respects_query_limits(method):
    result = adaptive_search(method, 4, lambda attempt: 0, lambda label: False, np.random.default_rng(3),
                             call_budget=5, attempt_budget=7)
    assert not result["success"]
    assert result["oracle_calls"] <= 5
    assert result["verifications"] == len(result["attempts"]) <= 7
    assert result["oracle_calls"] == sum(a["oracle_calls"] for a in result["attempts"])
    found = adaptive_search(method, 4, lambda attempt: 7, lambda label: label == 7, np.random.default_rng(3))
    assert found["success"] and found["verifications"] == 1 and found["oracle_calls"] == 0
