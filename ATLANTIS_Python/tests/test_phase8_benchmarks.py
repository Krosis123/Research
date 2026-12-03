"""Phase 8 harness guards against false parity and input mismatch."""
from pathlib import Path

import numpy as np
import pytest

from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import _local_plan


@pytest.fixture
def benchmark_tools(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"tools"))
    from benchmark_bnet_competitive import classical_tables
    from merge_phase8_results import merge
    return classical_tables, merge


def test_classical_table_generator_matches_original_rules(benchmark_tools, tmp_path):
    tables, _ = benchmark_tools
    path = tmp_path/"test.bnet"
    path.write_text("targets,factors\nA,!B & I\nB,A ^ B\nC,C\n", encoding="utf-8")
    network = load_bnet(path, inputs={"I": 1})
    _, modules, fallback, _ = _local_plan(network)
    predict = tables(network, modules, fallback)
    rows = np.array([[a, b, c, 1] for a in (0, 1) for b in (0, 1) for c in (0, 1)], dtype=np.uint8)
    np.testing.assert_array_equal(predict(rows), network.step(rows.copy()))


def test_merge_rejects_mismatched_starts_and_transient_lengths(benchmark_tools):
    _, merge = benchmark_tools
    observation = dict(status="verified", method="cpu", attractors=[dict(canonical=["00"], starts=1)],
                       transient_lengths=[1], unresolved=0)
    run = dict(provenance={}, law="boolean", fixed_inputs={}, starts=[[1]], start_sha256="hash",
               horizon=8, seed=40, methods=[observation], shared_independent_audit=None,
               comparison_seconds=1)
    assert len(merge(run, run)["methods"]) == 2
    with pytest.raises(ValueError, match="starts"):
        merge(run, dict(run, starts=[[0]]))
    with pytest.raises(ValueError, match="trajectory mismatch"):
        merge(run, dict(run, methods=[dict(observation, transient_lengths=[2])]))
