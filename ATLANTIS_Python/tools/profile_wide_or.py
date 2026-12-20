"""Compare exact monolithic and split quantum evaluation of a wide biological OR."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit, transpile

from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import _device, _local_gpu_backend, _timed_statevectors
from atlantis.quantum.reversible_bnet import select
from tools.benchmark_direct_scaling import case_safe_export
from tools.resume_direct_gpu import unpacked


def or_circuit(n):
    circuit = QuantumCircuit(n+1)
    circuit.x(range(n+1))
    circuit.mcx(list(range(n)), n)
    circuit.x(range(n))
    return circuit


def evaluate(backend, jobs, wait, stats):
    answer = []
    for offset in range(0, len(jobs), 64):
        batch = []
        for body, row in jobs[offset:offset+64]:
            if body.num_qubits != len(row)+1:
                raise ValueError("Circuit and basis input disagree")
            prepared = body.copy_empty_like()
            active = np.flatnonzero(row).tolist()
            if active:
                prepared.x(active)
            prepared.compose(body, inplace=True)
            prepared.save_probabilities([body.num_qubits-1])
            batch.append(prepared)
        result = _timed_statevectors(backend, batch, wait, stats)
        for i in range(len(batch)):
            probability = result.data(i)["probabilities"]
            index = int(np.argmax(probability))
            if not np.isclose(probability[index], 1, rtol=0, atol=1e-9):
                raise RuntimeError("Non-deterministic basis output")
            answer.append(index)
    return np.asarray(answer, dtype=np.uint8)


def profile(network, identity, rows, symbols):
    fixed = {i: network.clamped[name] for i, name in enumerate(network.names) if name in network.clamped}
    choices = [(i, rule) for i, rule in enumerate(network.rules) if rule is not None
               and len(rule.sources) >= 21 and all(term[0] in {"input", "|"} for term in rule.instructions)
               and all(fixed.get(src, 0) == 0 for src in rule.sources)]
    output, rule = max(choices, key=lambda pair: len(pair[1].sources))
    lowering, _ = select(rule, fixed, 25)
    if lowering is None:
        raise ValueError("The widest positive OR remains outside the reference budget")
    inputs = list(lowering.inputs)
    width = len(inputs)
    controls = np.vstack((np.zeros((1, width), dtype=np.uint8), np.eye(width, dtype=np.uint8),
                          np.ones((1, width), dtype=np.uint8)))
    assignments = np.vstack((rows[:, inputs], controls))
    reference_rows = np.repeat(rows[:1], len(assignments), axis=0)
    reference_rows[:, inputs] = assignments
    expected = rule.evaluate(reference_rows)

    telemetry = _device()
    if not telemetry:
        raise RuntimeError("No NVIDIA device telemetry")
    budget = min(4096, telemetry["free_mib"])
    if budget*1024**2 < 48*(1 << lowering.width):
        raise ValueError("Wide reference exceeds the conservative GPU memory guard")
    backend = _local_gpu_backend(budget)
    reference = QuantumCircuit(lowering.width)
    lowering.append(reference, tuple(range(lowering.width)))
    group_size = 8
    parts = [slice(i, i+group_size) for i in range(0, width, group_size)]
    bodies = [or_circuit(min(group_size, width-p.start)) for p in parts] + [or_circuit(len(parts))]
    records = {}
    started = perf_counter()

    def wait():
        remaining = 240-(perf_counter()-started)
        if remaining <= 0:
            raise RuntimeError("Wide rule profile exceeded its deadline")
        return remaining

    for name, circuit_list in (("monolithic", [reference]), ("partitioned", bodies)):
        began = perf_counter()
        bodies_compiled = transpile(circuit_list, backend=backend, num_processes=1, optimization_level=0)
        compilation = perf_counter()-began
        began = perf_counter()
        stats = dict(circuits=0, budget=50000, gpu_seconds=0.)
        if name == "monolithic":
            actual = evaluate(backend, [(bodies_compiled[0], row) for row in assignments], wait, stats)
        else:
            first_stage = evaluate(backend, [(body, row[part]) for row in assignments
                                            for body, part in zip(bodies_compiled[:-1], parts, strict=True)], wait, stats)
            actual = evaluate(backend, [(bodies_compiled[-1], row)
                                        for row in first_stage.reshape(len(assignments), len(parts))], wait, stats)
        if not np.array_equal(actual, expected):
            raise RuntimeError("Quantum evaluation disagrees with the original rule")
        records[name] = dict(compilation_seconds=compilation, wall_seconds=perf_counter()-began,
                             output_bits=actual.tolist(), max_wires=max(c.num_qubits for c in bodies_compiled),
                             gates=[c.size() for c in bodies_compiled], depths=[c.depth() for c in bodies_compiled], **stats)
    return dict(model_sha256=identity["source_sha256"], target=symbols[network.names[output]],
                dynamic_inputs=[symbols[network.names[i]] for i in inputs],
                original_reference=expected.tolist(), trajectory_samples=len(rows), basis_controls=len(controls),
                memory_budget_mib=budget, gpu=telemetry["name"], records=records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("trajectory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = json.loads(args.trajectory.read_text(encoding="utf-8"))
    with TemporaryDirectory() as tmp:
        model = Path(tmp)/"safe.bnet"
        symbols, fingerprint = case_safe_export(args.model, model)
        identity = data["identity"]
        network = load_bnet(model, **identity["config"])
        if fingerprint != identity["source_sha256"] or network.metadata["source"]["sha256"] != identity["executable_sha256"]:
            raise ValueError("Wrong model for the trajectory")
        indices = np.linspace(0, len(data["history"])-1, 12, dtype=int)
        rows = unpacked([data["history"][i] for i in indices], network.n)
        result = profile(network, identity, rows, symbols)
        result["trajectory_indices"] = indices.tolist()
    args.output.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({k: {key: v[key] for key in ("circuits", "max_wires", "wall_seconds")}
                      for k, v in result["records"].items()}))


if __name__ == "__main__":
    main()
