"""Matched archived-cohort experiments for native cuStateVec trajectory simulation."""
import argparse
from collections import Counter
from dataclasses import dataclass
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
from atlantis.quantum.native_batches import NativeBatches, reversible_template
from atlantis.quantum.ross.grouped import grouped_circuit
from atlantis.quantum.ross.modular import Module, supports


@dataclass(frozen=True)
class Template:
    module: Module
    width: int
    gates: tuple
    depth: int


def project(rows, inputs):
    # Little-endian integer basis labels, one per original input row.
    return rows[:, inputs] @ (1 << np.arange(len(inputs), dtype=np.uint32))


def partitions(outputs):
    if not outputs:
        yield ()
        return
    first, *tail = outputs
    for rest in partitions(tail):
        yield ((first,), *rest)
        for i, block in enumerate(rest):
            yield (*rest[:i], (first, *block), *rest[i+1:])


def shifted(gates, displacement):
    return tuple((target+displacement, tuple(g+displacement for g in controls), kind)
                 for target, controls, kind in gates)


def features(width, gates, depth, outcomes, instances, batch, pack=1):
    copies = (instances+pack-1)//pack
    jobs = (copies+batch-1)//batch
    packed_width = width*pack
    gates_work = sum((1 << packed_width)/(1 << len(controls)) for _, controls, _ in gates)*pack
    return np.array([jobs, instances/1000, jobs*len(gates)*pack/1000, jobs*depth/1000,
                     copies*(1 << packed_width)/1e6, copies*gates_work/1e6,
                     copies*(1 << (outcomes*pack))/1e6])


def calibrate(runner):
    from scipy.optimize import nnls

    data = []
    runner.run(np.array([0, 1]), 3, ((2, (0,), "x"),), (2,))
    for width in (4, 8, 12, 15):
        for size in (1, 32, min(256, runner.max_batch(width))):
            for controls, count in ((1, 5), (min(5, width-1), 13), (min(2, width-1), 32)):
                gates = ((width-1, tuple(range(controls)), "x"),)*count
                ids = np.arange(size) % (1 << (width-1))
                runner.run(ids, width, gates, (width-1,))
                samples = []
                for _ in range(3):
                    started = perf_counter()
                    runner.run(ids, width, gates, (width-1,))
                    samples.append(perf_counter()-started)
                data.append((features(width, gates, count, 1, size, size), float(np.median(samples))))
    matrix, times = map(np.asarray, zip(*data, strict=True))
    weights = 1/np.maximum(times, np.median(times)*.25)
    return nnls(matrix*weights[:, None], times*weights)[0]


def schedule(network, initial, runner, policy, coefficients):
    net, seed_groups, fallback, _ = _local_plan(network)
    if fallback or net.alternatives:
        raise ValueError("Native schedules require complete exact X-family compilation")
    deps = supports(net)
    plans = []

    def options(outputs):
        inputs = tuple(sorted(set().union(*(deps[i] for i in outputs))))
        module = Module(inputs, outputs)
        circuit = grouped_circuit(net, module)
        gates = reversible_template(circuit, len(inputs), len(outputs))
        depth = circuit.depth()-bool(inputs)
        template = Template(module, circuit.num_qubits, gates, max(depth, 1))
        instances = len(np.unique(project(initial, inputs)))
        choices = []
        for pack in (1, 2) if policy == "adaptive" and instances > 1 and template.width*2 <= 14 else (1,):
            cap = runner.max_batch(template.width*pack)
            for batch in sorted({min(cap, b) for b in ((32, 128, 512) if policy == "adaptive" else (128,))}):
                cost = features(template.width, gates, template.depth, len(outputs), instances, batch, pack)
                choices.append((float(cost @ coefficients), template, pack, batch, instances))
        return min(choices, key=lambda item: item[0])

    for group in seed_groups:
        candidates = (tuple((i,) for i in group.outputs),) if policy == "singleton" else ((group.outputs,),)
        if policy == "adaptive":
            candidates = tuple(partitions(group.outputs))
        blocks = {block: options(block) for block in {b for choice in candidates for b in choice}}
        plans.extend(min(([blocks[b] for b in choice] for choice in candidates),
                         key=lambda entries: sum(item[0] for item in entries)))
    return plans


def transition(rows, plans, runner, held, deadline):
    result = np.empty_like(rows)
    for _, template, pack, batch, _ in plans:
        if perf_counter() >= deadline:
            raise ExecutionLimit("Native trajectory deadline reached")
        module, width, gates = template.module, template.width, template.gates
        ids, inverse = np.unique(project(rows, module.inputs), return_inverse=True)
        output = np.empty(len(ids), dtype=np.int32)
        read = tuple(range(len(module.inputs), module.width))
        for offset in range(0, len(ids), pack*batch):
            if perf_counter() >= deadline:
                raise ExecutionLimit("Native trajectory deadline reached")
            subset = ids[offset:offset+pack*batch]
            if pack == 2:
                even = len(subset) & ~1
                if even:
                    labels = subset[:even:2] | (subset[1:even:2] << width)
                    probs = runner.run(labels, width*2, gates+shifted(gates, width), read+tuple(x+width for x in read))
                    chosen = deterministic(probs)
                    output[offset:offset+even:2] = chosen & ((1 << len(read))-1)
                    output[offset+1:offset+even:2] = chosen >> len(read)
                if even < len(subset):
                    output[offset+even] = deterministic(runner.run(subset[even:], width, gates, read))[0]
            else:
                output[offset:offset+len(subset)] = deterministic(runner.run(subset, width, gates, read))
        result[:, module.outputs] = (output[inverse, None] >> np.arange(len(read))) & 1
    for index, bit in held:
        result[:, index] = bit
    return result


def deterministic(probabilities):
    index = np.argmax(probabilities, axis=1)
    selected = probabilities[np.arange(len(index)), index]
    if not np.all(np.isfinite(selected) & (abs(selected-1) <= 1e-9)):
        raise RuntimeError("Native circuit did not produce a deterministic marginal")
    return index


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
    with NativeBatches(memory_mib=min(4096, device["free_mib"])) as runner:
        calibration_start = perf_counter()
        coefficients = calibrate(runner) if args.policy == "adaptive" else np.ones(7)
        calibration_seconds = perf_counter()-calibration_start
        started = perf_counter()
        plans = schedule(net, states, runner, args.policy, coefficients)
        compile_seconds = perf_counter()-started
        ready = perf_counter()
        positive_targets = [target for _,t,_,_,_ in plans for target in t.module.outputs]
        if Counter(chain(positive_targets, (key for key,_ in held))) != Counter(range(net.n)):
            raise RuntimeError("Every scheduled regulatory target must be assigned exactly once")
        for repeat in range(args.passes):
            before = runner.stats.copy()
            started = perf_counter()
            traced = archived_cycle_details(net, states, data["horizon"],
                  lambda rows: transition(rows, plans, runner, held, started+args.seconds), (ExecutionLimit,))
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
    value = dict(case=data["case"], condition=data["condition"], replicate=data["replicate"], starts=len(states),
                 condition_index=data["condition_index"],
                 initial_sha256=sha256(states.tobytes()).hexdigest(), policy=args.policy, device=device,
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
    args = parser.parse_args()
    if not 1 <= args.seconds <= 245 or not 1 <= args.passes <= 2:
        parser.error("Use one or two bounded trajectory passes")
    worker(args)


if __name__ == "__main__":
    main()
