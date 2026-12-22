"""Load and run a portable, fingerprinted ATLANTIS replication cohort."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from .analysis import Attractor
from .bnet import load_bnet
from .fates import load_fate_logic
from .quantum.bnet_engine import plan_bnet, run_bnet


def read_case(path):
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "atlantis-original-cohort-v1":
        raise ValueError("Select an original ATLANTIS cohort manifest")
    return data


def load_archive(path):
    path = Path(path)
    data = read_case(path)

    def checked(key):
        entry = data[key]
        base = path.resolve().parent
        item = (base / entry["path"]).resolve()
        if not item.is_relative_to(base):
            raise ValueError(f"{key} must reside inside the case bundle")
        if sha256(item.read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError(f"Archived {key} fingerprint does not match")
        return item

    inputs = data["fixed_inputs"]
    network = load_bnet(checked("model"), inputs=inputs)
    names = data["node_names"]
    if len(names) != network.n or network.names != [f"v{i}" for i in range(len(names))]:
        raise ValueError("Archived BNET does not match the original ordered coordinates")
    with np.load(checked("states"), allow_pickle=False) as archive:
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
    fate = load_fate_logic(checked("fates"), original_names)
    reference = json.loads(checked("reference").read_text(encoding="utf-8"))
    return data, network, states, fate, reference


def run_archive(path, settings, *, planning=False, prefix=0):
    data, network, states, fate, reference = load_archive(path)
    if prefix:
        if not 0 < prefix <= len(states):
            raise ValueError("Archived pilot prefix exceeds the cohort")
        states = states[:prefix]
    settings = replace(settings, mode="direct", starts=len(states), horizon=data["horizon"],
                       audit_samples=0, allow_classical_rules=False)
    context = dict(case=data["case"], condition=data["condition"], condition_index=data["condition_index"],
                   replicate=data["replicate"], original_cohort_starts=data["starts"],
                   initial_sha256=sha256(states.tobytes()).hexdigest(), pilot_prefix=prefix,
                   biological_state_order=data["node_names"])
    if planning:
        return {**plan_bnet(network, settings, archived=True), **context}
    result = run_bnet(network, settings, initial_states=states, verify_transitions=True, archived=True)
    for row in result["attractors"]:
        row["fate"] = fate.associate(Attractor(np.asarray(row["states"]), 0).stratified) or "unclassified"
    result.update(context)
    if not prefix:
        def signature(rows, observed):
            found = {}
            for row in rows:
                cycle = (tuple("".join(map(str, state)) for state in row["states"])
                         if observed else tuple(row["states"]))
                at = cycle.index(min(cycle))
                found[cycle[at:]+cycle[:at]] = (
                    row["sampled_starts" if observed else "count"], row["fate"], row["period"])
            return found

        observed = signature(result["attractors"], True)
        expected = signature(reference["attractors"], False)
        result["reference_fate_counts"] = reference["fate_counts"]
        result["reference_unresolved"] = reference["unresolved"]
        result["reference_attractors"] = len(expected)
        result["reference_agreement"] = (
            all(key in expected and value[0] <= expected[key][0] and value[1:] == expected[key][1:]
                for key, value in observed.items()))
        if result["status"] == "complete":
            result["reference_agreement"] &= (observed == expected and
                                              result["unresolved_trajectories"] == reference["unresolved"])
        if not result["reference_agreement"]:
            raise RuntimeError("Quantum cycle or basin evidence disagrees with the original-rule reference")
    return result
