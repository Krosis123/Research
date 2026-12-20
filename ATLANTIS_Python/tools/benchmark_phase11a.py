"""Frozen Phase 11A panel and circuit measurement protocol."""
import argparse
import ast
from hashlib import sha256
import json
import math
from pathlib import Path
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.exceptions import QiskitError

from atlantis.expressions import from_expressions
from atlantis.feedback import exact_cycles
from phase11a_certificate import certify
from atlantis.quantum.ross.grouped import amplify
from atlantis.quantum.ross.reduced_trace import reduce_trace, reduced_phase
from benchmark_bnet_competitive import Monitor
from benchmark_general_period import circuits, dense_backend, fixture, plan_for, probabilities
from phase11a_reference import BinaryTable, affine_period, projected_labels, verify_lift

METHODS = ("history", "checkpoint", "adaptive", "trace", "reduced")
BASIS = ["u", "cx"]


def schedule(bits, marked, prepare, oracle, diffusion, target=0.9):
    if marked == 0:
        return None
    mass = marked / (1 << bits)
    theta = math.asin(math.sqrt(mass))
    # One fixed number of Grover rounds per restart. A retrospective resource
    # estimate using measured reference counts, never an oracle parameter.
    limit = min(4096, max(0, math.ceil(math.pi / (4 * theta) - .5)))
    options = []
    for rounds in range(limit + 1):
        hit = min(1, math.sin((2 * rounds + 1) * theta) ** 2)
        repeats = 1 if hit + 1e-14 >= target else math.ceil(math.log1p(-target) / math.log1p(-hit))
        gate_cap = repeats * (prepare["gates"] + rounds * (oracle["gates"] + diffusion["gates"]))
        options.append((gate_cap, repeats * rounds, repeats, rounds, hit))
    gates, queries, repeats, rounds, hit = min(options)
    return dict(gates=gates, queries=queries, attempts=repeats, rounds=rounds, hit_per_attempt=hit,
                target=target, cx=repeats*rounds*(oracle["cx"]+diffusion["cx"]),
                depth_cap=repeats*(prepare["depth"]+rounds*(oracle["depth"]+diffusion["depth"])))


def profile(circuit):
    began = perf_counter()
    compiled = transpile(circuit, basis_gates=BASIS, optimization_level=0, seed_transpiler=17,
                         qubits_initially_zero=False, num_processes=1)
    return dict(gates=compiled.size(), cx=int(compiled.count_ops().get("cx", 0)),
                depth=compiled.depth(), raw_gates=circuit.size(), raw_depth=circuit.depth(),
                compilation_s=perf_counter()-began)


def label_projection(paths, plan, period, method, reduction, traces):
    if method in ("history", "checkpoint", "adaptive"):
        return set(paths)
    if method == "trace":
        return traces
    projected = {reduction.system.project(label) for label in traces}
    assert {reduction.system.expand(label) for label in projected} == traces
    assert len(projected) == len(traces)
    return projected


def check_phase(backend, oracle, search, expected):
    qc = oracle.copy_empty_like()
    qc.h(range(search))
    qc.compose(oracle, inplace=True)
    compiled = transpile(qc, backend=backend, optimization_level=0, seed_transpiler=17,
                         qubits_initially_zero=False, num_processes=1)
    compiled.save_statevector()
    result = backend.run(compiled, shots=1).result(timeout=35)
    meta = result.results[0].metadata
    if not result.success or meta.get("device") != "GPU" or not meta.get("cuStateVec_enable"):
        raise RuntimeError("GPU-only coherent phase check did not confirm cuStateVec")
    amplitudes = np.asarray(result.get_statevector())
    target = np.ones(1 << search, dtype=complex) / math.sqrt(1 << search)
    target[list(expected)] *= -1
    observed = amplitudes[:len(target)]
    phase = np.vdot(target, observed)
    error = float(np.max(np.abs(observed-target*phase)))
    leakage = float(np.linalg.norm(amplitudes[len(target):])**2)
    if not (error < 1e-9 and leakage < 1e-10 and abs(abs(phase)-1) < 1e-9):
        raise AssertionError(f"Incorrect unitary action on uniform superposition: {error=} {leakage=}")
    return dict(max_phase_amplitude_error=error, oracle_ancilla_leakage=leakage)


