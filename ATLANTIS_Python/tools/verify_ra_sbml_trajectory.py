"""Verify the GPU trajectory directly against the pinned SBML-qual MathML."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from xml.etree import ElementTree

import numpy as np

from tools.audit_ra_components import local
from tools.resume_direct_gpu import unpacked


def attributes(node):
    return {local(key): value for key, value in node.attrib.items()}


def formula(element, rows, columns):
    kind = local(element.tag)
    if kind == "ci" and not len(element):
        return rows[:, columns[element.text.strip()]]
    if kind == "cn" and not len(element) and element.text.strip() in {"0", "1"}:
        return int(element.text)
    if kind != "apply" or len(element) < 2:
        raise ValueError(f"Unsupported MathML element {kind}")
    op = local(element[0].tag)
    operands = [formula(child, rows, columns) for child in list(element)[1:]]
    if op == "eq" and len(operands) == 2:
        return np.equal(*operands)
    if op == "and":
        return np.logical_and.reduce(operands)
    if op == "or":
        return np.logical_or.reduce(operands)
    raise ValueError(f"Unsupported MathML operator {op}")


def verify(path, data):
    root = ElementTree.parse(path)
    species = [attributes(item) for item in root.iter() if local(item.tag) == "qualitativeSpecies"]
    sanitized = {row["id"]: re.sub(r"[^a-zA-Z0-9_]", "_", row["name"]) for row in species}
    names = Counter(sanitized.values())
    aliases = {label: "v_" + (f"{label}_" if names[name] > 1 else "") + name
               for label, name in sanitized.items()}
    state_order = data["identity"]["state_order"]
    index = {name: i for i, name in enumerate(state_order)}
    if (len(state_order) != len(species) or set(index) != set(aliases.values())
            or any(row["maxLevel"] != "1" for row in species)):
        raise ValueError("SBML species names or levels do not match the Boolean checkpoint")
    columns = {label: index[name] for label, name in aliases.items()}
    fixed = {aliases[row["id"]] for row in species if row["constant"] == "true"}
    held = data["identity"]["fixed_inputs"]
    if fixed != set(held) or not set(held.values()) <= {0, 1}:
        raise ValueError("The checkpoint inputs do not match the source SBML constant species")

    keys = data["history"]
    rows = unpacked(keys, len(species))
    if any(np.any(rows[:, index[name]] != value) for name, value in held.items()):
        raise ValueError("A checkpoint row violates a fixed input")
    checked = set()
    mismatches = []
    for transition in root.iter():
        if local(transition.tag) != "transition":
            continue
        output, = [attributes(item) for item in transition.iter() if local(item.tag) == "output"]
        default, = [attributes(item)["resultLevel"] for item in transition.iter() if local(item.tag) == "defaultTerm"]
        term, = [item for item in transition.iter() if local(item.tag) == "functionTerm"]
        predicate, = [item for item in term if local(item.tag) == "math"]
        if (output["transitionEffect"] != "assignmentLevel" or default != "0"
                or attributes(term)["resultLevel"] != "1" or len(predicate) != 1):
            raise ValueError("Unsupported SBML transition semantics")
        name = aliases[output["qualitativeSpecies"]]
        if name in checked or name in fixed:
            raise ValueError(f"Duplicate or constant output at {name}")
        checked.add(name)
        expected = formula(predicate[0], rows[:-1], columns)
        wrong = np.flatnonzero(expected != rows[1:, index[name]])
        if len(wrong):
            mismatches.append(dict(rule=name, first_failed_update=int(wrong[0])+1, count=len(wrong)))
    if checked != set(state_order)-fixed:
        raise ValueError("SBML did not supply exactly one update for each dynamic rule")
    if len(set(keys[:-1])) != len(keys)-1:
        raise ValueError("Checkpoint continued past an earlier recurrence")
    first = {key: i for i, key in enumerate(keys[:-1])}.get(keys[-1])
    return dict(sbml_sha256=sha256(path.read_bytes()).hexdigest(), trajectory_rules=len(checked),
                clamped_variables=len(fixed), checked_updates=len(rows)-1,
                checked_dynamic_outputs=len(checked)*(len(rows)-1), mismatches=mismatches,
                transient=first, period=len(rows)-1-first if first is not None else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sbml", type=Path)
    parser.add_argument("trajectory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raw = args.trajectory.read_bytes()
    result = verify(args.sbml, json.loads(raw))
    result["trajectory_sha256"] = sha256(raw).hexdigest()
    args.output.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(result))
    return bool(result["mismatches"])


if __name__ == "__main__":
    raise SystemExit(main())
