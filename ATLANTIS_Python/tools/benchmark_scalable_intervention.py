"""Bounded GPU search and probability estimation on published multi-readout cones."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit

from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import _device
from atlantis.quantum.intervention import (
    compile_intervention, lower_product_phases, product_diffuser, pulse_cone, pulse_predicate,
)
from atlantis.quantum.product_gpu import product_search
from atlantis.quantum.product_oracle import ProductOracle
from tools.benchmark_coherent_depth import basis, dense, matched_samples
from tools.benchmark_coherent_intervention import audit, monitor_gpu, quantum_metrics, reference, structural_witness
from tools.benchmark_direct_scaling import case_safe_export
from tools.benchmark_phenotype_amplitude import clopper_pearson, confidence_set, interval_result


PANEL = Path(__file__).resolve().parents[1]/"docs/scalable-biological-intervention/panel.json"
ESTIMATION = {"fibroblast12": ((0, 1, 2, 4), .04, (576, 704)),
              "persistent20": ((0, 1, 2, 4, 8, 16), .003, (2368, 4736))}


@contextmanager
def load_case(path, name):
    panel = json.loads(PANEL.read_text(encoding="utf-8"))
    case = panel["cases"][name]
    with TemporaryDirectory() as folder:
        bnet = Path(folder)/"case-safe.bnet"
        aliases, digest = case_safe_export(path, bnet)
        if digest != panel["model_sha256"]:
            raise ValueError("Expected the fingerprinted multicellular model")
        original_to_safe = {original: alias for alias, original in aliases.items()}
        held = dict.fromkeys(load_bnet(bnet).metadata["external_inputs"], 0)
        for source in panel["nonzero_fixed_inputs"]:
            alias = original_to_safe[source]
            if alias not in held:
                raise ValueError("Expected an independently identified external input")
            held[alias] = 1
        network = load_bnet(bnet, inputs=held)
        order = [aliases[safe] for safe in network.names]
        location = {name: i for i, name in enumerate(order)}
        background = np.array([held.get(safe, 0) for safe in network.names], dtype=np.uint8)
        for source in panel["initially_on_dynamic_components"]:
            background[location[source]] = 1
        conditions = tuple((location[target], tick, value) for target, tick, value in case["conditions"])
        sites = tuple(location[site] for site in case["sites"])
        yield network, conditions, sites, background, order


def original_readouts(context, labels):
    network, conditions, sites, background, _ = context
    return [reference(network, target, sites, background, tick, value, labels)
            for target, tick, value in conditions]


def evaluate_reduced(rule, labels):
    """Competitive classical baseline with the very same folded expression DAG."""
    values = []
    ops = {"&": np.logical_and, "|": np.logical_or, "^": np.logical_xor}
    for op, left, *rest in rule.instructions:
        if op == "constant":
            value = bool(left)
        elif op == "input":
            value = ((labels >> left) & 1).astype(bool)
        elif op == "!":
            value = np.logical_not(values[left])
        else:
            value = ops[op](values[left], values[rest[0]])
        values.append(value)
    return np.broadcast_to(values[rule.result], labels.shape)


def physical_resources(oracle, rule):
    start = perf_counter()
    phase = basis(oracle.circuit(), 1)
    flag = basis(oracle.circuit(flag=True), 1)
    diffusion = basis(lower_product_phases(product_diffuser(oracle.width)), 1)
    result = dict(phase=quantum_metrics(phase), terminal_compute=quantum_metrics(flag),
                  diffuser=quantum_metrics(diffusion), preparation_hadamards=oracle.width,
                  compile_seconds=perf_counter()-start)
    start = perf_counter()
    try:
        existing = compile_intervention(rule, oracle.width)
        comparison = dict(lowering=existing.strategy, phase=quantum_metrics(basis(existing.phase(optimized=True), 1)),
                          diffuser=quantum_metrics(basis(existing.diffuser(optimized=True), 1)),
                          terminal_compute=quantum_metrics(basis(existing.compute, 1)))
    except ValueError as error:
        comparison = dict(status="resource_rejected", reason=str(error))
    result["existing_compiler"] = dict(comparison, compile_seconds=perf_counter()-start)
    return result


def search_sweep(oracle, budget, depths):
    traces, snapshots = [], []
    with product_search(oracle, budget) as (search, meta):
        # Leave first-use kernel and allocator costs in the cold execution.
        for repetition in range(3):
            search.reset()
            search.cp.cuda.Device().synchronize()
            times, previous = [], 0
            for rounds in depths:
                start = perf_counter()
                search.amplify(rounds-previous)
                search.cp.cuda.Device().synchronize()
                times.append(perf_counter()-start)
                previous = rounds
                if repetition == 0:
                    start = perf_counter()
                    vector = search.read()
                    readback = perf_counter()-start
                    start = perf_counter()
                    probability, shots, norm = search.sample_flag(1024, 87212+rounds)
                    candidates = search.sample_candidates(256, 88012+rounds)
                    snapshots.append((rounds, vector, probability, int(shots.sum()), norm,
                                      readback, perf_counter()-start, candidates))
            traces.append(times)
        search.reset()
        search.mark()
        marked_phase = search.read()
    return snapshots, marked_phase, dict(meta, round_increment_seconds=traces)


def verify_search(context, rule, oracle, snapshots, marked_phase):
    labels = np.arange(1 << oracle.width)
    start = perf_counter()
    outputs = original_readouts(context, labels)
    truth = np.logical_and.reduce(outputs)
    reference_s = perf_counter()-start
    marked = int(truth.sum())
    if not 0 < marked < len(labels):
        raise ValueError("Expected nonconstant phenotype truth")
    start = perf_counter()
    dag = evaluate_reduced(rule, labels)
    exhaustive_s = perf_counter()-start
    if not np.array_equal(truth, dag):
        raise RuntimeError("Folded expression and original trajectory disagree")
    start = perf_counter()
    witness = structural_witness(rule, oracle.width, 1)
    witness_s = perf_counter()-start
    start = perf_counter()
    if witness["witness"] is None or not np.logical_and.reduce(original_readouts(
            context, np.array([witness["witness"]]))).item():
        raise RuntimeError("Structured witness did not pass independent replay")
    witness_verify_s = perf_counter()-start
    influence = [int(np.count_nonzero(truth != truth[labels ^ (1 << i)])) for i in range(oracle.width)]
    if not all(influence):
        raise RuntimeError("The panel contains irrelevant search bits")
    ablation = [int(np.logical_and.reduce([other for j, other in enumerate(outputs) if j != i]).sum())
                for i in range(len(outputs))] if len(outputs) > 1 else [len(labels)]
    if not all(count > marked for count in ablation):
        raise RuntimeError("The panel contains a redundant phenotype condition")
    # Measure non-affine interactions over the complete initial-state domain.
    derivative_pairs = 0
    for i in range(oracle.width):
        derivative = truth ^ truth[labels ^ (1 << i)]
        for j in range(i):
            derivative_pairs += int(np.any(derivative ^ derivative[labels ^ (1 << j)]))
    network, conditions, sites, background, names = context
    supports = [set(pulse_cone(network, target, sites, background, tick).sources)
                for target, tick, value in conditions]
    overlap = sorted(names[sites[i]] for i in range(len(sites)) if sum(i in support for support in supports) > 1)
    phase_check = audit(marked_phase, float(np.vdot(marked_phase, marked_phase).real),
                        (1-2*truth.astype(np.int8))/np.sqrt(len(labels)))
    theta = np.arcsin(np.sqrt(marked/len(labels)))
    rows = []
    for depth, actual, flag, shots, norm, read_s, flag_s, candidates in snapshots:
        angle = (2*depth+1)*theta
        expected = np.where(truth, np.sin(angle)/np.sqrt(marked), np.cos(angle)/np.sqrt(len(labels)-marked))
        probability = float(np.sum(np.abs(actual[truth])**2))
        ideal = float(np.sin(angle)**2)
        errors = audit(actual, float(np.vdot(actual, actual).real), expected)
        if max(abs(probability-ideal), abs(flag-ideal)) > 1e-9:
            raise RuntimeError("Born marginal or independently summed marked mass failed parity")
        verified = np.logical_and.reduce(original_readouts(context, candidates))
        rows.append(dict(rounds=depth, checked_amplitudes=len(labels), probability=probability,
                         ideal_probability=ideal, born_flag_probability=flag, measured_flag_hits=shots,
                         flag_shots=1024, flag_norm=norm, readback_s=read_s, physical_flag_simulation_s=flag_s,
                         parity=errors, phase_oracle_calls=depth, terminal_evaluations=1, preparations=1,
                         measured_candidate_labels=candidates.tolist(), verified_candidate_hits=int(verified.sum()),
                         classical=matched_samples(marked, len(labels), depth+1, min(probability, 1.))))
    return dict(marked=marked, labels=len(labels), prior_probability=marked/len(labels), influence=influence,
                condition_ablation_counts=ablation, interacting_pairs=derivative_pairs, shared_support=overlap,
                independent_reference_s=reference_s, folded_cpu_enumeration_s=exhaustive_s,
                structure=dict(witness, solve_s=witness_s, verification_s=witness_verify_s),
                phase_check=phase_check, rounds=rows)


def amplitude_estimation(context, oracle, budget, case):
    depths, tolerance, larger = ESTIMATION[case]
    replicates, shots, seed, alpha = 256, 32, 81400, .05
    calls = shots*sum(depth+1 for depth in depths)
    results = []
    with product_search(oracle, budget) as (search, meta):
        for i, depth in enumerate(depths):
            start = perf_counter()
            search.reset()
            search.amplify(depth)
            flag, samples, norm = search.sample_flag(shots*replicates, seed+i)
            results.append((flag, samples.reshape(replicates, shots).sum(axis=1), norm, perf_counter()-start))

    exact = np.logical_and.reduce(original_readouts(context, np.arange(1 << oracle.width)))
    truth = float(exact.mean())
    theta = np.linspace(0, np.pi/2, 8193)
    p = np.clip(np.sin((2*np.asarray(depths)[:, None]+1)*theta)**2, 1e-15, 1-1e-15)
    actual = np.array([result[0] for result in results])
    expected = np.sin((2*np.asarray(depths)+1)*np.arcsin(np.sqrt(truth)))**2
    if np.max(np.abs(actual-expected)) > 1e-9:
        raise RuntimeError("Estimation flag marginal disagrees with the independent phenotype reference")
    hits = np.asarray([result[1] for result in results]).T
    start = perf_counter()
    quantum = []
    for tally in hits:
        scores = (tally[:, None]*np.log(p)+(shots-tally[:, None])*np.log1p(-p)).sum(axis=0)
        estimate = float(np.sin(theta[int(np.argmax(scores))])**2)
        quantum.append(interval_result(estimate, confidence_set(tally, shots, depths, alpha), truth, tolerance))
    fit_s = perf_counter()-start
    start = perf_counter()
    draws = np.random.default_rng(seed+100).integers(0, len(exact), size=(replicates, max((calls, *larger))))
    observations = np.logical_and.reduce(original_readouts(context, draws))
    mc_s = perf_counter()-start

    def summarize(rows):
        covered = sum(row["covers_truth"] for row in rows)
        good = sum(row["covers_at_target_width"] and row["estimates_within_tolerance"] for row in rows)
        return dict(covered=covered, joint_pass=good, interval_95=clopper_pearson(good, replicates, alpha),
                    median_point_error=float(np.median([abs(row["estimate"]-truth) for row in rows])),
                    empty_sets=sum(row["span"] is None for row in rows))

    mc = {}
    for budget_calls in (calls, *larger):
        start = perf_counter()
        counts = observations[:, :budget_calls].sum(axis=1)
        rows = [interval_result(float(k/budget_calls), [clopper_pearson(int(k), budget_calls, alpha)], truth, tolerance)
                for k in counts]
        mc[budget_calls] = dict(summarize(rows), counts=counts.tolist(), interval_seconds=perf_counter()-start)
    return dict(gpu=meta, simulator_instances=len(depths), seed=seed, shots_per_depth_per_block=shots,
                replications=replicates, depths=depths, measured_flag_probabilities=actual.tolist(),
                max_flag_probability_error=float(max(abs(actual-expected))), absolute_error_target=tolerance,
                nominal_confidence=1-alpha, exact_truth=truth, exact_labels=len(exact),
                predicate_calls=calls, forward_predicate_phases=shots*sum(depths),
                inverse_predicate_calls=0, terminal_evaluations=shots*len(depths),
                state_preparations=shots*len(depths), quantum=summarize(quantum),
                counts=hits.tolist(), quantum_fit_rows=quantum, classical=mc,
                gpu_layer_seconds=[row[3] for row in results], fit_seconds=fit_s, classical_sampling_s=mc_s)


def independent_sbml(context, path):
    from tools.verify_intervention_source import SBML_SHA, parse
    from tools.verify_ra_sbml_trajectory import formula

    names, held, rules = parse(path)
    net, goals, sites, base, order = context
    coordinates = {name: i for i, name in enumerate(order)}
    clamped = {order[i] for i, safe in enumerate(net.names) if safe in net.clamped}
    if set(order) != set(names.values()) or held != clamped:
        raise ValueError("BNET and SBML source namespaces differ")
    columns = {source: coordinates[name] for source, name in names.items()}
    labels = (np.arange(1 << len(sites)) if len(sites) <= 8 else
              np.random.default_rng(81470).choice(1 << len(sites), size=256, replace=False))
    rows = np.repeat(base[None, :], len(labels), axis=0)
    rows[:, sites] ^= ((labels[:, None] >> np.arange(len(sites))) & 1).astype(np.uint8)
    bnet = rows.copy()
    phenotypes = []
    horizon = max(h for _, h, _ in goals)
    for tick in range(1, horizon+1):
        nxt = rows.copy()
        for name, expression in rules.items():
            nxt[:, coordinates[name]] = formula(expression, rows, columns)
        rows = nxt
        bnet = net.step(bnet)
        if not np.array_equal(rows, bnet):
            raise RuntimeError("SBML and BNET disagreed on a complete synchronous state")
        phenotypes.extend((target, tick, int(rows[:, target].sum())) for target, h, _ in goals if h == tick)
    return dict(source_sha256=SBML_SHA, labels_checked=len(labels), equation_outputs=len(labels)*horizon*len(rules),
                phenotype_ones=phenotypes, components=len(order), fixed_inputs=len(held),
                source_ids={name: source for source, name in names.items()
                            if name in {order[i] for i in (*sites, *(t for t, _, _ in goals))}})


def aer_parity(oracle, budget, context):
    # Prepare the actual U_f circuit with a flag and a clean recycled work wire.
    flag = oracle.circuit(flag=True)
    circuit = QuantumCircuit(flag.num_qubits)
    circuit.h(range(oracle.width))
    circuit.compose(flag, inplace=True)
    vector, norm, metrics = dense(basis(circuit, 1), tuple(range(oracle.width+1)), budget, 1)
    labels = np.arange(1 << oracle.width)
    truth = np.logical_and.reduce(original_readouts(context, labels))
    expected = np.zeros(2*len(labels), dtype=complex)
    expected[labels+(truth.astype(np.int64) << oracle.width)] = 1/np.sqrt(len(labels))
    flag_check = audit(vector, norm, expected)
    phase = oracle.circuit()
    phase_state = QuantumCircuit(phase.num_qubits)
    phase_state.h(range(oracle.width))
    phase_state.compose(phase, inplace=True)
    vector, norm, second = dense(basis(phase_state, 1), tuple(range(oracle.width)), budget, 1)
    phase_check = audit(vector, norm, (1-2*truth.astype(np.int8))/np.sqrt(len(labels)))
    return dict(flag_gpu=metrics, phase_gpu=second, checked_amplitudes=len(labels),
                flag_check=flag_check, phase_check=phase_check)


def entanglement(oracle, budget, depths):
    """Analyze genuine GPU state vectors on two explicit bipartitions."""
    vectors = []
    with product_search(oracle, budget) as (search, metadata):
        vectors.append((0, search.read()))
        for depth in depths:
            search.amplify(depth-search.rounds)
            vectors.append((depth, search.read()))
    width = oracle.width
    half = 1 << (width//2)
    order = [*range(0, width, 2), *range(1, width, 2)]
    rows = []
    for depth, data in vectors:
        tensor = data.reshape((2,)*width, order="F")
        cuts = {}
        for name, array in (("contiguous", tensor), ("even_odd", tensor.transpose(order))):
            values = np.linalg.svd(array.reshape((half, -1), order="F"), compute_uv=False)
            weights = values**2
            weights /= weights.sum()
            entropy = -float(np.sum(weights[weights > 0]*np.log2(weights[weights > 0])))
            cuts[name] = dict(rank_above_1e_10=int(np.count_nonzero(values > 1e-10)), entropy_bits=entropy,
                              largest_singular_values=values[:16].tolist(), squared_tail_rank_16=float(weights[16:].sum()))
        rows.append(dict(rounds=depth, cuts=cuts))
    return dict(gpu=metadata, results=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("case", choices=tuple(json.loads(PANEL.read_text(encoding="utf-8"))["cases"]))
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=("plan", "search", "estimate", "source", "aer", "entanglement"), default="search")
    parser.add_argument("--rounds", type=int, nargs="+", default=(32, 64, 128, 256))
    parser.add_argument("--sbml", type=Path)
    args = parser.parse_args()
    if sorted(set(args.rounds)) != list(args.rounds) or not all(1 <= r <= 256 for r in args.rounds):
        parser.error("Provide increasing unique round counts from 1 to 256")
    start = perf_counter()
    with load_case(args.model, args.case) as context:
        network, goals, sites, base, _ = context
        load_s = perf_counter()-start
        start = perf_counter()
        rule = pulse_predicate(network, goals, sites, base)
        oracle = ProductOracle.compile(rule, len(sites))
        construction = perf_counter()-start
        data = dict(case=args.case, mode=args.mode, search_bits=len(sites), model_load_seconds=load_s,
                    predicate_nodes=len(rule.instructions), symbolic_gpu_gate_construction_s=construction,
                    oracle_phase_gates=len(oracle.gates), maximum_gate_support=max(
                        ((a | b).bit_count() for a, b in oracle.gates), default=0))
        if args.mode == "source":
            if args.sbml is None:
                parser.error("--sbml is required for source validation")
            evidence = independent_sbml(context, args.sbml)
        elif args.mode == "plan":
            evidence = physical_resources(oracle, rule)
        else:
            device = _device()
            if not device or not device["free_mib"]:
                raise RuntimeError("NVIDIA telemetry unavailable")
            budget = min(4096, device["free_mib"])*1024**2
            stop, samples = Event(), [device]
            watcher = Thread(target=monitor_gpu, args=(stop, samples), daemon=True)
            watcher.start()
            try:
                if args.mode == "search":
                    snapshots, phase, gpu = search_sweep(oracle, budget, args.rounds)
                    evidence = dict(gpu=gpu, **verify_search(context, rule, oracle, snapshots, phase))
                elif args.mode == "estimate":
                    evidence = amplitude_estimation(context, oracle, budget, args.case)
                elif args.mode == "entanglement":
                    evidence = entanglement(oracle, budget, args.rounds)
                else:
                    evidence = aer_parity(oracle, budget, context)
            finally:
                stop.set()
                watcher.join(timeout=4)
            data.update(device=device["name"], memory_budget_bytes=budget,
                        measured_device_peak_mib=max(sample["used_mib"] for sample in samples),
                        measured_device_utilization=max(sample["utilization"] for sample in samples))
        data.update(evidence, wall_s=perf_counter()-start, status="passed")
    args.output.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({key: data.get(key) for key in ("case", "mode", "search_bits", "oracle_phase_gates", "status")}),
          flush=True)


if __name__ == "__main__":
    main()
