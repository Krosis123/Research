"""Join runs from the CUDA-Boolean and Aer GPU environments after checking parity."""
import argparse
import json
from pathlib import Path


def certificates(record):
    audit = record["shared_independent_audit"]
    if audit is None:
        return None
    return (audit["discovered_cycles"], audit["coverage_lower"],
            [(r["success"], r["unknown"], r["unresolved"]) for r in audit["strata"]])


def observations(row):
    return (sorted((a["canonical"], a["starts"]) for a in row["attractors"]),
            row["transient_lengths"], row["unresolved"])


def merge(cpu, gpu):
    if "methods" not in cpu or "methods" not in gpu:
        raise ValueError("A panel subprocess failed at the case level")
    for key in ("provenance", "law", "fixed_inputs", "starts", "start_sha256", "horizon", "seed"):
        if cpu[key] != gpu[key]:
            raise ValueError(f"Panel configuration differs for {key}")
    reference = next(observations(row) for row in cpu["methods"] if row["status"] == "verified")
    for row in (*cpu["methods"], *gpu["methods"]):
        if row["status"] == "verified" and observations(row) != reference:
            raise ValueError(f"Cross-environment trajectory mismatch for {row['method']}")
    if certificates(gpu) is not None and certificates(cpu) != certificates(gpu):
        raise ValueError("Cross-environment audit mismatch")
    return dict(cpu, methods=[*cpu["methods"], *gpu["methods"]],
                comparison_seconds=dict(cpu_cuda=cpu["comparison_seconds"], aer=gpu["comparison_seconds"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cpu_cuda", type=Path)
    parser.add_argument("aer", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("w", encoding="utf-8") as output:
        for path in sorted(args.cpu_cuda.glob("*.json")):
            other = args.aer/path.name
            if not other.is_file():
                raise FileNotFoundError(other)
            record = merge(json.loads(path.read_text()), json.loads(other.read_text()))
            print(path.stem, sum(row["status"] == "verified" for row in record["methods"]), flush=True)
            output.write(json.dumps(dict(case=path.stem, **record))+"\n")


if __name__ == "__main__":
    main()
