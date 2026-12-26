from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector

from atlantis.bnet import BnetRule, load_bnet
from atlantis.bnet_cli import configuration
import atlantis.quantum.bnet_engine as engine
from atlantis.quantum.staged import esop, normalize, stages
from tools.bnet_reference import Reference

CASE = Path(__file__).resolve().parents[1]/"case study networks"/"CaseStudy1"
MODEL, CONFIG = CASE/"Network-corrected.bnet", CASE/"Network-inputs.json"
DEVICE = dict(name="CPU test double", free_mib=4096, used_mib=0, utilization=0)


def replay(compiled, rows):
    """Apply the X/MCX gates to basis states and check that inputs stay unchanged."""
    measured = {}
    for stage in compiled:
        lowering = stage.lowering
        wires = np.zeros((len(rows), lowering.width), dtype=np.uint8)
        for j, source in enumerate(lowering.inputs):
            wires[:, j] = measured[source] if source in measured else rows[:, source]
        before = wires[:, :-1].copy()
        for gate in lowering.gates:
            wires[:, gate[-1]] ^= np.all(wires[:, list(gate[:-1])], axis=1)
        np.testing.assert_array_equal(wires[:, :-1], before)
        measured[stage.output] = wires[:, -1]
    return measured[compiled[-1].output]


@pytest.fixture(scope="module")
def failing():
    if not MODEL.exists():
        pytest.skip("The 197-variable case study is not present")
    config = configuration(CONFIG)
    network = load_bnet(MODEL, **config)
    return network, Reference(MODEL, config["inputs"], network.names)


@pytest.fixture
def aer_double(monkeypatch):
    from qiskit_aer import AerSimulator

    class Double(AerSimulator):
        def __init__(self, **options):
            super().__init__(**dict(options, device="CPU", cuStateVec_enable=False))

        def available_devices(self):
            return ("GPU",)

        def run(self, circuits, **kwargs):
            job = super().run(circuits, **kwargs)

            def result(timeout):
                value = job.result(timeout=timeout)
                for item in value.results:
                    item.metadata.update(device="GPU", cuStateVec_enable=True)
                return value
            return SimpleNamespace(result=result)

    monkeypatch.setattr(engine, "_local_gpu_backend",
                        lambda memory: Double(method="statevector", max_memory_mb=1024))
    monkeypatch.setattr(engine, "_device", lambda: dict(DEVICE))


def test_failing_model_rejections_are_diagnosed(failing, monkeypatch):
    monkeypatch.setattr(engine, "_device", lambda: dict(DEVICE))
    network, _ = failing
    assert (network.n, len(network.clamped)) == (197, 13)
    for compiler, count in (("anf", 18), ("adaptive", 2)):
        plan = engine.plan_bnet(network, engine.BnetSettings(compiler=compiler))
        assert "Partial classical regulatory evaluation is prohibited" in plan["rejection_reasons"]
        assert len(plan["rejected_rules"]) == len(plan["classical_rules"]) == count
        assert plan["suggested_settings"] == {"compiler": "auto"}
        rows = {row["rule"]: row for row in plan["rejected_rules"]}
        assert (rows["src"]["required_wires"], rows["rac"]["required_wires"]) == (12, 13)
        assert all(row["category"] == "symbolic compiler budget" for row in rows.values())
        message = engine.rejection_message(plan)
        assert "src" in message and "needs 12 wires" in message and "--compiler auto" in message


def test_auto_admits_every_rule_of_the_failing_model(failing):
    network, reference = failing
    net, modules, fallback, stats = engine._local_plan(network, compiler="auto")
    assert not fallback and stats["max_module_wires"] <= 16 and net.wires == network.n
    dynamic = {i for i, name in enumerate(network.names) if name not in network.clamped}
    outputs = [i for module in modules for i in module.outputs]
    assert len(outputs) == 184 and set(outputs) == dynamic
    # Every assignment of every rescued rule, including variables that simplification removed.
    for target, lowering in net.alternatives.items():
        rows = reference.assignments([s for s in network.rules[target].sources if s not in reference.fixed])
        np.testing.assert_array_equal(
            replay((SimpleNamespace(output=target, lowering=lowering),), rows), reference.evaluate(target, rows))
    # The remaining rules use grouped ANF, evaluated here from the compiled terms.
    for target in dynamic-net.alternatives.keys():
        rule = net.rules[target]
        rows = reference.assignments([s for s in rule.inputs if s not in reference.fixed])
        value = np.zeros(len(rows), dtype=np.uint8)
        for term in rule.anf_terms:
            value ^= np.all(rows[:, [s for j, s in enumerate(rule.inputs) if term >> j & 1]], axis=1)
        np.testing.assert_array_equal(value, reference.evaluate(target, rows))


