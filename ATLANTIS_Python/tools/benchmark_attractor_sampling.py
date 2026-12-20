"""Matched rare-basin and estimation controls using executed GPU Grover circuits."""
import argparse
from collections import Counter
import json
from math import asin, sin, sqrt
from pathlib import Path
import resource
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

import numpy as np
from scipy.stats import beta

from attractor_benchmark_panel import source
from benchmark_bnet_competitive import Monitor
from benchmark_general_period import dense_backend, probabilities
from benchmark_rare_basin_search import grover, prepared
from atlantis.basin_trajectories import batch_cycle_details
from atlantis.quantum.ross.terminal_oracle import symbolic_terminal

DEPTHS = (0, 1, 2, 4, 8)
PROPOSALS = 24
SHOTS = 24
TRIALS = 48


def binomial_interval(count, n, alpha=.05):
    lower = beta.ppf(alpha/2, count, n-count+1) if count else 0.
    upper = beta.ppf(1-alpha/2, count+1, n-count) if count < n else 1.
    return [float(lower), float(upper)]


def run(n, seed):
    from benchmark_phenotype_amplitude import confidence_set

    with TemporaryDirectory() as tmp:
        model, digest = source((f"rare-{n}-17", "synthetic", ("rare", n, 17)), None, Path(tmp))
    n, starts, frozen, known, bootstrap_s = prepared(model)
    total = 1 << n
    began = perf_counter()
    cpu = process_time()
    oracle, compile_profile = symbolic_terminal(model, n, frozen)
    construction = perf_counter()-began
    backend = dense_backend()
    distributions = {}
    circuits = []
    with Monitor(True) as device:
        for depth in DEPTHS:
            tick = perf_counter()
            circuit = grover(oracle, n, depth)
            distribution, profile = probabilities(backend, circuit, n)
            distributions[depth] = distribution/distribution.sum()
            circuits.append(dict(profile, depth=depth, wires=circuit.num_qubits,
                                 wall_s=perf_counter()-tick))
        gpu = device.report()
    gpu_setup = perf_counter()-began + bootstrap_s
    shots_by_trial = []
    discovery = {key: [] for key in ("uniform", "permutation", "amplified")}
    classical_updates = SHOTS*sum(2*r+1 for r in DEPTHS)
    for trial in range(TRIALS):
        draw, mc, amp = [np.random.default_rng(key) for key in
                         np.random.SeedSequence([seed, trial]).spawn(3)]
        for name in discovery:
            tick = perf_counter()
            if name == "uniform":
                labels = draw.integers(total, size=PROPOSALS)
            elif name == "permutation":
                labels = np.random.default_rng([seed, trial, 0]).choice(total, PROPOSALS, replace=False)
            else:
                labels = [amp.choice(total, p=distributions[DEPTHS[k % len(DEPTHS)]])
                          for k in range(PROPOSALS)]
            cycles, updates, transients = batch_cycle_details(model, starts(labels), n+2)
            prefix = [i for i, hit in enumerate(cycles) if hit is not None and hit != known]
            first = prefix[0]+1 if prefix else None
            elapsed = perf_counter()-tick
            quantum = name == "amplified"
            discovery[name].append(dict(trial=trial, cycles=[hit for hit in cycles],
                                        draws=PROPOSALS, warm_s=elapsed,
                                        cold_amortized_s=elapsed+(gpu_setup/TRIALS if quantum else 0),
                                        cold_standalone_s=elapsed+(gpu_setup if quantum else bootstrap_s),
                                        phase_calls=sum(DEPTHS[i % len(DEPTHS)] for i in range(PROPOSALS))
                                        if quantum else 0, candidate_trajectories=PROPOSALS,
                                        trajectory_updates=updates, transients=transients, first=first))
        tick = perf_counter()
        mc_labels = mc.integers(total, size=classical_updates)
        states = starts(mc_labels)
        for _ in range(n):
            states = model.step(states)
        mc_hits = int(np.any(states != frozen[0][0], axis=1).sum())
        mc_s = perf_counter()-tick
        tick = perf_counter()
        depth_hits = []
        for depth in DEPTHS:
            labels = amp.choice(total, SHOTS, p=distributions[depth])
            states = starts(labels)
            for _ in range(n):
                states = model.step(states)
            depth_hits.append(int(np.any(states != frozen[0][0], axis=1).sum()))
        # These are original-rule flag checks on measured labels, charged in the
        # observed GPU-assisted runtime. The corresponding quantum flag count
        # below is a conceptual circuit-cost comparator.
        warm = perf_counter()-tick
        started = perf_counter()
        intervals = confidence_set(depth_hits, SHOTS, DEPTHS, .05)
        fit_s = perf_counter()-started
        shots_by_trial.append(dict(trial=trial, depth_counts=depth_hits, mc_hits=mc_hits,
                                   mc_s=mc_s, amplified_classical_flag_s=warm, intervals=intervals,
                                   inversion_s=fit_s,
                                   classical_per_shot_flags=len(DEPTHS)*SHOTS,
                                   monte_carlo_interval=binomial_interval(mc_hits, classical_updates)))
    # Score only after discovery and estimation have executed.
    rows = starts(np.arange(total))
    original, _, transient = batch_cycle_details(model, rows, n+2)
    basin_counts = Counter(original)
    if None in basin_counts or len(basin_counts) != 2:
        raise AssertionError("The exact basin baseline did not resolve the control")
    outside = np.array([hit != known for hit in original])
    ground_truth = float(outside.mean())
    for _ in range(n):
        rows = model.step(rows)
    if not np.array_equal(outside, np.any(rows != frozen[0][0], axis=1)):
        raise AssertionError("Finite horizon differs from basin membership")
    parity = {}
    for depth, values in distributions.items():
        mass = sin((2*depth+1)*asin(sqrt(ground_truth)))**2
        want = np.where(outside, mass/outside.sum(), (1-mass)/(~outside).sum())
        parity[depth] = float(np.max(np.abs(values-want)))
    if max(parity.values()) > 1e-9:
        raise AssertionError("Executed Born distributions disagree with the baseline")
    comparison = {}
    for name, rows in discovery.items():
        hits = sum(row["first"] is not None for row in rows)
        comparison[name] = dict(hits=hits, trials=TRIALS, interval=binomial_interval(hits, TRIALS))
    return dict(variables=n, seed=seed, model_sha256=digest, fixed_inputs={},
                basin_probability=ground_truth, exact_basin_counts=list(basin_counts.items()),
                exact_max_transient=max(transient), oracle=compile_profile,
                oracle_construction_s=construction, gpu_cold_shared_setup_s=gpu_setup,
                cpu_s=process_time()-cpu, peak_process_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                gpu=gpu, circuits=circuits, max_probability_error_by_depth=parity,
                discovery=comparison, discovery_trials=discovery, proposals=PROPOSALS,
                shots_per_depth=SHOTS, depths=DEPTHS, estimation_trials=shots_by_trial,
                conceptual_probability_calls=classical_updates, terminal_evolution_ticks=n)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("width", type=int, choices=(6, 8, 10, 12))
    parser.add_argument("seed", type=int)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(run(args.width, args.seed), out, separators=(",", ":"))
        out.write("\n")


if __name__ == "__main__":
    main()
