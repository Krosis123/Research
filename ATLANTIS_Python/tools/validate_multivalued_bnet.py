"""Replay the previous threshold cohort, expand discovery, then audit fresh draws."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import numpy as np

from atlantis.basin_trajectories import batch_cycle_details, canonical
from atlantis.bnet import load_bnet
from atlantis.coverage import Stratum, audit, verify_proposals
from atlantis.quantum.bnet_engine import BnetSettings, _encoding, _unpack, run_bnet


def run(path, config, previous, gpu):
    started=perf_counter()
    network=load_bnet(path,**config)
    assert network.metadata["source"]["sha256"] == previous["model_sha256"]
    assert network.clamped == previous["settings"]["inputs"]
    validate,draw=_encoding(network,"threshold")

    def trace(rows):
        return validate(network.step(rows))

    proxy=SimpleNamespace(**vars(network),n=network.n,step=trace,
                          require_resolved_rules=network.require_resolved_rules)
    # Historical ordering affects the seeded draw stream, not the membership of
    # the threshold groups. The manifest supplies membership for both runs.
    external=set(network.metadata["external_inputs"])
    original=[name for name in network.names if name not in external]+sorted(external)
    position={name:i for i,name in enumerate(original)}
    historical=dict(config["encoding"], threshold_groups=sorted(
        config["encoding"]["threshold_groups"],key=lambda group:min(position[name] for name in group)))
    prior_model=load_bnet(path,inputs=config["inputs"],encoding=historical)
    _, prior_draw=_encoding(prior_model,"threshold")
    first_seed,audit_seed=np.random.SeedSequence(40).spawn(2)
    prior_discovery=prior_draw(np.random.default_rng(first_seed),100)
    initial,_,_=batch_cycle_details(proxy,prior_discovery,256)
    early=set(c for c in initial if c is not None)
    audit_rng=np.random.default_rng(audit_seed)
    observed=Counter()
    unresolved=0
    for offset in range(0,3000,128):
        starts=prior_draw(audit_rng,min(128,3000-offset))
        cycles,_,_=batch_cycle_details(proxy,starts,256)
        observed.update(c for c in cycles if c is not None)
        unresolved+=cycles.count(None)
    other={cycle:count for cycle,count in observed.items() if cycle not in early}
    assert sum(other.values()) == previous["cohorts"]["threshold_40"]["audit_unknown"]
    assert unresolved == previous["cohorts"]["threshold_40"]["audit"]["counts"].get("unresolved",0)

    expanded=early | observed.keys()
    gpu_record=None
    if gpu:
        settings=BnetSettings(mode="tables", compiler="adaptive", distribution="threshold",
                             starts=100,seed=84033,horizon=256)
        result=run_bnet(network,settings)
        expanded.update(canonical(a["states"]) for a in result["attractors"])
        gpu_record={k:result[k] for k in ("backend","circuits","gpu_rules","cpu_rules","max_wires",
                    "compiled_gates","compiled_mcx","total_seconds","transient_lengths","transient_summary",
                    "sampled_gpu_peak_mib","sampling_law","unresolved_trajectories","attractors")}
    frozen=tuple(sorted(expanded))
    candidates=[validate(_unpack(cycle,network.n)) for cycle in frozen]
    verified,rejected=verify_proposals(network,candidates)
    assert not rejected and tuple(verified)==frozen
    latest=audit(proxy,candidates,[Stratum("threshold",1.,3000,1.,draw)],np.random.default_rng(84002),
                 horizon=256,delta=.05)
    record=dict(model=network.metadata["source"], encoding=network.metadata["encoding_provenance"],
                bit_order=network.names, held_inputs=network.clamped, declared_groups=len(historical["threshold_groups"]),
                prior_seed=40, prior_audit_unknown=sum(other.values()),prior_unresolved=unresolved,
                fresh_audit_seed=84002, fresh_gpu_discovery_seed=84033,
                frozen_cycles=[dict(id=sha256(" ".join(cycle).encode()).hexdigest(), period=len(cycle),
                          initial_discovery=cycle in early, historical_audit_starts=observed[cycle],
                          formerly_unknown_starts=other.get(cycle,0), states=cycle) for cycle in frozen],
                fresh_audit=latest, gpu_discovery=gpu_record, total_seconds=perf_counter()-started)
    return record


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model",type=Path)
    parser.add_argument("config",type=Path)
    parser.add_argument("--previous",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--gpu",action="store_true")
    args=parser.parse_args()
    inputs=json.loads(args.config.read_text(encoding="utf-8"))
    previous=json.loads(args.previous.read_text(encoding="utf-8"))
    result=run(args.model,inputs,previous,args.gpu)
    args.output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
