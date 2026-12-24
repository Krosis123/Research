"""Matched archived-cohort experiments for native cuStateVec trajectory simulation."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import chain
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from atlantis.analysis import Attractor
from atlantis.basin_trajectories import archived_cycle_details, attractor_id
from atlantis.bnet_archive import checked_file, load_archive
from atlantis.quantum.bnet_engine import ExecutionLimit, _device, _local_plan, _unpack
from atlantis.quantum.native_batches import NativeBatches
from atlantis.quantum.native_schedule import calibrate, schedule, transition


def summarize(network, fate, traced):
    cycles, updates, transients, ticks, error = traced
    result = []
    for key, count in sorted(Counter(cycle for cycle in cycles if cycle is not None).items()):
        states = _unpack(key, network.n)
        result.append(dict(period=len(key), sampled_starts=count, states=states,
                           fate=fate.associate(Attractor(states, 0).stratified) or "unclassified"))
    return dict(cycles=result, verified_steps=ticks, transition_rows=updates,
                unresolved=sum(x is None for x in transients), stop_reason=error,
                status="censored" if error else "complete")


def encode_cycles(outcome):
    for orbit in outcome["cycles"]:
        states = orbit["states"]
        orbit["attractor_id"] = attractor_id(states)
        orbit["states"] = ["".join(map(str,state)) for state in states]


def worker(args):
    beginning = perf_counter()
    data, net, states, fate, _ = load_archive(args.manifest,include_reference=False)
    states = states[:args.starts]
    device = _device()
    if not device or len(states) != args.starts:
        raise ValueError("Missing NVIDIA telemetry or invalid archived prefix")
    held = [(net.names.index(name), bit) for name, bit in net.clamped.items()]
    passes = []
    traces = []
    with NativeBatches(memory_mib=min(4096, device["free_mib"]), reuse_buffer=not args.fresh_buffer,
                       sync_each_gate=args.sync_each_gate) as runner:
        calibration_start = perf_counter()
        coefficients = calibrate(runner) if args.policy == "adaptive" else np.ones(7)
        calibration_seconds = perf_counter()-calibration_start
        started = perf_counter()
        plans = schedule(states, runner, _local_plan(net), args.policy, coefficients,
                         batch_limit=args.batch_limit, force_pack=args.force_pack)
        compile_seconds = perf_counter()-started
        if args.graphs:
            runner.enable_graphs(args.graphs)
        ready = perf_counter()
        positive_targets = [target for _,t,_,_,_ in plans for target in t.module.outputs]
        if Counter(chain(positive_targets, (key for key,_ in held))) != Counter(range(net.n)):
            raise RuntimeError("Every scheduled regulatory target must be assigned exactly once")
        for repeat in range(args.passes):
            before = runner.stats.copy()
            started = perf_counter()
            def wait():
                if perf_counter()-started >= args.seconds:
                    raise ExecutionLimit("Native trajectory deadline reached")

            traced = archived_cycle_details(net, states, data["horizon"],
                  lambda rows: transition(rows, plans, runner, held, wait), (ExecutionLimit,))
            output = summarize(net, fate, traced)
            output.update(analysis_seconds=perf_counter()-started, temperature="cold" if repeat==0 else "warm",
                          **{k: v-before[k] for k,v in runner.stats.items()})
            passes.append(output)
            traces.append((traced[0], traced[2]))
            if traced[-1]:
                break
        peak_reserved = runner.pool.total_bytes()
        version = runner.cvs.get_version()
    timings_done = perf_counter()
    # A fresh deterministic replay identifies each archived start's actual cycle and transient.
    expected = archived_cycle_details(net, states, data["horizon"], net.step, ())
    reference = summarize(net, fate, expected)
    reference_rows = [(r["period"], r["sampled_starts"],r["fate"]) for r in reference["cycles"]]
    for row, trace in zip(passes, traces, strict=True):
        labels = [(r["period"], r["sampled_starts"],r["fate"]) for r in row["cycles"]]
        row["reference_agreement"] = (trace==(expected[0], expected[2]) and labels==reference_rows
                                      and row["transition_rows"]==reference["transition_rows"]) if row["status"]=="complete" else None
        if row["reference_agreement"] is False:
            raise RuntimeError("Native cohort disagrees with independent replay")
    variant = ("-graph" if args.graphs else "-serial" if args.batch_limit==1 else "-packed" if args.force_pack else
               "-fresh-buffer" if args.fresh_buffer else "-gate-sync" if args.sync_each_gate else "")
    value = dict(case=data["case"], condition=data["condition"], replicate=data["replicate"], starts=len(states),
                 condition_index=data["condition_index"],
                 initial_sha256=sha256(states.tobytes()).hexdigest(), policy=args.policy+variant,
                 graph_cache_limit=args.graphs, device=device,
                 batch_limit=args.batch_limit, force_pack=args.force_pack, persistent_buffer=not args.fresh_buffer,
                 sync_each_gate=args.sync_each_gate,
                 timing_protocol="analysis-v2", reference_in_setup=False,
                 backend="native cuStateVec FP64", custatevec_version=version, passes=passes,
                 end_to_end_cold_seconds=ready-beginning+passes[0]["analysis_seconds"],
                 calibration_seconds=calibration_seconds, compilation_seconds=compile_seconds,
                 independent_replay_seconds=perf_counter()-timings_done, pool_reserved_bytes=peak_reserved,
                 decision_coefficients=coefficients.tolist(), held_input_count=len(held),
                 groups=len(plans), packed_groups=sum(pack>1 for _,_,pack,_,_ in plans),
                 peak_width=max(t.width*p for _,t,p,_,_ in plans),
                 gates=sum(len(t.gates) for _,t,_,_,_ in plans), depth=max(t.depth for _,t,_,_,_ in plans),
                 first_tick_instances=sum(i for _,_,_,_,i in plans), gpu_rules=len(positive_targets),
                 cpu_fallback=0, transition_tables=False)
    archive_reference = (json.loads(checked_file(args.manifest,data,"reference").read_text(encoding="utf-8"))
                         if len(states)==data["starts"] else None)
    finish_records = perf_counter()
    for row in passes:
        encode_cycles(row)
        if row["status"]=="complete" and archive_reference is not None:
            known = {attractor_id([list(bits) for bits in cycle["states"]]):
                     (cycle["count"],cycle["period"],cycle["fate"]) for cycle in archive_reference["attractors"]}
            observed = {cycle["attractor_id"]: (cycle["sampled_starts"],cycle["period"],cycle["fate"])
                        for cycle in row["cycles"]}
            if len(observed)!=len(row["cycles"]) or len(known)!=len(archive_reference["attractors"]):
                raise RuntimeError("An attractor label collision prevents an unambiguous comparison")
            row["archive_agreement"] = observed==known and row["unresolved"]==archive_reference["unresolved"]
            if not row["archive_agreement"]:
                raise RuntimeError("Native full-cohort basin counts disagree with the archived reference")
    value["post_analysis_record_and_comparison_seconds"] = perf_counter()-finish_records
    draft = args.output.with_suffix(".pending")
    draft.write_text(json.dumps(value,separators=(",",":"))+"\n", encoding="utf-8")
    draft.replace(args.output)
    print(args.output.stem, [(r["status"], round(r["analysis_seconds"],2), r["verified_steps"], r["unresolved"]) for r in passes], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--starts", type=int, default=4)
    parser.add_argument("--seconds", type=int, default=90)
    parser.add_argument("--passes", type=int, default=1)
    parser.add_argument("--policy", choices=("grouped", "singleton", "adaptive"), default="adaptive")
    parser.add_argument("--graphs", type=int, default=0, help="Opt-in CUDA Graph cache size (0–256)")
    parser.add_argument("--batch-limit", type=int, default=512)
    parser.add_argument("--force-pack", action="store_true")
    parser.add_argument("--fresh-buffer", action="store_true")
    parser.add_argument("--sync-each-gate", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.seconds <= 245 or not 1 <= args.passes <= 2 or not 0 <= args.graphs <= 256:
        parser.error("Use one or two bounded trajectory passes")
    if not 1 <= args.batch_limit <= 512 or sum((args.batch_limit!=512, bool(args.graphs),args.force_pack,
                                                args.fresh_buffer,args.sync_each_gate))>1:
        parser.error("Use one controlled backend ablation at a time")
    worker(args)


if __name__ == "__main__":
    main()
