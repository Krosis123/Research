"""Load and run a portable, fingerprinted ATLANTIS replication cohort."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import numpy as np

from .analysis import Attractor
from .basin_trajectories import attractor_id
from .bnet import load_bnet
from .fates import load_fate_logic
from .quantum.bnet_engine import plan_bnet, run_bnet


def read_case(path):
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") not in ("atlantis-original-cohort-v1", "atlantis-source-cohort-v1"):
        raise ValueError("Select an ATLANTIS cohort manifest")
    return data


def checked_file(path, data, key):
    entry = data[key]
    base = Path(path).resolve().parent
    item = (base / entry["path"]).resolve()
    if not item.is_relative_to(base):
        raise ValueError(f"{key} must reside inside the case bundle")
    if sha256(item.read_bytes()).hexdigest() != entry["sha256"]:
        raise ValueError(f"Archived {key} fingerprint does not match")
    return item


def load_archive(path, *, include_reference=True):
    data = read_case(path)
    inputs = data["fixed_inputs"]
    network = load_bnet(checked_file(path,data,"model"), inputs=inputs,
                        threshold_groups=data.get("threshold_groups", ()))
    names = data["node_names"]
    if len(names) != network.n or network.names != [f"v{i}" for i in range(len(names))]:
        raise ValueError("Archived BNET does not match the original ordered coordinates")
    with np.load(checked_file(path,data,"states"), allow_pickle=False) as archive:
        packed = archive["states"]
    if packed.dtype != np.uint8 or packed.shape != (data["starts"], (network.n+7)//8):
        raise ValueError("Archived cohort dimensions do not match the manifest")
    states = np.unpackbits(packed, axis=1, count=network.n)
    states = states.copy()
    for name, bit in inputs.items():
        states[:, network.names.index(name)] = bit
    if sha256(states.tobytes()).hexdigest() != data["initial_sha256"]:
        raise ValueError("Fixed-input cohort fingerprint does not match the reference")
    positions = {name.casefold(): index for index, name in enumerate(names)}
    original_names = SimpleNamespace(index=lambda name: positions[name.strip().casefold()])
    original = data["schema"] == "atlantis-original-cohort-v1"
    fate = load_fate_logic(checked_file(path,data,"fates"), original_names) if original else None
    reference = (json.loads(checked_file(path,data,"reference").read_text(encoding="utf-8"))
                 if original and include_reference else None)
    return data, network, states, fate, reference


def run_archive(path, settings, *, planning=False, prefix=0):
    started = perf_counter()
    data, network, states, fate, reference = load_archive(path)
    load_seconds = perf_counter()-started
    if prefix:
        if not 0 < prefix <= len(states):
            raise ValueError("Archived pilot prefix exceeds the cohort")
        states = states[:prefix]
    settings = replace(settings, mode="native" if settings.mode=="native" else "direct",
                       starts=len(states), horizon=data["horizon"],
                       audit_samples=0, allow_classical_rules=False)
    context = dict(case=data["case"], condition=data["condition"], condition_index=data["condition_index"],
                   replicate=data["replicate"], original_cohort_starts=data["starts"],
                   initial_sha256=sha256(states.tobytes()).hexdigest(), pilot_prefix=prefix,
                   biological_state_order=data["node_names"], model_sha256=data["model"]["sha256"])
    if planning:
        return {**plan_bnet(network, settings, archived=True), **context}
    result = run_bnet(network, settings, initial_states=states, verify_transitions=True, archived=True)

    def cycle_key(states, observed):
        cycle = tuple("".join(map(str, state)) if observed else state for state in states)
        at = cycle.index(min(cycle))
        return cycle[at:]+cycle[:at]

    expected = {cycle_key(row["states"], False): row for row in reference["attractors"]} if reference else {}
    fate_seconds = 0.
    for row in result["attractors"]:
        row["attractor_id"] = attractor_id(row["states"])
        before = perf_counter()
        row["fate"] = (fate.associate(Attractor(np.asarray(row["states"]), 0).stratified)
                       if fate else "") or "unclassified"
        fate_seconds += perf_counter()-before
        original = expected.get(cycle_key(row["states"], True))
        row["reference_full_cohort_basin_count"] = original["count"] if original else None
    result.update(context)
    comparison_started = perf_counter()
    if reference and not prefix:
        observed = {cycle_key(row["states"], True): (row["sampled_starts"], row["fate"], row["period"])
                    for row in result["attractors"]}
        expected = {key: (row["count"], row["fate"], row["period"]) for key, row in expected.items()}
        result["reference_fate_counts"] = reference["fate_counts"]
        result["reference_unresolved"] = reference["unresolved"]
        result["reference_attractors"] = len(expected)
        consistent = all(key in expected and value[0] <= expected[key][0] and value[1:] == expected[key][1:]
                         for key, value in observed.items())
        if result["status"] == "complete":
            consistent &= (observed == expected and result["unresolved_trajectories"] == reference["unresolved"])
        result["reference_agreement"] = consistent if result["status"] == "complete" else None
        result["reference_partial_agreement"] = consistent if observed else None
        if not consistent:
            raise RuntimeError("Quantum cycle or basin evidence disagrees with the original-rule reference")
    result.update(archive_load_seconds=load_seconds, archive_fate_seconds=fate_seconds,
                  archive_agreement_seconds=perf_counter()-comparison_started,
                  archive_end_to_end_seconds=perf_counter()-started)
    try:
        import resource
    except ImportError:
        pass  # The Windows desktop normally runs archive discovery in WSL.
    else:
        import sys
        divisor = 1024**2 if sys.platform == "darwin" else 1024
        result["peak_process_rss_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/divisor
    return result
