"""Isolated affine-cohort amplification, coverage and bounded-SAT benchmark workers."""
import argparse
from hashlib import sha256
import json
from math import sin, asin, sqrt
from pathlib import Path
import platform
from time import perf_counter

import numpy as np
import psutil

from atlantis.bnet import load_bnet
from atlantis.io import load_network
from tools.benchmark_coherent_recurrence import domain


def trajectory_hits(network, starts, horizon):
    """Independent reference only. Do not use in the gate worker."""
    history = [starts]
    for _ in range(horizon):
        history.append(network.step(history[-1]))
    lags = np.zeros(len(starts), dtype=np.int32)
    for lag in range(horizon, 0, -1):
        lags[np.all(history[-1] == history[horizon-lag], axis=1)] = lag
    cycles = set()
    for row, period in enumerate(lags):
        if period:
            cycle = tuple(tuple(int(bit) for bit in frame[row]) for frame in history[-period-1:-1])
            pivot = min(range(period), key=cycle.__getitem__)
            cycles.add(cycle[pivot:]+cycle[:pivot])
    return lags, cycles


def starts_for(network, args, generator, seed):
    from atlantis.quantum.recurrence_cohort import affine_cohort, cohort_rows

    if args.samples is None:
        if network.clamped or network.metadata.get("threshold_groups") or network.n > 12:
            raise ValueError("Reference full enumeration is limited to small unclamped product domains")
        return ((np.arange(1 << network.n)[:, None] >> np.arange(network.n)) & 1).astype(np.uint8)
    return (affine_cohort(network, args.samples, seed, mix=generator == "affine-mixed").rows if generator != "table"
            else cohort_rows(network, args.samples, seed))


def reference(network, args, common, save):
    from atlantis.quantum.recurrence_cohort import cohort_digest

    for seed in range(args.cohort_seed, args.cohort_seed+args.cohorts):
        for generator in args.generators if args.samples else ("full",):
            started = perf_counter()
            starts = starts_for(network, args, generator, seed)
            periods, cycles = trajectory_hits(network, starts, args.horizon)
            p = float(np.count_nonzero(periods)/len(starts))
            result = dict(status="reference", cohort_sha256=cohort_digest(starts),
                          distinct_configurations=len(np.unique(starts, axis=0)), hit_fraction=p,
                          orbit_identities=len(cycles), forward_transition_calls=len(starts)*args.horizon,
                          classical_analysis_seconds=perf_counter()-started,
                          theoretical_round_probabilities={k: sin((2*k+1)*asin(sqrt(p)))**2 for k in args.rounds})
            save(f"{args.id}-{generator}-{seed}", common, result, generator=generator, seed=seed)


def bounded_sat(network, args):
    """Existential search for the same cohort and cutoff, in a separate worker."""
    import z3

    from atlantis.synchronous_sat import rule_formula

    started = perf_counter()
    network.require_resolved_rules()
    rows = starts_for(network, args, "affine", args.cohort_seed)
    fixed = {network.index(name): bool(value) for name, value in network.clamped.items()}
    states = [tuple(z3.BoolVal(fixed[i]) if i in fixed else z3.Bool(f"x{t}_{i}") for i in range(network.n))
              for t in range(args.horizon+1)]
    solver = z3.Then("simplify", "tseitin-cnf", "sat").solver()
    solver.set(timeout=3000)
    active = tuple(i for i in range(network.n) if i not in fixed)
    solver.add(z3.Or(*(z3.And(*(states[0][i] == bool(row[i]) for i in active)) for row in rows)))
    for old, new in zip(states[:-1], states[1:], strict=True):
        solver.add(*(new[i] == rule_formula(network, i, old) for i in active))
    equal = [z3.And(*(states[-1][i] == states[-1-lag][i] for i in active)) for lag in range(1, len(states))]
    if args.period:
        solver.add(equal[args.period-1], *(z3.Not(eq) for eq in equal[:args.period-1]))
    else:
        solver.add(z3.Or(*equal))
    compiled = perf_counter()
    status = solver.check()
    elapsed = perf_counter()
    result = dict(status=str(status), compilation_seconds=compiled-started, classical_analysis_seconds=elapsed-compiled,
                  sat_checks=1, verification_steps=0)
    if status == z3.unknown:
        result["resource_limitation"] = solver.reason_unknown()
    if status == z3.sat:
        solution = solver.model()
        path = np.asarray([[int(z3.is_true(solution.eval(x, model_completion=True))) for x in state]
                           for state in states], dtype=np.uint8)
        if not np.any(np.all(rows == path[0], axis=1)) or not np.array_equal(network.step(path[:-1]), path[1:]):
            raise RuntimeError("SAT witness failed independent replay")
        period = next(lag for lag in range(1, len(path)) if np.array_equal(path[-1], path[-1-lag]))
        if args.period and period != args.period:
            raise RuntimeError("SAT witness has an incorrect exact period")
        result.update(verification_steps=args.horizon, witnesses=[
            dict(period=period, attractor=path[-period-1:-1].tolist(), initial_state=path[0].tolist()),
        ])
    return result


