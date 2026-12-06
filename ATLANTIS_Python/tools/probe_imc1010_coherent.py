"""Verify coherent search for the paper's illustrative hycF regulatory rule."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from atlantis.bnet import load_bnet
from atlantis.imc1010 import RegulatoryModel, read_workbook
from atlantis.quantum.bnet_engine import _device
from atlantis.quantum.intervention import pulse_cone
from atlantis.quantum.product_gpu import product_search
from atlantis.quantum.product_oracle import ProductOracle
from tools.benchmark_coherent_intervention import audit
from tools.prepare_imc1010 import SourceReference


def probe(source, prepared, medium):
    evidence = json.loads((prepared/"source-audit.json").read_text(encoding="utf-8"))
    config = json.loads((prepared/f"{medium}-config.json").read_text(encoding="utf-8"))
    network = load_bnet(prepared/"imc1010v1.bnet", **config)
    model = RegulatoryModel.compile(read_workbook(source))
    atoms = evidence["environments"][medium]["conditions"]
    sites = ("b2731", "b3202")
    target = "b2720"
    base = np.array([network.clamped.get(name, 0) for name in network.names], dtype=np.uint8)
    candidate_indices = [network.names.index(gene) for gene in sites]
    expression = pulse_cone(network, network.names.index(target), candidate_indices, base, 1)
    oracle = ProductOracle.compile(expression, len(sites))
    device = _device()
    if device is None or not device["free_mib"]:
        raise RuntimeError("GPU unavailable")
    budget = min(4096, device["free_mib"])*1024**2
    start = perf_counter()
    with product_search(oracle, budget) as (search, metadata):
        search.mark()
        phase_state = search.read()
        search.reset()
        search.amplify(1)
        state = search.read()
        flag, flag_shots, total_norm = search.sample_flag(256, 625)
        measured_labels = search.sample_candidates(256, 712)
    wall = perf_counter()-start
    # Score the already executed state with the original source over all four inputs.
    labels = np.arange(1 << len(sites))
    bits = ((labels[:, None] >> np.arange(len(sites))) & 1).astype(bool)
    reference = SourceReference(model)
    truth, = reference.evaluate(dict(zip(sites, bits.T, strict=True)), atoms, [target])
    truth = np.broadcast_to(truth, labels.shape)
    phase = audit(phase_state, float(np.vdot(phase_state, phase_state).real), np.where(truth, -.5, .5))
    # One exact Grover diffuser on the independently evaluated post-oracle vector.
    expected_phase = np.where(truth, -.5, .5)
    expected_search = 2*expected_phase.mean()-expected_phase
    parity = audit(state, float(np.vdot(state, state).real), expected_search)
    success = float(np.sum(np.abs(state[truth])**2))
    if abs(success-flag) > 1e-10:
        raise RuntimeError("Reversible flag and independent scoring disagree")
    return dict(medium=medium, target=target, uncertain_prior_gene_states=sites, compiled_gates=len(oracle.gates),
                predicate_prior=float(truth.mean()), rounds=1, gpu=metadata, sampled_flag_probability=flag,
                amplified_success=success, verified_candidate_hits=int(truth[measured_labels].sum()),
                verified_flag_hits=int(flag_shots.sum()), shots=256, readout_state_norm=total_norm,
                wall_seconds=wall, oracle_phase=phase, final_state=parity)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("prepared", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    rows = [probe(args.source, args.prepared, medium) for medium in ("glucose-anaerobic", "glucose-aerobic")]
    args.out.write_text(json.dumps(rows, indent=2)+"\n", encoding="utf-8")
