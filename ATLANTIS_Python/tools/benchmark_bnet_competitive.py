"""Compare BNET trajectories with shared inputs, starts, horizons and audit draws."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from threading import Event, Thread
from time import perf_counter
from types import SimpleNamespace

import numpy as np
import psutil

from atlantis.basin_trajectories import batch_cycle_details
from atlantis.bnet import load_bnet
from atlantis.coverage import Stratum, audit, verify_proposals
from atlantis.quantum.bnet_engine import (
    BnetSettings, _device, _encoding, _plan, _prepare_hybrid, _unpack,
)
from atlantis.quantum.ross.modular import step as grouped_step
from audit_bnet_reproducibility import threshold_groups

METHODS = ("scalar", "cpu_tables", "cpu_vector", "cuda_boolean", "direct", "tables")


def classical_tables(network, modules, fallback):
    tables = []
    fixed = [(network.index(name), bit) for name, bit in network.clamped.items()]
    fixed_one = [i for i, bit in fixed if bit]
    for module in modules:
        labels = np.arange(1 << len(module.inputs))
        table = np.empty(len(labels), dtype=np.int_)
        for start in range(0, len(labels), 256):
            window = labels[start:start+256]
            states = np.zeros((len(window), network.n), dtype=np.uint8)
            states[:, module.inputs] = (window[:, None] >> np.arange(len(module.inputs))) & 1
            states[:, fixed_one] = 1
            outputs = np.zeros(len(window), dtype=np.int_)
            for j, target in enumerate(module.outputs):
                outputs |= np.asarray(network.rules[target].evaluate(states), dtype=np.int_) << j
            table[start:start+len(window)] = outputs
        tables.append(table)
    def transition(rows):
        output = grouped_step(rows, modules, tables)
        for target in fallback:
            output[:, target] = network.rules[target].evaluate(rows)
        for i, bit in fixed:
            output[:, i] = bit
        return output

    return transition


CUDA_SOURCE = """
extern "C" __global__ void bnet(
    const unsigned char* old, unsigned char* out, unsigned char* scratch,
    const int* commands, const int* offsets, const int* outputs,
    int width, int steps, int batch) {
  int id = blockIdx.x * blockDim.x + threadIdx.x;
  if (id >= width * batch) return;
  int row = id / width;
  int gene = id % width;
  unsigned char* work = scratch + row * steps;
  for (int i = offsets[gene]; i < offsets[gene + 1]; ++i) {
    int op = commands[i * 3], a = commands[i * 3 + 1], b = commands[i * 3 + 2];
    if (op == 0) work[i] = old[row * width + a];
    else if (op == 1) work[i] = a;
    else if (op == 2) work[i] = 1 ^ work[a];
    else if (op == 3) work[i] = work[a] & work[b];
    else if (op == 4) work[i] = work[a] | work[b];
    else work[i] = work[a] ^ work[b];
  }
  out[id] = work[outputs[gene]];
}
"""


def cuda_boolean(network, memory, batch):
    import cupy as cp

    codes = dict(zip(("input", "constant", "!", "&", "|", "^"), range(6), strict=True))
    commands, offsets, outputs = [], [0], []
    for name, rule in zip(network.names, network.rules, strict=True):
        base = len(commands)
        if name in network.clamped:
            commands.append((1, network.clamped[name], 0))
            outputs.append(base)
        else:
            for operation, first, *rest in rule.instructions:
                a = first if operation in ("input", "constant") else first+base
                b = rest[0]+base if rest else 0
                commands.append((codes[operation], a, b))
            outputs.append(base+rule.result)
        offsets.append(len(commands))
    budget = memory*1024**2
    if (len(commands)+2*network.n)*batch + len(commands)*12 > budget:
        raise ValueError("CUDA Boolean buffers exceed working memory budget")
    cp.cuda.Device(0).use()
    pool = cp.cuda.MemoryPool()
    pool.set_limit(size=budget)
    with cp.cuda.using_allocator(pool.malloc):
        commands_device, offsets_device, outputs_device = (
            cp.asarray(values, dtype=np.int32) for values in (commands, offsets, outputs))
        scratch = cp.empty((batch, len(commands)), dtype=np.uint8)
        kernel = cp.RawKernel(CUDA_SOURCE, "bnet")
        kernel.compile()

    def transition(rows):
        with cp.cuda.using_allocator(pool.malloc):
            old = cp.asarray(np.ascontiguousarray(rows))
            out = cp.empty_like(old)
            kernel(((rows.size+127)//128,), (128,),
                   (old, out, scratch, commands_device, offsets_device, outputs_device,
                    np.int32(network.n), np.int32(len(commands)), np.int32(len(rows))))
            return cp.asnumpy(out)

    return transition, pool


class Monitor:
    """Sample current process RSS and device-wide memory during each method."""
    def __init__(self, gpu):
        self.process = psutil.Process()
        self.rss = []
        self.device = []
        self.stop = Event()
        self.gpu = gpu
        self.thread = Thread(target=self.sample, daemon=True)

    def sample(self):
        while not self.stop.is_set():
            self.rss.append(self.process.memory_info().rss)
            if self.gpu:
                reading = _device()
                if reading:
                    self.device.append(reading["used_mib"])
            self.stop.wait(.05)

    def __enter__(self):
        self.rss.append(self.process.memory_info().rss)
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join()

    def report(self):
        return dict(cpu_rss_first_bytes=self.rss[0], cpu_rss_peak_bytes=max(self.rss),
                    gpu_used_first_mib=self.device[0] if self.device else None,
                    gpu_used_peak_mib=max(self.device, default=None))


def run_method(network, args, method, initial, validate):
    deadline = perf_counter()+args.limit
    started = perf_counter()
    stats = dict(circuits=0, budget=30000, max_wires=0, compiled_gates=0, compiled_cx=0,
                 gpu_rules=[], gpu_seconds=0., compilation_seconds=0.)
    pool = None

    def wait():
        remaining = deadline-perf_counter()
        if remaining <= 0:
            raise RuntimeError("Method deadline reached")
        return remaining

    with Monitor(method in ("cuda_boolean", "direct", "tables")) as monitor:
        if method in ("cpu_tables", "direct", "tables"):
            is_gpu = method != "cpu_tables"
            device = _device() if is_gpu else {"free_mib": 4096}
            memory = min(4096, device["free_mib"]) if device else 4096
            settings = BnetSettings(mode=method if is_gpu else "tables", allow_classical_rules=True)
            plan, local, _ = _plan(network, settings, device, memory)
            if is_gpu and plan["rejection_reasons"]:
                raise RuntimeError("; ".join(plan["rejection_reasons"]))
            stats["classical_rules"] = plan["classical_rules"]
            stats["structural_plan"] = {key: plan[key] for key in (
                "largest_scc", "feedback_candidate_size", "max_fanin", "max_two_tick_cone", "local_anf_terms")}
            if method == "cpu_tables":
                transition = classical_tables(network, local[1], local[2])
            else:
                transition = _prepare_hybrid(network, local, method, memory, validate, wait, stats)
        elif method == "cuda_boolean":
            device = _device()
            if not device or device["free_mib"] < 1:
                raise RuntimeError("CUDA Boolean evaluator requires available GPU memory")
            transition, pool = cuda_boolean(network, min(4096, device["free_mib"]), len(initial))
        elif method == "scalar":
            def transition(rows):
                return np.concatenate([network.step(row.copy()) for row in rows])
        else:
            transition = network.step
        setup = perf_counter()-started

        def checked(rows):
            wait()
            return validate(transition(rows))

        proxy = SimpleNamespace(names=network.names, clamped=network.clamped, step=checked)
        passes = []
        for label in ("cold_trajectory", "warm_trajectory"):
            before = perf_counter()
            original_circuits = stats["circuits"]
            cycles, updates, entries = batch_cycle_details(proxy, initial, args.horizon)
            duration = perf_counter()-before
            passes.append(dict(pass_name=label, seconds=duration, updates=updates,
                               updates_per_second=updates/max(duration, 1e-12),
                               starts_per_second=len(initial)/max(duration, 1e-12),
                               circuits=stats["circuits"]-original_circuits))
            if label == "cold_trajectory":
                cold = cycles, entries
        assert cold == (cycles, entries)
        counts = Counter(cycle for cycle in cycles if cycle is not None)
        candidates = [_unpack(cycle, network.n) for cycle in counts]
        checked_cycles, rejected = verify_proposals(network, candidates)
        assert not rejected and set(checked_cycles) == set(counts)
        work = dict(preprocessing_seconds=setup, cold_end_to_end_seconds=setup+passes[0]["seconds"],
                    passes=passes, transient_lengths=entries, unresolved=cycles.count(None),
                    attractors=[dict(canonical=key, period=len(key), starts=count) for key,count in counts.items()],
                    cuda_boolean_pool_reserved_bytes=pool.total_bytes() if pool else None, **stats)
    return dict(work, **monitor.report()), (cycles, entries), candidates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("--law", choices=("boolean", "threshold"), required=True)
    parser.add_argument("--methods", nargs="+", choices=METHODS, default=METHODS)
    parser.add_argument("--starts", type=int, default=2)
    parser.add_argument("--audit-starts", type=int, default=256)
    parser.add_argument("--horizon", type=int, default=64)
    parser.add_argument("--seed", type=int, default=8317)
    parser.add_argument("--limit", type=int, default=110)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw = load_bnet(args.model)
    fixed = dict.fromkeys(raw.metadata["external_inputs"], 0)
    groups = threshold_groups(raw.names) if args.law == "threshold" else ()
    network = load_bnet(args.model, inputs=fixed, threshold_groups=groups)
    validate, draw = _encoding(network)
    discovery_seed, audit_seed = np.random.SeedSequence(args.seed).spawn(2)
    initial = draw(np.random.default_rng(discovery_seed), args.starts)
    expected = None
    started = perf_counter()
    candidates = None
    rows = []
    for method in args.methods:
        try:
            result, observations, found = run_method(network, args, method, initial, validate)
            if expected is None:
                expected, candidates = observations, found
            assert observations == expected, f"{method} disagreed on cycle identity, transient or censoring"
            result["status"] = "verified"
        except (ImportError, RuntimeError, ValueError) as error:
            result = dict(status="failed", reason=str(error))
        result["method"] = method
        rows.append(result)
        print(args.model.name, args.law, method, result["status"], result.get("reason", ""), flush=True)
    certificate = None
    if candidates is not None:
        classical = SimpleNamespace(**vars(network), n=network.n,
                                   step=lambda rows: validate(network.step(rows)),
                                   require_resolved_rules=network.require_resolved_rules)
        certificate = audit(classical, candidates, [Stratum(args.law, 1., args.audit_starts, 1., draw)],
                            np.random.default_rng(audit_seed), horizon=args.horizon)
    record = dict(provenance=network.metadata["source"], variables=network.n, law=args.law, fixed_inputs=fixed,
                  horizon=args.horizon, seed=args.seed, starts=initial.tolist(), state_order=network.names,
                  start_sha256=sha256(initial.tobytes()).hexdigest(), methods=rows, shared_independent_audit=certificate,
                  comparison_seconds=perf_counter()-started)
    args.output.write_text(json.dumps(record, indent=2, default=str)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
