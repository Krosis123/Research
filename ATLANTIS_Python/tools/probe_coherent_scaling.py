"""Estimate large coherent-search admission and check phases on a small circuit."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit, transpile

from atlantis.bnet import load_bnet
from atlantis.feedback import conditioned_graphs, feedback_vertices
from atlantis.quantum.bnet_engine import BnetSettings, _coherent_plan, plan_bnet
from atlantis.quantum.ross.feedback_oracle import feedback_phase, reconstruct_candidate
from benchmark_direct_scaling import case_safe_export, synthetic_model


def admission(network):
    graph, _, _ = conditioned_graphs(network)
    feedback, _, _ = feedback_vertices(graph, exact_limit=0)
    modes = {mode: plan_bnet(network, replace(BnetSettings(compiler="adaptive"), mode=mode))
             for mode in ("dense", "tensor", "mps")}
    return dict(bits=network.n, free_bits=network.n-len(network.clamped),
                feedback_bits=len(feedback),
                free_register_alone_complex128_log2_bytes=4+network.n-len(network.clamped),
                planner={mode: {k: plan[k] for k in ("rejection_reasons", "oracle_wires", "raw_oracle_gates",
                                                     "dense_working_bytes") if k in plan}
                         for mode, plan in modes.items()})


def check_control(network):
    import cupy as cp
    import cuquantum
    from cuquantum.tensornet import NetworkOptions
    from cuquantum.tensornet.experimental import MPSConfig, NetworkState, TNConfig

    plan, residuals, resources = _coherent_plan(network, 1, 4096, "tensor")
    oracle = feedback_phase(residuals, period=1, share=True)
    wires = list(range(len(residuals)))
    labels = 1 << len(wires)
    signs = np.array([-1 if reconstruct_candidate(plan, i) is not None else 1 for i in range(labels)])
    if len(set(signs)) != 2:
        raise RuntimeError("Control must contain both marked and unmarked labels")
    signed = np.zeros(1 << oracle.num_qubits, dtype=complex)
    signed[:labels] = signs / np.sqrt(labels)
    interference = np.zeros_like(signed)
    for output in range(labels):
        interference[output] = sum((-1)**((i & output).bit_count()) * sign
                                   for i, sign in enumerate(signs)) / labels

    prefix = QuantumCircuit(oracle.num_qubits)
    prefix.h(wires)
    prefix.compose(oracle, inplace=True)
    suffix = prefix.copy()
    suffix.h(wires)
    data = dict(nodes=network.n, **resources, marked=int(np.count_nonzero(signs == -1)),
                cuquantum=cuquantum.__version__, results=[])
    budget = 4096 * 1024**2
    for target, config in (("tensor", TNConfig()), ("mps", MPSConfig(mpo_application="exact"))):
        for experiment, circuit, expected in (("relative_phase", prefix, signed),
                                               ("interference", suffix, interference)):
            compiled = transpile(circuit, basis_gates=["u", "cx"], optimization_level=0)
            started = perf_counter()
            with cp.cuda.Device(0):
                pool = cp.cuda.MemoryPool()
                pool.set_limit(size=budget)
                with cp.cuda.using_allocator(pool.malloc):
                    options = NetworkOptions(device_id=0, memory_limit=budget)
                    with NetworkState.from_circuit(compiled, dtype="complex128", backend="cupy",
                                                   config=config, options=options) as state:
                        tensor = state.compute_state_vector()
                        if not isinstance(tensor, cp.ndarray) or tensor.device.id != 0:
                            raise RuntimeError("No CUDA device state tensor")
                        values = cp.asnumpy(tensor).ravel(order="F")
                        bonds = (list(map(lambda array: int(array.shape[-1]), state.compute_output_state()[:-1]))
                                 if target == "mps" else None)
                    del tensor
                reserved = pool.total_bytes()
                pool.free_all_blocks()
            overlap = np.vdot(expected, values)
            error = float(np.max(np.abs(values - expected * np.exp(1j*np.angle(overlap)))))
            leakage = float(np.linalg.norm(values[labels:])**2)
            if not np.isfinite(error + leakage) or error > 1e-9 or leakage > 1e-12:
                raise RuntimeError(f"{target} {experiment} failed: {error=} {leakage=}")
            data["results"].append(dict(backend=target, experiment=experiment, device="GPU", device_id=0,
                                        amplitude_error=error, scratch_leakage=leakage,
                                        probability_zero=float(abs(values[0])**2), depth=compiled.depth(),
                                        cx=compiled.count_ops().get("cx", 0), final_mps_bonds=bonds,
                                        pool_reserved_bytes=reserved, wall_seconds=perf_counter()-started))
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--epidermis", type=Path, required=True)
    parser.add_argument("--ra", type=Path)
    args = parser.parse_args()
    config = json.loads(Path("docs/EPIDERMIS2D_THRESHOLD_INPUTS.json").read_text(encoding="utf-8"))
    data = {"epidermis-2d": admission(load_bnet(args.epidermis, **config))}
    with TemporaryDirectory() as tmp:
        if args.ra:
            relabeled = Path(tmp) / args.ra.name
            _, input_hash = case_safe_export(args.ra, relabeled)
            zero = dict.fromkeys(load_bnet(relabeled).metadata["external_inputs"], 0)
            data["ra1076"] = dict(input_sha256=input_hash, **admission(load_bnet(relabeled, inputs=zero)))
        path = Path(tmp) / "motif.bnet"
        for size in (500, 600, 1000, 10):
            path.write_text(synthetic_model(size), encoding="utf-8")
            network = load_bnet(path)
            if size == 10:
                data["control"] = check_control(network)
            else:
                data[f"synthetic-{size}"] = admission(network)
            print(f"Coherent probe finished for {size} nodes", flush=True)
    args.output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
