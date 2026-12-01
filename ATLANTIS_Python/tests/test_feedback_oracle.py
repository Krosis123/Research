from pathlib import Path

import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector

from atlantis.expressions import from_expressions
from atlantis.feedback import Reconstruction, conditioned_graphs, feedback_vertices
from atlantis.io import load_network
from atlantis.model import Network, TruthRule, decimal_to_binary
from atlantis.quantum.adapter import QuantumNetwork
from atlantis.quantum.ross.compact import compact_oracle
from atlantis.quantum.ross.feedback_oracle import feedback_phase, fixed_point_residuals, reconstruct_candidate


def fixture(name):
    if name == 'none':
        return from_expressions({'a': '~a', 'b': 'b'}), {}
    if name == 'external':
        model = Network(['e', 'a', 'b'], rules=[None, TruthRule([0, 1], [0, 0, 0, 1]),
                                              TruthRule([2], [0, 1])],
                        metadata={'external_inputs': ['e']})
        model.clamped['e'] = 1
        return model, {'e': 1}
    if name == 'shared':
        return from_expressions({'a': 'a ^ (a & b)', 'b': 'b ^ (a & b)', 'c': 'c ^ (a & b)'}), {}
    return load_network(Path(__file__).resolve().parents[1] / 'examples/quantum' / f'{name}.json'), {}


def check_controlled(oracle, n, marked):
    circuit = QuantumCircuit(oracle.num_qubits+1)
    circuit.append(oracle.to_gate().control(), range(circuit.num_qubits))
    rng = np.random.default_rng(241)
    amplitudes = np.zeros(1 << circuit.num_qubits, complex)
    amplitudes[:2 << n] = rng.normal(size=2 << n)+1j*rng.normal(size=2 << n)
    amplitudes /= np.linalg.norm(amplitudes)
    expected = amplitudes.copy()
    expected[[2*label+1 for label in marked]] *= -1
    observed = Statevector(amplitudes).evolve(circuit)
    np.testing.assert_allclose(observed.data, expected, rtol=0, atol=1e-10)
    np.testing.assert_allclose(observed.evolve(circuit.inverse()).data, amplitudes, rtol=0, atol=1e-10)


@pytest.mark.parametrize('name', ['rossini4', 'giacomantonio5', 'none', 'external', 'shared'])
def test_feedback_phase_against_complete_fixed_points(name):
    model, held = fixture(name)
    graph, _, fixed = conditioned_graphs(model, held)
    feedback, order, _ = feedback_vertices(graph)
    plan = Reconstruction(model, feedback, order, fixed)
    table = decimal_to_binary(np.arange(1 << model.n), model.n)
    full_labels = np.flatnonzero((model.step(table) == table).all(axis=1))
    full_states = {tuple(table[label]) for label in full_labels}
    projected = {sum(int(state[g]) << i for i, g in enumerate(feedback)): state for state in full_states}
    residuals, _ = fixed_point_residuals(plan)
    rebuilt = {}
    for label in range(1 << len(feedback)):
        state = reconstruct_candidate(plan, label)
        if state is not None:
            rebuilt[label] = tuple(state)
    assert rebuilt == projected

    check_controlled(compact_oracle(QuantumNetwork(model), 1, block_size=min(4, model.n)),
                     model.n, full_labels)
    exclusions = tuple(sorted(projected)[:1])
    for share in (False, True):
        oracle = feedback_phase(residuals, exclusions, share=share)
        check_controlled(oracle, len(feedback), set(projected)-set(exclusions))
    if name == 'shared':
        assert feedback_phase(residuals, share=True).num_qubits == feedback_phase(residuals).num_qubits+1