def verify_logic(oracle, n, expected):
    # For the smaller pairings use exact CPU state-vector replay as an
    # independent coherent check on every clean input label simultaneously.
    from qiskit.quantum_info import Statevector

    qc = oracle.copy_empty_like()
    qc.h(range(n))
    qc.compose(oracle, inplace=True)
    vec = np.asarray(Statevector.from_instruction(qc))
    signs = np.ones(1 << n) / math.sqrt(1 << n)
    signs[list(expected)] *= -1
    overlap = np.vdot(signs, vec[:len(signs)])
    assert abs(abs(overlap)-1) < 1e-9
    leakage = float(np.linalg.norm(vec[len(signs):])**2)
    assert leakage < 1e-10
    return dict(device="CPU", oracle_ancilla_leakage=leakage, overlap_abs=float(abs(overlap)))


def circuit_arm(net, period, plan, method, paths, traces, gpu):
    began = perf_counter()
    reduction = None
    record = {}
    if method == "reduced":
        reduction = reduce_trace(plan, period)
        record.update(reduction.profile)
        if reduction.empty or reduction.width == 0:
            assert (not traces if reduction.empty else bool(reduction.verify(0)[0]) == bool(traces))
            return dict(record, status="classically_resolved", total_wires=None, marked=len(traces),
                        pipeline_s=perf_counter()-began)
        build, shape = reduced_phase(reduction)
    else:
        build, _, shape = circuits(net, plan, period, method)
    record.update(shape)
    record["planning_s"] = perf_counter()-began
    if build is None:
        return dict(record, status="guarded", reason=record.get("reason", "64-wire guard"))
    start = perf_counter()
    oracle = build()
    total = oracle.num_qubits
    n = shape["search_wires"]
    record.update(total_wires=total, ancilla_wires=total-n, dense_working_bytes=48*(1<<total),
                  construction_s=perf_counter()-start)
    if total > 38 or oracle.size() > 10000:
        return dict(record, status="guarded", reason="38-wire or 10000 raw gate compile cap")
    prepare = profile(amplify(oracle, n, 0))
    per_oracle = profile(oracle)
    # Use the same diffusion routine with an empty oracle. Removing the n
    # leading H operations is exact under the level-0 all-to-all basis.
    full_diff = amplify(QuantumCircuit(total), n, 1)
    diffusion = profile(_without_preparation(full_diff, n))
    expected = label_projection(paths, plan, period, method, reduction, traces)
    assert len(expected) == len(paths)
    record.update(preparation=prepare, oracle=per_oracle, diffusion=diffusion, marked=len(expected),
                  marked_fraction=len(expected)/(1<<n), oracle_width_depth=total*per_oracle["depth"],
                  target_cost=schedule(n, len(expected), prepare, per_oracle, diffusion))
    record["status"] = "compiled"
    if gpu and total <= 20 and n <= 12 and per_oracle["gates"] <= 10000:
        backend = dense_backend()
        with Monitor(True) as monitor:
            phase_check = check_phase(backend,oracle,n,expected)
            values, metrics = probabilities(backend, amplify(oracle,n,1), n)
        fraction = record["marked_fraction"]
        target = math.sin(3*math.asin(math.sqrt(fraction)))**2 if 0 < fraction < 1 else fraction
        want = np.full(1 << n,(1-target)/((1<<n)-len(expected)) if fraction < 1 else 0.)
        if expected:
            want[list(expected)] = target/len(expected)
        np.testing.assert_allclose(values, want, atol=1e-9, rtol=0)
        record.update(status="gpu_verified", phase=phase_check,
                      one_iterate=dict(metrics, max_probability_error=float(max(abs(values-want))),
                                       **monitor.report()))
    elif total <= 13 and per_oracle["gates"] <= 1500:
        record.update(status="cpu_phase_verified", phase=verify_logic(oracle,n,expected))
    else:
        record["simulation_scope"] = "preset verification envelope excludes this arm"
    record["pipeline_s"] = perf_counter()-began
    return record


def _without_preparation(circuit, n):
    diff = circuit.copy_empty_like()
    for instr in circuit.data[n:]:
        diff.append(instr.operation, [circuit.find_bit(bit).index for bit in instr.qubits])
    return diff


