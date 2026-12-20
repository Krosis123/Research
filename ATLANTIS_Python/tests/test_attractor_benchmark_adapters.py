import importlib.util
from pathlib import Path
import sys

import numpy as np
import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

from atlantis.io import load_network
from attractor_benchmark_panel import source
from benchmark_attractor_solvers import exact_run
from phase11a_reference import BinaryTable


def test_yeast_truth_table_conversion_preserves_every_transition(tmp_path):
    from atlantis.states import all_states

    name = "budding-yeast-taoma15"
    converted, _ = source((name, "fixture", name), None, tmp_path)
    original = load_network(TOOLS.parent / f"examples/quantum/{name}.json")
    states = np.asarray(all_states(15))
    np.testing.assert_array_equal(converted.step(states), original.step(states))


@pytest.mark.parametrize("method,module", [("clingo", "clingo"), ("aeon", "biodivine_aeon")])
def test_external_solver_against_exhaustive_reference(tmp_path, method, module):
    if not importlib.util.find_spec(module):
        pytest.skip(f"Optional benchmark solver {module} is not installed")
    model, _ = source(("rotation", "synthetic", ("rotation", 4, 17)), None, tmp_path)
    model.clamped["x0"] = 1
    fixed = {0: 1}
    reference = BinaryTable.build(model, fixed)
    periods = (1, 2, 4) if method == "clingo" else (1,)
    for period in periods:
        obtained = exact_run(model, fixed, period, method, 17)
        assert obtained["status"] == "complete"
        assert set(obtained["cycles"]) == set(reference.exact_period(period).values())
    model.clamped.clear()
    if method == "clingo":
        reference = BinaryTable.build(model, {})
        found = exact_run(model, {}, 4, "clingo", 17)
        assert found["status"] == "complete"
        assert set(found["cycles"]) == set(reference.exact_period(4).values())
        assert len(found["cycles"]) == 3
