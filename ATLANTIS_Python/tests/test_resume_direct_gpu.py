from dataclasses import replace
import json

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

    def prepare(network, local, mode, memory, validate, wait, stats, batch):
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
