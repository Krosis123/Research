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


def test_multiple_start_auto_plan_requires_direct_execution(tmp_path, monkeypatch):
    net = load_bnet(model(tmp_path, "A,!A\n"))
    monkeypatch.setattr(engine, "_device", lambda: {"free_mib": 4096})
    for mode, expected in (("auto", "direct"), ("tables", "tables"), ("grouped", "tables")):
        plan = engine.plan_bnet(net, engine.BnetSettings(mode=mode, starts=4))
        assert plan["selected_mode"] == expected


def test_cli_parses_all_boolean_settings(tmp_path, monkeypatch, capsys):
    from atlantis import bnet_cli

    path = model(tmp_path, "A,!A\n")
    received = []

    def plan(network, settings):
        received.append((settings.allow_classical_rules, settings.retain_fixed_controls))
        return {"selected_mode": settings.mode}

    monkeypatch.setattr(bnet_cli, "plan_bnet", plan)
    assert bnet_cli.main([str(path), "--plan"]) == 0
    assert bnet_cli.main([str(path), "--plan", "--allow-classical-rules", "--retain-fixed-controls"]) == 0
    assert received == [(False, False), (True, True)]
    assert '"selected_mode": "auto"' in capsys.readouterr().out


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


@pytest.mark.parametrize("mode", ("mps", "native"))
def test_windows_bridge_passes_paths_and_policy_as_arguments(tmp_path, monkeypatch, mode):
    import subprocess
    from atlantis.bnet_ui import run_in_wsl

    commands = []

    def execute(args, **kwargs):
        commands.append(args)
        if args[4] == "wslpath":
            return SimpleNamespace(returncode=0, stdout="/mnt/c/path with spaces\n", stderr="")
        if args[4] == "printenv":
            return SimpleNamespace(returncode=0, stdout="/home/test\n", stderr="")
        return SimpleNamespace(returncode=0, stdout=f'{{"actual_mode":"{mode}"}}', stderr="")

    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    monkeypatch.setattr(subprocess, "run", execute)
    settings = engine.BnetSettings(mode=mode, allow_classical_rules=mode=="mps")
    archive = tmp_path/"cohort with spaces.json" if mode=="native" else None
    result = run_in_wsl(tmp_path / "quoted name.bnet", None, settings, True, "Test", archive=archive, prefix=16)
    command = commands[-1]
    assert command[:5] == ["wsl.exe", "-d", "Test", "--exec", "timeout"]
    assert "/home/test/.venvs/atlantis-tensornet/bin/python" in command
    assert "/mnt/c/path with spaces" in command
    assert ("--allow-classical-rules" in command)==(mode=="mps")
    assert "--plan" in command and "--compact" in command
    assert command[command.index("--mode")+1]==mode
    if archive:
        assert command[command.index("--archive-prefix")+1]=="16"
    assert result == {"actual_mode": mode}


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


@pytest.mark.parametrize("starts,batch_size", [(1, 1), (3, 16)])
def test_direct_reexecutes_circuits_for_each_tick(tmp_path, monkeypatch, starts, batch_size):
    from qiskit_aer import AerSimulator

    batches = []

    class AerCpuTestDouble(AerSimulator):
        def __init__(self, **options):
            super().__init__(**dict(options, device="CPU", cuStateVec_enable=False))

        def available_devices(self):
            return ("GPU",)

        def run(self, circuits, **kwargs):
            batches.append(len(circuits))
            job = super().run(circuits, **kwargs)

            def result(timeout):
                value = job.result(timeout=timeout)
                for experiment in value.results:
                    experiment.metadata.update(device="GPU", cuStateVec_enable=True)
                return value

            return SimpleNamespace(result=result)

    monkeypatch.setattr(engine, "_local_gpu_backend",
                        lambda memory: AerCpuTestDouble(method="statevector", max_memory_mb=memory))
    monkeypatch.setattr(engine, "_device", lambda: dict(name="test double", free_mib=4096,
                                                      used_mib=0, utilization=0))
    path = model(tmp_path, "A,!A & I\nI,\n")
    network = load_bnet(path, inputs={"I": 1})
    settings = engine.BnetSettings(mode="direct", starts=starts, direct_batch_size=batch_size)
    result = engine.run_bnet(network, settings, initial_states=[[0, 1]] * starts,
                             verify_transitions=True)
    assert result["circuits"] == sum(batches) == 2
    assert result["updates"] == result["verified_transition_rows"] == 2 * starts
    assert result["gpu_rules"] == ["A"] and not result["cpu_rules"]
    assert result["attractors"][0]["period"] == 2
    assert result["regulatory_edges"] == [[0, 0], [1, 0]]
    assert result["discovery_samples"] == [{"state_hex": "40", "attractor_index": 0}] * starts


def test_direct_rejects_incomplete_module_plan(tmp_path):
    network = load_bnet(model(tmp_path, "A,!A\n"))
    with pytest.raises(engine.ExecutionUnavailable, match="every regulatory target exactly once"):
        engine._prepare_hybrid(network, (None, (), {}, {}), "direct", 4096, None, None, {})


def test_direct_opt_in_wider_lowering_respects_memory_and_preserves_tables(tmp_path, monkeypatch):
    names = [f"a{i}" for i in range(24)]
    path = model(tmp_path, "".join(f"{name},{name}\n" for name in names)
                 + "out," + " | ".join(names) + "\n")
    network = load_bnet(path)
    monkeypatch.setattr(engine, "_device", lambda: {"free_mib": 4096})
    default = engine.plan_bnet(network, engine.BnetSettings(mode="direct", compiler="adaptive"))
    assert "out" in default["classical_rules"]
    wide = engine.BnetSettings(mode="direct", compiler="adaptive", direct_alternative_width=25)
    admitted = engine.plan_bnet(network, wide)
    assert admitted["classical_rules"] == {} and admitted["max_module_wires"] == 25
    low_memory = engine.plan_bnet(network, engine.BnetSettings(mode="direct", compiler="adaptive",
                                                              direct_alternative_width=25, memory_mib=512))
    assert "out" in low_memory["classical_rules"]
    tables = engine.plan_bnet(network, engine.BnetSettings(mode="tables", compiler="adaptive",
                                                          direct_alternative_width=25))
    assert "out" in tables["classical_rules"]


def test_case_sensitive_benchmark_relabel_keeps_distinct_inputs(tmp_path):
    from tools.benchmark_direct_scaling import case_safe_export

    source = model(tmp_path, "A,a ^ I\na,A\n")
    output = tmp_path / "relabeled.bnet"
    mapping, _ = case_safe_export(source, output)
    assert list(mapping.values()) == ["A", "a", "I"]
    network = load_bnet(output, inputs={"qnode_0002": 1})
    np.testing.assert_array_equal(network.step([[1, 1, 1], [0, 0, 1]]), [[0, 1, 1], [1, 0, 1]])


def test_synthetic_scaling_network_has_no_inactive_padding(tmp_path):
    import networkx as nx
    from tools.benchmark_direct_scaling import synthetic_model

    path = tmp_path / "synthetic.bnet"
    path.write_text(synthetic_model(100), encoding="ascii")
    network = load_bnet(path)
    graph = nx.DiGraph()
    for target, rule in enumerate(network.rules):
        support = 0
        terms = rule.anf()
        for term in terms:
            support |= term
        assert support.bit_count() == len(rule.sources)
        assert any(term.bit_count() > 1 for term in terms)
        graph.add_edges_from((source, target) for source in rule.sources)
    assert len(graph) == network.n == 100 and nx.is_strongly_connected(graph)
