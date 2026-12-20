"""Independently verify the new trajectories and derive comparable throughput figures."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from atlantis.basin_trajectories import canonical
from tools.resume_direct_gpu import packed, unpacked
from tools.run_biological_validation_panel import SEEDS
from tools.verify_ra_sbml_trajectory import verify


def read(path):
    return json.loads(path.read_bytes())


def trajectory(path, source):
    row = read(path)
    identity = row["identity"]
    checks = verify(source, row)
    if checks["mismatches"]:
        raise ValueError(f"SBML trajectory mismatch in {path.name}")
    first = checks["transient"]
    witness = None
    if first is not None:
        orbit = canonical(unpacked(row["history"][first:-1], len(identity["state_order"])))
        witness = dict(transient=first, period=len(orbit), ordered_packed_states=list(orbit),
                       sha256=sha256("\n".join(orbit).encode("ascii")).hexdigest())
    if witness != row["attractor"]:
        raise ValueError(f"Canonical witness mismatch in {path.name}")
    rng = np.random.default_rng(np.random.SeedSequence(identity["seed"]).spawn(2)[0])
    initial = rng.integers(0, 2, size=(1, len(identity["state_order"])), dtype=np.uint8)
    named = dict(zip(identity["state_order"], range(initial.shape[1]), strict=True))
    for name, bit in identity["fixed_inputs"].items():
        initial[0, named[name]] = bit
    if identity["distribution"] != "uniform" or packed(initial[0]) != row["history"][0]:
        raise ValueError(f"Independent start draw mismatch in {path.name}")
    chunks = row["chunks"]
    relabeled = identity["source_sha256"] != identity["executable_sha256"]
    dynamic_names = {f"qnode_{i:04}" if relabeled else name for i, name in enumerate(identity["state_order"])
                     if name not in identity["fixed_inputs"]}
    totals = {field: sum(c.get(field, 0) for c in chunks) for field in
              ("wall_seconds", "gpu_seconds", "compilation_seconds", "circuits", "gpu_jobs",
               "host_probability_bytes", "direct_prepare_seconds", "direct_decode_seconds", "verification_seconds")}
    begin = 0
    for part in chunks:
        settings = part["settings"]
        if (part["start_update"] != begin or part["end_update"]-begin != part["verified_updates"]
                or settings["mode"] != "direct" or settings["allow_classical_rules"]
                or settings["memory_mib"] != 4096 or part["metadata"]["device"] != "GPU"
                or part["metadata"]["cuStateVec_enable"] is not True or part["wall_seconds"] >= 300
                or set(part["gpu_rules"]) != dynamic_names):
            raise RuntimeError(f"Unverified direct chunk in {path.name}")
        begin = part["end_update"]
    if begin != checks["checked_updates"]:
        raise ValueError(f"Intervals do not cover the entire trajectory in {path.name}")
    shape = {key: chunks[-1][key] for key in ("max_wires", "compiled_gates", "compiled_max_depth", "compiled_gate_types")}
    return dict(seed=identity["seed"], model_sha256=identity["source_sha256"],
                conditions_sha256=sha256(json.dumps(identity["fixed_inputs"], sort_keys=True).encode()).hexdigest(),
                trail_sha256=sha256(path.read_bytes()).hexdigest(), initial_sha256=sha256(initial.tobytes()).hexdigest(),
                packed_widths=sorted({part.get("pack_width", 0) for part in chunks}),
                checked_sbml_updates=begin, outputs=checks["checked_dynamic_outputs"],
                transient=first, period=checks["period"], attractor=witness["sha256"] if witness else None,
                peak_gpu_mib=max(part["sampled_peak_gpu_mib"] for part in chunks),
                peak_gpu_utilization=max(part["sampled_peak_utilization"] for part in chunks),
                max_submitted_wires=max(part.get("max_submitted_wires", part["max_wires"]) for part in chunks),
                payload_instrumented_updates=sum(part["verified_updates"] for part in chunks if "host_probability_bytes" in part),
                **shape, **totals)


def historical_cases(repo, baseline):
    paths = repo/"docs"/"local-gpu-scaling"/"results"
    comparisons = []
    for name, path in [(f"Synthetic {n}", paths/f"synthetic-{n}.json") for n in (500, 600, 1000)] + [
        ("Skin2D", paths/"epidermis-2d.json"),
        ("RA fibroblast", repo/"docs"/"biological-gpu-scaling"/"results"/"bbm242-direct.json")
    ]:
        row = read(path)
        comparisons.append(dict(case=name, bits=row["boolean_variables"], rules=row["gpu_rule_count"],
                                seconds=row["total_seconds"], updates=row["updates"], circuits=row["circuits"],
                                gpu_seconds=row["gpu_seconds"], depth=row["compiled_max_depth"], wires=row["max_wires"],
                                gates=row["compiled_gates"], peak_gpu_mib=row["sampled_gpu_peak_mib"]))
    comparisons.append(dict(case="RA original", bits=1076, rules=853, seconds=baseline["wall_seconds"],
                            updates=baseline["checked_sbml_updates"], circuits=baseline["circuits"],
                            gpu_seconds=baseline["gpu_seconds"], depth=baseline["compiled_max_depth"],
                            wires=baseline["max_wires"], gates=baseline["compiled_gates"],
                            peak_gpu_mib=baseline["peak_gpu_mib"]))
    return comparisons


def save_figure(fig, output):
    fig.savefig(output, metadata={"Date": None})
    if output.suffix == ".svg":
        lines = output.read_text(encoding="utf-8").splitlines()
        output.write_text("\n".join(line.rstrip() for line in lines)+"\n", encoding="utf-8")


def figure(data, output):
    import matplotlib.pyplot as plt

    names = [row["case"] for row in data]
    with plt.rc_context({"svg.hashsalt": "biological-validation", "font.size": 9}):
        fig, axes = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
        colors = ["#247285" if row["case"].startswith("Synthetic") else "#ae5e28" for row in data]
        metrics = [("circuits_per_update", "GPU circuits executed per network update"),
                   ("outputs_per_second", "Verified regulatory outputs per second")]
        for ax, (metric, label) in zip(axes, metrics, strict=True):
            values = [row[metric] for row in data]
            ax.barh(names, values, color=colors)
            ax.invert_yaxis()
            ax.margins(x=.18)
            ax.set_xlabel(label)
            ax.grid(axis="x", alpha=.25)
            for pos, value in enumerate(values):
                ax.annotate(f"{value:,.0f}", (value, pos), xytext=(4, 0), textcoords="offset points", va="center")
        fig.suptitle("Strict direct GPU simulation on the RTX 4060 Laptop GPU")
        save_figure(fig, output)


def packing_figure(profiles, output):
    import matplotlib.pyplot as plt

    labels = [f"{w} wires" if w else "Unpacked" for row in profiles for w in row["packed_widths"]]
    with plt.rc_context({"svg.hashsalt": "biological-packing", "font.size": 9}):
        fig, axes = plt.subplots(1, 2, figsize=(8.5, 3.6), layout="constrained")
        for ax, metric, unit, text_format in ((axes[0], "circuits", "Actual GPU circuits", ",.0f"),
                                             (axes[1], "wall_seconds", "Elapsed seconds", ".2f")):
            bars = ax.bar(labels, [row[metric] for row in profiles], color=["#4e5f68", "#368899", "#226c83"])
            ax.bar_label(bars, labels=[format(row[metric], text_format) for row in profiles], padding=3)
            ax.margins(y=.18)
            ax.set_ylabel(unit)
            ax.grid(axis="y", alpha=.22)
        fig.suptitle("Product packing on the same eight verified RA updates")
        save_figure(fig, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sbml", type=Path)
    parser.add_argument("records", type=Path)
    parser.add_argument("summary", type=Path)
    parser.add_argument("figure", type=Path)
    parser.add_argument("--packing-figure", type=Path)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    baseline = trajectory(repo/"docs"/"biological-gpu-scaling"/"results"/"ra1076-trajectory.json", args.sbml)
    starts, profiles = [], []
    for seed in SEEDS:
        checkpoint = args.records/f"ra-{seed}.json"
        if not checkpoint.exists():
            break
        starts.append(trajectory(checkpoint, args.sbml))
    profile_histories = []
    for width in (0, 8, 12):
        profile = args.records/f"profile-pack-{width}.json"
        if profile.exists():
            profiles.append(trajectory(profile, args.sbml))
            profile_histories.append(read(profile)["history"])
    if any(history != profile_histories[0] for history in profile_histories[1:]):
        raise ValueError("Packed timing profiles do not follow the same exact trajectory")
    if len({row["conditions_sha256"] for row in [baseline, *starts, *profiles]}) != 1:
        raise ValueError("External input configuration varied across specimens")
    if len({row["initial_sha256"] for row in starts}) != len(starts):
        raise ValueError("Duplicate starting rows")
    for start in starts:
        if start["model_sha256"] != baseline["model_sha256"]:
            raise ValueError("Model fingerprint mismatch")
    frequencies = {}
    for size in sorted({4, 8, 16, len(starts)} - {0}):
        if size <= len(starts):
            frequencies[size] = dict(Counter(row["attractor"] or "unresolved" for row in starts[:size]))
    comparisons = historical_cases(repo, baseline)
    if starts:
        comparisons.append(dict(case="RA validation panel", bits=1076, rules=853,
                                seconds=sum(row["wall_seconds"] for row in starts),
                                updates=sum(row["checked_sbml_updates"] for row in starts),
                                circuits=sum(row["circuits"] for row in starts),
                                gpu_seconds=sum(row["gpu_seconds"] for row in starts),
                                depth=max(row["compiled_max_depth"] for row in starts),
                                wires=max(row["max_submitted_wires"] for row in starts),
                                gates=max(row["compiled_gates"] for row in starts),
                                peak_gpu_mib=max(row["peak_gpu_mib"] for row in starts)))
    for row in comparisons:
        row["circuits_per_update"] = row["circuits"]/row["updates"]
        row["updates_per_second"] = row["updates"]/row["seconds"]
        row["outputs_per_second"] = row["rules"]*row["updates_per_second"]
    args.summary.write_text(json.dumps(dict(baseline=baseline, starts=starts, profiles=profiles,
                                            sampled_counts=frequencies, comparison=comparisons), indent=2)+"\n",
                            encoding="utf-8")
    figure(comparisons, args.figure)
    if args.packing_figure:
        packing_figure(profiles, args.packing_figure)


if __name__ == "__main__":
    main()
