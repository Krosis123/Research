"""Matched E. coli trajectories, exact solving, and circuit-width ablations."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

import numpy as np

from atlantis.bnet import load_bnet
from atlantis.bnet_cli import configuration
from atlantis.feedback import exact_cycles
from atlantis.quantum.bnet_engine import BnetSettings, _device, _encoding, _local_plan, _plan, _prepare_hybrid
from attractor_benchmark_panel import feedback_plan, normalized_bnet
from benchmark_attractor_trajectories import build, outcomes, trajectory
from benchmark_attractor_solvers import asp, aeon
from benchmark_bnet_competitive import Monitor
from verify_ecoli924_certificate import pinned_paths, verify

ARMS = ("vector", "cpu-tables", "cuda", "cubewalkers", "boolnet", "direct")
EXACT = ("clingo", "sat", "feedback-sat", "feedback-enum", "aeon", "certificate")


def open_model(folder):
    model, inputs = pinned_paths(folder)
    return load_bnet(model, **configuration(inputs))


def draw(network, starts):
    _, sample = _encoding(network)
    rng = np.random.default_rng(np.random.SeedSequence(2501).spawn(2)[0])
    return sample(rng, starts)


def digest(values):
    return sha256(np.ascontiguousarray(values).tobytes()).hexdigest()


def strict(network, args, memory, device, stats, deadline):
    settings = BnetSettings(mode="direct", memory_mib=memory, compiler=args.compiler,
                            retain_fixed_controls=args.retain, direct_batch_size=args.batch,
                            direct_alternative_width=args.alternative_width)
    tick = perf_counter()
    plan, local, _ = _plan(network,settings,device,memory)
    stats["planning_s"] = perf_counter()-tick
    if plan["rejection_reasons"] or local[2]:
        raise ValueError(f"Strict quantum plan rejected: {plan['rejection_reasons']}, {len(local[2])} fallback rules")
    net, modules, _, _ = local
    widths = []
    for module in modules:
        chosen = net.alternatives.get(module.outputs[0])
        widths.append((chosen.width if chosen else module.width,
                       [network.names[j] for j in module.outputs],
                       [network.names[j] for j in module.inputs]))
    width, output_genes, input_genes = max(widths,key=lambda row:row[0])
    stats.update(plan_max_unpacked_wires=width, widest_template_targets=output_genes,
                 widest_template_inputs=input_genes, packed_target_width=args.pack,
                 fixed_input_controls=plan["fixed_input_controls"], plans=plan["module_count"],
                 selected_alternatives=dict(Counter(rule.strategy for rule in net.alternatives.values())),
                 classical_regulatory_rule_fallback=len(local[2]), transition_tables_used=False)

    def wait():
        remaining = deadline-perf_counter()
        if remaining <= 0:
            raise TimeoutError("Strict direct GPU worker reached the deadline")
        return remaining

    validate, _ = _encoding(network)
    return _prepare_hybrid(network,local,"direct",memory,validate,wait,stats,args.batch,pack_width=args.pack)


def stats_init():
    return dict(circuits=0, budget=50000, gpu_seconds=0.,
                max_output_probability_error=0.)


def compiler_plans(network, alternative_width):
    plans = []
    for retain in (False, True):
        for compiler in ("anf", "adaptive"):
            _, _, fallback, profile = _local_plan(network, compiler=compiler,
                alternative_width=alternative_width, retain_fixed_controls=retain)
            plans.append(dict(retain_fixed_controls=retain, compiler=compiler,
                              fallback={network.names[i]: reason for i, reason in fallback.items()},
                              profile=profile))
    return plans


def boolnet(network, starts, ticks, deadline):
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        model, initial, output = (folder/name for name in ("model.bnet","starts.csv","paths.bin"))
        fixed = {network.index(name):bit for name,bit in network.clamped.items()}
        began = perf_counter()
        model.write_text(normalized_bnet(network,fixed), encoding="utf-8")
        np.savetxt(initial,starts,fmt="%d",delimiter=",")
        conversion = perf_counter()-began
        default = Path.home()/".local"/"atlantis-competitor-tools"/"boolnet"
        prefix = Path(os.environ.get("ATLANTIS_BOOLNET_PREFIX",default))
        argv = ["prlimit","--as=2147483648","--",str(prefix/"bin"/"Rscript"),
                str(Path(__file__).with_name("benchmark_boolnet_trajectory.R")),str(model),
                str(initial),str(ticks),str(output)]
        tick = perf_counter()
        response = subprocess.run(argv,capture_output=True,text=True,timeout=max(1,deadline-perf_counter()))
        process_seconds = perf_counter()-tick
        if response.returncode:
            raise RuntimeError(f"BoolNet exit {response.returncode}: {response.stderr[-1600:]}")
        info = json.loads(response.stdout)
        data = np.fromfile(output,dtype=np.uint8).reshape(2,ticks+1,*starts.shape)
    return data, info["setup_s"]+conversion, [info["cold_s"], info["warm_s"]], dict(
        child_process_s=process_seconds, child_peak_rss_mib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss/1024,
        boolnet_version=info["version"], format_conversion_s=conversion)


def trajectory_benchmark(network,args, record):
    states = draw(network,args.starts)
    record["cohort_sha256"] = digest(states)
    if args.cohort_csv:
        np.savetxt(args.cohort_csv,states,fmt="%d",delimiter=",",
                   header=",".join(network.names),comments="")
    began = perf_counter()
    deadline = began+args.seconds
    cpu = process_time()
    gpu_method = args.arm in ("cuda","cubewalkers","direct")
    device = _device() if gpu_method else None
    if gpu_method and (not device or device["free_mib"] < 1):
        raise RuntimeError("GPU telemetry is unavailable")
    record["working_budget_mib"] = min(4096,device["free_mib"]) if device else None
    stats = stats_init()
    passes = []
    expected = []
    pool = None
    extra = {}
    with Monitor(gpu_method) as monitor:
        if args.arm == "boolnet":
            expected, setup, times, extra = boolnet(network,states,args.ticks,deadline)
            passes = [dict(seconds=value,circuits=0) for value in times[:args.passes]]
        else:
            if args.arm == "direct":
                update = strict(network,args,record["working_budget_mib"],device,stats,deadline)
            else:
                update,pool = build(network,args.arm,args.starts,args.ticks,stats,16)
            setup = perf_counter()-began
            for _ in range(args.passes):
                tick = perf_counter()
                before = stats["circuits"]
                path = update(states) if args.arm == "cubewalkers" else trajectory(update,states,args.ticks)
                seconds = perf_counter()-tick
                expected.append(path)
                passes.append(dict(seconds=seconds,circuits=stats["circuits"]-before))
                record.update(stats, preparation_s=setup, passes=passes)
    verification = perf_counter()
    baseline = trajectory(network.step,states,args.ticks)
    for path in expected[:args.passes]:
        np.testing.assert_array_equal(path,baseline)
    properties = outcomes(network,expected[0])
    record.update(stats,**monitor.report(),**extra,status="passed",preparation_s=setup,
                  passes=passes,cpu_s=process_time()-cpu, verification_s=perf_counter()-verification,
                  trajectory_sha256=digest(baseline), verified_frame_values=int(baseline.size),
                  result=properties, pool_reserved_bytes=pool.total_bytes() if pool else None,
                  peak_process_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
    if args.arm == "direct" and (not record["circuits"] or len(stats["gpu_rules"]) != 935):
        raise AssertionError("GPU output accounting does not cover the strict model")


def exact_benchmark(network,args,record):
    from atlantis.synchronous_sat import enumerate_cycles

    proof = json.loads(args.certificate.read_text(encoding="utf-8"))
    trusted = {**network.clamped, **proof["assignment"]}
    expected = tuple(trusted[name] for name in network.names)
    fixed = {network.index(name):bit for name,bit in network.clamped.items()}
    start = perf_counter()
    if args.arm == "certificate":
        result = verify(args.source,proof)
        cycles = {(expected,)}
        status = "certificate_verified"
    elif args.arm == "clingo":
        result = asp(network,fixed,1,17)
        status, cycles = result["status"], result.pop("cycles")
    elif args.arm == "aeon":
        result = aeon(network,fixed)
        status, cycles = result["status"],result.pop("cycles")
    else:
        plan = None
        if args.arm.startswith("feedback"):
            plan, _ = feedback_plan(network,fixed)
        if args.arm == "feedback-enum":
            cycles,consistent = exact_cycles(plan,1)
            status,result = "complete",dict(feedback_bits=len(plan.feedback),consistent=consistent)
        else:
            result = enumerate_cycles(network,1,fixed,plan=plan,cap=2,seconds=min(5,args.seconds))
            status,cycles = result["status"],result.pop("cycles")
    seconds = perf_counter()-start
    values = {tuple(tuple(row) for row in value) for value in cycles}
    if values != {(expected,)}:
        raise AssertionError(f"Expected exactly the independently certified witness, got {len(values)}")
    record.update(result,status=status,elapsed_s=seconds, verified_witnesses=len(values),
                  complete_agreement=status in ("complete","exhausted","certificate_verified"),
                  witness_sha256=digest(np.array(expected,dtype=np.uint8)),
                  peak_process_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)


def layers_benchmark(network,args,record):
    from tools.run_regulatory_extension import dependencies

    gpu = _device()
    memory = min(4096,gpu["free_mib"])
    full = {name:rule.expression for name,rule in zip(network.names,network.rules,strict=True) if rule is not None}
    # dependencies() consumes raw identifier tokens which already appear
    # whitespace-separated in this pinned BNET.
    known = dict(network.clamped)
    detail = []
    began = perf_counter()
    with Monitor(True) as monitor, TemporaryDirectory() as tmp:
        for layer in dependencies(full):
            path = Path(tmp)/"layer.bnet"
            path.write_text("targets,factors\n"+"\n".join(f"{name},{full[name]}" for name in layer)+"\n")
            required = set().union(*(set(full[name].split()) for name in layer))
            bound = {k:v for k,v in known.items() if k in required}
            local = load_bnet(path,inputs=bound)
            state = np.asarray([[bound.get(name,0) for name in local.names]],dtype=np.uint8)
            stats = stats_init()
            update = strict(local,args,memory,gpu,stats,began+args.seconds)
            got = update(state)
            np.testing.assert_array_equal(local.step(state.copy()),got)
            known.update({g:int(got[0,local.index(g)]) for g in layer})
            detail.append(stats)
    proof = json.loads(args.certificate.read_text(encoding="utf-8"))
    if any(known[name] != value for name,value in proof["assignment"].items()):
        raise AssertionError("Layered GPU output differs from the independent certificate")
    record.update(status="passed",wall_s=perf_counter()-began,stages=detail,
                  verified_gpu_rules=sum(len(s["gpu_rules"]) for s in detail),
                  max_unpacked=max(s["max_wires"] for s in detail),
                  max_submitted=max(s["max_submitted_wires"] for s in detail),
                  circuits=sum(s["circuits"] for s in detail), **monitor.report())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("kind",choices=("trajectory","exact","layers","compiler-plans"))
    parser.add_argument("arm",choices=ARMS+EXACT)
    parser.add_argument("output",type=Path)
    parser.add_argument("--certificate",type=Path)
    parser.add_argument("--starts",type=int,default=4)
    parser.add_argument("--ticks",type=int,choices=(1,5),default=5)
    parser.add_argument("--passes",type=int,choices=(1,2),default=2)
    parser.add_argument("--seconds",type=float,default=220)
    parser.add_argument("--compiler",choices=("adaptive","anf"),default="adaptive")
    parser.add_argument("--pack",type=int,choices=(0,12),default=0)
    parser.add_argument("--retain",action="store_true")
    parser.add_argument("--batch",type=int,choices=(16,128),default=16)
    parser.add_argument("--alternative-width",type=int,choices=(21,25),default=21)
    parser.add_argument("--cohort-csv",type=Path)
    args = parser.parse_args()
    if not (1 <= args.starts <= 32768 and 0 < args.seconds <= 280):
        parser.error("Starts or worker deadline exceeds the benchmark bounds")
    if args.kind in ("exact","layers") and not args.certificate:
        parser.error("Exact and layer checks require the independent certificate")
    if args.arm not in (EXACT if args.kind == "exact" else ARMS):
        parser.error("Unsupported benchmark arm for this kind of run")
    record = dict(kind=args.kind,arm=args.arm,starts=args.starts,ticks=args.ticks,
                  pack=args.pack,retain_controls=args.retain,compiler=args.compiler,batch=args.batch,
                  alternative_width=args.alternative_width,method_deadline_s=args.seconds)
    began = perf_counter()
    with args.output.open("x",encoding="utf-8") as stream:
        try:
            network = open_model(args.source)
            if args.kind == "trajectory":
                trajectory_benchmark(network,args,record)
            elif args.kind == "exact":
                exact_benchmark(network,args,record)
            elif args.kind == "compiler-plans":
                record.update(compiler_plans=compiler_plans(network,args.alternative_width))
            else:
                layers_benchmark(network,args,record)
        except (AssertionError,RuntimeError,ValueError,MemoryError,TimeoutError,subprocess.TimeoutExpired,ImportError) as error:
            record.update(status="failed_or_censored",reason=f"{type(error).__name__}: {error}")
        record["worker_wall_s"] = perf_counter()-began
        json.dump(record,stream,separators=(",",":"))
        stream.write("\n")
    print(record.get("status", "static_record"), args.output.name, flush=True)


if __name__ == "__main__":
    main()
