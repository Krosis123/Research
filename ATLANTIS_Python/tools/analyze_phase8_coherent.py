"""Audit the matched-proposal rare-shift trial and account for full work."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from atlantis.coverage import Stratum, audit
from atlantis.model import decimal_to_binary
from benchmark_unknown_search import load_fixture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    experiment = json.loads(args.source.read_text(encoding="utf-8"))
    if experiment["fixture"] != "rare-shift10":
        raise ValueError("This analysis uses the rare-shift10 model and fixed-point objective")
    start = perf_counter()
    network, period = load_fixture(experiment["fixture"])
    states = decimal_to_binary(np.arange(1 << network.n), network.n)
    exact = np.flatnonzero(np.all(network.step(states.copy()) == states, axis=1)).tolist()
    exhaustive_seconds = perf_counter()-start
    assert period == 1 and exact == experiment["structural"]["fixed"]

    def draw(rng, count):
        return rng.integers(0, 2, (count, network.n), dtype=np.uint8)

    certificates = {}
    totals = {}
    for policy, result in experiment["policies"].items():
        rows = []
        for trial in result["trials"]:
            cycles = [decimal_to_binary(c, network.n) for c in trial["cycles"]]
            rng = np.random.default_rng(np.random.SeedSequence([8208, trial["seed"]]))
            value = audit(network, cycles, [Stratum("uniform", 1., 256, 1., draw)], rng, horizon=64)
            counts = value["strata"][0]
            rows.append(dict(seed=trial["seed"], coverage_lower=value["coverage_lower"],
                             unknown=counts["unknown"], unresolved=counts["unresolved"]))
        totals[policy] = sum(trial["runtime_s"] for trial in result["trials"])
        certificates[policy] = rows
    record = dict(experiment=experiment, campaign_seconds=totals,
                  gpu_cache_circuits=len(experiment["gpu_circuits"]),
                  exact_classical=dict(checked_states=len(states), fixed_points=exact,
                                       cold_seconds=exhaustive_seconds),
                  independent_audit=certificates,
                  audit_settings=dict(seed_namespace=8208, starts_per_trial=256,
                                      horizon=64, confidence=.95))
    args.output.write_text(json.dumps(record, separators=(",", ":"))+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
