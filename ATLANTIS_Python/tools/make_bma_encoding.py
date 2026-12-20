"""Build a fingerprinted threshold manifest from a BMA source and its BBM export."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
from xml.etree import ElementTree

from atlantis.bnet import load_bnet


def manifest(bnet, source, provenance):
    model = load_bnet(bnet)
    source_bytes = source.read_bytes()
    variables = json.loads(source_bytes)["Model"]["Variables"]
    ranges = {int(row["Id"]): (int(row["RangeFrom"]),int(row["RangeTo"])) for row in variables}
    if len(ranges) != len(variables) or any(lo != 0 or hi < lo for lo,hi in ranges.values()):
        raise ValueError("Converter requires unique BMA IDs with zero-based ranges")
    bits = defaultdict(dict)
    for name in model.names:
        match = re.fullmatch(r"v_v([0-9]+)_.+_b([1-9][0-9]*)", name)
        if match:
            identity, level = map(int, match.groups())
        else:
            # Boolean variables in this export may retain a single unsuffixed name.
            match = re.fullmatch(r"v_v([0-9]+)_.+",name)
            if not match or ranges.get(int(match[1])) != (0,1):
                raise ValueError(f"Unmapped BBM variable: {name}")
            identity, level = int(match[1]),1
        if level in bits[identity]:
            raise ValueError(f"Multiple exported bits for BMA variable {identity}, threshold {level}")
        bits[identity][level] = name
    groups = []
    if set(bits) - ranges.keys():
        raise ValueError("Export contains IDs absent from authoritative source")
    for identity, (_, maximum) in sorted(ranges.items()):
        thresholds = bits.get(identity,{})
        if set(thresholds) != set(range(1,maximum+1)):
            raise ValueError(f"Export thresholds for BMA variable {identity} disagree with range 0..{maximum}")
        if maximum > 1:
            groups.append([thresholds[i] for i in range(1,maximum+1)])
    return dict(scheme="van-ham", source=provenance, source_sha256=sha256(source_bytes).hexdigest(),
                model_sha256=model.metadata["source"]["sha256"],
                reference_ranges={"variable_count":len(ranges),
                                  "constant_count":sum(hi == 0 for _,hi in ranges.values())},
                threshold_groups=groups)


def validate_original_xml(source, xml, provenance):
    source_ranges = {int(row["Id"]): (int(row["RangeFrom"]),int(row["RangeTo"]))
                     for row in json.loads(source.read_bytes())["Model"]["Variables"]}
    body = xml.read_bytes()
    rows = [node for node in ElementTree.fromstring(body).iter("Variable")]
    xml_ranges = {int(node.attrib["Id"]): (int(node.findtext("RangeFrom")),int(node.findtext("RangeTo")))
                  for node in rows}
    if len(rows) != len(xml_ranges) or source_ranges != xml_ranges:
        raise ValueError("Catalog BMA ranges disagree with the original XML")
    return dict(url=provenance, sha256=sha256(body).hexdigest(), matched_variables=len(xml_ranges))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bnet", type=Path)
    parser.add_argument("bma_source", type=Path)
    parser.add_argument("--source", required=True)
    parser.add_argument("--inputs", type=Path, required=True, help="JSON file containing the input assignments")
    parser.add_argument("--original-xml", type=Path)
    parser.add_argument("--original-source")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    inputs = json.loads(args.inputs.read_text(encoding="utf-8-sig"))["inputs"]
    config = dict(inputs=inputs, encoding=manifest(args.bnet, args.bma_source,args.source))
    if args.original_xml:
        if not args.original_source:
            parser.error("--original-xml requires --original-source")
        config["encoding"]["original_xml"] = validate_original_xml(
            args.bma_source,args.original_xml,args.original_source)
    load_bnet(args.bnet,**config)
    args.output.write_text(json.dumps(config, indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
