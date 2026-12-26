from itertools import product
from pathlib import Path

import numpy as np
import pytest

from atlantis.bnet import load_bnet
from tools.convert_case_networks import read, write

ROOT = Path(__file__).resolve().parents[1]/"case study networks"
WEIGHTED = {"CaseStudy2a/Network.csv": None, "CaseStudy2b/Network-13gene.csv": None,
            "CaseStudy3/Network.csv": None, "CaseStudy4/Network.csv": 0}


@pytest.mark.parametrize("name,extra", [(n, b) for n, b in WEIGHTED.items()] + [("CaseStudy4/Network.csv", None)])
def test_weighted_conversion_matches_arithmetic(tmp_path, name, extra):
    source = ROOT/name
    if not source.exists():
        pytest.skip("Case study is not present")
    _, names, basal, edges = read(source)
    write(source, tmp_path/"n.bnet", basal_override=extra)
    network = load_bnet(tmp_path/"n.bnet")
    index = {n: i for i, n in enumerate(names)}
    weights = np.zeros((len(names), len(names)))
    for s, w, t in edges:
        weights[index[s], index[t]] += float(w)
    base = np.array([float(basal[n]) if extra is None else extra for n in names])
    for target in names:
        sources = sorted({index[s] for s, _, t in edges if t == target} | {index[target]})
        rows = np.zeros((1 << len(sources), len(names)), dtype=np.uint8)
        rows[:, sources] = list(product((0, 1), repeat=len(sources)))
        total = (rows @ weights+base)[:, index[target]]
        expected = np.where(total == 0, rows[:, index[target]], total > 0)
        aligned = np.zeros_like(rows)
        aligned[:, [network.names.index(n) for n in names]] = rows
        np.testing.assert_array_equal(network.step(aligned)[:, network.names.index(target)], expected)


def test_yeast_matches_published_basins(tmp_path):
    source = ROOT/"CaseStudy3/Network.csv"
    if not source.exists():
        pytest.skip("Case study is not present")
    write(source, tmp_path/"n.bnet")
    states = np.array(list(product((0, 1), repeat=11)), dtype=np.uint8)
    network = load_bnet(tmp_path/"n.bnet")
    for _ in range(40):
        states = network.step(states)
    np.testing.assert_array_equal(states, network.step(states))
    assert sorted(np.unique(states, axis=0, return_counts=True)[1].tolist()) == [1, 7, 7, 9, 109, 151, 1764]
