"""Run a source-verified strict direct GPU trajectory of the conditioned iMC1010v1 model."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from atlantis.bnet import load_bnet
from atlantis.imc1010 import RegulatoryModel, WORKBOOK_SHA256, read_workbook
from atlantis.quantum.bnet_engine import BnetSettings
from tools.prepare_imc1010 import SourceReference
from tools.resume_direct_gpu import advance, atomic_save, unpacked


def check_source_history(model, network, history, atoms):
    """Replay every output against the original rule cells through a second interpreter."""
    rows = unpacked(history, network.n)
    reference = SourceReference(model)
    genes = list(model.table.expressions)
    slot = {name: i for i, name in enumerate(network.names)}
    if set(genes) != set(network.names)-network.clamped.keys():
        raise ValueError("GPU trajectory domain differs from the source rule table")
    for atom, name in model.input_symbols.items():
        if name in slot and np.any(rows[:, slot[name]] != atoms[atom]):
            raise RuntimeError("The GPU trajectory changed a conditioned source atom")
    previous_genes = {tag: rows[:-1, slot[tag]].astype(bool) for tag in genes}
    output = reference.evaluate(previous_genes, atoms, genes)
    expected = np.column_stack([np.broadcast_to(column, (len(rows)-1,)) for column in output])
    if not np.array_equal(expected, rows[1:, [slot[tag] for tag in genes]]):
        raise RuntimeError("A GPU successor disagrees with the original workbook")
    return expected.size


def run(source, prepared, medium, checkpoint, seed, distribution, horizon, chunk):
    model = RegulatoryModel.compile(read_workbook(source))
    evidence = json.loads((prepared/"source-audit.json").read_text(encoding="utf-8"))
    if evidence["workbook_sha256"] != WORKBOOK_SHA256:
        raise ValueError("The original source and preprocessing audit differ")
    config = json.loads((prepared/f"{medium}-config.json").read_text(encoding="utf-8"))
    atoms = evidence["environments"][medium]["conditions"]
    network = load_bnet(prepared/"imc1010v1.bnet", **config)
    digest = network.metadata["source"]["sha256"]
    if digest != evidence["imported_bnet_sha256"]:
        raise ValueError("Model bytes differ from the exhaustive audit")
    if any(bit != atoms[atom] for atom, name in model.input_symbols.items()
           if (bit := network.clamped.get(name)) is not None):
        raise ValueError("The prepared configuration differs from the audited boundary values")
    identity = dict(source_sha256=WORKBOOK_SHA256, executable_sha256=digest,
                    conditioning_sha256=sha256(json.dumps(atoms, sort_keys=True).encode()).hexdigest(),
                    state_order=network.names, fixed_inputs=dict(network.clamped), medium=medium,
                    seed=seed, distribution=distribution, retain_fixed_controls=True)
    settings = BnetSettings(mode="direct", starts=1, horizon=horizon, distribution=distribution, seed=seed,
                            timeout=240, circuit_budget=50000, compiler="adaptive", direct_batch_size=128,
                            direct_alternative_width=25, retain_fixed_controls=True)
    data = advance(network, identity, checkpoint, settings, horizon, chunk, pack_width=12)
    old_annotation = evidence["annotation"]["direct_locus_to_refseq"]
    rules = set(model.table.expressions)
    for step in data["chunks"]:
        if step["verified_updates"] and (set(step["gpu_rules"]) != rules
                or not step["metadata"]["cuStateVec_enable"] or step["metadata"]["device"] != "GPU"):
            raise RuntimeError("A trajectory chunk did not evaluate all source rules on cuStateVec")
    checked = check_source_history(model, network, data["history"], atoms)
    ids = {old_annotation[tag]["GeneID"] for tag in rules & old_annotation.keys()
           if old_annotation[tag]["class"] == "protein_coding"} if checked else set()
    data["source_verification"] = dict(directly_evaluated_rule_loci=len(rules) if checked else 0,
                                       verified_protein_coding_gene_ids=len(ids),
                                       workbook_outputs_compared=checked, updates=len(data["history"])-1,
                                       classical_rule_fallback=0, classical_synchronous_assembly=True)
    atomic_save(checkpoint, data)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("prepared", type=Path)
    parser.add_argument("medium", choices=("glucose-aerobic", "glucose-anaerobic"))
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--seed", type=int, default=2501)
    parser.add_argument("--distribution", choices=("zero", "uniform"), default="uniform")
    parser.add_argument("--horizon", type=int, default=32)
    parser.add_argument("--chunk", type=int, default=12)
    args = parser.parse_args()
    data = run(args.source, args.prepared, args.medium, args.checkpoint, args.seed,
               args.distribution, args.horizon, args.chunk)
    print(json.dumps(dict(data["source_verification"], attractor=data["attractor"])), flush=True)
    if len(data["history"]) == 1:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
