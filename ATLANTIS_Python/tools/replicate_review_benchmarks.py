"""Repeat central benchmarks in fresh processes, with a fixed upper time limit."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

ARMS = {
    "affine20": ("gpu_oracle", "reduced_enumeration"),
    "sink7": ("terminal", "vector_cpu"),
    "cancer183": ("tables", "cpu_tables", "vector_cpu"),
}


def affine(arm):
    from benchmark_general_period import dense_backend, plan_for
    from benchmark_reduced_trace import affine_product, reduced_reference, run_dense
    from atlantis.quantum.ross.reduced_trace import reduce_trace, reduced_phase

    started = perf_counter()
    plan, _ = plan_for(affine_product())
    reduction = reduce_trace(plan, 20)
    if arm == "reduced_enumeration":
        answer = reduced_reference(reduction)
        assert answer["marked"] == 60 and len(answer["cycles"]) == 3
        return dict(protocol_seconds=perf_counter() - started, reference=answer)
    build, profile = reduced_phase(reduction)
    result = run_dense(build, reduction.width, profile, reduction.verify, dense_backend())
    assert result["status"] == "executed" and result["marked_count"] == 60
    assert len(result["verified_cycles"]) == 3
    return dict(protocol_seconds=perf_counter() - started, **result)


def sink(arm, seed):
    import numpy as np
    from atlantis.basin_trajectories import batch_cycle_details
    from atlantis.coverage import verify_proposals
    from atlantis.quantum.bnet_engine import _unpack
    from atlantis.quantum.ross.terminal_oracle import symbolic_terminal
    from benchmark_general_period import dense_backend
    from benchmark_rare_basin_search import PROPOSALS, VERIFY_H, Sampler, design, prepared, trial

    started = perf_counter()
    with TemporaryDirectory() as temporary:
        cfg = design("sink7", temporary)
        net = cfg.network
        n, starts, frozen, known, _ = prepared(net)
        if arm == "terminal":
            oracle, _ = symbolic_terminal(net, cfg.horizon, frozen)
            sampler = Sampler(oracle, n, dense_backend())
            rows = trial(net, starts, n, known, cfg.horizon, seed, arm, sampler=sampler, charge=2)
            first = next((row["proposal"] for row in rows if row["novel"]), None)
            observed = {row["cycle"] for row in rows}
            details = dict(events=rows, circuits=sampler.profile)
        else:
            labels = np.random.default_rng(seed).integers(1 << n, size=PROPOSALS)
            cycles, _, entries = batch_cycle_details(net, starts(labels), VERIFY_H)
            observed = set(cycles)
            good, rejected = verify_proposals(net, [_unpack(c, net.n) for c in observed if c])
            assert not rejected and set(good) == observed
            first = next((i for i, cycle in enumerate(cycles, 1) if cycle != known), None)
            details = dict(labels=labels.tolist(), cycles=cycles, transients=entries)
        assert observed <= {("00",), ("fe",)}
        return dict(protocol_seconds=perf_counter() - started, first_verified_novel=first, **details)


def cancer(arm, model):
    from hashlib import sha256
    import numpy as np
    from atlantis.bnet import load_bnet
    from atlantis.quantum.bnet_engine import _encoding
    from benchmark_bnet_competitive import run_method

    digest = sha256(model.read_bytes()).hexdigest()
    if digest != "525f0d1d5429ef0a7eafc2d56705e90bb7d2d9434fddca8bda772d245312fa58":
        raise ValueError("Unexpected cancer183 export")
    started = perf_counter()
    raw = load_bnet(model)
    fixed = dict.fromkeys(raw.metadata["external_inputs"], 0)
    network = load_bnet(model, inputs=fixed)
    validate, draw = _encoding(network, "boolean")
    seed, _ = np.random.SeedSequence(8317).spawn(2)
    initial = draw(np.random.default_rng(seed), 1)
    result, observations, _ = run_method(network, SimpleNamespace(limit=110, horizon=64),
                                         arm, initial, validate)
    assert observations[0][0] is not None
    return dict(protocol_seconds=perf_counter() - started, observations=observations,
                start_sha256=sha256(initial.tobytes()).hexdigest(), fixed_inputs=fixed,
                model_sha256=digest, initial=initial.tolist(), seed=8317, **result)


def worker(case, arm, seed, model):
    if case == "affine20":
        return affine(arm)
    if case == "sink7":
        return sink(arm, seed)
    return cancer(arm, model)


def campaign(args):
    with args.output.open("x", encoding="utf-8") as stream:
        for case in args.cases:
            for index in range(args.runs):
                # Rotate method order to mitigate machine drift. No simulator or
                # compiled circuit is shared across processes.
                arms = ARMS[case]
                offset = index % len(arms)
                for arm in arms[offset:] + arms[:offset]:
                    seed = 51000 + index
                    cmd = [sys.executable, str(Path(__file__).resolve()), str(args.output),
                           "--worker", case, arm, "--seed", str(seed)]
                    if args.model is not None:
                        cmd += ["--model", str(args.model)]
                    started = perf_counter()
                    try:
                        reply = subprocess.run(cmd, capture_output=True, text=True, timeout=150)
                        payload = (json.loads(reply.stdout) if reply.returncode == 0 else
                                   dict(error=reply.stderr[-2500:], status="failed"))
                    except subprocess.TimeoutExpired:
                        payload = dict(status="timeout", error="150-second worker deadline")
                    row = dict(case=case, arm=arm, repetition=index + 1, trial_seed=seed,
                               process_seconds=perf_counter() - started,
                               **payload)
                    row.setdefault("status", "verified")
                    stream.write(json.dumps(row, separators=(",", ":")) + "\n")
                    stream.flush()
                    print(case, arm, index + 1, row["status"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--runs", type=int, choices=range(1, 11), default=10)
    parser.add_argument("--cases", nargs="+", choices=ARMS, default=list(ARMS))
    parser.add_argument("--worker", nargs=2, metavar=("CASE", "ARM"))
    parser.add_argument("--seed", type=int, default=51000)
    args = parser.parse_args()
    if not args.worker and "cancer183" in args.cases and args.model is None:
        parser.error("--model is required for cancer183")
    if args.worker:
        print(json.dumps(worker(*args.worker, args.seed, args.model), separators=(",", ":")))
    else:
        campaign(args)


if __name__ == "__main__":
    main()
