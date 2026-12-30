"""Cost-guided scheduling of exact local cuStateVec batches."""
from dataclasses import dataclass
from collections import Counter
from time import perf_counter

import numpy as np

from .native_batches import reversible_template
from .ross.grouped import grouped_circuit
from .ross.modular import Module, supports


@dataclass(frozen=True)
class Template:
    module: Module
    width: int
    gates: tuple
    depth: int
    level: int = 0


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


def calibrate(runner, wait=lambda: None):
    from scipy.optimize import nnls

    data = []
    wait()
    runner.run(np.arange(min(2, runner.max_batch(3))), 3, ((2, (0,), "x"),), (2,))
    for width in (4, 8, 12, 15):
        if (16 << width) > runner.block_bytes:
            continue
        for size in sorted({min(n,runner.max_batch(width)) for n in (1,32,256)}):
            for controls, count in ((1, 5), (min(5, width-1), 13), (min(2, width-1), 32)):
                gates = ((width-1, tuple(range(controls)), "x"),)*count
                ids = np.arange(size) % (1 << (width-1))
                wait()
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


def schedule(initial, runner, local, policy, coefficients, wait=lambda: None, *, batch_limit=512, force_pack=False):
    net, seed_groups, fallback, details = local
    if fallback:
        raise ValueError("Native schedules require complete exact X-family compilation")
    deps = supports(net)
    plans = []

    def options(outputs):
        lowering = net.alternatives.get(outputs[0])
        inputs = lowering.inputs if lowering else tuple(sorted(set().union(*(deps[i] for i in outputs))))
        module = Module(inputs, outputs)
        if lowering:
            from qiskit import QuantumCircuit

            circuit = QuantumCircuit(lowering.width)
            lowering.append(circuit, range(lowering.width))
            gates = reversible_template(circuit, 0, 0) if circuit.size() else ((len(inputs), (), "i"),)
            depth = circuit.depth()
        else:
            circuit = grouped_circuit(net, module, max_width=details["module_width_limit"])
            gates = reversible_template(circuit, len(inputs), len(outputs))
            depth = circuit.depth()-bool(inputs)
        template = Template(module, circuit.num_qubits, gates, max(depth, 1),
                            getattr(net, "levels", {}).get(outputs[0], 0))
        instances = (min(len(initial), 1 << len(inputs)) if any(i >= initial.shape[1] for i in inputs)
                     else len(np.unique(project(initial, inputs))))
        choices = []
        packable = instances>1 and template.width*2<=14 and (16 << (template.width*2))<=runner.block_bytes
        packing = ((2,) if force_pack else (1,2)) if packable and (force_pack or policy=="adaptive") else (1,)
        for pack in packing:
            cap = min(batch_limit, runner.max_batch(template.width*pack))
            for batch in sorted({min(cap, b) for b in ((32, 128, 512) if policy == "adaptive" else (128,))}):
                cost = features(template.width, gates, template.depth, len(outputs), instances, batch, pack)
                choices.append((float(cost @ coefficients), template, pack, batch, instances))
        return min(choices, key=lambda item: item[0])

    for group in seed_groups:
        wait()
        candidates = (tuple((i,) for i in group.outputs),) if policy == "singleton" else ((group.outputs,),)
        if policy == "adaptive":
            candidates = tuple(partitions(group.outputs))
        blocks = {block: options(block) for block in {b for choice in candidates for b in choice}}
        plans.extend(min(([blocks[b] for b in choice] for choice in candidates),
                         key=lambda entries: sum(item[0] for item in entries)))
    return sorted(plans, key=lambda plan: plan[1].level)


def transition(rows, plans, runner, held, wait):
    width = rows.shape[1]
    scratch = max((i+1 for _, template, _, _, _ in plans for i in template.module.outputs), default=width)-width
    source = np.pad(rows, ((0, 0), (0, scratch))) if scratch > 0 else rows
    result = np.empty_like(source)
    for _, template, pack, batch, _ in plans:
        wait()
        module, width, gates = template.module, template.width, template.gates
        ids, inverse = np.unique(project(source, module.inputs), return_inverse=True)
        output = np.empty(len(ids), dtype=np.int32)
        read = tuple(range(len(module.inputs), module.width))
        for offset in range(0, len(ids), pack*batch):
            wait()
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
        for index in module.outputs:
            if index >= rows.shape[1]:
                source[:, index] = result[:, index]
    for index, bit in held:
        result[:, index] = bit
    return result[:, :rows.shape[1]]


def deterministic(probabilities):
    index = np.argmax(probabilities, axis=1)
    selected = probabilities[np.arange(len(index)), index]
    if not np.all(np.isfinite(selected) & (abs(selected-1) <= 1e-9)) or not np.allclose(
            probabilities.sum(axis=1), 1, atol=1e-9, rtol=0):
        raise RuntimeError("Native circuit did not produce a deterministic marginal")
    return index


def prepare_discovery(network, local, initial, runner, validate, wait, stats):
    from .bnet_engine import ExecutionLimit

    started = perf_counter()
    coefficients = calibrate(runner, wait)
    stats["calibration_seconds"] = perf_counter()-started
    started = perf_counter()
    plans = schedule(initial, runner, local, "adaptive", coefficients, wait)
    stats["compilation_seconds"] = perf_counter()-started
    held = [(i, bit) for i,name in enumerate(network.names) if (bit := network.clamped.get(name)) is not None]
    targets = [target for _,template,_,_,_ in plans for target in template.module.outputs]
    if Counter(targets+[i for i,_ in held]) != Counter(range(getattr(local[0], "wires", network.n))):
        raise RuntimeError("Native execution requires one exact scheduled circuit per target or group")
    stats.update(gpu_rules=[network.names[i] for i in targets if i < network.n],
                 native_groups=len(plans), native_packed_groups=sum(pack>1 for _,_,pack,_,_ in plans),
                 max_wires=max(t.width*pack for _,t,pack,_,_ in plans),
                 compiled_gates=sum(len(t.gates) for _,t,_,_,_ in plans),
                 compiled_max_depth=max(t.depth for _,t,_,_,_ in plans),
                 compiled_cx=sum(len(controls)==1 for _,t,_,_,_ in plans for _,controls,_ in t.gates),
                 metadata=dict(device="GPU", method="native batched FP64 statevector",
                               cuStateVec_enable=True, custatevec_version=runner.cvs.get_version()))
    before = runner.stats.copy()

    def guard():
        wait()
        if runner.stats["batches"]-before["batches"] >= stats["budget"]:
            raise ExecutionLimit("Native GPU batch budget reached")

    def apply(rows):
        try:
            return validate(transition(rows, plans, runner, held, guard))
        finally:
            measured = {key:value-before[key] for key,value in runner.stats.items()}
            stats.update(circuits=measured["circuits"], gpu_jobs=measured["batches"],
                         gpu_seconds=sum(measured[f"device_{stage}_seconds"] for stage in ("basis","gate","readout")),
                         native_profile=measured, native_pool_reserved_bytes=runner.pool.total_bytes())

    return apply
