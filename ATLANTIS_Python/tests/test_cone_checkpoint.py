import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector

from atlantis.bnet import load_bnet
from atlantis.quantum.cone_checkpoint import cone_checkpoint, schedule_checkpoint


def test_weighted_schedule_finds_a_split_balanced_cannot_use():
    schedule = schedule_checkpoint((3, 1, 4, 1, 2), (1, 40, 30, 2), 2)
    assert schedule is None  # Every ordered binary schedule must visit the large slice.
    schedule = schedule_checkpoint((3, 1, 4, 1, 2), (1, 40, 30, 2), 6)
    assert schedule is not None and schedule.split != 2 and schedule.peak <= 6


def test_cone_writer_preserves_phases_and_xors_into_arbitrary_destination(tmp_path):
    path = tmp_path/"rules.bnet"
    path.write_text("targets,factors\nx0,x1 ^ x2\nx1,x2 & e\nx2,!x1\nx3,!x3\n",
                    encoding="utf-8")
    network = load_bnet(path, inputs={"e": 1})
    writer, profile = cone_checkpoint(network, 3, readouts=("x0",), max_wires=8, trim_initial=True)
    assert "x3" not in writer.input_genes
    assert profile["initial_dependencies"] < network.n-1
    for dirty in (0, 1):
        circuit = QuantumCircuit(writer.circuit.num_qubits)
        for j in writer.inputs:
            circuit.h(j)
            circuit.s(j)
        if dirty:
            circuit.x(writer.outputs[0])
        circuit.compose(writer.circuit, inplace=True)
        actual = Statevector(circuit).data
        expected = np.zeros_like(actual)
        for label in range(1 << len(writer.inputs)):
            state = np.zeros((1, network.n), dtype=np.uint8)
            n_ones = 0
            basis = 0
            for pos, (name, wire) in enumerate(zip(writer.input_genes, writer.inputs, strict=True)):
                bit = (label >> pos) & 1
                state[0, network.index(name)] = bit
                basis |= bit << wire
                n_ones += bit
            for _ in range(3):
                state = network.step(state)
            basis |= (int(state[0,0]) ^ dirty) << writer.outputs[0]
            expected[basis] = (1j**n_ones) / np.sqrt(1 << len(writer.inputs))
        np.testing.assert_allclose(actual, expected, atol=1e-12)
