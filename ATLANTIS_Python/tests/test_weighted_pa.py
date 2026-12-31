import numpy as np
import pytest

from atlantis.model import Network
from atlantis.weighted_pa import weighted_cuda, weighted_network


def test_tison_edge_orientation_and_legacy_matrix():
    exports = [
        b'A,-0.25\nB,0.75\n,,\nA,2,B\n,,\nA,-0.25,3,4,white\nB,0.75,1,2,white\n,,\nWeight Based\n',
        b',A,B\nA,0,2\nB,0,0\nbasal,-0.25,0.75\n',
    ]
    for data in exports:
        net = weighted_network(data, "example.csv")
        assert net.names == ["A", "B"]
        np.testing.assert_array_equal(net.weights, [[0., 2.], [0., 0.]])
        np.testing.assert_array_equal(net.basal, [-.25, .75])


def test_weighted_pa_rejects_non_weighted_or_duplicate_inputs_without_gpu():
    with pytest.raises(ValueError, match="weighted"):
        weighted_network(b'A = !A\n', "rules.txt")
    network = Network(["A"], [[1]])
    with pytest.raises(ValueError, match="distinct"):
        weighted_cuda(network, [[0], [0]])
    with pytest.raises(MemoryError, match="budget"):
        weighted_cuda(network, [[0], [1]], memory_mib=1)
    with pytest.raises(ValueError, match="clamps"):
        weighted_cuda(Network(["A"], [[1]], clamped={"A": 0}))
