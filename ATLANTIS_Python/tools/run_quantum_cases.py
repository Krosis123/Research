"""Rebuild exact portable case inputs, or execute a bounded sequential GPU suite."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import resource
import shutil
import subprocess
import sys
from time import perf_counter, process_time

import numpy as np

from atlantis.quantum.bnet_engine import BnetSettings
from replicate_atlantis_cases import decimal_to_binary, load_case, load_states, table, write_bnet


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, default=str)+"\n", encoding="utf-8")


def case_list():
    for case, count in enumerate((1, 8, 5, 17), start=1):
        for condition in range(count):
            for replicate in (range(1, 4) if case > 2 else (2,)):
                yield case, condition, replicate


def prepare(bundle, references):
    bundle.mkdir(parents=True, exist_ok=True)
    items = []

    def entry(path):
        return {"path": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}

    for case, condition, replicate in case_list():
        spec = load_case(case, condition, replicate, 0)
        key = f"case{case}-{condition:02}-r{replicate}"
        model = bundle / f"case{case}-{condition:02}.bnet"
        if not model.exists():
            write_bnet(spec.model, model, anf=True)
            fixed = {f"v{spec.model.index(name)}" for name in spec.model.clamped}
            lines = model.read_text(encoding="utf-8").splitlines()
            model.write_text("\n".join(line.split(",", 1)[0]+"," if line.split(",", 1)[0] in fixed
                                       else line for line in lines)+"\n", encoding="utf-8")
        stem = f"case{case}-archived-r{replicate}" if case > 2 else f"case{case}-exhaustive"
        statefile = bundle / f"{stem}.npz"
        if not statefile.exists():
            original = load_states(spec.start_path, spec.model.n) if spec.start_path else spec.states
            np.savez_compressed(statefile, states=np.packbits(original, axis=1))
        fate = bundle / f"case{case}-fates.csv"
        shutil.copyfile(spec.fate_path, fate)
        filename = (f"case{case}-cpu-{condition}-rep{replicate}.json" if case > 2
                    else f"case2-cpu-{condition}.json" if case == 2 else "case1-cpu.json")
        archived = json.loads((references / filename).read_text(encoding="utf-8-sig"))
        digest = sha256(spec.states.tobytes()).hexdigest()
        if digest != archived["initial_sha256"]:
            raise ValueError(f"Original start fingerprint changed in {key}")
        ref = bundle / f"{key}-reference.json"
        ref.write_text(json.dumps({name: archived[name] for name in
                                   ("attractors", "unresolved", "fate_counts", "transients")},
                                  separators=(",", ":"))+"\n", encoding="utf-8")
        manifest = bundle / f"{key}.json"
        write_json(manifest, dict(schema="atlantis-original-cohort-v1", case=case, condition=spec.condition,
                                condition_index=condition, replicate=replicate, starts=len(spec.states),
                                horizon=200, node_names=spec.model.names,
                                initial_sha256=digest, model=entry(model), states=entry(statefile),
                                fates=entry(fate), reference=entry(ref),
                                archive=spec.start_path.name if spec.start_path else "exhaustive",
                                fixed_inputs={f"v{spec.model.index(name)}": value
                                              for name, value in spec.model.clamped.items()}))
        items.append(dict(case=case, condition=spec.condition, replicate=replicate, manifest=manifest.name))
    write_json(bundle/"CATALOG.json", items)


def verify_bundle(bundle, output):
    from atlantis.bnet_archive import load_archive

    tested = set()
    rows = []
    for item in json.loads((bundle/"CATALOG.json").read_text(encoding="utf-8")):
        data, network, starts, _, reference = load_archive(bundle/item["manifest"])
        total = sum(attractor["count"] for attractor in reference["attractors"]) + reference["unresolved"]
        if total != len(starts):
            raise ValueError("Reference basin counts and unresolved starts do not match the cohort")
        number, condition = data["case"], data["condition_index"]
        key = (number, condition)
        checked = 0
        if key not in tested:
            original = load_case(number, condition, data["replicate"], 1).model
            fixed = {original.index(name): value for name, value in original.clamped.items()}
            for target, rule in enumerate(network.rules):
                if rule is None:
                    if fixed[target] != network.clamped[network.names[target]]:
                        raise ValueError("Transformed fixed setting does not match the original model")
                    continue
                sources, values = table(original, target)
                local = (decimal_to_binary(np.arange(len(values)), len(sources)) if sources
                         else np.empty((1, 0), dtype=np.uint8))
                agree = np.ones(len(values), dtype=bool)
                for i, source in enumerate(sources):
                    if source in fixed:
                        agree &= local[:, i] == fixed[source]
                states = np.zeros((sum(agree), original.n), dtype=np.uint8)
                states[:, sources] = local[agree]
                got = np.broadcast_to(rule.evaluate(states), len(states))
                np.testing.assert_array_equal(got, values[agree], err_msg=f"{item['manifest']}, target {target}")
                checked += len(got)
            tested.add(key)
        rows.append(dict(**item, starts=len(starts), initial_sha256=data["initial_sha256"],
                         reference_count=len(reference["attractors"]), checked_truth_table_rows=checked))
    write_json(output, rows)
    print(f"{len(rows)} verified cohorts; {len(tested)} models; "
          f"{sum(row['checked_truth_table_rows'] for row in rows):,} exact local rule rows")


def profile_first_update(bundle, output):
    from atlantis.bnet_archive import load_archive
    from atlantis.quantum.bnet_engine import _local_plan, _split_diverse_groups
    from atlantis.quantum.ross.grouped import shared_terms

    rows = []
    cache = {}
    for item in json.loads((bundle/"CATALOG.json").read_text(encoding="utf-8")):
        data, network, starts, _, _ = load_archive(bundle/item["manifest"])
        key = data["model"]["sha256"]
        if key not in cache:
            local = _local_plan(network)
            net, modules, fallback, profile = local
            if fallback:
                raise ValueError("Expected strict local compilation for the case bundle")
            reuse = [shared_terms(net, module) if module.width < 16 else [] for module in modules]
            unconditioned = _local_plan(network, retain_fixed_controls=True)
            cache[key] = local, reuse, unconditioned[-1], len(unconditioned[2])
        local, reuse, retained, retained_fallback = cache[key]
        _, modules, _, folded = local
        split = {}
        _split_diverse_groups(local, starts, split)
        packed = active_width = batch_instances = count = max_width = 0
        for module, terms in zip(modules, reuse, strict=True):
            width = module.width + bool(terms)
            max_width = max(width, max_width)
            if module.inputs:
                inputs = starts[:, module.inputs]
                powers = 1 << np.arange(len(module.inputs)-1, -1, -1, dtype=np.uint32)
                instances = len(np.unique(inputs @ powers))
            else:
                instances = 1
            count += instances
            for _ in range(instances):
                if not active_width or active_width+width > 12:
                    packed += 1
                    active_width = width
                else:
                    active_width += width
                batch_instances += 1
                if batch_instances == 128:
                    active_width = batch_instances = 0
        rows.append(dict(**item, variables=network.n, starts=len(starts),
                         dynamic_rules=network.n-len(network.clamped), modules=len(modules),
                         first_update_local_instances=count, first_update_packed_circuits=packed,
                         max_template_width=max_width, scratch_using_modules=sum(map(bool, reuse)),
                         scratch_shared_terms=sum(map(len, reuse)),
                         **split,
                         folded_anf_terms=folded["local_anf_terms"],
                         retained_anf_terms=retained["local_anf_terms"],
                         retained_fixed_controls=retained["fixed_input_controls"],
                         retained_fallback=retained_fallback))
    write_json(output, rows)


def worker(args):
    from atlantis.bnet_archive import load_archive, read_case, run_archive
    from atlantis.quantum.bnet_engine import plan_bnet, run_bnet

    case = read_case(args.manifest)
    before, cpu = perf_counter(), process_time()
    settings = BnetSettings(mode=args.mode, timeout=args.seconds, direct_pack_width=args.pack,
                           direct_batch_size=args.batch, circuit_budget=50000, period=args.period,
                           direct_fusion_threshold=args.fusion, direct_packed_keys=args.packed_keys,
                           direct_split_diverse_groups=args.split, starts=args.proposals)
    try:
        if args.mode == "direct":
            result = run_archive(args.manifest, settings, prefix=args.prefix)
        else:
            _, network, _, _, reference = load_archive(args.manifest)
            plan = plan_bnet(network, settings)
            if plan["rejection_reasons"]:
                result = dict(status="rejected", resource_plan=plan,
                              stop_reason="; ".join(plan["rejection_reasons"]))
            else:
                result = run_bnet(network, settings)
                result["status"] = "complete"
                if case["case"] <= 2 and args.period == 1:
                    expected = {row["states"][0] for row in reference["attractors"] if row["period"] == 1}
                    observed = {"".join(map(str, row["states"][0])) for row in result["attractors"]}
                    if not observed <= expected:
                        raise RuntimeError("Coherent fixed point disagrees with the exhaustive reference")
                    result["fixed_point_reference_total"] = len(expected)
                    result["fixed_point_reference_recovered"] = len(observed)
    except (RuntimeError, ValueError, ImportError, OSError) as error:
        result = {"status": "failed", "stop_reason": str(error)}
    result.update({key: case[key] for key in ("case", "condition", "condition_index", "replicate")})
    result.update(arm=(f"pack{args.pack}-batch{args.batch}" if args.mode == "direct" else args.mode),
                  starts=(args.prefix or case["starts"]) if args.mode == "direct" else settings.starts,
                  oracle_period=args.period if args.mode != "direct" else None, fusion_threshold=args.fusion,
                  packed_keys=args.packed_keys,
                  split=args.split,
                  pilot_prefix=args.prefix, variables=len(case["node_names"]), horizon=case["horizon"],
                  configured_seconds=args.seconds, wall_seconds=perf_counter()-before,
                  cpu_seconds=process_time()-cpu,
                  peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
    write_json(args.output, result)
    print(args.output.stem, result["status"], result.get("completed_cohort_updates"),
          result.get("circuits"), result.get("stop_reason") or "", flush=True)


def suite(bundle, output, stage):
    output.mkdir(parents=True, exist_ok=True)
    entries = json.loads((bundle/"CATALOG.json").read_text(encoding="utf-8"))
    tasks = []
    for item in entries:
        case, rep = item["case"], item["replicate"]
        path = bundle/item["manifest"]
        control = path.name.startswith(("case3-04", "case4-03"))
        if stage == "pilots" and (case == 1 or (case == 2 and "-00-" in path.name)
                                  or (rep == 2 and control)):
            tasks.append((path, 4 if case > 2 else 128, 12, 128, 90))
        if stage == "full":
            tasks.append((path, 0, 12, 128, 120 if case < 3 else 10))
        if stage == "extra" and (case == 1 or (case == 2 and "-00-" in path.name)
                                 or (rep == 2 and control)):
            tasks.append((path, 0, 0, 128, 120 if case < 3 else 20))
            if case < 3:
                for pack, batch in ((0, 16), (0, 128), (12, 16)):
                    tasks.append((path, 128, pack, batch, 70))
            else:
                tasks.append((path, 0, 12, 128, 120))
        if stage == "split" and case > 2 and rep == 2 and control:
            tasks.append((path, 4, 12, 128, 100))
            tasks.append((path, 0, 12, 128, 240))
        if stage == "split" and case > 2:
            short = output/f"full-{path.stem}-n0-p12-b128-t10.json"
            if short.exists() and not json.loads(short.read_text(encoding="utf-8")).get("circuits"):
                tasks.append((path, 0, 12, 128, 40))
    for path, prefix, pack, batch, seconds in tasks:
        target = output / f"{stage}-{path.stem}-n{prefix}-p{pack}-b{batch}-t{seconds}.json"
        if target.exists():
            continue
        command = [sys.executable, __file__, "worker", str(path), str(target),
                   "--prefix", str(prefix), "--pack", str(pack), "--batch", str(batch), "--seconds", str(seconds)]
        if stage == "split":
            command.extend(("--split", "--packed-keys"))
        try:
            result = subprocess.run(command, timeout=seconds+15, check=False)
            if result.returncode and not target.exists():
                raise RuntimeError(f"Worker exit {result.returncode}")
        except (subprocess.TimeoutExpired, RuntimeError) as error:
            case = json.loads(path.read_text(encoding="utf-8"))
            write_json(target, dict(case=case["case"], condition=case["condition"], replicate=case["replicate"],
                                   condition_index=case["condition_index"],
                                   starts=prefix or case["starts"], pilot_prefix=prefix,
                                   variables=len(case["node_names"]), arm=f"pack{pack}-batch{batch}",
                                   configured_seconds=seconds, status="worker stopped", stop_reason=str(error)))


def tensor_smoke(bundle, output):
    manifest = bundle/"case1-00-r2.json"
    for mode in ("tensor", "mps"):
        target = output/f"coherent-case1-00-r2-{mode}-one-proposal.json"
        if target.exists():
            continue
        command = [sys.executable, __file__, "worker", str(manifest), str(target),
                   "--mode", mode, "--pack", "0", "--proposals", "1", "--seconds", "24"]
        started = perf_counter()
        try:
            done = subprocess.run(command, timeout=34, capture_output=True, text=True, check=False)
            reason = f"Worker exit code {done.returncode} before a result record"
            diagnostics = (done.stdout+done.stderr)[-1500:]
        except subprocess.TimeoutExpired as error:
            reason = "Worker exceeded the 34-second process limit before a result record"
            diagnostics = str(error.stderr or "")[-1500:]
        if not target.exists():
            write_json(target, dict(status="worker stopped", case=1, condition="Yeast", starts=1,
                                    variables=11, condition_index=0, replicate=2, arm=mode, oracle_period=1,
                                    configured_seconds=24, wall_seconds=perf_counter()-started,
                                    stop_reason=reason, worker_diagnostics=diagnostics))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    files = sub.add_parser("prepare")
    files.add_argument("bundle", type=Path)
    files.add_argument("references", type=Path)
    verify = sub.add_parser("verify")
    verify.add_argument("bundle", type=Path)
    verify.add_argument("output", type=Path)
    profile = sub.add_parser("profile")
    profile.add_argument("bundle", type=Path)
    profile.add_argument("output", type=Path)
    smoke = sub.add_parser("tensor-smoke")
    smoke.add_argument("bundle", type=Path)
    smoke.add_argument("output", type=Path)
    batch = sub.add_parser("suite")
    batch.add_argument("bundle", type=Path)
    batch.add_argument("output", type=Path)
    batch.add_argument("stage", choices=("pilots", "full", "extra", "split"))
    run = sub.add_parser("worker")
    run.add_argument("manifest", type=Path)
    run.add_argument("output", type=Path)
    run.add_argument("--prefix", type=int, default=0)
    run.add_argument("--batch", type=int, default=128)
    run.add_argument("--pack", type=int, default=12)
    run.add_argument("--seconds", type=int, default=120)
    run.add_argument("--mode", choices=("direct", "dense", "tensor", "mps"), default="direct")
    run.add_argument("--period", type=int, default=1)
    run.add_argument("--proposals", type=int, default=16)
    run.add_argument("--fusion", type=int, default=0)
    run.add_argument("--packed-keys", action="store_true")
    run.add_argument("--split", action="store_true")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.bundle, args.references)
    elif args.command == "verify":
        verify_bundle(args.bundle, args.output)
    elif args.command == "profile":
        profile_first_update(args.bundle, args.output)
    elif args.command == "tensor-smoke":
        tensor_smoke(args.bundle, args.output)
    elif args.command == "suite":
        suite(args.bundle, args.output, args.stage)
    else:
        worker(args)


if __name__ == "__main__":
    main()

