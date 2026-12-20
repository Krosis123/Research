"""Fixed-horizon trajectories with paired starts and full-state replay."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import resource
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

import numpy as np

from attractor_benchmark_panel import DOCS, cases, normalized_bnet, source
from atlantis.basin_trajectories import canonical
from atlantis.coverage import verify_proposals
from atlantis.quantum.bnet_engine import BnetSettings, _device, _plan, _prepare_hybrid, _unpack
from benchmark_bnet_competitive import Monitor, classical_tables, cuda_boolean

ARMS = ("scalar", "vector", "cpu-tables", "cuda", "cubewalkers",
        "direct-anf", "direct-adaptive", "direct-packed", "quantum-tables")


def build(network, arm, batch, horizon, stats, cube_block):
    if arm == "scalar":
        return lambda rows: np.concatenate([network.step(row.copy()) for row in rows]), None
    if arm == "vector":
        return network.step, None
    gpu = None if arm == "cpu-tables" else _device()
    if arm != "cpu-tables" and (not gpu or gpu["free_mib"] < 1):
        raise ValueError("No admitted NVIDIA GPU")
    memory = min(4096, gpu["free_mib"]) if gpu else 4096
    if arm == "cuda":
        return cuda_boolean(network, memory, batch)
    if arm == "cubewalkers":
        import cupy as cp
        from cubewalkers.parser import bnet2rawkernel
        from cubewalkers.simulation import simulate_ensemble
        from cubewalkers.update_schemes import synchronous

        pool = cp.get_default_memory_pool()
        pool.set_limit(size=memory*1024**2)
        if (horizon+5)*network.n*batch*8 > memory*1024**2:
            raise ValueError("CubeWalkers history exceeds the memory budget")
        fixed = {network.index(name): value for name, value in network.clamped.items()}
        kernel, names, _ = bnet2rawkernel(normalized_bnet(network, fixed).split("\n", 1)[1], "benchmark_walkers")
        into = [int(name[1:]) for name in names]
        out = np.argsort(into)
        kernel.compile()

        def trace(initial):
            d_initial = cp.asarray(np.ascontiguousarray(initial[:, into].T), dtype=cp.bool_)
            path = simulate_ensemble(kernel, network.n, horizon, batch,
                                     initial_states=d_initial, maskfunction=synchronous,
                                     threads_per_block=(cube_block, cube_block))
            return cp.asnumpy(path).transpose(0, 2, 1)[:, :, out].astype(np.uint8)

        return trace, pool
    mode = "direct" if arm.startswith("direct") else "tables"
    settings = BnetSettings(mode=mode, compiler="anf" if arm == "direct-anf" else "adaptive",
                            starts=batch, horizon=horizon, memory_mib=memory, circuit_budget=30000)
    plan, local, _ = _plan(network, settings, gpu or {"free_mib": 4096}, memory)
    if arm == "cpu-tables":
        stats["declared_cpu_fallback_rules"] = len(local[2])
        return classical_tables(network, local[1], local[2]), None
    if plan["rejection_reasons"] or local[2]:
        raise ValueError(f"Strict GPU plan rejected: {plan['rejection_reasons']}; {len(local[2])} fallback rules")
    deadline = perf_counter()+235

    def remaining():
        seconds = deadline-perf_counter()
        if seconds <= 0:
            raise TimeoutError("Quantum path reached its deadline")
        return seconds

    step = _prepare_hybrid(network, local, mode, memory, lambda output: output, remaining, stats,
                           pack_width=12 if arm == "direct-packed" else 0)
    return step, None


def trajectory(step, initial, horizon):
    values = [initial.copy()]
    for _ in range(horizon):
        values.append(step(values[-1].copy()))
    return np.asarray(values)


def outcomes(network, history):
    occurrences = Counter()
    transients = []
    for path in history.transpose(1, 0, 2):
        seen = {}
        for t, state in enumerate(path):
            key = state.tobytes()
            if key in seen:
                first = seen[key]
                occurrences[canonical(path[first:t])] += 1
                transients.append(first)
                break
            seen[key] = t
        else:
            transients.append(None)
    cycles, rejected = verify_proposals(network, [_unpack(key, network.n) for key in occurrences])
    assert not rejected and set(occurrences) == set(cycles)
    return dict(cycles=[dict(orbit=key, period=len(key), starts=count)
                        for key, count in sorted(occurrences.items())],
                transient_lengths=transients, unresolved=transients.count(None))


def run(case, args):
    with TemporaryDirectory() as tmp:
        network, digest = source(case, args.bbm, Path(tmp))
    states = np.random.default_rng(args.seed).integers(0, 2, size=(args.starts, network.n), dtype=np.uint8)
    for name, value in network.clamped.items():
        states[:, network.index(name)] = value
    stats = dict(circuits=0, budget=30000, max_wires=0, compiled_gates=0, compiled_cx=0,
                 gpu_rules=[], gpu_seconds=0., compilation_seconds=0., max_output_probability_error=0.)
    arm = args.arm
    cpu = process_time()
    began = perf_counter()
    gpu_arm = arm not in ("vector", "scalar", "cpu-tables")
    with Monitor(gpu_arm) as monitor:
        update, pool = build(network, arm, len(states), args.horizon, stats, args.cube_block)
        setup = perf_counter()-began
        histories = []
        passes = []
        for name in ("first", "warm"):
            tick = perf_counter()
            before = stats["circuits"]
            path = update(states) if arm == "cubewalkers" else trajectory(update, states, args.horizon)
            passes.append(dict(name=name, seconds=perf_counter()-tick, circuits=stats["circuits"]-before))
            histories.append(path)
    timing = perf_counter()-began
    cpu_timing = process_time()-cpu
    verify = perf_counter()
    expected = trajectory(network.step, states, args.horizon)
    for path in histories:
        np.testing.assert_array_equal(path, expected)
    verified = outcomes(network, histories[0])
    return dict(case=case[0], arm=arm, variables=network.n, model_sha256=digest, starts=args.starts,
                horizon=args.horizon, seed=args.seed, cube_block=args.cube_block if arm == "cubewalkers" else None,
                initial_sha256=sha256(states.tobytes()).hexdigest(),
                trajectory_sha256=sha256(expected.tobytes()).hexdigest(), fixed_inputs=network.clamped,
                status="passed", method_wall_s=timing, cpu_s=cpu_timing,
                preparation_s=setup, passes=passes, verified=verified,
                verification_s=perf_counter()-verify,
                peak_process_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                device_pool_reserved_bytes=pool.total_bytes() if pool else None,
                **stats, **monitor.report())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case")
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("output", type=Path)
    parser.add_argument("--bbm", type=Path, default=Path("."))
    parser.add_argument("--starts", type=int, choices=(1, 8, 32, 128), default=8)
    parser.add_argument("--horizon", type=int, choices=(8, 16, 32), default=8)
    parser.add_argument("--seed", type=int, default=9517)
    parser.add_argument("--cube-block", type=int, choices=(16, 32), default=32)
    args = parser.parse_args()
    registry = json.loads((DOCS/"registry.json").read_bytes())
    all_cases = {case[0]: case for stage in ("pilot", "expansion") for case in cases(registry, stage)}
    with args.output.open("x", encoding="utf-8") as stream:
        try:
            record = run(all_cases[args.case], args)
        except (ValueError, RuntimeError, TimeoutError, ImportError) as error:
            record = dict(status="rejected_or_failed", reason=f"{type(error).__name__}: {error}",
                          case=args.case, arm=args.arm, starts=args.starts, horizon=args.horizon, seed=args.seed)
        json.dump(record, stream, separators=(",", ":"))
        stream.write("\n")


if __name__ == "__main__":
    main()
