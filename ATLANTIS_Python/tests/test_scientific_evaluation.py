from pathlib import Path

import numpy as np

from atlantis.analysis import find_cycle
from atlantis.expressions import from_expressions
from tools.evaluate_atlantis import evaluate, frontier, replay_prefix


def test_frontier_does_not_rank_missing_measurements():
    rows = [dict(name='narrow', width=8, cx=10), dict(name='fast', width=10, cx=3),
            dict(name='dominated', width=12, cx=10), dict(name='unknown', width=5)]
    assert frontier(rows, ('width', 'cx')) == ['narrow', 'fast']


def test_replay_counts_only_affordable_verification():
    trial = {'events': [[2, 3, 1, None], [3, 5, 2, [5, 7]]]}
    budget = dict(query_cap=5, update_cap=3, equivalent_cap=43, period=2)
    assert replay_prefix(trial, {(5, 7)}, **budget)
    for key in ('query_cap', 'update_cap', 'equivalent_cap'):
        assert not replay_prefix(trial, {(5, 7)}, **(budget | {key: budget[key]-1}))


def test_saved_evaluation_separates_workloads_and_uncached_runs():
    report = evaluate()
    assert report['backends']['gpu']['max_successful_wires'] == 26
    assert report['compilers']['yeast:terminal_h2_four_outputs']['measured_frontier'] == [
        'history', 'factored', 'shared']
    assert report['compilers']['rare-shift10:clean_phase_oracle']['compile_frontier'] == [
        'compact', 'full_history']
    assert report['uncached_wall_comparison']['bbht']['hits'] == 0
    assert report['uncached_wall_comparison']['uniform']['hits'] == 4
    assert {r['variables'] for r in report['hybrid']} == {15, 201, 371}


def test_batch_cycles_preserve_conditioning_and_unresolved_paths(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'tools'))
    from benchmark_biological_basins import batch_cycles, canonical

    net = from_expressions({'a': '0', 'b': 'a', 'c': '~c'})
    net.clamped['a'] = 0
    starts = np.array([[1, 1, 0], [0, 0, 1]], dtype=np.uint8)
    results, steps = batch_cycles(net, starts, 2)
    assert results[0] is None
    assert results[1] == canonical(find_cycle(net, starts[1], 2))
    assert steps == 4
    assert starts[0, 0] == 1
