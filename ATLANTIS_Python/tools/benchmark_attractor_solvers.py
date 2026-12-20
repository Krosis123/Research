"""Isolated exact-attractor measurements. Run from ATLANTIS_Python under WSL."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter, process_time

from attractor_benchmark_panel import DOCS, cases

METHODS = ("vector", "z3-full", "z3-fvs", "fvs-enum", "clingo", "aeon")
CAP = 256
COMPLETE = {"complete", "exhausted", "unsat"}


def asp_program(network, fixed, period):
    """Deterministic gates above guessed frames, with a unique least rotation."""
    def state(t, g):
        return f"x({t},{g})"

    yield "#show x/2."
    for t in range(period):
        for g, rule in enumerate(network.rules):
            x = state(t, g)
            if g in fixed:
                if fixed[g]:
                    yield f"{x}."
                continue
            yield f"{{{x}}}."
            values = []
            for k, (op, a, *rest) in enumerate(rule.instructions):
                y = f"v({t},{g},{k})"
                if op == "input":
                    y = state((t-1) % period, a)
                elif op == "constant":
                    if a:
                        yield f"{y}."
                elif op == "!":
                    yield f"{y} :- not {values[a]}."
                else:
                    left, right = values[a], values[rest[0]]
                    if op == "&":
                        yield f"{y} :- {left},{right}."
                    elif op == "|":
                        yield f"{y} :- {left}."
                        yield f"{y} :- {right}."
                    else:
                        yield f"{y} :- {left},not {right}."
                        yield f"{y} :- {right},not {left}."
                values.append(y)
            y = values[rule.result]
            yield f":- {x},not {y}."
            yield f":- {y},not {x}."
    for t in range(1, period):
        yield f"eq({t},0)."
        for g in range(network.n):
            x, y = state(0, g), state(t, g)
            yield f"eq({t},{g+1}) :- eq({t},{g}), {x}, {y}."
            yield f"eq({t},{g+1}) :- eq({t},{g}), not {x}, not {y}."
            yield f":- eq({t},{g}), {x}, not {y}."
        yield f":- eq({t},{network.n})."


def replay(network, fixed, cycle, period):
    import numpy as np

    if len(cycle) != period or len(set(cycle)) != period or cycle[0] != min(cycle):
        raise AssertionError("Incorrect period, repeated state or noncanonical rotation")
    states = np.asarray(cycle, dtype=np.uint8)
    if states.shape != (period, network.n) or np.any(states > 1):
        raise AssertionError("Malformed binary witness")
    if any(np.any(states[:, g] != value) for g, value in fixed.items()):
        raise AssertionError("Witness violates a fixed input")
    if not np.array_equal(network.step(states.copy()), np.roll(states, -1, axis=0)):
        raise AssertionError("Original-rule replay failed")


def asp(network, fixed, period, seed):
    import clingo
    import numpy as np

    began = perf_counter()
    program = "\n".join(asp_program(network, fixed, period))
    ctl = clingo.Control(["--warn=none", "--parallel-mode=1", f"--seed={seed}", str(CAP + 1)])
    ctl.add("base", [], program)
    ctl.ground([("base", [])])
    prep = perf_counter()-began
    found = []
    first = None
    start = perf_counter()
    with ctl.solve(yield_=True) as handle:
        for model in handle:
            bits = np.zeros((period, network.n), dtype=np.uint8)
            for atom in model.symbols(shown=True):
                t, g = (arg.number for arg in atom.arguments)
                bits[t, g] = 1
            cycle = tuple(tuple(map(int, state)) for state in bits)
            if len(found) == CAP:
                handle.cancel()
                break
            found.append(cycle)
            if first is None:
                replay(network, fixed, cycle, period)
                first = perf_counter()-began
        exhausted = handle.get().exhausted
    return dict(status="complete" if exhausted else "witness_cap",
                construction_s=prep, solve_s=perf_counter()-start,
                first_verified_s=first, cycles=found, program_bytes=len(program))


def aeon(network, fixed):
    from biodivine_aeon import AsynchronousGraph, BooleanNetwork, FixedPointsComp
    from attractor_benchmark_panel import normalized_bnet

    began = perf_counter()
    graph = AsynchronousGraph(BooleanNetwork.from_bnet(normalized_bnet(network, fixed), repair_graph=True))
    prep = perf_counter()-began
    start = perf_counter()
    solutions = FixedPointsComp.create_from(graph).symbolic_vertices()
    count = solutions.cardinality()
    first = None
    found = []
    for vertex in solutions.items():
        if len(found) == CAP:
            break
        cycle = (tuple(int(vertex[f"x{i}"]) for i in range(network.n)),)
        found.append(cycle)
        if first is None:
            replay(network, fixed, cycle, 1)
            first = perf_counter()-began
    return dict(status="complete" if count <= CAP else "count_complete_witness_cap",
                construction_s=prep, solve_s=perf_counter()-start,
                first_verified_s=first, exact_count=count,
                bdd_nodes=solutions.symbolic_size(), aeon_repair_graph=True, cycles=found)


def exact_run(network, fixed, period, method, seed):
    from attractor_benchmark_panel import feedback_plan

    if method == "vector":
        from phase11a_reference import BinaryTable

        if network.n-len(fixed) > 16:
            return dict(status="width_rejected", reason="More than 16 active variables")
        began = perf_counter()
        table = BinaryTable.build(network, fixed)
        prep = perf_counter()-began
        start = perf_counter()
        found = sorted(set(table.exact_period(period).values()))
        return dict(status="complete" if len(found) <= CAP else "count_complete_witness_cap",
                    cycles=found[:CAP], exact_count=len(found), construction_s=prep,
                    solve_s=perf_counter()-start)
    if method == "aeon":
        return aeon(network, fixed) if period == 1 else dict(status="unsupported")
    if method == "clingo":
        return asp(network, fixed, period, seed)
    began = perf_counter()
    plan = feedback_plan(network, fixed)[0] if method != "z3-full" else None
    feedback_s = perf_counter()-began
    if method == "fvs-enum":
        from atlantis.feedback import exact_cycles

        if period*len(plan.feedback) > 16:
            return dict(status="width_rejected", feedback_s=feedback_s,
                        reason="More than 16 feedback trace bits")
        began = perf_counter()
        cycles, _ = exact_cycles(plan, period, max_trace_bits=16)
        return dict(status="complete" if len(cycles) <= CAP else "count_complete_witness_cap",
                    cycles=sorted(cycles)[:CAP], exact_count=len(cycles),
                    solve_s=perf_counter()-began, feedback_s=feedback_s)
    if period*network.n > 8000:
        return dict(status="width_rejected", reason="ATLANTIS SAT phase budget")
    from atlantis.synchronous_sat import enumerate_cycles

    result = enumerate_cycles(network, period, fixed, plan=plan, cap=CAP+1, seconds=3, seed=seed)
    result["cycles"] = result["cycles"][:CAP]
    result["feedback_s"] = feedback_s
    return result


def worker(args):
    import resource

    from attractor_benchmark_panel import source, structure

    case, bbm, period, method, seed = args
    started = perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        network, digest = source(case, Path(bbm), Path(tmp))
    network.require_resolved_rules()
    fixed = {network.names.index(name): value for name, value in network.clamped.items()}
    shared_setup = perf_counter()-started
    start = perf_counter()
    cpu = process_time()
    if method == "structure":
        result = dict(status="recorded", features=structure(network, fixed))
    else:
        result = exact_run(network, fixed, period, method, seed)
    verification_started = perf_counter()
    witnesses = [tuple(tuple(state) for state in cycle) for cycle in result.get("cycles", [])]
    if len(witnesses) != len(set(witnesses)):
        raise AssertionError("Duplicate canonical witnesses")
    for cycle in witnesses:
        replay(network, fixed, cycle, period)
    result.update(case=case[0], origin=case[1], spec=case[2], model_sha256=digest,
                  period=period, method=method, trial_seed=seed, variable_count=network.n,
                  fixed_inputs=network.clamped, witness_count=len(witnesses),
                  all_witnesses_replayed=bool(witnesses), verification_s=perf_counter()-verification_started,
                  shared_setup_s=shared_setup, method_wall_s=perf_counter()-start,
                  method_cpu_s=process_time()-cpu,
                  peak_process_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
    if network.n > 32 and witnesses:
        import numpy as np

        result.pop("cycles")
        result["cycles_packed_hex"] = [
            [np.packbits(state, bitorder="little").tobytes().hex() for state in cycle]
            for cycle in witnesses]
    return result


def run(args):
    registry = json.loads((DOCS / "registry.json").read_bytes())
    suite = [case for case in cases(registry, args.stage) if not args.only or case[0] in args.only]
    if not suite:
        raise SystemExit("Model selection is empty")
    if args.output.exists():
        raise SystemExit("Choose a new result path to preserve previous runs")
    output = args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1",
               PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
    with output.open("x", encoding="utf-8") as stream:
        for case in suite:
            methods = list(args.methods or METHODS)
            if not args.skip_structure:
                jobs = [(0, "structure", 17)]
            else:
                jobs = []
            for period in args.periods:
                jobs.extend((period, method, seed) for method in methods
                            for seed in (17, 41, 83)[:args.trials])
            for period, method, seed in jobs:
                payload = case, str(args.bbm), period, method, seed
                began = perf_counter()
                try:
                    result = subprocess.run(
                        [sys.executable, __file__, "--worker", json.dumps(payload)],
                        env=env, timeout=args.timeout, capture_output=True, text=True)
                    if result.returncode:
                        row = dict(status="worker_failed", detail=result.stderr[-2000:])
                    else:
                        row = json.loads(result.stdout)
                except subprocess.TimeoutExpired:
                    row = dict(status="hard_timeout", timeout_s=args.timeout)
                row.update(case=case[0], origin=case[1], period=period, method=method,
                           trial_seed=seed, process_wall_s=perf_counter()-began)
                stream.write(json.dumps(row, separators=(",", ":")) + "\n")
                stream.flush()
            print(case[0], len(jobs), flush=True)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        print(json.dumps(worker(json.loads(sys.argv[2]))))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("pilot", "expansion"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--bbm", type=Path, default=Path("."))
    parser.add_argument("--only", nargs="+")
    parser.add_argument("--periods", nargs="+", type=int, default=[1, 2, 3])
    parser.add_argument("--methods", nargs="+", choices=METHODS)
    parser.add_argument("--trials", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--timeout", type=float, default=12)
    parser.add_argument("--skip-structure", action="store_true")
    args = parser.parse_args()
    if not (0 < args.timeout <= 300 and all(1 <= p <= 20 for p in args.periods)):
        parser.error("Use positive worker deadlines at most 300 s and periods 1 through 20")
    run(args)


if __name__ == "__main__":
    main()
