"""Cross-check pulse cases directly against the pinned SBML-qual MathML."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from xml.etree import ElementTree

import numpy as np

from tools.benchmark_coherent_intervention import load_case, reference
from tools.verify_ra_sbml_trajectory import attributes, formula, local


SBML_SHA = "2e61c294daedbd8a6aba30e20ca55c2352b31bac67f598d4e10c586ebb0ea8ff"


def parse(path):
    if sha256(path.read_bytes()).hexdigest() != SBML_SHA:
        raise ValueError("The source SBML fingerprint differs")
    root = ElementTree.parse(path)
    raw = [attributes(element) for element in root.iter() if local(element.tag) == "qualitativeSpecies"]
    if any(row["maxLevel"] != "1" for row in raw):
        raise ValueError("Expected a binary source model")
    stem = {row["id"]: re.sub(r"[^a-zA-Z0-9_]", "_", row["name"]) for row in raw}
    multiplicity = Counter(stem.values())
    model_ids = {i: "v_" + (f"{i}_" if multiplicity[name] > 1 else "") + name for i, name in stem.items()}
    held = {model_ids[row["id"]] for row in raw if row["constant"] == "true"}
    values = {}
    for item in root.iter():
        if local(item.tag) != "transition":
            continue
        output, = [attributes(child) for child in item.iter() if local(child.tag) == "output"]
        default, = [attributes(child) for child in item.iter() if local(child.tag) == "defaultTerm"]
        term, = [child for child in item.iter() if local(child.tag) == "functionTerm"]
        expression, = [child for child in term if local(child.tag) == "math"]
        name = model_ids[output["qualitativeSpecies"]]
        if (output["transitionEffect"] != "assignmentLevel" or default["resultLevel"] != "0"
                or attributes(term)["resultLevel"] != "1" or name in held or name in values):
            raise ValueError("The source transition is not a single Boolean assignment")
        values[name] = expression[0]
    if set(values) | held != set(model_ids.values()):
        raise ValueError("Source outputs do not cover the model")
    return model_ids, held, values


def verify(bnet, sbml):
    names, held, rules = parse(sbml)
    order = sorted(names.values())
    coordinates = {name: i for i, name in enumerate(order)}
    columns = {source: coordinates[name] for source, name in names.items()}
    results = []
    # All labels of both small pipelines, including intermediate complete states.
    for objective, nbits in (("apoptosis", 4), ("apoptosis", 6), ("apoptosis", 8),
                             ("inflammation", 4), ("inflammation", 8)):
        with load_case(bnet, objective, nbits) as (network, target, sites, background, ticks, wanted, info):
            from tempfile import TemporaryDirectory
            from tools.benchmark_direct_scaling import case_safe_export

            with TemporaryDirectory() as folder:
                aliases, _ = case_safe_export(bnet, Path(folder)/"names.bnet")
            bnet_names = [aliases[name] for name in network.names]
            if set(bnet_names) != set(order) or {aliases[name] for name in network.clamped} != held:
                raise ValueError("Source order or constant inputs disagree with the BNET export")
            labels = np.arange(1 << nbits)
            flips = ((labels[:, None] >> np.arange(nbits)) & 1).astype(np.uint8)
            initial = np.repeat(background[None, :], len(labels), axis=0)
            initial[:, sites] ^= flips
            original_rows = initial
            source_slots = [coordinates[name] for name in bnet_names]
            sbml_rows = np.empty_like(original_rows)
            sbml_rows[:, source_slots] = original_rows
            for _ in range(ticks):
                next_rows = sbml_rows.copy()
                for name, expression in rules.items():
                    next_rows[:, coordinates[name]] = formula(expression, sbml_rows, columns)
                original_rows = network.step(original_rows)
                if not np.array_equal(next_rows[:, source_slots], original_rows):
                    raise RuntimeError("The earlier export and SBML disagree on a complete pulse successor")
                sbml_rows = next_rows
            result = original_rows[:, target] == wanted
            if not np.array_equal(reference(network, target, sites, background, ticks, wanted, labels), result):
                raise RuntimeError("Independently evaluated causal cone disagrees with the whole network")
            results.append(dict(info, objective=objective, search_bits=nbits, labels_checked=len(labels),
                                source_equation_outputs_checked=len(labels)*ticks*len(rules), marked=int(result.sum()),
                                target_sbml_id=next(i for i, name in names.items() if name == info["target"])))
    return dict(sbml_sha256=SBML_SHA, cases=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bnet", type=Path)
    parser.add_argument("sbml", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = verify(args.bnet, args.sbml)
    args.output.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    print(sum(case["source_equation_outputs_checked"] for case in data["cases"]), "SBML outputs matched", flush=True)


if __name__ == "__main__":
    main()
