"""End-to-end checks of solution-independent bounded BNET discovery."""
import json

import numpy as np
import pytest

pytest.importorskip("qiskit")
from qiskit.quantum_info import Statevector

from atlantis.bnet import load_bnet
from atlantis.bnet_cli import main
from atlantis.quantum.bnet_recurrence import (
    RecurrenceSettings, compile_recurrence, run_recurrence, run_recurrence_series,
)
from atlantis.quantum.recurrence_sparse import sparse_sample


def model(tmp_path, rules, **options):
    path = tmp_path / "network.bnet"
    path.write_text(rules, encoding="utf-8")
    return load_bnet(path, **options)


@pytest.mark.parametrize("backend", ["dense", "sparse", "mps"])
def test_unknown_period_and_fixed_input(tmp_path, backend):
    if backend != "sparse":
        pytest.importorskip("qiskit_aer")
    network = model(tmp_path, "A, E & A & !B\nB, !A & !B\n", inputs={"E": 1})
    result = run_recurrence(network, RecurrenceSettings(3, distribution="zero", backend=backend))
    assert result["status"] == "verified_witness"
    assert result["period"] == result["quantum_period"] == 2
    assert result["quantum_cycle"] == [[0, 1, 1], [0, 0, 1]]
    assert result["terminal_measurement_bits"] == 10
    assert result["attractor"] == [[0, 0, 1], [0, 1, 1]]
    assert result["verification_steps"] == result["forward_transition_calls"] == 3
    assert result["inverse_transition_calls"] == 0
    # The same unmodified model also has a fixed point, found by an exact-period search.
    fixed = run_recurrence(network, RecurrenceSettings(3, period=1, backend=backend, attempts=16, seed=7))
    assert fixed["status"] == "verified_witness"
    assert fixed["attractor"] == [[1, 0, 1]]
    assert fixed["quantum_period"] == 1


def test_coherent_phase_and_transient_cutoff(tmp_path, monkeypatch):
    network = model(tmp_path, "A, !A & !B\nB, A & !B\n")
    settings = RecurrenceSettings(3, backend="sparse")
    circuits = compile_recurrence(network, settings)
    # All cycle phases recur in three ticks. The fourth start needs a transient tick first.
    marked = Statevector.from_instruction(circuits.initial.compose(circuits.oracle))
    amplitudes = [marked.data[i] for i in range(4)]
    np.testing.assert_allclose(amplitudes, [-0.5, -0.5, -0.5, 0.5], atol=1e-12)
    assert np.count_nonzero(np.abs(marked.data[4:]) > 1e-12) == 0
    amplified = Statevector.from_instruction(circuits.attempt(1))
    # With three marks out of four, one Grover iterate overshoots entirely.
    probabilities = amplified.probabilities()
    np.testing.assert_allclose(sum(probabilities[i] for i in range(3, len(probabilities), 4)), 1)
    found = run_recurrence(network, RecurrenceSettings(4, backend="sparse"))
    assert found["period"] == 3
    assert len(found['attractor']) == 3
    assert found['initial_state'] == [1, 1]
    assert found['initial_state'] not in found['attractor']
    assert sparse_sample(circuits.attempt(1), 4, np.random.default_rng(9)) & 3 == 3

    def no_classical_transition(*args):
        pytest.fail("A negative terminal flag must not call the classical evaluator")

    monkeypatch.setattr(type(network), "step", no_classical_transition)
    failed = run_recurrence(network, RecurrenceSettings(2, backend="sparse", attempts=4))
    assert failed["status"] == "not_found_within_budget"
    assert failed["verification_steps"] == 0
    assert failed["phase_oracle_calls"] > 0
    assert failed["inverse_transition_calls"] == 2*failed["phase_oracle_calls"]


def test_one_round_amplifies_an_unknown_period_mark(tmp_path):
    network = model(tmp_path, "A, !A & B\nB, A & !B\n")
    circuit = compile_recurrence(network, RecurrenceSettings(1))
    probability = []
    for rounds in (0, 1):
        output = Statevector.from_instruction(circuit.attempt(rounds)).probabilities()
        probability.append(sum(value for i, value in enumerate(output) if circuit.measured_period(i)))
    np.testing.assert_allclose(probability, [0.25, 1], atol=1e-12)
    sample = sparse_sample(circuit.attempt(1), 4, np.random.default_rng(1))
    assert circuit.measured_period(sample) == 1
    assert sample & 3 == 0