def doses(network, args, common, save):
    from atlantis.quantum.bnet_recurrence import RecurrenceSettings, compile_recurrence, gate_profile, verify_witness
    from atlantis.quantum.recurrence_cohort import cohort_digest
    from atlantis.quantum.recurrence_sparse import sparse_sample

    start = perf_counter()
    settings = RecurrenceSettings(args.horizon, sample_size=args.samples, cohort_seed=args.cohort_seed if args.samples else None,
                                  cohort_generator="affine" if args.samples else "table")
    base = compile_recurrence(network, settings, reserve_exclusion=args.exclude_first)
    build_s = perf_counter()-start
    rows = base.cohort
    prefix = None
    circuit = base

    def arm(k, shots, key):
        started = perf_counter()
        program = circuit.attempt(k)
        profile = gate_profile(program, compact=rows is not None)
        load = gate_profile(circuit.loader, compact=True) if rows is not None else {}
        compiled_s = perf_counter()-started
        support = 1 << len(circuit.search)
        if profile["gates"] > 3_000_000 or profile["native_gates"]*support > 1_500_000_000:
            raise ValueError("Fixed-round probe exceeds the declared elementary-gate or sparse-work budget")
        stats = {}
        rng = np.random.default_rng(np.random.SeedSequence([args.seed, key, k]))
        labels = sparse_sample(program, support, rng, shots=shots, stats=stats)
        labels = (labels,) if shots == 1 else labels
        started = perf_counter()
        hits = 0
        witnesses = {}
        for label in labels:
            period = circuit.measured_period(label)
            if not period:
                continue
            verified = verify_witness(network, circuit, label, period)
            hits += 1
            orbit = tuple(map(tuple, verified["attractor"]))
            witnesses.setdefault(orbit, verified)
        return dict(status="completed", actual_attempts=shots, successful_shots=hits,
                    hit_fraction=hits/shots, witnesses=list(witnesses.values()), fixed_rounds=k,
                    forward_transition_calls=shots*(k+1)*args.horizon, inverse_transition_calls=shots*k*args.horizon,
                    forward_load_calls=shots*(k+1) if rows is not None else 0,
                    inverse_load_calls=shots*k if rows is not None else 0, phase_oracle_calls=shots*k,
                    verification_steps=hits*args.horizon, verification_seconds=perf_counter()-started,
                    terminal_measurement_bits=len(circuit.readout),
                    logical_wires=program.num_qubits, elementary_gate_equivalent_total=shots*profile["gates"],
                    toffoli_total=shots*profile["toffolis"], max_executed_depth=profile["depth"],
                    largest_attempt=profile, loader=load,
                    cohort_sha256=cohort_digest(rows) if rows is not None else None,
                    affine_rank=circuit.affine_rank, distinct_configurations=circuit.affine_distinct,
                    duplicate_configurations=(len(rows)-circuit.affine_distinct) if rows is not None else None,
                    affine_parameter_bytes=len(circuit.dynamic)*(len(circuit.search)+1) if rows is not None else None,
                    host_cohort_bytes=rows.nbytes if rows is not None else None,
                    simulation=[stats], simulation_seconds=stats["seconds"], classical_gate_propagations=1,
                    compilation_seconds=compiled_s)

    if args.exclude_first:
        prefix = arm(0, 1, 0)
        prefix.update(compilation_seconds=prefix["compilation_seconds"]+build_s, exclusion_prefix=True)
        save(f"{args.id}-prefix", common, prefix)
        if not prefix["witnesses"]:
            return
        started = perf_counter()
        measured = prefix["witnesses"][0]["quantum_cycle"]
        circuit = base.with_exclusions(tuple(map(tuple, measured)))
        build_s = perf_counter()-started
    for k in args.rounds:
        result = arm(k, args.shots, 1)
        result.update(compilation_seconds=result["compilation_seconds"]+build_s,
                      exclusion_prefix_id=f"{args.id}-prefix" if prefix else None)
        save(f"{args.id}-k{k}", common, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("grover", "reference", "sat"))
    parser.add_argument("model", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--id", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--horizon", required=True, type=int)
    parser.add_argument("--samples", type=int)
    parser.add_argument("--seed", type=int, default=57)
    parser.add_argument("--cohort-seed", type=int, default=53)
    parser.add_argument("--cohorts", type=int, default=1)
    parser.add_argument("--generators", nargs="+", choices=("affine", "affine-mixed", "table"), default=["affine", "table"])
    parser.add_argument("--rounds", nargs="+", type=int, default=[0, 1])
    parser.add_argument("--shots", type=int, default=16)
    parser.add_argument("--exclude-first", action="store_true")
    parser.add_argument("--period", type=int)
    args = parser.parse_args()
    if min(args.rounds) < 0 or max(args.rounds) > 4 or not 1 <= args.shots <= 4096:
        parser.error("Use 0-4 rounds and 1-4096 shots")
    if args.period is not None and (args.mode != "sat" or not 1 <= args.period <= args.horizon):
        parser.error("An exact period is only accepted for the independent SAT worker")
    started = perf_counter()
    config = json.loads(args.config.read_text(encoding="utf-8")) if args.config else {}
    network = load_bnet(args.model, **config) if args.model.suffix != ".json" else load_network(args.model)
    meta = dict(model=args.model.name, model_sha256=sha256(args.model.read_bytes()).hexdigest(),
                config_sha256=sha256(args.config.read_bytes()).hexdigest() if args.config else None,
                method=args.mode, requested_backend="sparse", host=platform.platform(),
                distribution="uniform cohort indices" if args.samples else "uniform declared domain", **domain(network))
    args.out.mkdir(parents=True, exist_ok=True)

    def save(name, common, result, *, generator=None, seed=None):
        profile = dict(horizon=args.horizon, sample_size=args.samples, seed=args.seed, memory_mib=128,
                       cohort_seed=args.cohort_seed if seed is None else seed,
                       cohort_generator=generator or ("affine" if args.samples else "full"),
                       period=args.period, targets=1, attempts=result.get("actual_attempts"),
                       oracle_budget=result.get("phase_oracle_calls"))
        memory = psutil.Process().memory_info()
        row = dict(common, id=name, settings=profile, result=result, worker_seconds=perf_counter()-started,
                   rss_bytes=memory.rss, peak_process_bytes=getattr(memory, "peak_wset", None))
        (args.out/f"{name}.jsonl").write_text(json.dumps(row)+"\n", encoding="utf-8")

    try:
        if args.mode == "grover":
            doses(network, args, meta, save)
        elif args.mode == "reference":
            reference(network, args, meta, save)
        else:
            save(args.id, meta, bounded_sat(network, args))
    except (ValueError, RuntimeError, MemoryError) as error:
        save(args.id, meta, dict(status="failed", resource_limitation=str(error)))


if __name__ == "__main__":
    main()
