"""Isolated bounded-recurrence benchmark workers. Each invocation runs one method."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import platform
from time import perf_counter

import numpy as np
import psutil

from atlantis.bnet import load_bnet
from atlantis.io import load_network


def domain(network):
    names = set(network.names)
    fixed = network.clamped
    groups = network.metadata.get("threshold_groups", ())
    ungrouped = names-set(fixed)-{name for group in groups for name in group}
    cardinality = 1 << len(ungrouped)
    varying = independent = len(ungrouped)
    for group in groups:
        low = max((i+1 for i, name in enumerate(group) if fixed.get(name) == 1), default=0)
        high = min((i for i, name in enumerate(group) if fixed.get(name) == 0), default=len(group))
        if high < low:
            raise ValueError("Declared threshold domain is empty")
        cardinality *= high-low+1
        varying += high-low
        independent += int(high > low)
    return dict(total_variables=network.n, fixed_inputs=len(fixed), dynamic_variables=network.n-len(fixed),
                varying_initial_bits=varying, independent_initial_coordinates=independent,
                initial_domain_size=cardinality)


def classical(network, args):
    """Separate sample-and-test worker. No output from this worker enters discovery."""
    from atlantis.quantum.bnet_engine import _encoding

    started = perf_counter()
    validate, draw = _encoding(network)
    cohort = None
    if args.sample_size is not None:
        from atlantis.quantum.recurrence_cohort import affine_cohort, cohort_rows

        seed = args.seed if args.cohort_seed is None else args.cohort_seed
        cohort = (affine_cohort(network, args.sample_size, seed, mix=args.cohort_generator == "affine-mixed").rows
                  if args.cohort_generator != "table"
                  else cohort_rows(network, args.sample_size, seed))
    rng = np.random.default_rng(args.seed)
    cycles = {}
    queries = checks = 0
    for trial in range(args.attempts):
        row = draw(rng, 1)[0] if cohort is None else cohort[int(rng.integers(len(cohort)))]
        path = [tuple(map(int, row))]
        first = {path[0]: 0}
        for _ in range(args.horizon):
            row = validate(network.step(row))[0]
            queries += 1
            key = tuple(map(int, row))
            checks += 1
            if key in first:
                cycle = path[first[key]:]
                pivot = min(range(len(cycle)), key=cycle.__getitem__)
                canonical = tuple(cycle[pivot:]+cycle[:pivot])
                cycles[canonical] = {"period": len(canonical), "attractor": canonical, "initial_state": path[0]}
                break
            first[key] = len(path)
            path.append(key)
        if len(cycles) >= args.targets:
            break
    return dict(status="target_reached" if len(cycles) >= args.targets else "search_budget",
                actual_attempts=trial+1, forward_transition_calls=queries, inverse_transition_calls=0,
                classical_recurrence_checks=checks, witnesses=list(cycles.values()),
                classical_analysis_seconds=perf_counter()-started)


def tensor_probe(network, settings, mode, ordered, safe_bond):
    """One guarded zero-round terminal sampling probe through the existing exact executor."""
    from qiskit import ClassicalRegister, QuantumCircuit
    from atlantis.quantum.bnet_recurrence import compile_recurrence, gate_profile, verify_witness
    from atlantis.quantum.tensornet import tensornet_counts

    started = perf_counter()
    compiled = compile_recurrence(network, settings)
    circuit = compiled.attempt(0)
    profile = gate_profile(circuit)
    if circuit.num_qubits > 128 or profile["gates"] > 100_000:
        raise ValueError("Tensor probe exceeds its 128-wire or 100,000-elementary-gate limit")
    width = circuit.num_qubits
    if ordered:
        from scipy.sparse import csr_matrix
        from scipy.sparse.csgraph import reverse_cuthill_mckee

        matrix = np.zeros((width, width), dtype=np.uint8)
        for item in circuit.data:
            positions = [circuit.find_bit(q).index for q in item.qubits]
            matrix[np.ix_(positions, positions)] = 1
        order = reverse_cuthill_mckee(csr_matrix(matrix), symmetric_mode=True)
    else:
        order = range(width)
    mapped = np.argsort(order).tolist()
    measured = QuantumCircuit(width)
    measured.compose(circuit, qubits=mapped, inplace=True)
    measured.add_register(ClassicalRegister(len(compiled.readout), "witness"))
    measured.measure([mapped[q] for q in compiled.readout], range(len(compiled.readout)))
    compilation = perf_counter()-started
    print(json.dumps({"probe_plan": dict(logical_wires=width, terminal_measurement_bits=len(compiled.readout),
                                         circuit=profile, compilation_seconds=compilation)}), flush=True)
    extent = None
    if safe_bond:
        from atlantis.quantum.backend_policy import worst_case_mps_bytes

        if mode != "mps-probe" or worst_case_mps_bytes(width) > settings.memory_mib*(1 << 20):
            raise ValueError("The full exact MPS rank bound does not fit the probe budget")
        extent = 1 << (width//2)
    counts, stats = tensornet_counts(measured, 1, seed=settings.seed, max_memory_mb=settings.memory_mib,
                                    mps=mode == "mps-probe", mps_exact=mode == "mps-probe",
                                    mps_max_bond_dimension=extent)
    bits = int(next(iter(counts)), 2)
    label = sum(((bits >> bit) & 1) << wire for bit, wire in enumerate(compiled.readout))
    period = compiled.measured_period(label)
    start_verify = perf_counter()
    witness = verify_witness(network, compiled, label, period) if period else None
    return dict(status="verified_witness" if witness else "search_budget", witnesses=[witness] if witness else [],
                actual_attempts=1, forward_transition_calls=settings.horizon, inverse_transition_calls=0,
                phase_oracle_calls=0, verification_steps=settings.horizon if witness else 0,
                verification_seconds=perf_counter()-start_verify if witness else 0,
                logical_wires=width, terminal_measurement_bits=len(compiled.readout),
                elementary_gate_equivalent_total=profile["gates"], max_executed_depth=profile["depth"],
                toffoli_total=profile["toffolis"], compilation_seconds=compilation+stats["transpilation_s"],
                simulation_seconds=stats["execution_s"], simulation=[stats],
                order="circuit interaction RCM" if ordered else "logical order")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--id", required=True)
    parser.add_argument("--method", choices=("quantum", "classical", "tensor-probe", "mps-probe"), default="quantum")
    parser.add_argument("--backend", default="sparse")
    parser.add_argument("--horizon", type=int, required=True)
    parser.add_argument("--targets", type=int, default=1)
    parser.add_argument("--attempts", type=int, default=1)
    parser.add_argument("--oracle-budget", type=int, default=0)
    parser.add_argument("--memory-mib", type=int, default=128)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--sample-size", type=int)
    parser.add_argument("--cohort-seed", type=int)
    parser.add_argument("--cohort-generator", choices=("table", "affine", "affine-mixed"), default="table")
    parser.add_argument("--order", action="store_true")
    parser.add_argument("--safe-bond", action="store_true")
    args = parser.parse_args()
    started = perf_counter()
    config = json.loads(args.config.read_text()) if args.config else {}
    network = load_bnet(args.model, **config) if args.model.suffix != ".json" else load_network(args.model)
    row = dict(id=args.id, model=args.model.name, model_sha256=sha256(args.model.read_bytes()).hexdigest(),
               config_sha256=sha256(args.config.read_bytes()).hexdigest() if args.config else None,
               method=args.method, requested_backend=args.backend if args.method == "quantum" else args.method,
               distribution="uniform declared domain",
               host=platform.platform(), **domain(network))
    from atlantis.quantum.bnet_recurrence import RecurrenceSettings, run_recurrence

    settings = RecurrenceSettings(args.horizon, backend=args.backend, memory_mib=args.memory_mib,
                                 attempts=args.attempts, oracle_budget=args.oracle_budget,
                                 seed=args.seed, targets=args.targets,
                                 sample_size=args.sample_size, cohort_seed=args.cohort_seed,
                                 cohort_generator=args.cohort_generator)
    row["settings"] = asdict(settings)
    if args.method.endswith("-probe"):
        # Flush provenance so a watchdog timeout still yields a usable benchmark row.
        print(json.dumps(row), flush=True)
    try:
        if args.method == "classical":
            result = classical(network, args)
        elif args.method.endswith("-probe"):
            if args.attempts != 1 or args.oracle_budget or args.targets != 1:
                raise ValueError("A tensor probe measures exactly one zero-round circuit")
            result = tensor_probe(network, settings, args.method, args.order, args.safe_bond)
        else:
            result = run_recurrence(network, settings)
        row["result"] = result
    except (ValueError, RuntimeError, ImportError, MemoryError, AttributeError) as error:
        cause = error
        while cause.__context__ is not None:
            cause = cause.__context__
        row["result"] = dict(status="not_admitted" if isinstance(error, ValueError) else "execution_failed",
                             resource_limitation=str(error), underlying_resource_error=str(cause))
    info = psutil.Process().memory_info()
    peak = getattr(info, "peak_wset", None)
    if platform.system() == "Linux":
        from resource import RUSAGE_SELF, getrusage

        peak = 1024*getrusage(RUSAGE_SELF).ru_maxrss
    row.update(worker_seconds=perf_counter()-started, rss_bytes=info.rss, peak_process_bytes=peak)
    print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
