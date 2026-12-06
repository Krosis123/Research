import numpy as np
import pytest

from atlantis.bnet import BnetRule
from tools.run_regulatory_extension import dependencies, lower_rule


def test_import_preserves_authored_proxy_and_comparison_behavior():
    signals = {"Stress": False, "Oxidative-Stress": False, "_flux_PGI": 2, "_flux_TAGURr": 0}
    atoms = {}
    expression = lower_rule(
        "(b0001 AND PGI > 0 AND TAGURr > 0 AND Oxidative-Stress) OR ((Stress)-(Stress))",
        signals, atoms,
    )
    assert {key: value for key, (_, value) in atoms.items()} == {
        "PGI > 0": 1, "TAGURr > 0": 1, "Oxidative-Stress": 1,
    }
    inputs = list(dict(atoms.values()))
    rows = np.array([[0, 1, 1, 1], [1, 1, 1, 1]], dtype=np.uint8)
    np.testing.assert_array_equal(BnetRule(expression, ["b0001", *inputs]).evaluate(rows), [0, 1])


def test_dependencies_keep_outputs_in_predecessor_layers_and_reject_cycles():
    assert list(dependencies({"b0001": "b0002", "b0002": "TRUE"})) == [["b0002"], ["b0001"]]
    with pytest.raises(ValueError, match="feedback cycle"):
        list(dependencies({"b0001": "b0002", "b0002": "NOT b0001"}))
