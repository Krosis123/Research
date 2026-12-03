"""Retain reproducible panel metrics and trial totals without proposal-level caches."""
import argparse
import json
from pathlib import Path


def trial_summary(events, rare):
    key = lambda cycle: tuple(cycle or [])
    first = next((row for row in events if key(row["cycle"]) in rare), None)
    last = events[-1]
    return dict(
        proposals=len(events), phase_queries=last["phase_queries"],
        verification_transitions=last["verification_transitions"], work=last["work"],
        wall_s=last["wall_s"], warm_s=last["warm_s"],
        verified_novel=sorted({key(row["cycle"]) for row in events if row["novel"]}),
        unresolved=sum(row["unresolved"] for row in events),
        first_rare={field: first[field] for field in
                    ("proposal", "work", "wall_s", "warm_s")} if first else None,
    )


def ordered_outcomes(trials):
    return [[(row["label"], row["cycle"], row["transient"]) for row in rows]
            for rows in trials]


def aggregate(directory):
    for source in sorted(directory.glob("*.json")):
        result = json.loads(source.read_text(encoding="utf-8"))
        result["artifact"] = source.stem
        if "events" in result:
            records = result.pop("events")
            if "native_cuda" in records:
                gpu = ordered_outcomes(records["native_cuda"])
                cpu = ordered_outcomes(records["vector_cpu"])
                assert gpu == cpu, source
                result["native_matches_cpu"] = sum(map(len, gpu))
            rare = {tuple(cycle) for cycle in result["rare_cycles"]}
            result["trials"] = {
                arm: [trial_summary(rows, rare) for rows in trials]
                for arm, trials in records.items()
            }
        yield result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = list(aggregate(args.directory))
    if not rows:
        parser.error("raw artifact directory contains no JSON results")
    with args.output.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
