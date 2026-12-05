from dataclasses import replace
import json
from types import SimpleNamespace

import pytest

from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import BnetSettings
from tools import resume_direct_gpu as resume


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    path = tmp_path / "test.bnet"
    path.write_text("targets,factors\nA,!A\nB,B | A\n", encoding="ascii")
    network = load_bnet(path)
    monkeypatch.setattr(resume, "_device", lambda: dict(name="fixture", free_mib=4096, used_mib=0, utilization=0))
    monkeypatch.setattr(resume, "version", lambda _: "fixture")

    def prepare(network, local, mode, memory, validate, wait, stats, batch, *, pack_width):
        def transition(previous):
            stats["circuits"] += 1
            return network.step(previous)
        return transition

    monkeypatch.setattr(resume, "_prepare_hybrid", prepare)
    settings = BnetSettings(mode="direct", starts=1, distribution="zero")
    return network, settings


def test_resumed_recurrence_matches_uninterrupted(prepared, tmp_path):
    network, settings = prepared
    path = tmp_path / "chunked.json"
    identity = {"fixture": 1}
    for expected in range(1, 5):
        partial = resume.advance(network, identity, path, settings, 16, 1)
        assert len(partial["history"])-1 == expected
    full = resume.advance(network, identity, tmp_path / "full.json", settings, 16, 16)
    assert partial["history"] == full["history"]
    assert partial["attractor"] == full["attractor"]
    assert full["attractor"]["transient"] == 2 and full["attractor"]["period"] == 2


def test_rejects_changed_manifest_invalid_update_and_fallback(prepared, tmp_path):
    network, settings = prepared
    path = tmp_path / "tamper.json"
    data = resume.advance(network, {"seed": 1}, path, settings, 16, 2)
    with pytest.raises(ValueError, match="fingerprint"):
        resume.advance(network, {"seed": 2}, path, settings, 16, 2)
    with pytest.raises(ValueError, match="strict direct"):
        resume.advance(network, {"seed": 1}, path, replace(settings, allow_classical_rules=True), 16, 2)
    data["history"][-1] = data["history"][0]
    path.write_text(json.dumps(data), encoding="ascii")
    with pytest.raises(ValueError, match="inconsistent"):
        resume.advance(network, {"seed": 1}, path, settings, 16, 2)


def test_product_packing_preserves_output_marginals_and_width_limit():
    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit_aer import AerSimulator
    from atlantis.quantum.bnet_engine import _pack_direct_circuits

    first = QuantumCircuit(2)
    first.x(0)
    first.cx(0, 1)
    second = QuantumCircuit(2)
    second.cx(0, 1)
    third = QuantumCircuit(3)
    third.x(1)
    small, large = SimpleNamespace(inputs=(0,), width=2), SimpleNamespace(inputs=(0,), width=3)
    templates = [(first, small, [0]), (second, small, [1]), (third, large, [0])]
    expected = ([0., 1.], [1., 0.], [0., 1., 0., 0.])
    for limit, circuit_widths in ((0, [2, 2, 3]), (4, [4, 3]), (7, [7])):
        circuits, positions = _pack_direct_circuits([(c.copy(), m, i) for c, m, i in templates], limit)
        assert [c.num_qubits for c in circuits] == circuit_widths
        result = AerSimulator(method="statevector").run(circuits, shots=1).result()
        assert result.success
        for (slot, key), output in zip(positions, expected, strict=True):
            np.testing.assert_allclose(result.data(slot)[key], output)
