"""Same-host BoolNet, published fASP and gate-level white-box QiGA comparisons."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from atlantis.feedback import canonical_cycle
from attractor_benchmark_panel import DOCS, cases, feedback_plan, normalized_bnet, source
from benchmark_attractor_solvers import replay
from phase11a_reference import BinaryTable


def qiga(network, fixed, period):
    from qiskit import transpile
    from qiskit_aer import AerSimulator
    from benchmark_general_period import circuits
    from phase11a_qiga import cores_from_aer, one_sample, subtract_uniform

    tick = perf_counter()
    plan, _ = feedback_plan(network,fixed)
    build, verify, shape = circuits(network,plan,period,"trace")
    if build is None or shape["total_wires"] > 20:
        return dict(status="width_rejected", shape=shape)
    n = shape["search_wires"]
    oracle = build()
    state = oracle.copy_empty_like()
    state.h(range(n))
    state.compose(oracle,inplace=True)
    synthesis = perf_counter()-tick
    limit = 1 << (oracle.num_qubits//2)
    # This bond cap accommodates every Schmidt rank at the admitted widths.
    backend = AerSimulator(method="matrix_product_state",device="CPU", max_parallel_threads=1,
                           matrix_product_state_max_bond_dimension=limit,
                           matrix_product_state_truncation_threshold=0)
    tick = perf_counter()
    compiled = transpile(state,backend=backend,optimization_level=0,seed_transpiler=17,
                         qubits_initially_zero=False,num_processes=1)
    compiled.save_matrix_product_state()
    compilation = perf_counter()-tick
    tick = perf_counter()
    job = backend.run(compiled,shots=1).result(timeout=30)
    execution = perf_counter()-tick
    if not job.success:
        raise RuntimeError(str(job.status))
    saved = job.data(0)["matrix_product_state"]
    tick = perf_counter()
    cores = subtract_uniform(cores_from_aer(saved,n))
    squared_norm,label = one_sample(cores,np.random.default_rng(118))
    extract = perf_counter()-tick
    cycle = None
    if label is not None:
        output,_ = verify(label)
        if output is None:
            raise AssertionError("White-box QiGA proposal failed original-rule verification")
        cycle = output[0]
        replay(network,fixed,cycle,period)
    return dict(status="one_verified_witness" if cycle else "zero_numerical_residual",
                cycles=[cycle] if cycle else [], residual_squared_norm=squared_norm,
                width=oracle.num_qubits, search_wires=n, measured_bond=max(map(len,saved[1]),default=1),
                compile_s=compilation, synthesis_s=synthesis, solve_s=execution,
                extraction_s=extract, compiled_gates=compiled.size(), oracle_simulations=1)


def external(arm, file, period, boolnet_loading):
    tools = Path(__file__).parent
    base = Path.home()/".local"/"atlantis-competitor-tools"
    if arm == "boolnet":
        prefix = Path(os.environ.get("ATLANTIS_BOOLNET_PREFIX",base/"boolnet"))
        argv = [prefix/"bin"/"Rscript",tools/"benchmark_boolnet_worker.R",file,str(period),boolnet_loading]
    else:
        if period != 1:
            return dict(status="unsupported_period",cycles=[])
        prefix = Path(os.environ.get("ATLANTIS_FASP_PREFIX",base/"fasp"))
        argv = [prefix/"bin"/"python","-I",tools/"benchmark_fasp_worker.py",file]
    env = dict(os.environ,PATH=str(prefix/"bin")+os.pathsep+os.environ["PATH"])
    env.pop("PYTHONPATH", None)
    start = perf_counter()
    result = subprocess.run(["prlimit","--as=1610612736","--",*argv],
                            env=env,text=True,capture_output=True,timeout=12)
    wall = perf_counter()-start
    if result.returncode:
        return dict(status="worker_failed",returncode=result.returncode,detail=result.stderr[-2500:],
                    process_wall_s=wall)
    parsed = json.loads(result.stdout)
    parsed.setdefault("status","complete" if parsed["complete_count"]<=256 else "count_complete_witness_cap")
    parsed["process_wall_s"] = wall
    parsed["external_process_address_space_limit_mib"] = 1536
    parsed["external_child_peak_rss_mib"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss/1024
    return parsed


def run(case, args):
    with TemporaryDirectory() as directory:
        path = Path(directory)
        net,digest = source(case,args.bbm,path)
        fixed = {net.index(name): value for name,value in net.clamped.items()}
        tick = perf_counter()
        if args.arm == "qiga":
            result = qiga(net,fixed,args.period)
        else:
            bnet = path/"normalized.bnet"
            normalization = perf_counter()
            bnet.write_text(normalized_bnet(net,fixed),encoding="utf-8")
            normalize_s = perf_counter()-normalization
            if args.arm == "boolnet" and args.boolnet_loading == "truth" and max(
                    (len(rule.sources) for rule in net.rules if rule is not None), default=0) > 12:
                raise ValueError("Truth-table loading guard exceeds twelve inputs per rule")
            result = external(args.arm,bnet,args.period,args.boolnet_loading)
            result.update(normalization_s=normalize_s, normalized_bnet_sha256=sha256(bnet.read_bytes()).hexdigest())
        witnesses = set()
        started = perf_counter()
        for raw in result.get("cycles",[]):
            cycle = canonical_cycle(raw)
            replay(net,fixed,cycle,args.period)
            witnesses.add(cycle)
        if len(witnesses) != len(result.get("cycles",[])):
            raise AssertionError("External solver emitted duplicate exact-period cycles")
        elapsed = perf_counter()-tick
        verification = perf_counter()-started
    if net.n-len(fixed) <= 16 and result["status"] not in ("worker_failed", "width_rejected"):
        table = BinaryTable.build(net,fixed)
        paths = table.exact_period(args.period)
        truth = set(paths.values())
        if not witnesses <= truth or result["status"] == "complete" and witnesses != truth:
            raise AssertionError("External solver and exhaustive reference differ")
        if result.get("complete_count") is not None and result["complete_count"] != len(truth):
            raise AssertionError("External solver count and exhaustive reference differ")
        if args.arm == "qiga":
            plan,_ = feedback_plan(net,fixed)
            target = 4*len(paths)/(1 << (len(plan.feedback)*args.period))
            if abs(result["residual_squared_norm"]-target) > 1e-8:
                raise AssertionError("QiGA residual norm disagrees with exhaustive reference")
        result["independent_exact_witness_count"] = len(truth)
    # Use the same packed little-endian witness encoding as the main study.
    result["cycles_packed_hex"] = [
        [np.packbits(state,bitorder="little").tobytes().hex() for state in cycle]
        for cycle in sorted(witnesses)]
    result.pop("cycles",None)
    return dict(result, case=case[0], model_sha256=digest, arm=args.arm, period=args.period,
                repetition=args.repetition, method_wall_s=elapsed, verify_s=verification,
                variables=net.n, fixed_inputs=net.clamped, witnesses=len(witnesses),
                python_peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case")
    parser.add_argument("arm",choices=("boolnet","fasp","qiga"))
    parser.add_argument("period",type=int,choices=(1,2,3))
    parser.add_argument("output",type=Path)
    parser.add_argument("--bbm",type=Path,required=True)
    parser.add_argument("--repetition",type=int,default=0)
    parser.add_argument("--boolnet-loading", choices=("symbolic","truth"), default="symbolic")
    args = parser.parse_args()
    registry = json.loads((DOCS/"registry.json").read_bytes())
    options = {case[0]:case for stage in ("pilot","expansion") for case in cases(registry,stage)}
    with args.output.open("x",encoding="utf-8") as stream:
        try:
            result = run(options[args.case],args)
        except subprocess.TimeoutExpired:
            result = dict(case=args.case,arm=args.arm,period=args.period,status="hard_timeout",
                          repetition=args.repetition,timeout_s=12)
        except (ValueError, RuntimeError, FileNotFoundError, TimeoutError, AssertionError) as error:
            result = dict(case=args.case,arm=args.arm,period=args.period,status="rejected_or_failed",
                          repetition=args.repetition,reason=f"{type(error).__name__}: {error}")
        json.dump(result,stream,separators=(",",":"))
        stream.write("\n")


if __name__ == "__main__":
    main()
