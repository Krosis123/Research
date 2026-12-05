"""Advance one strict direct-GPU trajectory and atomically checkpoint verified history."""
import argparse
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Event, Thread
from time import perf_counter

import numpy as np

from atlantis.basin_trajectories import canonical
from atlantis.bnet import load_bnet
from atlantis.coverage import verify_proposals
from atlantis.quantum.bnet_engine import (
    BnetSettings, ExecutionUnavailable, _device, _encoding, _plan, _prepare_hybrid, _validate,
)
from tools.benchmark_direct_scaling import case_safe_export


def packed(row):
    return np.packbits(row).tobytes().hex()


def unpacked(keys, width):
    size = (width + 7)//8
    raw = b"".join(bytes.fromhex(key) for key in keys)
    if any(len(key) != 2*size for key in keys) or len(raw) != len(keys)*size:
        raise ValueError("Invalid checkpoint state width")
    rows = np.unpackbits(np.frombuffer(raw, dtype=np.uint8).reshape(len(keys), size), axis=1, count=width)
    if [packed(row) for row in rows] != keys:
        raise ValueError("Noncanonical checkpoint state encoding")
    return rows


def audit_history(network, initial, data, validate):
    keys = data["history"]
    if not 1 <= len(keys) <= 1025 or keys[0] != packed(initial[0]):
        raise ValueError("Checkpoint does not have the expected initial state and horizon")
    rows = validate(unpacked(keys, network.n))
    if not np.array_equal(network.step(rows[:-1]), rows[1:]):
        raise ValueError("Checkpoint contains a transition inconsistent with the original equations")
    if len(set(keys[:-1])) != len(keys)-1:
        raise ValueError("Checkpoint continued past a previous recurrence")
    first = {key: i for i, key in enumerate(keys[:-1])}.get(keys[-1])
    expected = certify_cycle(network, rows[first:-1], first) if first is not None else None
    if data["attractor"] != expected:
        raise ValueError("Checkpoint attractor or recurrence metadata does not match the trajectory")
    cursor = 0
    for chunk in data["chunks"]:
        end = chunk["end_update"]
        if (chunk["start_update"] != cursor or not cursor <= end < len(keys)
                or chunk["verified_updates"] != end-cursor or (end > cursor and not chunk["circuits"])):
            raise ValueError("Checkpoint chunk intervals do not cover the verified trajectory")
        cursor = end
    if cursor != len(keys)-1:
        raise ValueError("Checkpoint chunk history is incomplete")
    return rows


def certify_cycle(network, rows, first):
    names, rejected = verify_proposals(network, [rows])
    cycle = canonical(rows)
    if rejected or set(names) != {cycle}:
        raise RuntimeError("Independent attractor verification failed")
    return dict(transient=first, period=len(cycle), ordered_packed_states=list(cycle),
                sha256=sha256("\n".join(cycle).encode("ascii")).hexdigest())


def atomic_save(path, data):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            json.dump(data, tmp, indent=2)
            tmp.write("\n")
        except BaseException:
            tmp.close()
            temp.unlink(missing_ok=True)
            raise
    temp.replace(path)


