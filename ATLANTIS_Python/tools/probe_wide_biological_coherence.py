"""Check a progressively wider coherent biological regulatory dependency cone."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.transpiler import CouplingMap

from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import _device, _local_gpu_backend, _timed_statevectors
from atlantis.quantum.reversible_bnet import select
from tools.benchmark_direct_scaling import case_safe_export


def source_rule(network):
    candidates = [(i, rule) for i, rule in enumerate(network.rules) if rule is not None
                  and all(item[0] in {"input", "|"} for item in rule.instructions)]
    return max(candidates, key=lambda pair: len(pair[1].sources))


def phase_circuit(count):
    """Compute a clean zero-input predicate with layout-local prefix ancillas."""
    wires = 2*count-2
    inputs = [0, 1, *range(3, wires, 2)]
    scratch = list(range(2, wires, 2))
    compute = QuantumCircuit(wires)
    compute.x(inputs)
    control = inputs[0]
    for bit, target in zip(inputs[1:-1], scratch, strict=True):
        compute.ccx(control, bit, target)
        control = target
    phase = QuantumCircuit(wires, global_phase=np.pi)
    phase.h(inputs)
    phase.compose(compute, inplace=True)
    phase.cz(control, inputs[-1])
    phase.compose(compute.inverse(), inplace=True)
    return phase, inputs


def references(signs, rails, width, projected=False):
    count = len(rails)
    labels = np.arange(len(signs))
    physical = (labels if projected else
                ((labels[:, None] >> np.arange(count)) & 1) @ (1 << np.asarray(rails)))
    phased = np.zeros(len(signs) if projected else 1 << width, dtype=np.complex128)
    mixed = np.zeros_like(phased)
    phased[physical] = signs / np.sqrt(len(signs))
    coeffs = signs.astype(float)
    for k in range(count):
        half = 1 << k
        blocks = coeffs.reshape(-1, 2, half)
        a, b = blocks[:, 0].copy(), blocks[:, 1].copy()
        blocks[:, 0] = a+b
        blocks[:, 1] = a-b
    mixed[physical] = coeffs / len(signs)
    return (phased, mixed), physical


def tensor_state(compiled, method, budget, fixed, mps_extent=None):
    import cupy as cp
    import cuquantum
    from cuquantum.tensornet import NetworkOptions
    from cuquantum.tensornet.experimental import MPSConfig, NetworkState, TNConfig

    config = MPSConfig(mpo_application="exact", max_extent=mps_extent) if method == "mps" else TNConfig()
    with cp.cuda.Device(0):
        pool = cp.cuda.MemoryPool()
        pool.set_limit(size=budget*1024**2)
        with cp.cuda.using_allocator(pool.malloc):
            options = NetworkOptions(device_id=0, memory_limit=budget*1024**2)
            with NetworkState.from_circuit(compiled, dtype="complex128", backend="cupy", config=config,
                                           options=options) as state:
                if fixed:
                    qstate, norm = state.compute_batched_amplitudes(fixed, return_norm=True)
                else:
                    qstate = state.compute_state_vector()
                    norm = None
                if not isinstance(qstate, cp.ndarray) or qstate.device.id != 0:
                    raise RuntimeError("Expected an actual CUDA state vector")
                result = cp.asnumpy(qstate).ravel(order="F")
                bonds = ([a.shape[-1] for a in state.compute_output_state()[:-1]] if method == "mps" else None)
            del qstate
        temporary = pool.total_bytes()
        pool.free_all_blocks()
    if norm is not None:
        scalar = complex(norm.item() if hasattr(norm, "item") else norm)
        if abs(scalar.imag) > 1e-12:
            raise RuntimeError("State norm has a nonzero imaginary component")
        norm = scalar.real
    return result, dict(device="GPU", device_id=0, cuquantum=cuquantum.__version__, stored_bonds=bonds,
                        reserved_pool_bytes=temporary, full_state_squared_norm=norm)


def simulate(phase, rails, signs, backend, exact_mps_extent=False):
    budget = 4096
    required = 48 * (1 << phase.num_qubits)
    if backend == "dense" and required > budget*1024**2:
        raise ValueError("Full-vector correctness readout exceeds the conservative memory guard")
    if backend == "dense" and phase.num_qubits > 22:
        raise ValueError("Independent full-vector verification is capped at 22 wires")
    device = _device()
    if device is None or device["free_mib"] < 1:
        raise ValueError("Device allocation admission is unavailable")
    budget = min(budget, device["free_mib"])
    if backend == "dense" and required > budget*1024**2:
        raise ValueError("Full-vector readout exceeds the current available GPU memory estimate")
    extent = None
    if exact_mps_extent:
        width = phase.num_qubits
        cut_extents = [1 << min(cut, width-cut) for cut in range(width+1)]
        extent = max(cut_extents)
        payload = 32*sum(a*b for a, b in zip(cut_extents, cut_extents[1:]))
        if 3*payload > budget*1024**2:
            raise ValueError(f"Three times the worst-case exact MPS payload ({payload} bytes) exceeds {budget} MiB")
    suffix = phase.copy()
    suffix.h(rails)
    projected = phase.num_qubits > 22
    fixed = {i: 0 for i in range(phase.num_qubits) if i not in rails} if projected else {}
    if projected:
        bell = QuantumCircuit(2)
        bell.h(0)
        bell.cx(0, 1)
        slice_check, meta = tensor_state(bell, backend, budget, {1: 0})
        if (not np.isclose(meta["full_state_squared_norm"], 1, rtol=0, atol=1e-12)
                or not np.isclose(np.vdot(slice_check, slice_check).real, .5, rtol=0, atol=1e-12)):
            raise RuntimeError("Projection norm control did not distinguish full and projected probability")
    (reference_phase, reference_mix), indices = references(signs, rails, phase.num_qubits, projected)
    inactive = np.ones(len(reference_phase), dtype=bool)
    inactive[indices] = False
    results = []
    for name, circuit, expected in (("phase", phase, reference_phase), ("interference", suffix, reference_mix)):
        t0 = perf_counter()
        compiled = transpile(circuit, basis_gates=["u", "cx"], optimization_level=0)
        compile_time = perf_counter()-t0
        t0 = perf_counter()
        if backend == "dense":
            simulator = _local_gpu_backend(budget)
            compiled.save_statevector()
            stats = dict(circuits=0, budget=1, gpu_seconds=0.)
            values = _timed_statevectors(simulator, [compiled], lambda: 130., stats)
            actual, metadata = np.asarray(values.get_statevector()), stats["metadata"]
        else:
            actual, metadata = tensor_state(compiled, backend, budget, fixed, extent)
        returned = perf_counter()-t0
        theta = np.angle(np.vdot(expected, actual))
        error = float(np.max(np.abs(actual-expected*np.exp(1j*theta))))
        norm_error = 0.
        if projected:
            full_norm = metadata["full_state_squared_norm"]
            scratch_leakage = abs(full_norm-float(np.vdot(actual, actual).real))
            norm_error = abs(full_norm-1)
        else:
            scratch_leakage = float(np.linalg.norm(actual[inactive])**2)
        if (not np.isfinite(error+scratch_leakage+norm_error) or error > 1e-9
                or scratch_leakage > 1e-12 or norm_error > 1e-9):
            raise RuntimeError(f"State or scratch verification failed: {error=}, {scratch_leakage=}")
        results.append(dict(task=name, gates=compiled.size()-(backend == "dense"), depth=compiled.depth()-(backend == "dense"),
                            cx=compiled.count_ops().get("cx", 0), compilation_seconds=compile_time,
                            execution_and_readback_seconds=returned, amplitude_error=error, scratch_leakage=scratch_leakage,
                            verification_readout="scratch-zero projection and full norm" if projected else "full vector",
                            projection_norm_control="Bell: full norm 1, projected probability 0.5" if projected else None,
                            effective_budget_mib=budget,
                            authorized_exact_mps_extent=extent,
                            zero_outcome_probability=float(abs(actual[0])**2), metadata=metadata))
    return results


def route(circuit):
    options = dict(basis_gates=["rz", "sx", "x", "cx"], optimization_level=1, seed_transpiler=19)
    full = transpile(circuit, **options)
    line = transpile(circuit, coupling_map=CouplingMap.from_line(circuit.num_qubits), **options)
    return {name: dict(width=c.num_qubits, depth=c.depth(), cx=c.count_ops().get("cx", 0), gates=c.size())
            for name, c in (("all_to_all", full), ("nearest_neighbor_line", line))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bnet", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--inputs", type=int, choices=(6, 8, 10, 12, 14, 16), default=6)
    parser.add_argument("--backend", choices=("dense", "tensor", "mps", "layout"), required=True)
    parser.add_argument("--exact-mps-extent", action="store_true")
    args = parser.parse_args()
    if args.exact_mps_extent and args.backend != "mps":
        parser.error("--exact-mps-extent requires --backend mps")
    with TemporaryDirectory() as folder:
        executable = Path(folder)/"source.bnet"
        aliases, sha = case_safe_export(args.bnet, executable)
        network = load_bnet(executable)
        target, rule = source_rule(network)
        data = dict(model_sha256=sha, target=aliases[network.names[target]], backend=args.backend)
        if args.backend == "layout":
            fixed = {i: 0 for i, item in enumerate(network.rules) if item is None}
            lower, _ = select(rule, fixed, 25)
            monolithic = QuantumCircuit(lower.width)
            lower.append(monolithic, tuple(range(lower.width)))
            ten, _ = phase_circuit(10)
            data.update(status="executed", basis=["rz", "sx", "x", "cx"],
                        local_rule=route(monolithic), coherent_cone=route(ten))
        else:
            selected = sorted(rule.sources)[:args.inputs]
            phase, rails = phase_circuit(len(selected))
            bank = np.zeros((1 << len(selected), network.n), dtype=np.uint8)
            bank[:, selected] = (np.arange(len(bank))[:, None] >> np.arange(len(selected))) & 1
            original = rule.evaluate(bank)
            essential = [i for i in range(len(selected)) if np.any(original != original[np.arange(len(bank)) ^ (1 << i)])]
            if len(essential) != len(selected) or original[0] != 0 or original.sum() != len(original)-1:
                raise RuntimeError("The reduced cone does not match the independently evaluated original OR")
            data.update(inputs=[aliases[network.names[i]] for i in selected], fixed_other_sources=0,
                        essential_inputs=len(essential), wires=phase.num_qubits, tested_input_labels=len(bank),
                        requested_explicit_exact_mps_extent=args.exact_mps_extent)
            try:
                data.update(status="passed", tests=simulate(phase, rails, 1-2*original.astype(np.int8), args.backend,
                                                           args.exact_mps_extent))
            except ValueError as error:
                data.update(status="resource_rejected", reason=str(error))
    args.output.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({key: data[key] for key in ("status", "backend", "target")}), flush=True)


if __name__ == "__main__":
    main()
