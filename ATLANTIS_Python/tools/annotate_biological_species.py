"""Resolve CaSQ species using the source SBML and stable HGNC cross-references."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
from xml.etree import ElementTree

from tools.audit_ra_components import local


MOLECULAR = {"GENE": "geneReference", "RNA": "rnaReference", "PROTEIN": "proteinReference"}
FIELDS = {"hgnc": "hgnc_id", "ncbigene": "entrez_id", "ensembl": "ensembl_gene_id", "uniprot": "uniprot_ids"}
CELL_TYPES = {"Fibroblast", "M1 macrophage", "M2 macrophage", "TH1"}


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def accessions(element):
    out = defaultdict(set)
    for qualifier in element.iter():
        if not qualifier.tag.startswith("{http://biomodels.net/biology-qualifiers/}"):
            continue
        if local(qualifier.tag) not in {"is", "isVersionOf", "isDescribedBy"}:
            continue
        for item in qualifier.iter():
            for attr, value in item.attrib.items():
                if local(attr) != "resource" or not value.startswith("urn:miriam:"):
                    continue
                _, _, namespace, key = value.split(":", 3)
                if namespace in FIELDS:
                    out[namespace].add(f"HGNC:{key}" if namespace == "hgnc" and key.isdigit() else key)
    return {key: sorted(values) for key, values in sorted(out.items())}


def read_hgnc(path):
    symbols = {}
    index = {field: defaultdict(set) for field in FIELDS}
    with path.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            if row["status"] != "Approved":
                continue
            locus = row["hgnc_id"]
            symbols[locus] = row["symbol"]
            for namespace, field in FIELDS.items():
                for value in row[field].split("|"):
                    if value:
                        index[namespace][value].add(locus)
    return symbols, index


def resolve(ids, index):
    recognized, unknown = [], []
    for namespace, keys in ids.items():
        for key in keys:
            found = index[namespace].get(key)
            if found:
                recognized.append(set(found))
            else:
                unknown.append(f"{namespace}:{key}")
    if not recognized:
        return "unmapped", None, [], unknown
    common = set.intersection(*recognized)
    if len(common) == 1:
        return "verified", common.pop(), [], unknown
    return "ambiguous", None, sorted(set.union(*recognized)), unknown


def annotate(logical_path, map_path, hgnc_path):
    logical, source = ElementTree.parse(logical_path), ElementTree.parse(map_path)
    symbols, index = read_hgnc(hgnc_path)
    compartments = {e.get("id"): e.get("name", e.get("id")) for e in source.iter()
                    if local(e.tag) == "compartment" and e.get("id")}
    species = {}
    for node in source.iter():
        if local(node.tag) != "species" or not node.get("id"):
            continue
        identity = next((e for e in node.iter() if local(e.tag) == "speciesIdentity"), None)
        if identity is None:
            continue
        fields = {local(e.tag): e.text for e in identity}
        kind = fields.get("class")
        parent = next((e.text for e in node.iter() if local(e.tag) == "complexSpecies"), None)
        comp = node.get("compartment")
        label = compartments.get(comp, comp)
        cell = label.split(":", 1)[0].strip() if label else None
        ids = accessions(node) if kind in MOLECULAR else {}
        status, gene, conflicts, unknown = resolve(ids, index) if kind in MOLECULAR else ("not_gene_bearing", None, [], [])
        species[node.get("id")] = dict(source_id=node.get("id"), kind=kind, parent_complex=parent,
                                       reference=fields.get(MOLECULAR.get(kind)), compartment=comp,
                                       compartment_name=label, cell_type=cell if cell in CELL_TYPES else None,
                                       accessions=ids, status=status, hgnc=gene, conflicting_loci=conflicts,
                                       unrecognized_accessions=unknown)

    members, selected, crosswalk = defaultdict(list), set(), []
    for row in species.values():
        members[row["parent_complex"]].append(row["source_id"])
    for node in logical.iter():
        if local(node.tag) != "qualitativeSpecies":
            continue
        attrs = {local(k): v for k, v in node.attrib.items()}
        refs = sorted({value.removeprefix("urn:casq:cdid:") for item in node.iter()
                       for value in item.attrib.values() if value.startswith("urn:casq:cdid:")})
        selected.update(refs)
        crosswalk.append(dict(id=attrs["id"], name=attrs["name"], source_ids=refs,
                              constant=attrs["constant"] == "true", max_level=int(attrs["maxLevel"])))
    core = [species[key] for key in sorted(selected & species.keys())]
    children = set()
    cursor = sorted(selected)
    while cursor:
        key = cursor.pop()
        for child in members.get(key, ()):
            if child not in children and child not in selected:
                children.add(child)
                cursor.append(child)
    subunits = [species[key] for key in sorted(children)]
    support = defaultdict(set)
    for row in species.values():
        if row["reference"] and row["status"] == "verified":
            support[row["kind"], row["reference"]].add(row["hgnc"])
    for row in core + subunits:
        if not row["reference"] or row["status"] not in {"unmapped", "verified"}:
            continue
        matches = support.get((row["kind"], row["reference"]), set())
        if row["status"] == "unmapped" and len(matches) == 1:
            row.update(status="verified_by_source_reference", hgnc=next(iter(matches)))
        elif len(matches) > 1:
            row.update(status="ambiguous_reference", hgnc=None, conflicting_loci=sorted(matches))

    proteins = [row for row in core if row["kind"] == "PROTEIN"]
    by_reference = defaultdict(set)
    for row in proteins:
        if row["reference"] and row["cell_type"]:
            by_reference[row["reference"]].add(row["cell_type"])
    reproduced_refs = {key for key, cells in by_reference.items() if len(cells) > 1}
    occupied_cells = sum(map(len, by_reference.values()))
    stats = dict(logical_species=len(crosswalk), fixed=sum(row["constant"] for row in crosswalk),
                 dynamic=sum(not row["constant"] for row in crosswalk),
                 distinct_mapped_source_species=len(core), missing_source_ids=sorted(selected-species.keys()),
                 logical_without_source_id=sum(not row["source_ids"] for row in crosswalk),
                 class_counts=Counter(row["kind"] for row in core),
                 identity_status=Counter(row["status"] for row in core),
                 cell_type_counts=Counter(row["cell_type"] or "shared_or_unspecified" for row in core),
                 compartment_counts=Counter(row["compartment_name"] for row in core),
                 protein_source_references=len({r["reference"] for r in proteins if r["reference"]}),
                 protein_references_in_multiple_cell_types=len(reproduced_refs),
                 protein_states_carried_by_multicell_references=sum(row["reference"] in reproduced_refs for row in proteins),
                 distinct_protein_reference_cell_type_pairs=occupied_cells,
                 extra_representations_across_cell_types=occupied_cells-len(by_reference),
                 distinct_annotated_uniprot_accessions=len({key for row in proteins
                                                           for key in row["accessions"].get("uniprot", [])}))
    core_loci = sorted({row["hgnc"] for row in core if row["hgnc"]})
    subunit_loci = sorted({row["hgnc"] for row in subunits if row["hgnc"]})
    return dict(hashes=dict(logical=fingerprint(logical_path), source=fingerprint(map_path), hgnc=fingerprint(hgnc_path)),
                summary=dict(stats, verified_core_loci=len(core_loci), complex_subunit_components=len(subunits),
                             verified_loci_including_complex_subunits=len(set(core_loci) | set(subunit_loci))),
                core_loci={key: symbols[key] for key in core_loci},
                additional_subunit_loci={key: symbols[key] for key in subunit_loci if key not in core_loci},
                logical_crosswalk=crosswalk, source_annotations=core, complex_subunit_annotations=subunits)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("logical", "source_map", "hgnc", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    result = annotate(args.logical, args.source_map, args.hgnc)
    args.output.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(result["summary"]))


if __name__ == "__main__":
    main()
