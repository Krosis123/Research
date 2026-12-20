"""Count typed components in the pinned multicellular CaSQ model and its source map."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from xml.etree import ElementTree


def local(tag):
    return tag.rsplit("}", 1)[-1]


def audit(logical_path, source_path):
    logical = ElementTree.parse(logical_path)
    source = ElementTree.parse(source_path)
    types = {}
    for node in source.iter():
        if local(node.tag) != "species" or not node.get("id"):
            continue
        identity = next((child for child in node.iter() if local(child.tag) == "speciesIdentity"), None)
        if identity is not None:
            types[node.get("id")] = {local(child.tag): child.text for child in identity}

    component_classes, copies, dynamic_classes = Counter(), Counter(), Counter()
    references = {key: set() for key in ("geneReference", "rnaReference", "proteinReference")}
    records = []
    for node in logical.iter():
        if local(node.tag) != "qualitativeSpecies":
            continue
        attrs = {local(key): value for key, value in node.attrib.items()}
        tags = {value.removeprefix("urn:casq:cdid:") for item in node.iter()
                for value in item.attrib.values() if value.startswith("urn:casq:cdid:")}
        mapped = {key: types[key] for key in sorted(tags) if key in types}
        classes = "+".join(sorted({value["class"] for value in mapped.values() if "class" in value})) or "unmapped"
        for value in mapped.values():
            for key, collection in references.items():
                if key in value:
                    collection.add(value[key])
        copies[len(tags)] += 1
        component_classes[classes] += 1
        if attrs["constant"] == "false":
            dynamic_classes[classes] += 1
        records.append(dict(id=attrs["id"], name=attrs["name"], constant=attrs["constant"] == "true",
                            max_level=int(attrs["maxLevel"]), source_ids=sorted(tags), classes=classes))
    if len({record["id"] for record in records}) != len(records):
        raise ValueError("Duplicate qualitative species IDs")
    return dict(logical_sha256=sha256(logical_path.read_bytes()).hexdigest(),
                source_sha256=sha256(source_path.read_bytes()).hexdigest(),
                qualitative_species=len(records), dynamic=sum(dynamic_classes.values()),
                classes=component_classes, dynamic_classes=dynamic_classes,
                distinct_linked_map_species=len({i for record in records for i in record["source_ids"]}),
                source_ids_per_logical_component=copies,
                distinct_source_references={key: len(values) for key, values in references.items()},
                max_level_distribution=Counter(record["max_level"] for record in records),
                component_crosswalk=records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logical", type=Path)
    parser.add_argument("source_map", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = audit(args.logical, args.source_map)
    args.output.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in data.items() if key != "component_crosswalk"}))


if __name__ == "__main__":
    main()
