"""Audit retained evidence and independently test bounded periodic reconstruction."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
import math
from pathlib import Path
import random

PANEL = "PHASE9C_PANEL.jsonl"


def documents(path):
    for source in sorted(path.glob("*.json*")):
        if source.name == "PHASE9D_EVIDENCE.json":
            continue
        payload = source.read_bytes().replace(b"\r\n", b"\n")
        if source.suffix == ".jsonl":
            rows = [json.loads(line) for line in payload.splitlines() if line.strip()]
        elif source.suffix == ".json":
            rows = [json.loads(payload)]
        else:
            continue
        yield source.name, rows, sha256(payload).hexdigest()


def audit_panel(rows, raw_directory):
    results = {}
    masks = []
    devices = 0
    native_matches = 0
    raw_checks = 0
    for row in rows:
        artifact = row["artifact"]
        if "trials" not in row:
            continue
        trials = row["trials"]
        assert sum(count for _, count in row["audit_basins"]) == row["audit_draws"], artifact
        assert sum(count for _, count in row["basins"]) == 1 << row["search_wires"], artifact
        for arm, records in trials.items():
            work = row["results"][arm]["work128"]
            assert work["trials"] == len(records) == (4 if arm == "terminal_cold" else 32)
            for trial in records:
                phase_cost = row["profiles"].get(arm, {}).get("logical_updates_per_phase", 0)
                if arm == "terminal_cold":
                    phase_cost = row["profiles"]["terminal"]["logical_updates_per_phase"]
                assert trial["work"] == trial["verification_transitions"] + phase_cost * trial["phase_queries"]
                assert trial["phase_queries"] <= 96
            assert work["hits"] == sum(
                item["first_rare"] is not None and item["first_rare"]["work"] <= 128
                for item in records
            )
        for profile in row["profiles"].values():
            groups = [profile.get("circuits", {}), *profile.get("per_trial_circuits", [])]
            for circuits in groups:
                for circuit in circuits.values():
                    assert circuit["device"] == "GPU" and circuit["custatevec"] is True
                    assert circuit["wires"] <= 22
                    devices += 1
        masks.extend(check["max_discrepancy"] for check in row["exact_oracle_checks"].values())
        native_matches += row.get("native_matches_cpu", 0)
        if raw_directory:
            raw = json.loads((raw_directory / f"{artifact}.json").read_text(encoding="utf-8"))
            rare = {tuple(cycle) for cycle in row["rare_cycles"]}
            for arm, rounds in raw["events"].items():
                metrics = row["results"][arm]
                hits = sum(any(tuple(event["cycle"] or []) in rare and event["work"] <= 128
                               for event in trial) for trial in rounds)
                assert hits == metrics["work128"]["hits"], (artifact, arm)
                raw_checks += len(rounds)
        if artifact in {"aer-sink7", "aer-sink10", "aer-sink13", "aer-delay-short"}:
            results[artifact] = {arm: [row["results"][arm][budget]["hits"]
                                      for budget in ("proposals", "work128", "warm50ms")]
                                 for arm in ("uniform", "terminal", "return_witness")}
    return dict(cases_with_trials=sum("trials" in row for row in rows),
                resource_rejections=[row["artifact"] for row in rows if row.get("status") == "rejected"],
                circuit_metadata_records=devices, native_cuda_matched_proposals=native_matches,
                max_probability_discrepancy=max(masks), raw_trial_recounts=raw_checks, headline=results)


def periodic_countercheck():
    from atlantis.expressions import from_expressions
    from atlantis.feedback import Reconstruction, conditioned_graphs, exact_cycles, feedback_vertices
    from atlantis.quantum.ross.reduced_trace import reduce_trace

    rng = random.Random(91004)
    labels = list(product((0, 1), repeat=3))
    names = ("a", "b", "c")
    cases = 0
    for _ in range(24):
        # Independent three-bit truth table. A DNF expression is only the input to ATLANTIS.
        table = {bits: tuple(rng.getrandbits(1) for _ in names) for bits in labels}
        expressions = {}
        for i, name in enumerate(names):
            terms = ["(" + " and ".join(var if bit else f"(not {var})"
                                         for var, bit in zip(names, bits, strict=True)) + ")"
                     for bits in labels if table[bits][i]]
            expressions[name] = " or ".join(terms) or "(a and not a)"
        network = from_expressions(expressions)
        graph, _, held = conditioned_graphs(network)
        fvs, order, _ = feedback_vertices(graph)
        plan = Reconstruction(network, fvs, order, held)
        for period in range(1, 5):
            expected = set()
            for first in labels:
                orbit = [first]
                for _ in range(period - 1):
                    orbit.append(table[orbit[-1]])
                if table[orbit[-1]] == first and len(set(orbit)) == period:
                    expected.add(min(tuple(orbit[j:] + orbit[:j]) for j in range(period)))
            assert exact_cycles(plan, period)[0] == expected
            reduced = reduce_trace(plan, period)
            actual = set()
            for label in range(1 << reduced.width):
                hit, _ = reduced.verify(label)
                if hit is not None:
                    actual.add(hit[0])
                    assert len(hit[1]) == period
            assert actual == expected
            cases += 1
    return dict(seed=91004, networks=24, period_checks=cases)


def plot(panel, output):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rows = [row for row in panel if row["artifact"] in
            {"aer-sink7", "aer-sink10", "aer-sink13", "aer-delay-short"}]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.7), sharey=True, layout="constrained")
    labels = [row["artifact"].removeprefix("aer-").replace("delay-short", "delay H=2") for row in rows]
    for ax, (budget, caption) in zip(axes, [("proposals", "24 proposals"),
                                            ("work128", "128 logical updates")], strict=True):
        for arm, legend, offset in [("uniform", "Uniform", -.2),
                                     ("terminal", "Terminal", 0),
                                     ("return_witness", "Return witness", .2)]:
            metrics = [row["results"][arm][budget] for row in rows]
            rate = [m["hits"] / m["trials"] for m in metrics]
            errors = [[max(0., value - m["ci95"][0]) for value, m in zip(rate, metrics)],
                      [max(0., m["ci95"][1] - value) for value, m in zip(rate, metrics)]]
            ax.errorbar([i + offset for i in range(len(rows))], rate, yerr=errors,
                        fmt="o", capsize=3, label=legend)
        ax.set_xticks(list(range(len(rows))), labels, rotation=18)
        ax.set_title(caption)
        ax.set_ylim(-.03, 1.03)
        ax.grid(axis="y", alpha=.25)
    axes[0].set_ylabel("Verified discovery probability")
    axes[1].legend(loc="lower left", fontsize="small")
    fig.savefig(output)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", type=Path, default=Path("docs"))
    parser.add_argument("--raw-phase9c", type=Path)
    parser.add_argument("--models", type=Path, nargs="*", default=[])
    parser.add_argument("--figure", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    artifacts = {}
    for name, rows, digest in documents(args.docs):
        artifacts[name] = {"records": len(rows), "sha256_canonical_lf": digest}
        if name == PANEL:
            panel = rows
    audit = audit_panel(panel, args.raw_phase9c)
    model_hashes = {path.name: sha256(path.read_bytes()).hexdigest() for path in args.models}
    result = dict(files=artifacts, model_sha256_raw_bytes=model_hashes,
                  phase9c=audit, independent_periodic=periodic_countercheck(),
                  zero_failure_coverage_3000=math.exp(math.log(.05) / 3000),
                  zero_failure_coverage_512=math.exp(math.log(.05) / 512))
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.figure:
        plot(panel, args.figure)


if __name__ == "__main__":
    main()