def advance(network, identity, checkpoint, settings, target, limit, *, pack_width=0):
    _validate(network, settings)
    if settings.mode != "direct" or settings.allow_classical_rules or settings.starts != 1 or settings.audit_samples:
        raise ValueError("Resumable trajectories require one strict direct GPU start")
    if not 1 <= target <= 1024 or not 1 <= limit <= 60:
        raise ValueError("Use at most 1024 updates in chunks of up to 60")
    validate, draw = _encoding(network, settings.distribution)
    seed = np.random.SeedSequence(settings.seed).spawn(2)[0]
    initial = draw(np.random.default_rng(seed), 1, settings.distribution == "zero")
    data = (json.loads(checkpoint.read_text(encoding="utf-8")) if checkpoint.exists()
            else dict(identity=identity, history=[packed(initial[0])], attractor=None, chunks=[]))
    if identity != data["identity"]:
        raise ValueError("Checkpoint model fingerprint, initial law, seed or input configuration differs")
    started = perf_counter()
    rows = audit_history(network, initial, data, validate)
    replay_seconds = perf_counter()-started
    begin = len(rows)-1
    if data["attractor"] is not None or begin >= target:
        return data

    device = _device()
    memory = min(settings.memory_mib, device["free_mib"]) if device else settings.memory_mib
    started = perf_counter()
    plan, local, _ = _plan(network, settings, device, memory)
    if plan["rejection_reasons"] or plan["classical_rules"]:
        raise ExecutionUnavailable(", ".join(plan["rejection_reasons"]) + str(plan["classical_rules"]))
    plan_seconds = perf_counter()-started

    def wait():
        remaining = settings.timeout-(perf_counter()-started)
        if remaining <= 0:
            raise ExecutionUnavailable("Chunk deadline reached")
        return remaining

    stop = Event()
    samples = [device]

    def monitor():
        while not stop.wait(.2):
            readings = _device()
            if readings:
                samples.append(readings)

    observer = Thread(target=monitor, daemon=True)
    observer.start()
    stats = dict(circuits=0, budget=settings.circuit_budget, gpu_seconds=0., max_output_probability_error=0.)
    times = dict(verification=0., updates=0.)
    seen = {key: i for i, key in enumerate(data["history"])}
    reason = "chunk limit"
    try:
        transition = _prepare_hybrid(network, local, "direct", memory, validate, wait, stats,
                                     settings.direct_batch_size, pack_width=pack_width)
        current = rows[-1:]
        for _ in range(min(limit, target-begin)):
            before = perf_counter()
            following = transition(current)
            after = perf_counter()
            if not np.array_equal(following, network.step(current)):
                raise RuntimeError("GPU transition disagrees with the original equations")
            times["verification"] += perf_counter()-after
            times["updates"] += after-before
            key = packed(following[0])
            first = seen.get(key)
            if first is not None:
                data["attractor"] = certify_cycle(network, unpacked(data["history"][first:], network.n), first)
            seen[key] = len(data["history"])
            data["history"].append(key)
            current = following
            if data["attractor"] is not None:
                reason = "verified recurrence"
                break
        else:
            if len(data["history"])-1 == target:
                reason = "target horizon"
    except ExecutionUnavailable as error:
        reason = str(error)
    finally:
        stop.set()
        observer.join(timeout=3.5)
    end = len(data["history"])-1
    chunk = dict(start_update=begin, end_update=end, verified_updates=end-begin,
                 reason=reason, requested_target=target, settings=asdict(settings), pack_width=pack_width,
                 device=device["name"],
                 sampled_peak_gpu_mib=max(row["used_mib"] for row in samples),
                 sampled_peak_utilization=max(row["utilization"] for row in samples),
                 history_recheck_seconds=replay_seconds, plan_seconds=plan_seconds,
                 verification_seconds=times["verification"], transition_seconds=times["updates"],
                 wall_seconds=perf_counter()-started, aer=version("qiskit-aer-gpu"), qiskit=version("qiskit"), **stats)
    data["chunks"].append(chunk)
    atomic_save(checkpoint, data)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--target", type=int, choices=(128, 256, 512, 1024), default=256)
    parser.add_argument("--chunk", type=int, default=48)
    parser.add_argument("--seed", type=int, default=11807)
    parser.add_argument("--batch", type=int, default=64)
    parser.add_argument("--config", type=Path, help="Explicit BNET conditions instead of all referenced external bits zero")
    parser.add_argument("--case-safe-symbols", action="store_true")
    parser.add_argument("--width", type=int, default=25)
    parser.add_argument("--pack-width", type=int, choices=(0, 4, 6, 8, 10, 12), default=0)
    args = parser.parse_args()
    if not 1 <= args.chunk <= 60 or args.config and args.case_safe_symbols:
        parser.error("Use chunks of 1–60 updates and either a config or symbol relabelling")
    source_hash = sha256(args.model.read_bytes()).hexdigest()
    with TemporaryDirectory() as temporary:
        model = args.model
        symbols = {}
        if args.case_safe_symbols:
            model = Path(temporary) / args.model.name
            symbols, original = case_safe_export(args.model, model)
            if original != source_hash:
                raise ValueError("Source fingerprint changed during import")
        config = (json.loads(args.config.read_text(encoding="utf-8")) if args.config else
                  dict(inputs=dict.fromkeys(load_bnet(model).metadata["external_inputs"], 0)))
        network = load_bnet(model, **config)
        settings = BnetSettings(mode="direct", compiler="adaptive", starts=1, timeout=250, horizon=1024,
                                seed=args.seed, circuit_budget=50000, direct_batch_size=args.batch,
                                direct_alternative_width=args.width)
        identity = dict(source_sha256=source_hash, executable_sha256=network.metadata["source"]["sha256"],
                        state_order=[symbols.get(name, name) for name in network.names], config=config,
                        fixed_inputs={symbols.get(name, name): bit for name, bit in network.clamped.items()},
                        seed=args.seed, distribution=settings.distribution)
        result = advance(network, identity, args.checkpoint, settings, args.target, args.chunk,
                         pack_width=args.pack_width)
    print(json.dumps(dict(updates=len(result["history"])-1,
                          reason=result["chunks"][-1]["reason"] if result["chunks"] else None,
                          transient=result["attractor"]["transient"] if result["attractor"] else None,
                          period=result["attractor"]["period"] if result["attractor"] else None)), flush=True)
    if result["attractor"] or len(result["history"])-1 >= args.target:
        return 0
    return int(result["chunks"][-1]["reason"] != "chunk limit")


if __name__ == "__main__":
    raise SystemExit(main())
