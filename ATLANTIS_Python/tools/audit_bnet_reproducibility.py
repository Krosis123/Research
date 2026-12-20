"""Reproduce the 760-variable BNET discrepancy from original saved artifacts."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import re
import sys

import numpy as np

from atlantis.basin_trajectories import batch_cycle_details, canonical
from atlantis.bnet import load_bnet
from atlantis.coverage import upper_binomial, verify_proposals
from atlantis.quantum.bnet_engine import BnetSettings, _encoding, _local_plan, _unpack, run_bnet


def threshold_groups(names):
    groups = defaultdict(dict)
    for name in names:
        match = re.fullmatch(r"(.+)_b([1-9][0-9]*)", name)
        if match:
            groups[match[1]][int(match[2])] = name
    return [[bits[i] for i in sorted(bits)] for bits in groups.values() if len(bits)>1]


def historical_module(directory):
    sys.path.insert(0, str(directory))
    spec = spec_from_file_location("historical_gpu_trial", directory/"gpu_trial.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cohort(network, batches, point_keys):
    counts = Counter()
    identities = Counter()
    transients = []
    for starts in batches:
        cycles, _, entries = batch_cycle_details(network, starts, 256)
        counts.update("unresolved" if cycle is None else point_keys.get(cycle, "other") for cycle in cycles)
        identities.update(cycle for cycle in cycles if cycle is not None)
        transients.extend(entry for entry in entries if entry is not None)
    return dict(counts=counts, max_transient=max(transients, default=None)), identities


def audit_model(model, config, directory, gpu):
    old_result = json.loads((directory/"model760-native.json").read_text(encoding="utf-8"))
    previous = historical_module(directory)
    old, _ = previous.load(model)
    network = load_bnet(model, inputs=config["inputs"])
    assert network.metadata["source"]["sha256"] == old_result["model_hash"]
    assert network.clamped == old.clamped == old_result["held_inputs"]
    groups = threshold_groups(old.names)
    constrained = load_bnet(model, inputs=network.clamped, threshold_groups=groups)
    validate, _ = _encoding(constrained)
    old_fallback = {old.names[i]: reason for i, reason in previous.compile_rules(old)[1].items()}
    _, _, fallback, stats = _local_plan(network)
    current_fallback = {network.names[i]: reason for i, reason in fallback.items()}
    assert old_fallback == old_result["cpu_rules"]
    names = old_result["state_order"]
    from_saved = [names.index(name) for name in network.names]
    from_historical = [old.names.index(name) for name in network.names]
    outcomes = [old_result["outcome"], *old_result["extra_outcomes"]]
    assert all(outcome["period"] == 1 for outcome in outcomes)
    points = sorted({outcome["states"][0] for outcome in outcomes})
    point_keys = {}
    point_info = {}
    for bits in points:
        tag = "zero" if "1" not in bits else "nonzero"
        original = np.array([[int(bits[names.index(name)]) for name in old.names]], dtype=np.uint8)
        aligned = validate(np.array([[int(bits[i]) for i in from_saved]], dtype=np.uint8))
        np.testing.assert_array_equal(old.step(original.copy()), original)
        np.testing.assert_array_equal(network.step(aligned.copy()), aligned)
        point_keys[canonical(aligned)] = tag
        point_info[tag] = dict(active=int(aligned.sum()), bits="".join(map(str, aligned[0])),
                               historical_starts=sum(x["states"][0]==bits for x in outcomes))

    historical_starts = [np.zeros((1, old.n), dtype=np.uint8)]
    rng = np.random.default_rng(42)
    held = {old.index(name): value for name, value in old.clamped.items()}
    for _ in old_result["extra_outcomes"]:
        initial = rng.integers(0, 2, size=(1, old.n), dtype=np.uint8)
        for group in previous.ordinal_groups(old):
            limit = next((i for i, j in enumerate(group) if held.get(j) == 0), len(group))
            initial[0, group] = np.arange(len(group)) < rng.integers(limit + 1)
        for j, bit in held.items():
            initial[:, j] = bit
        historical_starts.append(initial)
    starts = validate(np.concatenate(historical_starts)[:, from_historical])
    old_replay, _ = cohort(constrained, [starts], point_keys)
    assert old_replay["counts"] == {key: detail["historical_starts"] for key, detail in point_info.items()}

    scenarios = {}
    indices = [[network.index(name) for name in group] for group in groups]
    for law, n in (("boolean", network), ("threshold", constrained)):
        for seed in (40, 42):
            discovery_seed, audit_seed = np.random.SeedSequence(seed).spawn(2)
            _, draw = _encoding(n)
            first = draw(np.random.default_rng(discovery_seed), 100)
            audit_rng = np.random.default_rng(audit_seed)
            later = [draw(audit_rng, min(128, 3000-i)) for i in range(0, 3000, 128)]
            if law == "threshold":
                from types import SimpleNamespace
                tracing = SimpleNamespace(step=lambda rows: validate(n.step(rows)), clamped=n.clamped, names=n.names)
            else:
                tracing = n
            a, discovered = cohort(tracing, [first], point_keys)
            b, audited = cohort(tracing, later, point_keys)
            all_cycles = discovered.keys() | audited.keys()
            if verify_proposals(n, [_unpack(cycle, n.n) for cycle in all_cycles])[1]:
                raise AssertionError("A cohort cycle fails original equation replay")
            new = sum(count for cycle, count in audited.items() if cycle not in discovered)
            failures = new + b["counts"].get("unresolved", 0)
            invalid = np.zeros(len(first), dtype=bool)
            for group in indices:
                invalid |= np.any(first[:, group[1:]] > first[:, group[:-1]], axis=1)
            scenarios[f"{law}_{seed}"] = dict(discovery=a, audit=b,
                spawn_keys=[discovery_seed.spawn_key, audit_seed.spawn_key],
                invalid_discovery_starts=int(invalid.sum()),
                audit_unknown=new, coverage_lower=1-upper_binomial(failures, 3000, .05),
                cycles=[dict(id=sha256(" ".join(cycle).encode()).hexdigest(), period=len(cycle),
                             kind=point_keys.get(cycle, "other"), discovery=discovered[cycle], audit=audited[cycle])
                        for cycle in sorted(all_cycles)])
    report = dict(model_sha256=old_result["model_hash"], settings=config, variables=network.n,
                  state_order=network.names, threshold_groups=len(groups), previous_fallback=old_fallback,
                  current_fallback=current_fallback, current_planning=stats, points=point_info,
                  historical_replay=old_replay, cohorts=scenarios,
                  zero_miss_lower=1-upper_binomial(0, 3000, .05))
    if gpu:
        result = run_bnet(network, BnetSettings(mode="tables", starts=100, audit_samples=3000,
                                               seed=40, allow_classical_rules=True))
        report["gpu_desktop_reproduction"] = {k: result[k] for k in (
            "backend", "circuits", "total_seconds", "coverage", "cpu_rules", "unresolved_trajectories",
            "gpu_device", "sampled_gpu_peak_mib", "attractors")}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("historical_artifacts", type=Path)
    parser.add_argument("--gpu", action="store_true")
    parser.add_argument("--reuse-gpu-record", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit_model(args.model, json.loads(args.config.read_text(encoding="utf-8-sig")),
                         args.historical_artifacts, args.gpu)
    if args.reuse_gpu_record:
        old = json.loads(args.reuse_gpu_record.read_text(encoding="utf-8"))
        if old["model_sha256"] != result["model_sha256"] or old["settings"] != result["settings"]:
            raise ValueError("Saved GPU record disagrees on fingerprint or settings")
        if not args.gpu:
            result["gpu_desktop_reproduction"] = old["gpu_desktop_reproduction"]
    args.output.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
