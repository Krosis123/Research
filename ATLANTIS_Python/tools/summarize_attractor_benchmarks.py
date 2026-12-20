"""Validate stratified results and regenerate the study tables and figures."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from benchmark_attractor_solvers import COMPLETE


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def witnesses(record):
    if "cycles_packed_hex" in record:
        return {tuple(cycle) for cycle in record["cycles_packed_hex"]}
    return {tuple(np.packbits(state, bitorder="little").tobytes().hex() for state in cycle)
            for cycle in record.get("cycles", [])}


def summarize_exact(records):
    groups = defaultdict(list)
    features = {}
    for record in records:
        if record["method"] == "structure" and record["status"] == "recorded":
            features[record["case"]] = dict(record["features"], origin=record["origin"],
                                             sha256=record["model_sha256"])
        if record["method"] != "structure":
            groups[record["case"], record["period"]].append(record)
    checks = Counter()
    table = []
    crossovers = []
    for (case, period), trials in sorted(groups.items()):
        fingerprints = {r["model_sha256"] for r in trials if "model_sha256" in r}
        if len(fingerprints) > 1 or len({tuple(sorted(r["fixed_inputs"].items()))
                                         for r in trials if "fixed_inputs" in r}) > 1:
            raise AssertionError(f"Unmatched model or clamps for {case} p={period}")
        complete = [r for r in trials if r["status"] in COMPLETE]
        truth = witnesses(complete[0]) if complete else None
        if truth is not None:
            checks["at_least_one_complete_case_period"] += 1
            checks["independent_witness_sets"] += int(len({r["method"] for r in complete}) >= 2)
            checks["exhaustive_reference_pairs"] += int(any(r["method"] == "vector" for r in complete))
            for r in trials:
                given = witnesses(r)
                if (not given <= truth or r["status"] in COMPLETE and given != truth
                        or "exact_count" in r and r["exact_count"] != len(truth)):
                    raise AssertionError(f"Witness discrepancy for {case} p={period} {r['method']}")
        checks["verified_witness_rows"] += sum(r.get("witness_count", 0) for r in trials)
        complete_medians = {}
        for method in sorted({r["method"] for r in trials}):
            these = [r for r in trials if r["method"] == method]
            # Retain the initial import rejection and use the repaired AEON
            # encoder when a matched repeat is available.
            if any(r.get("aeon_repair_graph") for r in these):
                eligible = [r for r in these if r.get("aeon_repair_graph")]
            else:
                eligible = these
            passed = [r for r in eligible if r["status"] in COMPLETE]
            values = [r["method_wall_s"] for r in passed]
            if values:
                complete_medians[method] = float(np.median(values))
            first = [r["first_verified_s"] for r in passed if r.get("first_verified_s") is not None]
            table.append(dict(case=case, period=period, method=method, variables=features.get(case,{}).get("variables"),
                              fvs=features.get(case,{}).get("fvs"), trials=len(these),
                              complete_trials=len(passed), statuses=dict(Counter(r["status"] for r in these)),
                              exact_witnesses=len(truth) if truth is not None else None,
                              median_s=complete_medians.get(method),
                              q25_s=float(np.quantile(values, .25)) if values else None,
                              q75_s=float(np.quantile(values, .75)) if values else None,
                              median_process_s=float(np.median([r["process_wall_s"] for r in passed])) if passed else None,
                              median_first_verified_s=float(np.median(first)) if first else None,
                              median_peak_process_mib=float(np.median([r["peak_process_rss_mib"] for r in passed])) if passed else None))
        if len(complete_medians) >= 2:
            best = min(complete_medians, key=complete_medians.get)
            ratio = (complete_medians["z3-full"]/complete_medians["z3-fvs"]
                     if {"z3-full", "z3-fvs"} <= complete_medians.keys() else None)
            crossovers.append(dict(case=case, period=period, winner=best, winner_s=complete_medians[best],
                                   z3_full_over_fvs=ratio,
                                   largest_scc=features.get(case, {}).get("largest_scc")))
    return dict(verification=dict(checks),
                statuses=dict(Counter(row["status"] for row in records if row["method"] != "structure")),
                features=features, median_results=table, complete_only_crossovers=crossovers)


def exact_figures(data, directory):
    results = [r for r in data["median_results"] if r["median_s"] is not None and r["variables"]]
    methods = sorted({r["method"] for r in results})
    fig, axes = plt.subplots(2, 2, figsize=(10, 7), layout="constrained")
    for method in methods:
        fixed = [r for r in results if r["period"] == 1 and r["method"] == method]
        axes[0, 0].scatter([r["variables"] for r in fixed], [1e3*r["median_s"] for r in fixed],
                           s=14, alpha=.55, label=method)
        axes[0, 1].scatter([r["variables"] for r in fixed], [r["median_peak_process_mib"] for r in fixed],
                           s=14, alpha=.55)
        periodic = [r for r in results if r["method"] == method
                    and data["features"][r["case"]]["origin"] != "synthetic"]
        periods = sorted({r["period"] for r in periodic})
        quantiles = [np.quantile([1e3*r["median_s"] for r in periodic if r["period"] == p], [.25,.5,.75])
                     for p in periods]
        if quantiles:
            q = np.array(quantiles)
            axes[1, 0].plot(periods, q[:, 1], "o-", label=method)
            axes[1, 0].fill_between(periods, q[:, 0], q[:, 2], alpha=.1)
    long_controls = [r for r in results if r["period"] > 3]
    if long_controls:
        axes[1, 0].scatter([r["period"] for r in long_controls],
                           [1e3*r["median_s"] for r in long_controls],
                           marker="x", color="#505050", s=15, label="Synthetic controls")
        axes[1, 0].legend(fontsize=6, ncol=2)
    ax = axes[1, 1]
    for row in data["complete_only_crossovers"]:
        if row["z3_full_over_fvs"] is not None:
            ax.scatter(row["largest_scc"], row["z3_full_over_fvs"], color="#225e78", alpha=.6, s=14)
    ax.axhline(1, color="#606060", linewidth=1)
    for axis, xlabel, ylabel, xlog in [
        (axes[0,0], "Boolean variables", "Fixed point enumeration (ms)", True),
        (axes[0,1], "Boolean variables", "Peak process RSS (MiB)", True),
        (axes[1,0], "Exact period", "Exact enumeration (ms)", False),
        (ax, "Largest syntactic SCC", "Full SAT / feedback SAT time", True),
    ]:
        axis.set(xlabel=xlabel, ylabel=ylabel, yscale="log")
        if xlog:
            axis.set_xscale("log")
        axis.grid(alpha=.16)
    axes[0,0].legend(fontsize=7, ncol=2)
    axes[1,0].set_xticks(sorted({r["period"] for r in results}))
    fig.savefig(directory/"exact-scaling.pdf")
    plt.close(fig)


def sampling_figures(samples, directory):
    from benchmark_attractor_sampling import binomial_interval

    fig, (left, right) = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
    for label, color in (("uniform", "#466568"), ("permutation", "#978454"), ("amplified", "#68477b")):
        widths = sorted({r["variables"] for r in samples})
        for width in sorted({widths[0], widths[-1]}):
            matched = [r for r in samples if r["variables"] == width]
            trials = [t for record in matched for t in record["discovery_trials"][label]]
            style = "-" if width == widths[0] else ":"
            prefix = np.arange(1, matched[0]["proposals"]+1)
            successes = [sum(t["first"] is not None and t["first"] <= k for t in trials) for k in prefix]
            n = len(trials)
            q = np.array([binomial_interval(k, n) for k in successes])
            left.plot(prefix, np.asarray(successes)/n, style, color=color,
                      label=f"{label} · n={width}", linewidth=1.1)
            left.fill_between(prefix, q[:,0], q[:,1], color=color, alpha=.08)
    summary = []
    for record in samples:
        truth = record["basin_probability"]
        trials = record["estimation_trials"]
        for method, key, color in (("Monte Carlo","monte_carlo_interval","#466568"),
                                   ("Amplified","intervals","#68477b")):
            widths, covered, costs = [], [], []
            for trial in trials:
                intervals = [trial[key]] if method == "Monte Carlo" else trial[key]
                covered.append(any(lo <= truth <= hi for lo, hi in intervals))
                if intervals:
                    widths.append(max(pair[1] for pair in intervals)-min(pair[0] for pair in intervals))
                    cost = trial["mc_s"] if method == "Monte Carlo" else (
                        trial["inversion_s"]+trial["amplified_classical_flag_s"]
                        +record["gpu_cold_shared_setup_s"]/len(trials))
                    costs.append(cost)
            if widths:
                right.scatter(np.median(costs)*1e3, np.median(widths), color=color)
            summary.append(dict(variables=record["variables"], seed=record["seed"], method=method, trials=len(trials),
                                contains_truth=sum(covered), coverage_interval=binomial_interval(sum(covered), len(trials)),
                                absent_interval=len(trials)-len(widths),
                                median_interval_span=float(np.median(widths)) if widths else None,
                                median_amortized_s=float(np.median(costs)) if costs else None))
    left.set(xlabel="Completed proposals", ylabel="Fraction discovering the rare basin", ylim=(0,1.02))
    left.legend(fontsize=8)
    right.set(xlabel="Median time per estimate (ms)", ylabel="Median confidence-set span",
              xscale="log", yscale="log")
    for ax in (left, right):
        ax.grid(alpha=.18)
    fig.savefig(directory/"rare-discovery-estimation.pdf")
    plt.close(fig)
    return summary


def discovery_summary(samples):
    from benchmark_attractor_sampling import binomial_interval

    result = []
    for n in sorted({r["variables"] for r in samples}):
        entries = [r for r in samples if r["variables"] == n]
        for method in ("uniform", "permutation", "amplified"):
            trials = [t for r in entries for t in r["discovery_trials"][method]]
            ntrials = len(trials)
            hits = sum(t["first"] is not None for t in trials)
            row = dict(variables=n, method=method, successes=hits, trials=ntrials,
                       reference_basin_mass=entries[0]["basin_probability"],
                       interval=binomial_interval(hits, ntrials),
                       median_cold_standalone_s=float(np.median([t["cold_standalone_s"] for t in trials])),
                       median_amortized_s=float(np.median([t["cold_amortized_s"] for t in trials])),
                       phase_calls_per_trial=trials[0]["phase_calls"])
            for budget in (.001, .01, .1, 1.0):
                row[f"verified_batch_hit_within_{budget:g}_s"] = sum(
                    t["first"] is not None and t["cold_standalone_s"] <= budget for t in trials)
            result.append(row)
    return result


def summarize_trajectories(paths, out):
    groups = defaultdict(list)
    failures = Counter()
    paired = {}
    for path in paths:
        if not path.stat().st_size:
            failures["worker_exit_without_record"] += 1
            continue
        record = json.loads(path.read_text())
        if record["status"] != "passed":
            failures[record["status"]] += 1
            continue
        context = (record["case"], record["starts"], record["horizon"], record["seed"])
        identity = (record["model_sha256"], record["initial_sha256"],
                    record["trajectory_sha256"], record["verified"])
        if paired.setdefault(context, identity) != identity:
            raise AssertionError(f"Trajectory methods disagree for {context}")
        groups[context[:3] + (record["arm"],)].append(record)
    if not groups:
        return dict(failures=dict(failures))
    rows = []
    for (case, starts, horizon, arm), records in sorted(groups.items()):
        cold = [r["preparation_s"] + r["passes"][0]["seconds"] + r["verification_s"]
                for r in records]
        warm = [r["passes"][1]["seconds"] for r in records]
        certified_gpu = [r for r in records if r.get("gpu_experiments_by_width") and r["circuits"] > 0]
        rows.append(dict(case=case, starts=starts, horizon=horizon, mode=arm, trials=len(records),
                         median_cold_s=float(np.median(cold)), median_warm_s=float(np.median(warm)),
                         cold_q25_s=float(np.quantile(cold, .25)), cold_q75_s=float(np.quantile(cold, .75)),
                         warm_q25_s=float(np.quantile(warm, .25)), warm_q75_s=float(np.quantile(warm, .75)),
                         median_update_rows_per_s=starts*horizon/float(np.median(warm)),
                         cuStateVec_verified_trials=len(certified_gpu),
                         gpu_circuits=sum(r["circuits"] for r in records),
                         maximal_wires=max((r.get("max_submitted_wires", r.get("max_wires", 0)) for r in records)),
                         median_peak_rss_mib=float(np.median([r["peak_process_rss_mib"] for r in records])),
                         max_gpu_used_mib=max((r["gpu_used_peak_mib"] for r in records
                                               if r["gpu_used_peak_mib"] is not None), default=None)))
    fig, axes = plt.subplots(1, 2, figsize=(11, 5.5), layout="constrained")
    for ax, law in zip(axes, ("cold", "warm"), strict=True):
        subset = [r for r in rows if r["case"] == "bbm-006" and r["starts"] == 8]
        if not subset:
            continue
        for tick, record in enumerate(subset):
            median = record[f"median_{law}_s"]*1000
            lower = record[f"{law}_q25_s"]*1000
            upper = record[f"{law}_q75_s"]*1000
            ax.errorbar(median, tick, xerr=[[max(0,median-lower)], [max(0,upper-median)]],
                        fmt="o", color="#2f5b77", capsize=3)
        ax.set_yticks(range(len(subset)), [r["mode"] for r in subset])
        ax.set(xscale="log", xlabel=f"{law.capitalize()} time (ms)",
               title="8 starts, 8 updates · BBM 006")
        ax.grid(alpha=.18)
    fig.savefig(out/"trajectory-runtime.pdf")
    plt.close(fig)
    return dict(cases_with_verified_trajectory_hashes=len(paired), failures=dict(failures), groups=rows)


def reported_coherence(paths):
    observations = []
    for path in paths:
        if path.stat().st_size:
            observations.append(json.loads(path.read_text()))
    return observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    records = [r for p in sorted(args.raw.glob("exact-*.jsonl")) for r in rows(p)]
    data = summarize_exact(records)
    data["raw_exact_records"] = len(records)
    data["trajectories"] = summarize_trajectories(sorted(args.raw.glob("trajectory-*.json")), args.output)
    data["coherent_runs"] = reported_coherence(sorted(args.raw.glob("coherent-*.json")))
    data["coherent_first_witness"] = reported_coherence(sorted(args.raw.glob("oracle-*.json")))
    exact_figures(data, args.output)
    samples = [json.loads(p.read_text()) for p in sorted(args.raw.glob("sampling-*.json"))
               if p.stat().st_size]
    if samples:
        data["estimation"] = sampling_figures(samples, args.output)
        data["rare_discovery"] = discovery_summary(samples)
    with (args.output/"exact-summary.csv").open("w", encoding="utf-8", newline="") as out:
        values = data["median_results"]
        writer = csv.DictWriter(out, fieldnames=list(values[0]))
        writer.writeheader()
        writer.writerows(dict(row, statuses=json.dumps(row["statuses"])) for row in values)
    for title, records in (
        ("trajectory-summary", data["trajectories"].get("groups", [])),
        ("discovery-summary", data.get("rare_discovery", [])),
        ("estimation-summary", data.get("estimation", [])),
    ):
        if records:
            with (args.output/f"{title}.csv").open("w", encoding="utf-8", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=list(records[0]))
                writer.writeheader()
                for record in records:
                    writer.writerow({k: json.dumps(v) if isinstance(v, (dict, list, tuple)) else v
                                     for k, v in record.items()})
    (args.output/"summary.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(data["verification"]))


if __name__ == "__main__":
    main()
