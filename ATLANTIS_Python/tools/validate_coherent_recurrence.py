"""One exact, small-domain quantum recurrence and interference check."""

import json
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit

from atlantis.model import Network, TruthRule
from atlantis.quantum.coherent_evolution import compile_evolution


def clean_mcx(circuit, controls, target, scratch):
    """Use a linear Toffoli ladder and return all work bits to zero."""
    chain = [(controls[0], controls[1], scratch[0])]
    chain.extend(
        (controls[i], scratch[i - 2], scratch[i - 1])
        for i in range(2, len(controls) - 1)
    )
    for gate in chain:
        circuit.ccx(*gate)
    circuit.ccx(controls[-1], scratch[len(controls) - 3], target)
    for gate in reversed(chain):
        circuit.ccx(*gate)


def compare(circuit, left, right, flag, scratch):
    """Toggle the flag iff both registers are equal, preserving their data."""
    for control, target in zip(right, left, strict=True):
        circuit.cx(control, target)
    circuit.x(left)
    clean_mcx(circuit, left, flag, scratch)
    circuit.x(left)
    for control, target in zip(right, left, strict=True):
        circuit.cx(control, target)


def sparse_amplitudes(circuit):
    """Apply the circuit's gates to a bounded sparse complex statevector."""
    amplitudes = {0: 1.0 + 0.0j}
    inverse_sqrt_two = 1 / np.sqrt(2)
    for item in circuit.data:
        gate = item.operation.name
        masks = [1 << circuit.find_bit(q).index for q in item.qubits]
        target = masks[-1]
        controls = sum(masks[:-1])
        if gate == "h":
            updated = {}
            for label, value in amplitudes.items():
                zero = label & ~target
                one = zero | target
                half = value * inverse_sqrt_two
                updated[zero] = updated.get(zero, 0) + half
                updated[one] = updated.get(one, 0) + (-half if label & target else half)
            amplitudes = {label: value for label, value in updated.items() if value != 0}
        elif gate in {"x", "cx", "ccx"}:
            amplitudes = {
                (label ^ target if (label & controls) == controls else label): value
                for label, value in amplitudes.items()
            }
        elif gate == "cz":
            mask = controls | target
            amplitudes = {
                label: -value if (label & mask) == mask else value
                for label, value in amplitudes.items()
            }
        else:
            raise ValueError(f"Unexpected gate in the validation circuit: {gate}")
        if len(amplitudes) > 4096:
            raise ValueError("Validation exceeded its 4,096-amplitude budget")
    phase = np.exp(1j * float(circuit.global_phase))
    return {label: value * phase for label, value in amplitudes.items()}


