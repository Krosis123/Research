"""Audit every original large cohort against its independent archived result."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from atlantis.basin_trajectories import attractor_id
from atlantis.bnet_archive import checked_file, read_case


def id_from_bits(rows):
    if isinstance(rows[0],str):
        rows = (np.frombuffer("".join(rows).encode("ascii"),dtype=np.uint8)-48).reshape(len(rows),-1)
    return attractor_id(rows)


def audit(bundle, records):
    cases = json.loads((bundle/"CATALOG.json").read_text(encoding="utf-8"))
    outcomes = []
    for case in cases:
        if case["case"]<3:
            continue
        manifest = bundle/case["manifest"]
        data = read_case(manifest)
        stem = manifest.stem
        choices = [records/f"condition-{stem}-10000.json",records/f"full-{stem}-10000.json"]
        path = next((candidate for candidate in choices if candidate.exists()),None)
        base = dict(case=case["case"],condition=data["condition"],replicate=data["replicate"],starts=data["starts"])
        if path is None:
            outcomes.append(dict(**base,status="no returned trajectory"))
            continue
        result = json.loads(path.read_text(encoding="utf-8"))
        assert result["initial_sha256"]==data["initial_sha256"] and result["gpu_rules"]==len(data["node_names"])-len(data["fixed_inputs"])
        assert result["backend"]=="native cuStateVec FP64" and result["custatevec_version"]>0
        assert not result["cpu_fallback"] and result["transition_tables"] is False
        trial = result["passes"][0]
        assert trial["circuits"]>0
        matched = None
        if trial["status"]=="complete":
            expected = json.loads(checked_file(manifest,data,"reference").read_text(encoding="utf-8"))
            reference = {id_from_bits(row["states"]):(row["count"],row["period"],row["fate"]) for row in expected["attractors"]}
            observed = {id_from_bits(row["states"]):(row["sampled_starts"],row["period"],row["fate"]) for row in trial["cycles"]}
            assert len(reference)==len(expected["attractors"]) and len(observed)==len(trial["cycles"])
            matched = trial["reference_agreement"] and observed==reference and trial["unresolved"]==expected["unresolved"]
            assert matched, stem
        outcomes.append(dict(**base,record=path.name,status=trial["status"],agreement=matched,
                             circuits=trial["circuits"],transition_rows=trial["transition_rows"],
                             completed_updates=trial["verified_steps"],unresolved=trial["unresolved"],
                             attractors=len(trial["cycles"]),analysis_seconds=trial["analysis_seconds"],
                             cold_seconds=result["end_to_end_cold_seconds"],peak_width=result["peak_width"],
                             pool_reserved_bytes=result["pool_reserved_bytes"]))

    totals = {}
    for case in (3,4):
        rows = [outcome for outcome in outcomes if outcome["case"]==case]
        verified = [row for row in rows if row.get("agreement")]
        totals[case] = dict(expected=len(rows),statuses=dict(Counter(r["status"] for r in rows)),complete=len(verified),
                            verified_starts=sum(r["starts"] for r in verified),
                            unresolved=sum(r["unresolved"] for r in verified),
                            circuits=sum(r.get("circuits",0) for r in rows))
    return dict(totals=totals,cohorts=outcomes)


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bundle",type=Path)
    cli.add_argument("records",type=Path)
    cli.add_argument("output",type=Path)
    args = cli.parse_args()
    result = audit(args.bundle,args.records)
    args.output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result["totals"],indent=2))
