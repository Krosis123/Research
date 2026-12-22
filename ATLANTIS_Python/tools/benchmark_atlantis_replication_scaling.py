"""Matched small-ensemble synchronous throughput on source-backed BNETs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import resource
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

import numpy as np

from atlantis.bnet import load_bnet
from atlantis.bnet_cli import configuration
from atlantis.quantum.bnet_engine import _device, _encoding
from benchmark_attractor_trajectories import build, outcomes, trajectory
from benchmark_bnet_competitive import Monitor
from benchmark_direct_scaling import case_safe_export
from benchmark_ecoli924 import stats_init, strict


def run(args, record):
    model_hash = sha256(args.model.read_bytes()).hexdigest()
    params = configuration(args.config)
    with TemporaryDirectory() as folder:
        path = args.model
        if args.case_safe:
            path = Path(folder)/"case-safe.bnet"
            aliases, _ = case_safe_export(args.model,path)
            inverse = {name: alias for alias,name in aliases.items()}
            params["inputs"] = {inverse.get(key,key): value for key,value in params.get("inputs",{}).items()}
        if args.declared_constants:
            fixed = params.pop("inputs",{})
            network = load_bnet(path,**params)
            for name,value in fixed.items():
                rule = network.rules[network.index(name)]
                if rule is None or tuple(rule.anf()) != ((0,) if value else ()):
                    raise ValueError(f"Exported fixed coordinate disagrees with its manifest at {name}")
            network.clamped.update(fixed)
        else:
            network = load_bnet(path,**params)
        if args.zero_external:
            missing = [n for n,rule in zip(network.names,network.rules,strict=True)
                       if rule is None and n not in network.clamped]
            network.clamped.update(dict.fromkeys(missing,0))
    _, sample = _encoding(network)
    states = sample(np.random.default_rng(18817), args.starts)
    stats = stats_init()
    device = _device() if args.mode != "vector" else None
    if args.mode != "vector" and not device:
        raise ValueError("No detected GPU")
    record.update(model_sha256=model_hash,n=network.n,fixed_inputs=len(network.clamped),
                  rules=network.n-len(network.clamped),
                  start_hash=sha256(states.tobytes()).hexdigest())
    with Monitor(args.mode != "vector") as monitor:
        clock = perf_counter()
        if args.mode == "direct":
            update = strict(network,args,min(4096,device["free_mib"]),device,stats,clock+100)
            pool = None
        else:
            update,pool = build(network,args.mode,args.starts,args.horizon,stats,16)
        record["preparation_s"] = perf_counter()-clock
        traces = []
        for _ in range(2):
            clock = perf_counter()
            before = stats["circuits"]
            traces.append(trajectory(update,states,args.horizon))
            record["passes"].append(dict(seconds=perf_counter()-clock,circuits=stats["circuits"]-before))
    reference = trajectory(network.step,states,args.horizon)
    for trace in traces:
        np.testing.assert_array_equal(trace,reference)
    if args.mode == "direct":
        assert len(stats["gpu_rules"]) == record["rules"] and stats["circuits"]
    record.update(stats,**monitor.report(), status="complete",
                  trace_hash=sha256(reference.tobytes()).hexdigest(),
                  result=outcomes(network,reference),
                  gpu_pool_reserved_bytes=pool.total_bytes() if pool else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model",type=Path)
    parser.add_argument("mode",choices=("vector","cuda","direct"))
    parser.add_argument("output",type=Path)
    parser.add_argument("--config",type=Path)
    parser.add_argument("--case-safe",action="store_true")
    parser.add_argument("--declared-constants",action="store_true")
    parser.add_argument("--zero-external",action="store_true")
    parser.add_argument("--starts",type=int,default=8)
    parser.add_argument("--horizon",type=int,default=8)
    parser.set_defaults(compiler="adaptive",retain=False,batch=128,pack=12,alternative_width=26)
    args = parser.parse_args()
    record = dict(mode=args.mode,model=args.model.name,starts=args.starts,horizon=args.horizon,passes=[])
    clock = perf_counter()
    cpu_time = process_time()
    try:
        run(args,record)
    except (ValueError,RuntimeError,TimeoutError,MemoryError,AssertionError) as error:
        record.update(status="failed_or_censored",reason=f"{type(error).__name__}: {error}")
    record.update(wall_s=perf_counter()-clock,cpu_s=process_time()-cpu_time,
                  peak_process_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
    with args.output.open("x",encoding="utf-8") as out:
        json.dump(record,out,indent=2)
        out.write("\n")
    print(record["status"],args.output.name,flush=True)


if __name__ == "__main__":
    main()
