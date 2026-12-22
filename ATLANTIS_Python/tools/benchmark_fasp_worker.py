"""Run the published fASP conjunctive encoder with clingo's Python API."""
from importlib.metadata import version
import io
import json
import sys
from time import perf_counter

import clingo
from fASP.fASP import read_bnet, solution_to_bool, write_naive_asp

began = perf_counter()
with open(sys.argv[1], encoding="utf-8") as handle:
    net = read_bnet(handle, "conj")
places = sorted((g for g in net.nodes if not g.startswith("-")), key=lambda g: int(g[1:]))
text = io.StringIO()
write_naive_asp(net, text, "conj", [])
control = clingo.Control(["257", "--parallel-mode=1", "--warn=none"])
control.add("base", [], text.getvalue())
control.ground([("base", [])])
setup = perf_counter()-began
tick = perf_counter()
cycles = []
count = 0
first_s = None
with control.solve(yield_=True) as handle:
    for model in handle:
        assignment = solution_to_bool(places, {str(term) for term in model.symbols(shown=True)})
        if not all(assignment):
            raise RuntimeError("fASP returned an incomplete fixed-point assignment")
        count += 1
        if count <= 256:
            cycles.append([[int(value.endswith(": 1")) for value in assignment]])
        if first_s is None:
            first_s = perf_counter()-began
    exact = handle.get().exhausted
status = "complete" if exact and count <= 256 else (
    "count_complete_witness_cap" if exact else "censored_or_witness_cap")
print(json.dumps(dict(status=status, cycles=cycles, version=version("fASP"),clingo_version=clingo.__version__,
                      complete_count=count if exact else None, first_model_s=first_s,
                      parse_s=setup, solve_s=perf_counter()-tick)))
