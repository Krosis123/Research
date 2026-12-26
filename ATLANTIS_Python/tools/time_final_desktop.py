"""Time the actual desktop archive backend in an isolated WSL process."""
import argparse
from collections import Counter
import json
from pathlib import Path
import resource
from time import perf_counter

from atlantis.basin_trajectories import archived_cycle_details, attractor_id
from atlantis.bnet_archive import checked_file, load_archive, run_archive
from atlantis.quantum.bnet_engine import _unpack
from atlantis.quantum.bnet_engine import BnetSettings, ExecutionLimit, ExecutionUnavailable


def classify(error):
    message = str(error).casefold()
    if isinstance(error, MemoryError) or "out of memory" in message or "history exceeds" in message:
        return "out of memory"
    if isinstance(error, ExecutionLimit) or "deadline" in message:
        return "timed out"
    if "disagree" in message or "violates" in message or "verification failed" in message:
        return "incorrect result"
    if isinstance(error, (ValueError, ExecutionUnavailable)) and "nvidia" not in message:
        return "unsupported model"
    return "software compatibility failure"


def verify_source(manifest, run, prefix):
    from tools.bnet_reference import Reference

    data, network, starts, _, _ = load_archive(manifest, include_reference=False)
    original = checked_file(manifest, data["provenance"], "original")
    inputs = {data["node_names"][network.index(name)]:value for name,value in network.clamped.items()}
    reference = Reference(original, inputs, data["node_names"])
    cycles, updates, transients, _, _ = archived_cycle_details(
        network, starts[:prefix] if prefix else starts, data["horizon"], reference.step, ())
    expected = {attractor_id(_unpack(key, network.n)):count
                for key,count in Counter(key for key in cycles if key is not None).items()}
    observed = {row["attractor_id"]:row["sampled_starts"] for row in run["attractors"]}
    if (observed!=expected or list(transients)!=run["transient_lengths"]
            or updates!=run["verified_transition_rows"]):
        raise RuntimeError("Independent source-rule replay disagrees with desktop results")
    return updates


def worker(args):
    settings = BnetSettings(mode="native", compiler=args.compiler, circuit_budget=args.batch_budget, timeout=args.seconds)
    passes = []
    for run in range(args.passes):
        before = perf_counter()
        try:
            row = run_archive(args.archive, settings, prefix=args.prefix)
            row["comparison_status"] = ("completed" if row["status"]=="complete" else
                                        "batch limit" if "batch budget" in (row.get("stop_reason") or "") else "timed out")
            if args.verify_source and row["status"]=="complete":
                verified = perf_counter()
                row["independent_source_updates"] = verify_source(args.archive,row,args.prefix)
                row["independent_source_seconds"] = perf_counter()-verified
        except (RuntimeError, ValueError, MemoryError, ImportError) as error:
            row = dict(comparison_status=classify(error), diagnostic=str(error))
        row.update(temperature="cold" if run==0 else "warm", wall_seconds=perf_counter()-before,
                   peak_process_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
        for orbit in row.get("attractors",[]):
            orbit["states"] = ["".join(map(str,state)) for state in orbit["states"]]
        passes.append(row)
        temporary = args.output.with_suffix(".pending")
        temporary.write_text(json.dumps(dict(manifest=args.archive.name, passes=passes),separators=(",",":"))+"\n",
                             encoding="utf-8")
        temporary.replace(args.output)
        if row["comparison_status"]!="completed":
            break
    print(args.output.name, [entry["comparison_status"] for entry in passes], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--passes", type=int, choices=(1,2), default=1)
    cli.add_argument("--compiler", choices=("auto","anf"), default="auto")
    cli.add_argument("--batch-budget", type=int, default=50000)
    cli.add_argument("--verify-source", action="store_true")
    cli.add_argument("--prefix", type=int, default=0)
    cli.add_argument("--seconds", type=int, choices=range(1,286), default=285, metavar="1–285")
    worker(cli.parse_args())
