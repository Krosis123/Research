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
