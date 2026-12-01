from types import SimpleNamespace

import numpy as np
import pytest

from atlantis.bnet import load_bnet
from atlantis.io import load_network, network_from_dict, network_to_dict
from atlantis.quantum import bnet_engine as engine


def model(tmp_path, rules):
    path = tmp_path / "model.bnet"
    path.write_text("targets, factors\n"+rules, encoding="utf-8")
    return path


def test_bnet_names_order_conditions_and_round_trip(tmp_path):
    path = model(tmp_path, "Z.1, !input-1 & (Z.1 | A)\nA, Z.1\ninput-1,\n")
    raw = load_network(path)
    assert raw.names == ["Z.1", "A", "input-1"]
    assert raw.metadata["external_inputs"] == ["input-1"]
    with pytest.raises(ValueError, match="explicit fixed input"):
        engine.plan_bnet(raw)
    network = load_bnet(path, inputs={"input-1": 1})
    np.testing.assert_array_equal(network.step([[1, 0, 1]]), [[0, 1, 1]])
    assert network.rules[0].anf(fixed={2: 1}) == ()
    assert network.metadata["source"]["sha256"] == raw.metadata["source"]["sha256"]
    assert network_to_dict(network_from_dict(network_to_dict(network))) == network_to_dict(network)


@pytest.mark.parametrize("expression", ("A &", "(A", "A)", "A A", "()", "", "(!A &)"))
def test_invalid_syntax_has_useful_context(tmp_path, expression):
    if not expression:
        assert load_bnet(model(tmp_path, "A,\n")).rules == [None]
        return
    with pytest.raises(ValueError, match="Invalid rule for A"):
        load_bnet(model(tmp_path, f"A,{expression}\n"))


def test_long_expression_uses_iterative_evaluation(tmp_path):
    expression = "("*5200 + "A" + " | A)"*5200
    network = load_bnet(model(tmp_path, f"A,{expression}\n"))
    np.testing.assert_array_equal(network.step([[0], [1]]), [[0], [1]])
    assert network.rules[0].anf() == (1,)


def test_threshold_sampling_is_explicit_and_respects_fixed_inputs(tmp_path):
    path = model(tmp_path, "L,L\nM,M\nH,\n")
    network = load_bnet(path, inputs={"H": 1}, threshold_groups=[["L", "M", "H"]])
    _, draw = engine._encoding(network)
    np.testing.assert_array_equal(draw(np.random.default_rng(12), 3), np.ones((3, 3)))


def test_grouped_compilation_invariant_under_renaming_and_reordering(tmp_path):
    from qiskit.quantum_info import Statevector
    from atlantis.quantum.ross.grouped import grouped_circuit
    from atlantis.quantum.ross.modular import decode_joint, step

    initial = np.asarray([[a, b, c] for a in (0, 1) for b in (0, 1) for c in (0, 1)], dtype=np.uint8)
    variants = (
        ("A,!B\nB,A ^ B\nC,C\n", (0, 1, 2)),
        ("W,W\nY,X ^ Y\nX,!Y\n", (2, 1, 0)),
    )
    results = []
    for rules, order in variants:
        network = load_bnet(model(tmp_path, rules))
        net, modules, fallback, _ = engine._local_plan(network)
        assert not fallback
        actual = initial[:, order]
        tables = [decode_joint(Statevector.from_instruction(grouped_circuit(net, m))
                               .probabilities(list(range(m.width))), m) for m in modules]
        output = step(actual, modules, tables)
        np.testing.assert_array_equal(output, network.step(actual))
        results.append(output[:, np.argsort(order)])
    np.testing.assert_array_equal(*results)


def test_strict_plan_rejects_missing_gpu_and_unapproved_rule_fallback(tmp_path, monkeypatch):
    names = [f"A{i}" for i in range(16)]
    path = model(tmp_path, "".join(f"{name},{name}\n" for name in names)
                 + "out,"+" & ".join(names)+"\n")
    network = load_bnet(path)
    monkeypatch.setattr(engine, "_device", lambda: None)
    result = engine.plan_bnet(network)
    assert "NVIDIA device telemetry is unavailable" in result["rejection_reasons"]
    assert "Partial classical regulatory evaluation is prohibited" in result["rejection_reasons"]
    assert result["classical_rules"] == {"out": "Local support exceeds 15 inputs"}
    with pytest.raises(engine.ExecutionUnavailable, match="NVIDIA"):
        engine.run_bnet(network)


def test_refuse_identified_cpu_execution():
    result = SimpleNamespace(success=True, results=[SimpleNamespace(metadata={"device": "CPU"})])
    job = SimpleNamespace(result=lambda timeout: result)
    backend = SimpleNamespace(run=lambda circuits, shots: job)
    stats = dict(circuits=0, budget=1, gpu_seconds=0.)
    with pytest.raises(engine.ExecutionUnavailable, match="did not confirm GPU"):
        engine._timed_statevectors(backend, [object()], lambda: 1., stats)
    assert stats["circuits"] == 0


def test_windows_bridge_passes_paths_and_policy_as_arguments(tmp_path, monkeypatch):
    import subprocess
    from atlantis.bnet_ui import run_in_wsl

    commands = []

    def execute(args, **kwargs):
        commands.append(args)
        if args[4] == "wslpath":
            return SimpleNamespace(returncode=0, stdout="/mnt/c/path with spaces\n", stderr="")
        if args[4] == "printenv":
            return SimpleNamespace(returncode=0, stdout="/home/test\n", stderr="")
        return SimpleNamespace(returncode=0, stdout='{"actual_mode":"mps"}', stderr="")

    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    monkeypatch.setattr(subprocess, "run", execute)
    settings = engine.BnetSettings(mode="mps", allow_classical_rules=True)
    result = run_in_wsl(tmp_path / "quoted name.bnet", None, settings, True, "Test")
    command = commands[-1]
    assert command[:5] == ["wsl.exe", "-d", "Test", "--exec", "timeout"]
    assert "/home/test/.venvs/atlantis-tensornet/bin/python" in command
    assert "/mnt/c/path with spaces" in command
    assert "--allow-classical-rules" in command and "--plan" in command
    assert result == {"actual_mode": "mps"}


def test_plan_adapts_group_width_to_gpu_budget(tmp_path, monkeypatch):
    names = [f"A{i}" for i in range(14)]
    path = model(tmp_path, "".join(f"{name},{name}\n" for name in names)
                 + "out,"+" & ".join(names)+"\n")
    network = load_bnet(path)
    monkeypatch.setattr(engine, "_device", lambda: {"free_mib": 4096})
    assert not engine.plan_bnet(network)["classical_rules"]
    result = engine.plan_bnet(network, engine.BnetSettings(memory_mib=1))
    assert result["module_width_limit"] == 14
    assert result["classical_rules"] == {"out": "Local support exceeds 13 inputs"}


def test_coherent_search_does_not_admit_unconstrained_threshold_bits(tmp_path):
    path = model(tmp_path, "L,L\nH,H\n")
    network = load_bnet(path, threshold_groups=[["L", "H"]])
    result = engine.plan_bnet(network, engine.BnetSettings(mode="dense"))
    assert any("threshold groups require hybrid" in reason for reason in result["rejection_reasons"])
