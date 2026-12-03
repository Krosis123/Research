"""Validate the fresh-process replication and summarize timings without pooling workloads."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median, quantiles


def describe(values):
    q1, _, q3 = quantiles(values, n=4, method="inclusive")
    return dict(median=median(values), q1=q1, q3=q3, minimum=min(values), maximum=max(values))


def summarize(rows, historical_cancer):
    groups = defaultdict(list)
    for row in rows:
        groups[row["case"], row["arm"]].append(row)
    expected = {"affine20": {"gpu_oracle", "reduced_enumeration"},
                "sink7": {"terminal", "vector_cpu"},
                "cancer183": {"tables", "cpu_tables", "vector_cpu"}}
    assert set(groups) == {(case, arm) for case, arms in expected.items() for arm in arms}
    reference = historical_cancer["start_sha256"]
    cancer = [r for case_arm, arm_rows in groups.items() if case_arm[0] == "cancer183"
              for r in arm_rows if "observations" in r]
    assert all(row["start_sha256"] == reference for row in cancer)
    assert all(row["observations"] == cancer[0]["observations"] for row in cancer)
    assert cancer[0]["observations"][0][0] == historical_cancer["methods"][0]["attractors"][0]["canonical"]
    assert cancer[0]["observations"][1] == historical_cancer["methods"][0]["transient_lengths"]
    affine = groups["affine20", "gpu_oracle"]
    for row in affine:
        if row["status"] == "executed":
            assert row["device"] == "GPU" and row["custatevec"] and row["marked_count"] == 60
            assert row["total_wires"] == 12 and row["max_error"] <= 1e-10
    for row in groups["sink7", "terminal"]:
        if row["status"] == "verified":
            assert row["circuits"]
            assert all(c["device"] == "GPU" and c["custatevec"] for c in row["circuits"].values())
    result = []
    for (case, arm), records in groups.items():
        assert sorted(row["repetition"] for row in records) == list(range(1, 11))
        verified = [row for row in records if row["status"] in {"executed", "verified"}]
        timing = {field: describe([row[field] for row in verified])
                  for field in ("protocol_seconds", "process_seconds", "cold_end_to_end_seconds")
                  if len(verified) >= 2 and all(field in row for row in verified)}
        row = dict(case=case, arm=arm, runs=len(records), successful=len(verified), timings_s=timing)
        if case == "sink7":
            row["verified_novel"] = sum(r["first_verified_novel"] is not None for r in verified)
        result.append(row)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = Path("docs")
    def load(name):
        return [json.loads(line) for line in (source / name).read_text(encoding="utf-8").splitlines()]
    history = next(row for row in load("PHASE8_COMPARISON.jsonl") if row["case"] == "cancer-boolean")
    result = summarize(load("PHASE10A_COLD.jsonl"), history)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
