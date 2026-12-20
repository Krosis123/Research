"""Run one bounded direct GPU experiment and save an independent transition check."""
import argparse
from csv import reader
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import platform
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

from atlantis.bnet import BnetRule, PRECEDENCE, TOKEN, load_bnet
from atlantis.quantum.bnet_engine import BnetSettings, ExecutionUnavailable, plan_bnet, run_bnet


def synthetic_model(size):
    """A ring of coupled feedback motifs with distinct signed input paths."""
    if size < 10 or size % 5:
        raise ValueError("Synthetic size must be a multiple of five and at least ten")
    lines = ["targets, factors"]
    for i in range(size // 5):
        prev = (i - 1) % (size // 5)
        a, b, c, d, e = (f"{role}{i:03}" for role in "ABCDE")
        up = f"E{prev:03}"
        lines.extend((
            f"{a}, (({a} | ({up} & {d})) & !{c})",
            f"{b}, ({a} & !{d})",
            f"{c}, ({b} & {e})",
            f"{d}, ({e} & !{b})",
            f"{e}, ({a} | ({d} & !{c}))",
        ))
    return "\n".join(lines) + "\n"


def case_safe_export(source, output):
    """Bijectively relabel a case-sensitive export and verify its indexed rules."""
    original = source.read_bytes()
    rows = [line for line in original.decode("utf-8-sig").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]
    pairs = [tuple(cell.strip() for cell in pair) for pair in reader(rows, strict=True)]
    if [part.lower() for part in pairs[0]] == ["targets", "factors"]:
        pairs = pairs[1:]
    original_rules = dict(pairs)
    if len(original_rules) != len(pairs):
        raise ValueError("Duplicate case-sensitive target")
    names = dict.fromkeys(original_rules)
    operators = {*PRECEDENCE, "(", ")", "0", "1"}
    for rule in original_rules.values():
        for token in TOKEN.findall(rule):
            if token not in operators:
                names.setdefault(token.strip(chr(96)), None)
    symbols = {name: f"qnode_{i:04}" for i, name in enumerate(names)}
    lines = ["targets, factors"]
    for name, rule in original_rules.items():
        expression = " ".join(token if token in operators else symbols[token.strip(chr(96))]
                              for token in TOKEN.findall(rule))
        lines.append(f"{symbols[name]}, {expression}")
    output.write_bytes(("\n".join(lines) + "\n").encode("ascii"))
    network = load_bnet(output)
    if network.names != list(symbols.values()):
        raise ValueError("Relabelling changed case-sensitive source order")
    for name, normalized in zip(names, network.rules, strict=True):
        expression = original_rules.get(name)
        if expression:
            original_rule = BnetRule(expression, names)
            if (normalized.instructions, normalized.result) != (original_rule.instructions, original_rule.result):
                raise ValueError(f"Relabelling changed the rule at {name}")
        elif normalized is not None:
            raise ValueError(f"Relabelling changed input semantics at {name}")
    return {value: name for name, value in symbols.items()}, sha256(original).hexdigest()


def summarize(result):
    data = {name: value for name, value in result.items()
            if name not in {"resource_plan", "metadata", "coverage"}}
    data["gpu_rule_count"] = len(result["gpu_rules"])
    data["cpu_fallback_count"] = len(result["cpu_rules"])
    data["statevector_metadata"] = {k: result["metadata"].get(k) for k in
                                   ("device", "method", "cuStateVec_enable", "parallel_state_update",
                                    "required_memory_mb", "num_qubits", "time_taken")}
    data["gpu_sampled_peak_over_baseline_mib"] = max(0, result["sampled_gpu_peak_mib"]
                                                     - result["sampled_gpu_baseline_mib"])
    data["trajectory_non_job_non_verification_seconds"] = max(0., result["trajectory_seconds"]
        - result["gpu_seconds"] - result["transition_verification_seconds"])
    data["gpu_rule_evaluations"] = data["gpu_rule_count"] * result["updates"]
    data["unique_compiled_circuits"] = result["resource_plan"]["module_count"]
    for attractor in data["attractors"]:
        states = ["".join(map(str, row)) for row in attractor.pop("states")]
        attractor["id"] = sha256("\n".join(states).encode("ascii")).hexdigest()
        attractor["ordered_bits"] = states
    return data


def benchmark(path, config, args):
    network = load_bnet(path, **config)
    settings = BnetSettings(mode="direct", compiler="adaptive", memory_mib=4096, starts=args.starts,
                            horizon=args.horizon, seed=args.seed, timeout=args.timeout,
                            direct_batch_size=args.batch, direct_alternative_width=args.alternative_width,
                            circuit_budget=50000)
    groups = network.metadata.get("threshold_groups", ())
    source = network.metadata["source"]
    case = f"synthetic-{args.size}" if args.size else "epidermis-2d" if args.epidermis else args.bnet.stem
    data = dict(case=case, biological_genes=None,
                boolean_variables=network.n, threshold_groups=len(groups), fixed_input_bits=len(network.clamped),
                encoded_components=network.n-sum(len(group)-1 for group in groups),
                dynamic_rule_count=network.n-len(network.clamped), input_sha256=source["sha256"],
                platform=platform.platform(), aer=version("qiskit-aer-gpu"), qiskit=version("qiskit"),
                driver=subprocess.check_output(["nvidia-smi", "--query-gpu=driver_version",
                                               "--format=csv,noheader", "-i", "0"],
                                               text=True, timeout=3).strip())
    started = perf_counter()
    try:
        result = run_bnet(network, settings, verify_transitions=True)
        if (result["updates"] != result["verified_transition_rows"] or result["cpu_rules"]
                or len(result["gpu_rules"]) != data["dynamic_rule_count"]):
            raise RuntimeError("Strict direct benchmark audit failed")
        data.update(status="executed", **summarize(result))
        # Keep fingerprinted model identity without an ephemeral local path.
        data.pop("provenance", None)
    except ExecutionUnavailable as error:
        data.update(status="blocked", reason=str(error), total_seconds=perf_counter()-started)
        if data["total_seconds"] < 0.5 * settings.timeout:
            plan = plan_bnet(network, settings)
            rejected = plan["classical_rules"]
            data.update(rejection_reasons=plan["rejection_reasons"], rejected_rules=rejected,
                        rejected_compiler_decisions={name: plan["compiler_decisions"].get(name)
                                                     for name in rejected})
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--size", type=int, choices=(100, 250, 500, 600, 1000))
    source.add_argument("--epidermis", type=Path)
    source.add_argument("--bnet", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--fix-undeclared-inputs-zero", action="store_true",
                        help="Declare the all-zero external context for a generic BNET stress test")
    parser.add_argument("--case-safe-symbols", action="store_true",
                        help="Bijectively relabel the case-sensitive export before importing it")
    parser.add_argument("--seed", type=int, default=11807)
    parser.add_argument("--starts", type=int, default=1)
    parser.add_argument("--horizon", type=int, default=64)
    parser.add_argument("--timeout", type=int, metavar="SECONDS", default=245)
    parser.add_argument("--batch", type=int, default=64)
    parser.add_argument("--alternative-width", type=int, default=21)
    args = parser.parse_args()
    if not 1 <= args.timeout <= 250:
        parser.error("--timeout must be between 1 and 250 seconds")
    if args.fix_undeclared_inputs_zero and (not args.bnet or args.config):
        parser.error("--fix-undeclared-inputs-zero requires --bnet and is separate from --config")
    if args.case_safe_symbols and (not args.bnet or args.config):
        parser.error("--case-safe-symbols requires --bnet without --config")
    if args.size:
        with TemporaryDirectory() as tmp:
            model = Path(tmp) / f"synthetic-{args.size}.bnet"
            model.write_bytes(synthetic_model(args.size).encode("ascii"))
            result = benchmark(model, {}, args)
    elif args.case_safe_symbols:
        with TemporaryDirectory() as tmp:
            normal = Path(tmp) / args.bnet.name
            symbols, original_sha = case_safe_export(args.bnet, normal)
            config = (dict(inputs=dict.fromkeys(load_bnet(normal).metadata["external_inputs"], 0))
                      if args.fix_undeclared_inputs_zero else {})
            result = benchmark(normal, config, args)
        result["relabeled_sha256"] = result.pop("input_sha256")
        result["input_sha256"] = original_sha
        result["relabel_indexed_rule_check"] = True
        for key in ("state_order", "gpu_rules"):
            if key in result:
                result[key] = [symbols[name] for name in result[key]]
        for key in ("fixed_inputs", "cpu_rules", "rejected_rules", "rejected_compiler_decisions"):
            if key in result:
                result[key] = {symbols[name]: value for name, value in result[key].items()}
    else:
        model = args.epidermis or args.bnet
        config_path = args.config or (Path("docs/EPIDERMIS2D_THRESHOLD_INPUTS.json") if args.epidermis else None)
        config = json.loads(config_path.read_text(encoding="utf-8")) if config_path else {}
        if args.fix_undeclared_inputs_zero:
            config["inputs"] = {name: 0 for name in load_bnet(model).metadata["external_inputs"]}
        result = benchmark(model, config, args)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({name: result.get(name) for name in
                     ("status", "case", "circuits", "updates", "transient_lengths",
                      "unresolved_trajectories", "total_seconds", "reason")}))
    return result["status"] != "executed"


if __name__ == "__main__":
    raise SystemExit(main())
