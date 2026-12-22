"""Independent trajectory and manifest regressions for original cohorts."""
from hashlib import sha256
import json

import numpy as np
import pytest

from atlantis.basin_trajectories import archived_cycle_details, batch_cycle_details
from atlantis.bnet_archive import load_archive
from atlantis.model import Network
from atlantis.quantum.bnet_engine import BnetSettings, ExecutionLimit, _validate


def test_packed_history_matches_ordinary_cycles_and_transients():
    network = Network(["A", "B", "C"], weights=np.array([[0, 1, 0], [0, 0, 0], [0, 0, -1]]),
                      basal=np.array([1, -1, 0]))
    states = np.array([[i >> 2, (i >> 1) & 1, i & 1] for i in range(8)], dtype=np.uint8)
    expected = batch_cycle_details(network, states, 9)
    cycles, counts, entries, ticks, stopped = archived_cycle_details(network, states, 9, network.step, ())
    assert (cycles, counts, entries) == expected
    assert ticks > 0 and stopped is None


def test_only_whole_updates_count_after_a_limit():
    starts = np.array([[0], [1]], dtype=np.uint8)

    def only_first(rows):
        if len(rows) == 1:
            raise ExecutionLimit("limit")
        return np.zeros_like(rows)

    cycles, updates, entries, ticks, stopped = archived_cycle_details(None, starts, 5, only_first,
                                                                       (ExecutionLimit,))
    assert cycles == [("00",), None] and entries == [0, None]
    assert (updates, ticks, stopped) == (2, 1, "limit")


def test_checked_fixture_and_bounded_cohort_admission(tmp_path):
    def entry(name):
        return {"path": name, "sha256": sha256((tmp_path/name).read_bytes()).hexdigest()}

    (tmp_path/"model.bnet").write_text("targets,factors\nv0, !v1\nv1,\n", encoding="utf-8")
    (tmp_path/"fates.csv").write_text("Fate,A\nActive,1\n", encoding="utf-8")
    (tmp_path/"reference.json").write_text("{}", encoding="utf-8")
    np.savez_compressed(tmp_path/"starts.npz", states=np.array([[0], [128]], dtype=np.uint8))
    manifest = dict(schema="atlantis-original-cohort-v1", node_names=["a", "b"], starts=2, horizon=200,
                    fixed_inputs={"v1": 1}, initial_sha256=sha256(bytes([0, 1, 1, 1])).hexdigest(),
                    model=entry("model.bnet"), fates=entry("fates.csv"), states=entry("starts.npz"),
                    reference=entry("reference.json"))
    path = tmp_path/"case.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    _, network, states, fate, _ = load_archive(path)
    assert states.tolist() == [[0, 1], [1, 1]] and fate.labels == ["Active"]
    _validate(network, BnetSettings(starts=65536, horizon=200), archived=True)
    with pytest.raises(ValueError, match="starts"):
        _validate(network, BnetSettings(starts=65536))
    with pytest.raises(ValueError, match="history"):
        _validate(network, BnetSettings(starts=65536, horizon=4096), archived=True)
    with pytest.raises(ValueError, match="strict"):
        _validate(network, BnetSettings(mode="tables"), archived=True)
    (tmp_path/"model.bnet").write_text("corrupt", encoding="utf-8")
    with pytest.raises(ValueError, match="fingerprint"):
        load_archive(path)


@pytest.mark.parametrize("width", (0, 1, 6, 25))
def test_numeric_input_groups_preserve_assignments_and_row_membership(width):
    from atlantis.quantum.bnet_engine import _direct_input_groups

    generator = np.random.default_rng(19)
    inputs = generator.integers(0, 2, size=(69, width), dtype=np.uint8)
    inputs[12:20] = inputs[42]
    standard = [(x.tolist(), list(ids)) for x, ids in _direct_input_groups(inputs, False)]
    numeric = [(x.tolist(), list(ids)) for x, ids in _direct_input_groups(inputs, True)]
    assert standard == numeric
