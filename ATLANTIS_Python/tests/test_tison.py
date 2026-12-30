"""Contract checks for physiological state input and the restricted rule grammar."""
import numpy as np
import pytest

from atlantis import tison

EXPORT = b"Z = B && !C\nB = Z || false\nC = undefined\n,,\nZ,15,10,white\nB,6,9,white\nC,0,0,white\n,,\nRules Based\n"


def test_drawing_export_and_explicit_order():
    net = tison.load_network(EXPORT, format="tison")
    assert net.names == ["Z", "B", "C"]
    net = tison.with_fixed_nodes(net, b"c\n0\n")
    starts = tison.initial_states(net, b"B,Z\n1,0\n0,1\n1,0\n")
    np.testing.assert_array_equal(starts, [[0, 1, 0], [1, 0, 0], [0, 1, 0]])
    np.testing.assert_array_equal(net.step(starts), [[1, 0, 0], [0, 1, 0], [1, 0, 0]])
    with pytest.raises(ValueError, match="duplicate"):
        tison.initial_states(net, b"B,b,Z\n1,0,0\n")
    with pytest.raises(ValueError, match="missing free"):
        tison.initial_states(net, b"Z\n0\n")
    with pytest.raises(ValueError, match="conflict"):
        tison.initial_states(net, b"Z,B,C\n0,1,1\n")


@pytest.mark.parametrize("rule", [b"A = alert(1)", b"A = B[0]\nB=0", b"A = B\nB = A ? 1 : 0",
                                  b"A = X", b"A=B&&&B\nB=true", b"A==0", b"A=true,foo,bar"])
def test_unsupported_rule_input_is_rejected(rule):
    with pytest.raises(ValueError):
        tison.load_network(rule, format="tison")


@pytest.mark.parametrize("csv", [b"C\n0.3\n", b"C\n0:1:1\n", b"C\n0\n1\n"])
def test_unsupported_fixed_states_are_rejected(csv):
    with pytest.raises(ValueError):
        tison.with_fixed_nodes(tison.load_network(EXPORT, format="tison"), csv)


def test_fates_repeated_labels_alternatives_and_allocation():
    net = tison.load_network(EXPORT, format="tison")
    logic = tison.cell_fates(net, b",Z,B\nBoth,1;2,\nBoth,2,2\nQuiet,0,\nSecond,2,\n")
    result = [{"states": [[0, 0, 0], [1, 1, 0]], "sampled_frequency": .6}]
    assert logic.annotate(result, "non_mutual")["propensities"] == {"Both": .3, "Quiet": 0., "Second": .3}
    assert result[0]["cell_fates"] == ["Both", "Second"]
    assert logic.annotate(result, "mutual")["propensities"]["Both"] == .6