def test_binary_period_uses_smallest_matching_lag(tmp_path):
    network = model(tmp_path, "A, A\nB, !B\n")
    for period, expected in ((None, 2), (2, 2), (4, 0)):
        circuit = compile_recurrence(network, RecurrenceSettings(4, period=period, distribution="zero"))
        label = sparse_sample(circuit.attempt(0), 4, np.random.default_rng(0))
        assert circuit.measured_period(label) == expected
        assert all((label >> flag) & 1 == 0 for flag in circuit.flags)


def test_packed_sparse_high_wire_and_mixing_boundary():
    from qiskit import QuantumCircuit

    circuit = QuantumCircuit(77)
    circuit.h(0)
    circuit.cx(0, 76)
    circuit.z(76)
    circuit.cx(0, 76)
    circuit.h(0)
    circuit.cx(0, 76)
    stats = {}
    label = sparse_sample(circuit, 2, np.random.default_rng(1), stats=stats)
    assert label == (1 << 76) | 1
    assert stats["peak_live_entries"] == 2
    assert stats["support_visits"] >= 7
    with pytest.raises(RuntimeError, match="nonzero workspace"):
        invalid = QuantumCircuit(77)
        invalid.x(76)
        invalid.h(0)
        sparse_sample(invalid, 2, np.random.default_rng(1))


def test_legal_threshold_superposition_and_closure(tmp_path):
    network = model(tmp_path, "L, L\nH, H\n", threshold_groups=[["L", "H"]])
    settings = RecurrenceSettings(1, backend="sparse")
    circuit = compile_recurrence(network, settings)
    probabilities = Statevector.from_instruction(circuit.initial).probabilities()
    np.testing.assert_allclose(probabilities[:4], [1/3, 1/3, 0, 1/3])
    result = run_recurrence(network, settings)
    assert result["prepared_labels"] == 3
    assert result["threshold_closure"] == "proved"
    assert result["period"] == 1

    invalid = model(tmp_path, "L, 0\nH, 1\n", threshold_groups=[["L", "H"]])
    with pytest.raises(ValueError, match="leave the declared legal encoding"):
        run_recurrence(invalid, settings, planning=True)


