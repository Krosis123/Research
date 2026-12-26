"""Verify and benchmark strict GPU regulatory evaluation against earlier compiler policies.

Every simulated circuit must report the Aer GPU device with cuStateVec enabled. This is
classical GPU simulation of quantum circuits. It is not evidence of quantum advantage.
"""
import argparse
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import platform
import sys
from time import perf_counter

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from atlantis.bnet import load_bnet
from atlantis.bnet_cli import configuration
from atlantis.quantum import bnet_engine as engine
from tools.bnet_reference import Reference

LEGACY = dict(direct_batch_size=16, direct_pack_width=0, allow_classical_rules=True)
PACKED = dict(direct_batch_size=128, direct_pack_width=12)
CASES = {
    "strict_auto": dict(mode="direct", compiler="auto", **PACKED),
    "strict_auto_unpacked": dict(mode="direct", compiler="auto", direct_batch_size=128),
    "hybrid_adaptive_packed": dict(mode="direct", compiler="adaptive", allow_classical_rules=True, **PACKED),
    "hybrid_anf_previous": dict(mode="direct", compiler="anf", **LEGACY),
    "strict_auto_gpu_tables": dict(mode="tables", compiler="auto"),
}
FIELDS = ("circuits", "gpu_jobs", "local_group_instances", "max_wires", "max_submitted_wires", "compiled_gates",
          "compiled_max_depth", "compiled_cx", "compiled_mcx", "updates", "verified_transition_rows",
          "transient_lengths", "unresolved_trajectories", "quantum_regulatory_coverage", "cpu_rules",
          "planning_seconds", "compilation_seconds", "gpu_seconds", "direct_prepare_seconds",
          "direct_decode_seconds", "transition_verification_seconds", "trajectory_seconds", "total_seconds",
          "sampled_gpu_baseline_mib", "sampled_gpu_peak_mib", "sampled_gpu_utilization",
          "max_output_probability_error", "gpu_experiments_by_width", "settings", "gpu_device")


def exhaustive_modules(network, reference, memory):
    """Compare every compiled circuit with the independent rules on all local inputs."""
    from qiskit import QuantumCircuit, transpile
    from atlantis.quantum.ross.grouped import grouped_circuit
    from atlantis.quantum.ross.modular import decode_joint

    net, modules, fallback, plan = engine._local_plan(network, compiler="auto")
    assert not fallback and net.wires == network.n, "Exhaustive check expects single-stage circuits"
    backend = engine._local_gpu_backend(memory)
    stats = dict(circuits=0, budget=50000, gpu_seconds=0.)
    assignments, covered = 0, []
    for module in modules:
        lowering = net.alternatives.get(module.outputs[0])
        if lowering is None:
            circuit = grouped_circuit(net, module, max_width=plan["module_width_limit"])
        else:
            circuit = QuantumCircuit(lowering.width)
            circuit.h(range(len(lowering.inputs)))
            lowering.append(circuit, tuple(range(lowering.width)))
        circuit = transpile(circuit, backend=backend, optimization_level=0)
        circuit.save_statevector()
        result = engine._timed_statevectors(backend, [circuit], lambda: 120., stats)
        labels = decode_joint(result.get_statevector(0).probabilities(qargs=list(range(module.width))), module)
        rows = reference.assignments(module.inputs)
        for j, target in enumerate(module.outputs):
            if not np.array_equal((labels >> j) & 1, reference.evaluate(target, rows)):
                raise RuntimeError(f"Circuit disagrees with the reference: {network.names[target]}")
            covered.append(target)
        assignments += len(rows)*len(module.outputs)
    dynamic = [i for i, name in enumerate(network.names) if name not in network.clamped]
    assert sorted(covered) == dynamic
    return dict(rules=len(covered), circuits=len(modules), rule_input_assignments=assignments,
                mismatches=0, gpu_seconds=stats["gpu_seconds"])


def check_trajectories(network, reference, result, horizon):
    size = (network.n+7)//8
    for i, sample in enumerate(result["discovery_samples"]):
        raw = np.frombuffer(bytes.fromhex(sample["state_hex"]), dtype=np.uint8)
        assert len(raw) == size
        expected = reference.trace(np.unpackbits(raw, count=network.n), horizon)
        if expected is None:
            assert sample["attractor_index"] is None
            continue
        transient, cycle = expected
        found = result["attractors"][sample["attractor_index"]]
        assert result["transient_lengths"][i] == transient, "Transient length differs from the reference"
        states = [tuple(state) for state in found["states"]]
        k = cycle.index(states[0])
        assert found["period"] == len(cycle) and states == cycle[k:]+cycle[:k], "Attractor differs from the reference"
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    parser.add_argument("--starts", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--horizon", type=int, default=256)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    config = configuration(args.config)
    network = load_bnet(args.model, **config)
    reference = Reference(args.model, config.get("inputs", {}), network.names)
    device = engine._device()
    if device is None:
        parser.error("No NVIDIA GPU is visible to this environment")
    packages = {}
    for name in ("qiskit", "qiskit-aer-gpu", "qiskit-aer", "numpy", "custatevec-cu12"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            pass
    record = dict(model=network.metadata["source"], variables=network.n, dynamic_rules=network.n-len(network.clamped),
                  fixed_inputs=network.clamped, device=device, python=platform.python_version(), packages=packages,
                  previous_strict_rejection={}, runs=[])

    def save():
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(record, indent=2, default=str)+"\n", encoding="utf-8")

    for compiler in ("anf", "adaptive"):
        plan = engine.plan_bnet(network, engine.BnetSettings(compiler=compiler))
        record["previous_strict_rejection"][compiler] = {
            key: plan.get(key) for key in ("rejection_reasons", "rejected_rules", "suggested_settings")}
    print("Checking every compiled circuit on all local inputs...", flush=True)
    record["exhaustive_gpu_check"] = exhaustive_modules(network, reference, min(4096, device["free_mib"]))
    print(record["exhaustive_gpu_check"], flush=True)
    save()
    for repeat in range(args.repeats):
        for case in args.cases:
            settings = engine.BnetSettings(starts=args.starts, seed=args.seed, horizon=args.horizon,
                                           circuit_budget=50000, timeout=295, **CASES[case])
            print(f"Running {case} (repeat {repeat+1}) ...", flush=True)
            started = perf_counter()
            try:
                result = engine.run_bnet(network, settings, verify_transitions=settings.mode == "direct")
                wall = perf_counter()-started
                row = dict(status="verified", wall_seconds=wall, **{key: result.get(key) for key in FIELDS})
                row["reference_match"] = check_trajectories(network, reference, result, args.horizon)
                row["attractors"] = [dict(period=a["period"], sampled_starts=a["sampled_starts"],
                                          states=["".join(map(str, s)) for s in a["states"]])
                                     for a in result["attractors"]]
            except (RuntimeError, ValueError) as error:
                row = dict(status="failed", reason=str(error), wall_seconds=perf_counter()-started)
            row.update(case=case, repeat=repeat)
            record["runs"].append(row)
            save()
            print(f"  {row['status']}: {row['wall_seconds']:.1f} s, circuits {row.get('circuits')}, "
                  f"classical rules {len(row.get('cpu_rules') or {})} {row.get('reason', '')}", flush=True)
    print("Saved", args.output.resolve())
    return int(any(row["status"] != "verified" for row in record["runs"]))


if __name__ == "__main__":
    raise SystemExit(main())
