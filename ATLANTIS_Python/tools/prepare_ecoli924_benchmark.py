"""Recreate the pinned benchmark files from the two published rule tables."""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from tools.run_regulatory_extension import SOURCE_COMMIT, load_rules, lower_rule
from tools.verify_ecoli924_certificate import INPUT_HASH, INPUT_NAME, MODEL_HASH, MODEL_NAME

HEADER = (
    "# E. coli K-12 MG1655, published iMC1010v2 and author-inferred RegulonDB extension.\n"
    "# Source publication: https://doi.org/10.1371/journal.pcbi.1014469 (section 2.2)\n"
    f"# Source artifact: https://github.com/maranasgroup/auxotroph-design/tree/{SOURCE_COMMIT}\n"
    "# Use the accompanying input configuration to fix the published aerobic-glucose boundary.\n"
    "# ATLANTIS synchronous settling test for the feed-forward equations. Steps are not biological time.\n"
    "targets, factors\n"
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Folder containing both pinned rule tables")
    parser.add_argument("audit", type=Path, help="Archived aerobic-glucose.json")
    parser.add_argument("new_output", type=Path)
    args = parser.parse_args()

    boundary = json.loads(args.audit.read_text(encoding="utf-8"))["boundary"]
    if boundary["source_commit"] != SOURCE_COMMIT or boundary["condition"] != "aerobic glucose":
        raise ValueError("Unexpected benchmark boundary")
    rules, _, _ = load_rules(args.source)
    atoms = {}
    model = HEADER + "".join(
        f"{name}, {lower_rule(expression, boundary['signals'], atoms)}\n"
        for name, expression in rules.items()
    )
    inputs = json.dumps({"inputs": dict(atoms.values())}, indent=2) + "\n"
    files = ((MODEL_NAME, model.encode(), MODEL_HASH), (INPUT_NAME, inputs.encode(), INPUT_HASH))
    for name, data, expected in files:
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"Rebuilt {name} differs from the pinned benchmark")
    args.new_output.mkdir()
    for name, data, _ in files:
        (args.new_output / name).write_bytes(data)
    print(f"Wrote two fingerprint-verified files to {args.new_output}")


if __name__ == "__main__":
    main()