def test_cli_and_resource_report(tmp_path, capsys):
    pytest.importorskip("qiskit_aer")
    network = model(tmp_path, "".join(f"X{i}, !X{i}\n" for i in range(8)))
    path = tmp_path / "network.bnet"
    assert main(["recurrence", str(path), "--horizon", "2", "--memory-mib", "1", "--plan"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["dynamic_bits"] == network.n
    assert plan["backend"] == "sparse"
    assert not plan["backends"]["dense"]["admitted"]
    assert plan["prepared_labels"] == 256
    with pytest.raises(ValueError, match="No coherent simulation backend"):
        run_recurrence(network, RecurrenceSettings(2, backend="dense", memory_mib=1))


def test_multiple_targets_use_only_measured_unique_cycles(tmp_path, monkeypatch):
    network = model(tmp_path, "A, A & !B\nB, !A & !B\n")
    original = type(network).step
    replays = []

    def verify_only(self, rows):
        replays.append(len(rows))
        return original(self, rows)

    monkeypatch.setattr(type(network), "step", verify_only)
    result = run_recurrence(network, RecurrenceSettings(3, targets=3, attempts=8, oracle_budget=0,
                                                       backend="sparse", seed=42))
    assert result["status"] == "partial_witnesses"
    assert result["stop_reason"] == "search_budget"
    assert [stage["excluded_orbit_states"] for stage in result["stages"]] == [0, 2, 3]
    assert {item["quantum_period"] for item in result["witnesses"]} == {1, 2}
    assert replays == [3, 3]
    assert len(result["attempts"]) == 8
    assert result["forward_transition_calls"] == 24
    assert result["inverse_transition_calls"] == 0


def test_exclusion_marks_terminal_cycle_not_start_or_rotation(tmp_path):
    network = model(tmp_path, "A, A & !B\nB, !A & !B\n")
    measured = run_recurrence(network, RecurrenceSettings(3, distribution="zero", backend="sparse"))
    base = compile_recurrence(network, RecurrenceSettings(3, targets=2))
    stage = base.with_exclusions(measured["quantum_cycle"])
    vector = Statevector.from_instruction(stage.initial.compose(stage.oracle)).data
    # Only the undiscovered fixed point remains marked. Both phases and their transient start are excluded.
    np.testing.assert_allclose(vector[:4], [0.5, -0.5, 0.5, 0.5], atol=1e-12)
    assert np.count_nonzero(np.abs(vector[4:]) > 1e-12) == 0
    measured = sparse_sample(stage.attempt(1), 4, np.random.default_rng(1))
    assert stage.measured_period(measured) == 1
    assert measured & 3 == 1


def test_progressive_cutoffs_carry_only_measured_orbits(tmp_path):
    network = model(tmp_path, "A, A & !B\nB, !A & !B\n")
    schedule = [RecurrenceSettings(h, backend="sparse", attempts=8, seed=42) for h in (2, 3)]
    first, second = run_recurrence_series(network, schedule)
    assert first["status"] == second["status"] == "verified_witness"
    assert first["preexisting_excluded_orbit_states"] == 0
    assert second["preexisting_excluded_orbit_states"] == first["quantum_period"]
    assert {first["quantum_period"], second["quantum_period"]} == {1, 2}
    assert first["prepared_labels"] == second["prepared_labels"] == 4
    with pytest.raises(ValueError, match="increasing unknown-period horizons"):
        run_recurrence_series(network, schedule[::-1])


def test_anf_budget_falls_through_to_an_exact_reversible_writer(tmp_path, monkeypatch):
    network = model(tmp_path, "A, !A\n")

    def exceed_budget(*args, **kwargs):
        raise ValueError("Symbolic ANF product budget exceeded")

    monkeypatch.setattr(type(network.rules[0]), "anf", exceed_budget)
    result = run_recurrence(network, RecurrenceSettings(2, backend="sparse"))
    assert result["rule_synthesis"] == "adaptive_reversible"
    assert result["quantum_period"] == 2
    assert result["attractor"] == [[0], [1]]


def test_sampled_non_power_of_two_preserves_multiplicity_and_interferes(tmp_path):
    network = model(tmp_path, "A, A & !B\nB, !A & !B\n")
    rows = [[1, 1], [1, 1], [1, 0]]
    settings = RecurrenceSettings(2, backend="sparse")
    circuits = compile_recurrence(network, settings, cohort=rows)
    vector = Statevector.from_instruction(circuits.initial.compose(circuits.oracle)).data
    np.testing.assert_allclose(vector[:4], np.array([1, 1, -1, 0])/np.sqrt(3), atol=1e-12)
    assert np.count_nonzero(np.abs(vector[4:]) > 1e-12) == 0
    output = Statevector.from_instruction(circuits.attempt(1)).probabilities()
    marked = sum(value for i, value in enumerate(output) if circuits.measured_period(i))
    np.testing.assert_allclose(marked, 25/27, atol=1e-12)
    sampled = sparse_sample(circuits.attempt(1), 4, np.random.default_rng(1))
    assert circuits.measured_period(sampled) == 1


def test_sampled_multiple_verified_attractors(tmp_path):
    network = model(tmp_path, "A, A & !B\nB, !A & !B\n")
    rows = [[0, 0], [0, 1], [1, 0], [1, 1]]
    result = run_recurrence(network, RecurrenceSettings(3, targets=2, attempts=8, oracle_budget=0,
                                                       backend="sparse"), cohort=rows)
    assert result["status"] == "target_reached"
    assert {w["period"] for w in result["witnesses"]} == {1, 2}
    for witness in result["witnesses"]:
        assert rows[witness["cohort_index"]] == witness["initial_state"]
    assert result["verification_steps"] == 6
    assert result["forward_load_calls"] == len(result["attempts"])
    assert result["inverse_load_calls"] == 0


def test_ten_thousand_valid_index_states():
    from atlantis.quantum.recurrence_cohort import prepare_index

    circuit = prepare_index(14, tuple(range(14)), 10_000)
    stats = {}
    outcome = sparse_sample(circuit, 1 << 14, np.random.default_rng(10), stats=stats)
    assert 0 <= outcome < 10_000
    assert stats["peak_live_entries"] == 10_000
    assert stats["norm"] == pytest.approx(1)


def test_original_cohort_uses_ordered_rows_without_loading_a_solution(tmp_path, capsys):
    from hashlib import sha256

    model_path = tmp_path / "model.bnet"
    model_path.write_text("v0, !v0\n", encoding="utf-8")
    rows = np.array([[0], [1], [0]], dtype=np.uint8)
    states_path = tmp_path / "states.npz"
    np.savez(states_path, states=np.packbits(rows, axis=1))
    manifest = tmp_path / "cohort.json"
    manifest.write_text(json.dumps({
        "schema": "atlantis-source-cohort-v1", "fixed_inputs": {}, "node_names": ["original"],
        "starts": 3, "initial_sha256": sha256(rows.tobytes()).hexdigest(),
        "model": {"path": model_path.name, "sha256": sha256(model_path.read_bytes()).hexdigest()},
        "states": {"path": states_path.name, "sha256": sha256(states_path.read_bytes()).hexdigest()},
        "reference": {"path": "must-not-be-loaded.json"},
    }), encoding="utf-8")
    assert main(["recurrence", "--archive-cohort", str(manifest), "--horizon", "2"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["cohort_origin"] == "explicit"
    assert result["prepared_labels"] == 3
    assert result["cohort_seed"] is None
    assert result["quantum_period"] == 2


def test_affine_valid_index_mapping_and_inverse(tmp_path):
    from qiskit.quantum_info import Statevector
    from atlantis.quantum.recurrence_cohort import affine_cohort

    network = model(tmp_path, "X, X ^ E\nY, Y\n", inputs={"E": 1})
    settings = RecurrenceSettings(2, backend="sparse", sample_size=3, cohort_seed=27, cohort_generator="affine")
    circuits = compile_recurrence(network, settings)
    generated = affine_cohort(network, 3, 27)
    assert circuits.affine_rank == generated.rank
    assert (generated.rows[:, 2] == 1).all()
    expected = {}
    for i, bits in enumerate(generated.rows):
        label = i + sum(int(bits[j]) << wire for j, wire in zip(circuits.dynamic, circuits.history[0], strict=True))
        expected[label] = 1/np.sqrt(3)
    loaded = circuits.initial.compose(circuits.loader)
    state = Statevector.from_instruction(loaded).data
    assert np.flatnonzero(abs(state) > 1e-12).tolist() == sorted(expected)
    np.testing.assert_allclose([state[i] for i in expected], list(expected.values()))
    cleaned = Statevector.from_instruction(loaded.compose(circuits.loader.inverse())).data
    np.testing.assert_allclose(cleaned, Statevector.from_instruction(circuits.initial).data, atol=1e-12)
    report = run_recurrence(network, settings)
    assert report["quantum_period"] == 2
    assert report["duplicate_configurations"] == 3-len(np.unique(generated.rows, axis=0))
    assert report["forward_load_calls"] == 1


def test_affine_non_power_of_two_rank_zero():
    from atlantis.model import Network
    from atlantis.quantum.recurrence_cohort import affine_cohort

    network = Network(["E"], rules=[None], clamped={"E": 1})
    cohort = affine_cohort(network, 3, 27)
    assert cohort.rank == 0
    assert cohort.distinct == 1
    assert cohort.rows.tolist() == [[1], [1], [1]]


def test_mixed_affine_loader_is_invertible_and_preserves_distinct_count(tmp_path):
    from atlantis.quantum.recurrence_cohort import affine_cohort

    network = model(tmp_path, "A, A\nB, B\nC, C\nD, D\n")
    base, mixed = (affine_cohort(network, 5, 12, mix=do_mix) for do_mix in (False, True))
    assert base.rank == mixed.rank
    assert base.distinct == mixed.distinct
    assert len(mixed.mixing) == 3
    circuits = compile_recurrence(network, RecurrenceSettings(
        1, sample_size=5, cohort_seed=12, cohort_generator="affine-mixed",
    ))
    assert circuits.loader.count_ops().get("ccx") == 3
    state = Statevector.from_instruction(circuits.initial.compose(circuits.loader)).data
    expected = [i+sum(int(row[j]) << q for j, q in zip(circuits.dynamic, circuits.history[0], strict=True))
                for i, row in enumerate(mixed.rows)]
    assert np.flatnonzero(abs(state) > 1e-12).tolist() == sorted(expected)
    cleaned = Statevector.from_instruction(
        circuits.initial.compose(circuits.loader).compose(circuits.loader.inverse()),
    )
    np.testing.assert_allclose(cleaned.data, Statevector.from_instruction(circuits.initial).data, atol=1e-12)


def test_shared_exclusion_literals_and_reusable_prefix_cleanup(tmp_path):
    network = model(tmp_path, "A, A & !B\nB, !A & !B\nC, C\nD, D\nE, E\nF, F\n")
    measured = run_recurrence(network, RecurrenceSettings(5, distribution="zero", backend="sparse"))
    rows = [[int(i & 1 != 0), int(i & 2 != 0), 0, 0, 0, 0] for i in range(4)]
    base = compile_recurrence(network, RecurrenceSettings(5, targets=2), cohort=rows)
    next_stage = base.with_exclusions(measured["quantum_cycle"])
    label = sparse_sample(next_stage.attempt(1), 4, np.random.default_rng(31))
    assert next_stage.measured_period(label) == 1
    assert label & 3 == 1
    assert not (label & sum(1 << q for q in (*next_stage.flags, *next_stage.scratch, next_stage.selector)))