def main():
    path = Path(__file__).resolve().parents[1] / "examples/quantum/budding-yeast-taoma15.json"
    source = json.loads(path.read_text(encoding="utf-8"))
    names = source["names"]
    rules = [TruthRule(item["sources"], item["outputs"]) for item in source["rules"]]
    original = Network(names, rules=rules)
    # Phase 6B.3 archived cycle, used only to select a closed subcube.
    cycle = np.array([list(map(int, row)) for row in ("100000011000000", "100001100111111")])
    free = np.flatnonzero(cycle[0] != cycle[1])
    held = np.flatnonzero(cycle[0] == cycle[1])
    n = len(free)
    conditioned = Network(names, rules=rules, clamped={names[i]: int(cycle[0, i]) for i in held})
    writer = compile_evolution(conditioned, 1, method="shared")
    assert writer.input_genes == tuple(names[i] for i in free) and writer.scratch == 0

    horizon = 3
    history = [tuple(range(t, n * (horizon + 1), horizon + 1)) for t in range(horizon + 1)]
    flags = (n * (horizon + 1), n * (horizon + 1) + 1)
    width = flags[-1] + 1 + n - 2
    scratch = tuple(range(flags[-1] + 1, width))
    evolution = QuantumCircuit(width)
    for previous, following in zip(history[:-1], history[1:], strict=True):
        mapping = dict(zip(writer.inputs, previous, strict=True))
        mapping.update(zip(writer.outputs, following, strict=True))
        for item in writer.circuit.data:
            wires = [mapping[writer.circuit.find_bit(q).index] for q in item.qubits]
            if item.operation.name == "mcx":
                clean_mcx(evolution, wires[:-1], wires[-1], scratch)
            else:
                evolution.append(item.operation, wires)

    comparison = QuantumCircuit(width)
    compare(comparison, history[1], history[3], flags[0], scratch)
    compare(comparison, history[2], history[3], flags[1], scratch)
    oracle = evolution.compose(comparison)
    oracle.x(flags[1])
    oracle.cz(*flags)
    oracle.x(flags[1])
    oracle.compose(comparison.inverse(), inplace=True)
    oracle.compose(evolution.inverse(), inplace=True)

    circuit = QuantumCircuit(width)
    labels = history[0]
    circuit.h(labels)
    circuit.compose(oracle, inplace=True)
    circuit.h(labels)
    circuit.x(labels)
    circuit.h(labels[-1])
    clean_mcx(circuit, labels[:-1], labels[-1], scratch)
    circuit.h(labels[-1])
    circuit.x(labels)
    circuit.h(labels)
    circuit.global_phase += np.pi  # Diffusion is 2|s><s| - I.
    indices = [sum(((x >> j) & 1) << q for j, q in enumerate(labels)) for x in range(1 << n)]
    amplitudes = sparse_amplitudes(circuit)
    actual = np.array([amplitudes.get(index, 0) for index in indices])

    # The original classical rules run only as an independent final check.
    states = np.tile(cycle[0], (1 << n, 1))
    states[:, free] = (np.arange(1 << n)[:, None] >> np.arange(n)) & 1
    trajectory = [states]
    for _ in range(horizon):
        updated = original.step(trajectory[-1])
        np.testing.assert_array_equal(updated[:, held], states[:, held])
        trajectory.append(updated)
    marked = np.all(trajectory[3] == trajectory[1], axis=1) & np.any(trajectory[3] != trajectory[2], axis=1)
    earlier = np.all(trajectory[2] == trajectory[0], axis=1) & np.any(trajectory[2] != trajectory[1], axis=1)
    assert marked.sum() == 104 and earlier.sum() == 4
    phase = (1 - 2 * marked.astype(int)) / np.sqrt(len(states))
    expected = 2 * phase.mean() - phase
    overlap = np.vdot(expected, actual)
    assert abs(overlap) > 0.99
    np.testing.assert_allclose(actual * (overlap.conjugate() / abs(overlap)), expected, atol=1e-9)
    np.testing.assert_allclose(sum(abs(a) ** 2 for a in amplitudes.values()), 1, atol=1e-9)
    np.testing.assert_allclose(np.vdot(actual, actual).real, 1, atol=1e-9)

    elementary = oracle.decompose(gates_to_decompose=["ccx"])
    lowered = circuit.decompose(gates_to_decompose=["ccx"])
    print(json.dumps({
        "labels": 1 << n, "marked": int(marked.sum()), "marked_at_cutoff_two": int(earlier.sum()),
        "marked_probability": float(np.sum(np.abs(actual[marked]) ** 2)),
        "max_amplitude_error": float(np.max(np.abs(actual * overlap.conjugate() / abs(overlap) - expected))),
        "clean_probability": float(np.vdot(actual, actual).real),
        "wires": width, "oracle_gates": elementary.size(), "oracle_depth": elementary.depth(),
        "oracle_toffolis": oracle.count_ops().get("ccx", 0),
        "prepare_and_grover_gates": lowered.size(), "prepare_and_grover_depth": lowered.depth(),
        "prepare_and_grover_toffolis": circuit.count_ops().get("ccx", 0),
    }))


if __name__ == "__main__":
    main()