def test_auto_leaves_admitted_anf_plans_unchanged(tmp_path):
    path = tmp_path/"small.bnet"
    path.write_text("a, b & !c\nb, a | c\nc, a ^ b\n", encoding="utf-8")
    network = load_bnet(path)
    old, new = (engine._local_plan(network, compiler=c) for c in ("anf", "auto"))
    assert old[1] == new[1] and [r.anf_terms for r in old[0].rules] == [r.anf_terms for r in new[0].rules]


def test_strict_short_trajectory_of_the_failing_model(failing, aer_double):
    network, reference = failing
    settings = engine.BnetSettings(**engine.INTERACTIVE_PROFILE, starts=2, horizon=3)
    result = engine.run_bnet(network, settings, verify_transitions=True)
    assert result["verified_transition_rows"] == result["updates"] == 6
    assert not result["cpu_rules"] and not result["resource_plan"]["classical_rules"]
    assert result["quantum_regulatory_coverage"] == dict(
        dynamic_rules=184, gpu_rules=184, classical_rules=0, strict=True)


def test_reference_agrees_with_production_step(failing):
    network, reference = failing
    rows = np.random.default_rng(5).integers(0, 2, (64, network.n), dtype=np.uint8)
    for i, bit in reference.fixed.items():
        rows[:, i] = bit
    np.testing.assert_array_equal(network.step(rows.copy()), reference.step(rows))


@pytest.mark.parametrize("width", [3, 5, 16])
def test_random_expressions_are_exact(width):
    rng = np.random.default_rng(width)
    names = [f"v{i}" for i in range(30)]
    for _ in range(30):
        parts = [("!" if rng.integers(2) else "")+names[i]
                 for i in rng.integers(0, int(rng.integers(3, 31)), int(rng.integers(4, 80)))]
        while len(parts) > 1:
            i = int(rng.integers(len(parts)-1))
            parts[i:i+2] = [f"({parts[i]} {rng.choice(list('&|^'))} {parts[i+1]})"]
        rule = BnetRule(parts[0], names)
        fixed = {i: int(rng.integers(2)) for i in range(30) if rng.random() < .1}
        rows = rng.integers(0, 2, (2000, 30), dtype=np.uint8)
        for i, bit in fixed.items():
            rows[:, i] = bit
        compiled = stages(0, rule, fixed, width, 30)
        assert max(stage.lowering.width for stage in compiled) <= width
        np.testing.assert_array_equal(replay(compiled, rows), np.broadcast_to(rule.evaluate(rows), 2000))


def test_esop_is_a_clean_unitary_xor():
    names = list("ABCDE")
    rule = BnetRule("(A & !B) | (C & (D ^ E)) | (!A & B & !D)", names)
    lowering = esop(normalize(rule, {4: 1}), 16)
    circuit = QuantumCircuit(lowering.width)
    lowering.append(circuit, range(lowering.width))
    n = len(lowering.inputs)
    labels = np.arange(1 << n)
    rows = np.ones((len(labels), 5), dtype=np.uint8)
    for j, source in enumerate(lowering.inputs):
        rows[:, source] = (labels >> j) & 1
    values = rule.evaluate(rows).astype(int)
    rng = np.random.default_rng(9)
    initial = rng.normal(size=2 << n)+1j*rng.normal(size=2 << n)
    initial /= np.linalg.norm(initial)
    expected = np.empty_like(initial)
    for y in (0, 1):
        expected[labels+((y ^ values) << n)] = initial[labels+(y << n)]
    np.testing.assert_allclose(Statevector(initial).evolve(circuit).data, expected, atol=1e-12)


