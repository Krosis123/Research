"""Compare finite-shot likelihood amplitude estimation and matched Monte Carlo."""
import argparse
import json
from pathlib import Path
from threading import Event, Thread
from time import perf_counter

import numpy as np
from qiskit import transpile
from scipy.stats import beta

from atlantis.quantum.bnet_engine import _device
from atlantis.quantum.intervention import compile_intervention, pulse_cone
from tools.benchmark_coherent_intervention import dense_shots, load_case, monitor_gpu, quantum_metrics, reference


def clopper_pearson(successes, size, alpha):
    lower = float(beta.ppf(alpha/2, successes, size-successes+1)) if successes else 0.
    upper = float(beta.ppf(1-alpha/2, successes+1, size-successes)) if successes < size else 1.
    return lower, upper


def inverse_sine_bounds(lo, hi, multiplier):
    """Invert q=sin²(kθ) on all branches with θ∈[0,π/2]."""
    left, right = float(np.arcsin(np.sqrt(lo))), float(np.arcsin(np.sqrt(hi)))
    bound = float(np.pi/2)
    pieces = []
    for period in range((multiplier+1)//2):
        offset = period*np.pi
        for a, b in ((offset+left, offset+right), (offset+np.pi-right, offset+np.pi-left)):
            lo_theta, hi_theta = a/multiplier, min(bound, b/multiplier)
            if lo_theta <= hi_theta:
                pieces.append((lo_theta, hi_theta))
    return pieces


def confidence_set(counts, shots, rounds, alpha):
    """Simultaneous binomial intervals, carried through every inverse branch."""
    feasible = [(0., float(np.pi/2))]
    for hits, depth in zip(counts, rounds, strict=True):
        lo, hi = clopper_pearson(int(hits), shots, alpha/len(rounds))
        inverse = inverse_sine_bounds(lo, hi, 2*depth+1)
        feasible = [(max(a, x), min(b, y)) for a, b in feasible for x, y in inverse if max(a, x) <= min(b, y)]
    return [(float(np.sin(a)**2), float(np.sin(b)**2)) for a, b in feasible]


def interval_result(estimate, components, truth, tolerance):
    covers = any(a-1e-12 <= truth <= b+1e-12 for a, b in components)
    span = max(b for _, b in components)-min(a for a, _ in components) if components else None
    return dict(estimate=estimate, confidence_set=components, covers_truth=covers, span=span,
                estimates_within_tolerance=abs(estimate-truth) <= tolerance,
                covers_at_target_width=covers and span is not None and span <= 2*tolerance)


def experiment(model, *, optimized=False, replicates=32, seed=13828):
    rounds = (0, 1, 2, 4)
    shots = 32
    tolerance, confidence = .04, .95
    calls_per_layer_set = sum(depth+1 if optimized else 2*depth+1 for depth in rounds)
    comparable = shots*calls_per_layer_set
    with load_case(model, "apoptosis", 4) as (network, target, sites, background, ticks, wanted, case):
        device = _device()
        if not device or device["free_mib"] < 1:
            raise RuntimeError("No admitted NVIDIA GPU")
        budget = min(4096, device["free_mib"])
        began = perf_counter()
        cone = pulse_cone(network, target, sites, background, ticks)
        oracle = compile_intervention(cone, len(sites), target_value=wanted)
        circuits = [oracle.amplified(depth, measure_flag=True, optimized=optimized) for depth in rounds]
        construction = perf_counter()-began
        began = perf_counter()
        compiled = transpile(circuits, basis_gates=["u", "cx"], optimization_level=1, seed_transpiler=19,
                             num_processes=1)
        compilation = perf_counter()-began
        stop, samples_device = Event(), [device]
        monitor = Thread(target=monitor_gpu, args=(stop, samples_device), daemon=True)
        monitor.start()
        try:
            memories, gpu = dense_shots(compiled, shots*replicates, budget, seed)
        finally:
            stop.set()
            monitor.join(timeout=3.5)
        shot_blocks = np.array([[int(x) for x in memory] for memory in memories]).reshape(len(rounds), replicates, shots)
        counts = shot_blocks.sum(axis=2).T

        began = perf_counter()
        exact = reference(network, target, sites, background, ticks, wanted, np.arange(1 << len(sites)))
        truth = float(exact.mean())
        exact_seconds = perf_counter()-began
        rng = np.random.default_rng(seed+1)
        began = perf_counter()
        classical_benchmarks = (576, 704) if optimized else ()
        max_classical_calls = max((comparable, *classical_benchmarks))
        candidates = rng.integers(0, 1 << len(sites), size=(replicates, max_classical_calls))
        mc_shots = reference(network, target, sites, background, ticks, wanted, candidates)
        mc_counts = mc_shots[:, :comparable].sum(axis=1)
        mc_execution = perf_counter()-began

        theta = np.linspace(0, np.pi/2, 8193)
        odds = np.clip(np.sin((2*np.asarray(rounds)[:, None]+1)*theta)**2, 1e-15, 1-1e-15)
        began = perf_counter()
        fits = []
        for tally in counts:
            likelihood = np.sum(tally[:, None]*np.log(odds)+(shots-tally[:, None])*np.log1p(-odds), axis=0)
            ml = float(np.sin(theta[int(np.argmax(likelihood))])**2)
            intervals = confidence_set(tally, shots, rounds, 1-confidence)
            fits.append(interval_result(ml, intervals, truth, tolerance))
        q_post = perf_counter()-began
        began = perf_counter()
        mc = [interval_result(float(hit/comparable), [clopper_pearson(int(hit), comparable, 1-confidence)],
                              truth, tolerance) for hit in mc_counts]
        mc_post = perf_counter()-began

        def aggregate(rows):
            widths = [row["span"] for row in rows if row["span"] is not None]
            joint = sum(row["covers_at_target_width"] and row["estimates_within_tolerance"] for row in rows)
            return dict(joint_target_passes=joint, empirical_joint_95_interval=clopper_pearson(joint, len(rows), .05),
                        median_absolute_error=float(np.median([abs(row["estimate"]-truth) for row in rows])),
                        median_interval_span=float(np.median(widths)) if widths else None,
                        covered=sum(row["covers_truth"] for row in rows),
                        estimates_within_tolerance=sum(row["estimates_within_tolerance"] for row in rows),
                        covered_within_width=sum(row["covers_at_target_width"] for row in rows),
                        empty_confidence_sets=sum(row["span"] is None for row in rows), replicates=len(rows))

        lower_budgets = []
        for small in (8, 16):
            calls = small*calls_per_layer_set
            tallies = shot_blocks[:, :, :small].sum(axis=2).T
            qresults = []
            for tally in tallies:
                score = np.sum(tally[:, None]*np.log(odds)+(small-tally[:, None])*np.log1p(-odds), axis=0)
                estimate = float(np.sin(theta[int(np.argmax(score))])**2)
                qresults.append(interval_result(estimate, confidence_set(tally, small, rounds, 1-confidence),
                                                truth, tolerance))
            classical_counts = mc_shots[:, :calls].sum(axis=1)
            cresults = [interval_result(float(hit/calls), [clopper_pearson(int(hit), calls, 1-confidence)],
                                        truth, tolerance) for hit in classical_counts]
            lower_budgets.append(dict(shots_per_round_per_replicate=small, predicate_calls=calls,
                                      quantum_counts=tallies.tolist(), classical_counts=classical_counts.tolist(),
                                      quantum=aggregate(qresults), classical=aggregate(cresults)))

        extended_classical = {}
        for calls in classical_benchmarks:
            tallies = mc_shots[:, :calls].sum(axis=1)
            scored = [interval_result(float(hit/calls), [clopper_pearson(int(hit), calls, 1-confidence)],
                                      truth, tolerance) for hit in tallies]
            extended_classical[calls] = dict(aggregate(scored), counts=tallies.tolist())

        return dict(case, device=device["name"], memory_budget_mib=budget, optimized=optimized, seed=seed,
                    extra_classical_budgets=extended_classical, comparable_predicate_calls=comparable,
                    search_bits=len(sites), total_wires=oracle.compute.num_qubits, scratch_wires=len(oracle.work)+1,
                    quantum_rounds=rounds, shots_per_round_per_replicate=shots, replicates=replicates,
                    forward_inverse_and_terminal_predicate_calls_per_replicate=None if optimized else comparable,
                    quantum_phase_oracle_calls_per_replicate=shots*sum(rounds),
                    state_preparations_per_replicate=shots*len(rounds),
                    construction_seconds=construction, compilation_seconds=compilation,
                    source_exact_probability=truth, exact_enumeration_calls=len(exact),
                    exact_enumeration_seconds=exact_seconds, nominal_confidence=confidence,
                    target_additive_error=tolerance, quantum_counts=counts.tolist(), quantum_fit=fits,
                    grouped_shot_bits=["".join(map(str, line.ravel().tolist())) for line in shot_blocks],
                    repeated_prefix_budgets=lower_budgets,
                    quantum_aggregate=aggregate(fits), gpu=gpu, circuit_costs=[quantum_metrics(c) for c in compiled],
                    quantum_classical_postprocessing_seconds=q_post, classical_success_counts=mc_counts.tolist(),
                    classical_fit=mc, classical_aggregate=aggregate(mc), classical_sampling_seconds=mc_execution,
                    classical_postprocessing_seconds=mc_post,
                    sampled_peak_device_mib=max(row["used_mib"] for row in samples_device),
                    sampled_peak_utilization=max(row["utilization"] for row in samples_device))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--kickback", action="store_true")
    parser.add_argument("--replicates", type=int, choices=(32, 128, 256), default=32)
    parser.add_argument("--seed", type=int, default=13828)
    args = parser.parse_args()
    data = experiment(args.model, optimized=args.kickback, replicates=args.replicates, seed=args.seed)
    args.output.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({key: data[key] for key in ("source_exact_probability", "quantum_aggregate", "classical_aggregate")}),
          flush=True)


if __name__ == "__main__":
    main()