def load_case(item):
    net = fixture(item["fixture"]) if "fixture" in item else from_expressions(item["rules"])
    return net, item["period"]


def structure(net,plan,period,ref):
    parent_sets = [tuple(g for g in getattr(rule,"sources",()) if g not in plan.fixed)
                   for rule in net.rules]
    cone = [{g} for g in range(net.n)]
    for _ in range(period):
        cone = [set().union(*(cone[g] for g in parents)) for parents in parent_sets]
    trees = [rule.tree for rule in net.rules if hasattr(rule,"tree")]
    subexpressions = [ast.dump(node) for tree in trees for node in ast.walk(tree)
                      if isinstance(node,(ast.UnaryOp,ast.BinOp))]
    expression_dag = len(set(subexpressions)) if trees else None
    shared = len(subexpressions)-expression_dag if trees else None
    return dict(expression_dag_ops=expression_dag, repeated_expression_ops=shared,
                expression_rule_count=len(trees), feedback=len(plan.feedback), mean_fanin=float(np.mean(list(map(len,parent_sets)))),
                max_fanin=max(map(len,parent_sets)), max_rule_degree=ref.get("max_rule_degree"),
                max_p_step_cone=max(map(len,cone)), period=period, variables=net.n)


def run(case, mode):
    net, period = load_case(case)
    started = perf_counter()
    plan, minimum = plan_for(net)
    prep = perf_counter()-started
    tick = perf_counter()
    tab = BinaryTable.build(net, plan.fixed)
    paths = tab.exact_period(period)
    enumeration_s = perf_counter()-tick
    cycles = set(paths.values())
    traces = projected_labels(paths,plan,period)
    assert len(traces) == len(paths)
    affine = affine_period(net, plan.fixed, period)
    if affine["status"] == "exact_affine":
        assert affine["exact_points"] == len(paths)
        if affine["exact_labels"] is not None:
            assert set(affine["exact_labels"]) == set(paths)
    data = dict(case=case["id"], family=case["family"], minimum_feedback=minimum,
                structure=structure(net,plan,period,affine), cut=plan.feedback, fixed=plan.fixed,
                cycle_count=len(cycles), marked=len(paths), structure_s=prep)
    if mode == "classical":
        from atlantis.synchronous_sat import enumerate_cycles

        lift = verify_lift(tab,plan,period,traces)
        if lift["status"] == "checked":
            t = perf_counter()
            found,_ = exact_cycles(plan,period,max_trace_bits=13)
            lift["fvs_enumeration_s"] = perf_counter()-t
            assert found == cycles
        results = {}
        for tag,projection in (("full",None),("feedback_dag",plan)):
            result = enumerate_cycles(net,period,plan.fixed,plan=projection,seconds=2,cap=128)
            claimed = {tuple(tuple(row) for row in cyc) for cyc in result["cycles"]}
            assert claimed <= cycles
            complete = result["status"] in ("unsat","exhausted")
            if complete:
                assert claimed == cycles
            result["independent_exhaustive_completion"] = complete
            if tag == "full" and complete:
                result["certificate"] = certify(tab, period, claimed)
            results[tag] = result
        return dict(data, original_rule_enumeration_s=enumeration_s, affine=affine, lift=lift,
                    cycle_witnesses=sorted(cycles), sat=results)
    arms = {}
    for method in METHODS:
        try:
            arms[method] = circuit_arm(net,period,plan,method,paths,traces,
                                       mode=="gpu" and case.get("gpu",False))
        except (ValueError, RuntimeError, TimeoutError, AssertionError, QiskitError) as error:
            arms[method] = dict(status="rejected_or_failed",reason=f"{type(error).__name__}: {error}")
    return dict(data, arms=arms)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel",type=Path)
    parser.add_argument("mode",choices=("classical","circuits","gpu"))
    parser.add_argument("case")
    args = parser.parse_args()
    panel = args.panel.read_bytes()
    item = next(item for item in json.loads(panel)["cases"] if item["id"]==args.case)
    result = run(item,args.mode)
    print(json.dumps(dict(result,mode=args.mode,panel_sha256=sha256(panel).hexdigest()), separators=(",",":")))


if __name__ == "__main__":
    main()