@pytest.mark.parametrize("operator", ["&", "|", "^"])
def test_fan_in_beyond_circuit_width_uses_stages(tmp_path, aer_double, operator):
    names = [f"a{i}" for i in range(40)]
    path = tmp_path/"wide.bnet"
    path.write_text("".join(f"{n},!{n}\n" for n in names)+"out,"+f" {operator} ".join(names)+"\n", encoding="utf-8")
    network = load_bnet(path)
    rng = np.random.default_rng(3)
    initial = rng.integers(0, 2, (4, 41), dtype=np.uint8)
    initial[0], initial[1] = 0, 1
    outcomes = []
    for mode in ("direct", "tables"):
        settings = engine.BnetSettings(mode=mode, compiler="auto", starts=4, horizon=8,
                                       direct_pack_width=12 if mode == "direct" else 0)
        result = engine.run_bnet(network, settings, initial_states=initial, verify_transitions=mode == "direct")
        plan = result["resource_plan"]
        assert plan["intermediate_bits"] > 0 and plan["stage_levels"] > 1 and plan["max_module_wires"] <= 21
        assert result["quantum_regulatory_coverage"]["strict"] and "out" in result["gpu_rules"]
        assert plan["max_fanin"] == 40
        outcomes.append((result["attractors"], result["transient_lengths"]))
    assert outcomes[0] == outcomes[1]


def test_dense_rule_exceeding_symbolic_budget_is_staged(monkeypatch):
    import atlantis.quantum.staged as staged
    monkeypatch.setattr(staged, "MAX_LIVE_NODES", 40)
    rng = np.random.default_rng(12)
    names = [f"x{i}" for i in range(14)]
    text = " | ".join("("+" & ".join(rng.choice(names, 5, replace=False))+")" for _ in range(60))
    rule = BnetRule(text, names)
    compiled = staged.stages(0, rule, {}, 16, 14)
    labels = np.arange(1 << 14)
    rows = ((labels[:, None] >> np.arange(14)) & 1).astype(np.uint8)
    assert len(compiled) > 1
    np.testing.assert_array_equal(replay(compiled, rows), rule.evaluate(rows))


def test_constant_and_self_regulated_rules():
    names = ["a", "b"]
    rows = np.array([[0, 0], [1, 0], [0, 1], [1, 1]], dtype=np.uint8)
    for text in ("a | !a", "a & !a", "a ^ a", "!a", "a", "(a & b) | (a & !b)"):
        rule = BnetRule(text, names)
        np.testing.assert_array_equal(replay(stages(0, rule, {}, 16, 2), rows),
                                      np.broadcast_to(rule.evaluate(rows), 4))


def test_exhausted_circuit_budget_names_the_settings(failing, aer_double):
    settings = engine.BnetSettings(compiler="auto", starts=2, horizon=3, circuit_budget=150)
    with pytest.raises(engine.ExecutionUnavailable, match="--circuit-budget"):
        engine.run_bnet(failing[0], settings)


def test_desktop_uses_strict_profile_and_explains_rejection(failing, qtapp, monkeypatch):
    from atlantis.bnet_ui import BnetDialog
    import atlantis.bnet_ui as ui

    monkeypatch.setattr(engine, "_device", lambda: dict(DEVICE))
    seen = []
    monkeypatch.setattr(ui, "Job", lambda work, parent: seen.append(work) or SimpleNamespace(
        success=SimpleNamespace(connect=lambda f: None), failure=SimpleNamespace(connect=lambda f: None),
        finished=SimpleNamespace(connect=lambda f: None), start=lambda: None))
    captured = []
    monkeypatch.setattr(ui, "plan_bnet", lambda network, settings: captured.append(settings))
    dialog = BnetDialog(None)
    dialog.source.setText(str(MODEL))
    dialog.config.setText(str(CONFIG))
    if dialog.wsl_distribution is not None:
        dialog.wsl_distribution.setText("")
    assert dialog.compiler.currentText() == "auto" and not dialog.fallback.isChecked()
    dialog._launch(True)
    seen[0](None, None)
    assert {key: getattr(captured[0], key) for key in engine.INTERACTIVE_PROFILE} == engine.INTERACTIVE_PROFILE
    assert not captured[0].allow_classical_rules
    dialog._result(engine.plan_bnet(failing[0], engine.BnetSettings()))
    assert "18 rules have no circuit" in dialog.status.text()
    assert "needs 12 wires" in dialog.output.toPlainText()
    dialog.job = None
