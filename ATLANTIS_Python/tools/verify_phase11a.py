"""Recheck saved exact-period SAT witnesses and RUP proofs without a solver."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from benchmark_phase11a import load_case
from phase11a_certificate import dimacs,residual_cnf,verify_proof
from phase11a_reference import BinaryTable,canonical


def verify(panel_path,records_path):
    payload=panel_path.read_bytes()
    panel=json.loads(payload)
    records=[json.loads(line) for line in records_path.read_bytes().splitlines()]
    # Git may normalize the line endings of the frozen panel on checkout.
    lf=payload.replace(b"\r\n",b"\n")
    historical=lf.rstrip(b"\n")+b"\r\n"
    variants=(payload,lf,lf.replace(b"\n",b"\r\n"),historical)
    fingerprints={hashlib.sha256(value).hexdigest() for value in variants}
    assert [row["case"] for row in records]==[case["id"] for case in panel["cases"]]
    checked=witnesses=0
    for item,row in zip(panel["cases"],records,strict=True):
        assert row["panel_sha256"] in fingerprints
        net,period=load_case(item)
        fixed={int(g):bit for g,bit in row["fixed"].items()}
        # The frozen panel uses only model-declared clamps.
        assert fixed=={net.names.index(g):bit for g,bit in net.clamped.items()}
        table=BinaryTable.build(net,fixed)
        full=row["sat"]["full"]
        cycles=set()
        for candidate in full["cycles"]:
            assert len(candidate)==period and all(len(frame)==net.n for frame in candidate)
            frames=np.asarray(candidate)
            assert np.all(np.isin(frames,(0,1)))
            assert all(np.all(frames[:,g]==bit) for g,bit in fixed.items())
            assert len(np.unique(frames,axis=0))==period
            assert np.array_equal(net.step(frames.copy()),np.roll(frames,-1,axis=0))
            key=canonical(frames)
            assert key not in cycles
            cycles.add(key)
            witnesses+=1
        cert=full.get("certificate",{})
        if cert.get("status")!="rup_verified":
            continue
        clauses,width=residual_cnf(table,period,cycles)
        assert hashlib.sha256(dimacs(clauses,width).encode()).hexdigest()==cert["cnf_sha256"]
        assert verify_proof(clauses,cert["proof_lines"])==cert["additions"]
        checked+=1
    return dict(witnesses=witnesses,checked_certificates=checked,records=len(records))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel",type=Path)
    parser.add_argument("classical_results",type=Path)
    args=parser.parse_args()
    print(json.dumps(verify(args.panel,args.classical_results)))


if __name__=="__main__":
    main()
