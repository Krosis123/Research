import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector

from atlantis.bnet import BnetRule
from atlantis.quantum.reversible_bnet import decision, factored


@pytest.mark.parametrize("compiler", [factored, lambda r,f,w: factored(r,f,w,recycle=True),
                                      decision, lambda r,f,w: decision(r,f,w,ordering="reverse")])
@pytest.mark.parametrize("expression", ["(A & B) | (!(A ^ C) & (B | D))",
    "((A | B) & (A | C)) ^ ((A | B) & D)", "(A ^ (B | C)) & (!D | C)",
    "((A ^ 1) & (D | C)) ^ (B & !(C ^ D))", "(1 ^ 0) | ((0 ^ 1) & A)"])
def test_reversible_truth_cleanup_and_phase(compiler, expression):
    rule = BnetRule(expression, list("ABCD"))
    fixed = {3: 1}
    lowering = compiler(rule, fixed, 16)
    circuit = QuantumCircuit(lowering.width)
    lowering.append(circuit, tuple(range(lowering.width)))
    n = len(lowering.inputs)
    labels = np.arange(1 << n)
    rows = np.zeros((len(labels), 4), dtype=np.uint8)
    rows[:,3] = 1
    for bit, node in enumerate(lowering.inputs):
        rows[:,node] = (labels >> bit) & 1
    values = np.broadcast_to(rule.evaluate(rows), (len(labels),))
    # A complex superposition of every input and both target values tests every
    # basis column, including input-dependent phase and leakage into scratch.
    rng = np.random.default_rng(768)
    amplitudes = rng.normal(size=2*len(labels)) + 1j*rng.normal(size=2*len(labels))
    amplitudes /= np.linalg.norm(amplitudes)
    initial = np.zeros(1 << lowering.width, dtype=complex)
    initial[:len(amplitudes)] = amplitudes
    expected = np.zeros_like(initial)
    for y in (0,1):
        expected[labels + ((y ^ values) << n)] = amplitudes[labels + (y << n)]
    actual = Statevector(initial).evolve(circuit)
    np.testing.assert_allclose(actual.data, expected, atol=1e-12)
    np.testing.assert_allclose(actual.evolve(circuit.inverse()).data, initial, atol=1e-12)
    kickback = np.zeros_like(initial)
    kickback[:len(labels)] = 1/np.sqrt(2*len(labels))
    kickback[len(labels):2*len(labels)] = -kickback[:len(labels)]
    sign = np.tile(1-2*values.astype(int),2)
    expected = kickback.copy()
    expected[:2*len(labels)] *= sign
    np.testing.assert_allclose(Statevector(kickback).evolve(circuit).data, expected, atol=1e-12)


@pytest.mark.parametrize("compiler", [factored, lambda r,f,w: factored(r,f,w,recycle=True), decision])
def test_seeded_random_truth_tables(compiler):
    rng = np.random.default_rng(626)
    names = list("ABCDE")
    for _ in range(15):
        expr = "A"
        for _ in range(5):
            op = rng.choice(["&","|","^"])
            variable = rng.choice(names)
            expr = f"({expr} {op} {'!' if rng.integers(2) else ''}{variable})"
        rule = BnetRule(expr, names)
        lowering = compiler(rule, {}, 16)
        circuit = QuantumCircuit(lowering.width)
        n = len(lowering.inputs)
        for wire in range(n):
            circuit.h(wire)
        lowering.append(circuit, tuple(range(circuit.num_qubits)))
        rows = np.zeros((1<<n,len(names)), dtype=np.uint8)
        labels = np.arange(len(rows))
        for j, source in enumerate(lowering.inputs):
            rows[:,source] = (labels >> j) & 1
        expected = np.zeros(1 << lowering.width)
        expected[labels + (np.asarray(rule.evaluate(rows),dtype=int) << n)] = 1/len(rows)
        np.testing.assert_allclose(Statevector.from_instruction(circuit).probabilities(), expected, atol=1e-12)
