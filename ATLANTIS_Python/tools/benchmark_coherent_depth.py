"""Profile exact coherent Grover search depth on pinned biological predicates."""
import argparse
from hashlib import sha256
import json
import logging
from math import ceil, log1p, pi
from pathlib import Path
from threading import Event, Thread
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Operator

from atlantis.quantum.bnet_engine import _device, _local_gpu_backend, _timed_statevectors
from atlantis.quantum.intervention import (
    compile_intervention, compile_two_tick_checkpoint, disjunction_phase,
    lower_product_phases, product_diffuser, pulse_cone,
)
from tools.benchmark_coherent_intervention import (
    audit, load_case, monitor_gpu, quantum_metrics, reference, structural_witness,
)

MIB = 1024**2


class AdmissionError(ValueError):
    def __init__(self, cause, **details):
        super().__init__(cause)
        self.details = details


def basis(circuit, level):
    return transpile(circuit, basis_gates=["u", "cx"], optimization_level=level, seed_transpiler=19)


def dense(circuit, rails, budget, repeats, fusion="default"):
    if circuit.num_qubits > 22 or 48*(1 << circuit.num_qubits) > budget:
        raise AdmissionError("Dense verifier width or memory guard")
    start = perf_counter()
    backend = _local_gpu_backend(budget//MIB)
    if fusion == "force":
        backend.set_options(fusion_enable=True, fusion_threshold=1)
    elif fusion == "off":
        backend.set_options(fusion_enable=False)
    setup = perf_counter()-start
    circuit = circuit.copy()
    circuit.save_statevector()
    stats = dict(circuits=0, budget=repeats, gpu_seconds=0.)
    times = []
    for _ in range(repeats):
        start = perf_counter()
        result = _timed_statevectors(backend, [circuit], lambda: 100., stats)
        vector = np.asarray(result.get_statevector())
        times.append(perf_counter()-start)
    labels = np.arange(1 << len(rails))
    indices = ((labels[:, None] >> np.arange(len(rails))) & 1) @ (1 << np.asarray(rails))
    return vector[indices], float(np.vdot(vector, vector).real), dict(
        backend_setup_s=setup, run_readback_s=times, fusion_policy=fusion, metadata=stats["metadata"])


def worst_case_mps_bytes(width):
    dims = [1 << min(i, width-i) for i in range(width+1)]
    return 96*sum(a*b for a, b in zip(dims, dims[1:]))


def apply_product_circuit(state, circuit, cp):
    # Two bond channels represent I^n and -2 |1..1><1..1|. Local
    # X and H gates are already present in the source quantum circuit.
    identity = cp.eye(2, dtype=cp.complex128)
    projector = cp.diag(cp.asarray([0., 1.], dtype=cp.complex128))
    first = cp.stack((identity, -2*projector), axis=1)
    middle = cp.zeros((2, 2, 2, 2), dtype=cp.complex128)
    middle[0, :, 0, :] = identity
    middle[1, :, 1, :] = projector
    last = cp.stack((identity, projector))
    for instruction in circuit.data:
        modes = [circuit.find_bit(q).index for q in instruction.qubits]
        gate = instruction.operation
        if gate.name == "mcphase" and len(modes) == circuit.num_qubits and float(gate.params[0]) == pi:
            state.apply_mpo(modes, [first, *([middle]*(len(modes)-2)), last],
                            immutable=True, unitary=True)
        elif len(modes) == 1:
            state.apply_tensor_operator(modes, cp.asarray(Operator(gate).data), immutable=True, unitary=True)
        else:
            raise ValueError("Product MPO backend expects local gates and full-register MCPhase(pi)")


def tensor(circuit, rails, budget, args):
    import cupy as cp
    import cuquantum
    from cuquantum.tensornet import NetworkOptions
    from cuquantum.tensornet.experimental import MPSConfig, NetworkState, TNConfig

    method = args.backend
    projected = {q: 0 for q in range(circuit.num_qubits) if q not in rails}
    estimate = worst_case_mps_bytes(circuit.num_qubits)
    if method == "mps" and estimate > budget:
        raise AdmissionError("Worst-case exact MPS guard", required_bytes=estimate, available_bytes=budget)
    logger = logging.getLogger("gpu-profile")
    if args.trace:
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(relativeCreated).0f ms %(message)s"))
            logger.addHandler(handler)
    with cp.cuda.Device(0):
        pool = cp.cuda.MemoryPool()
        pool.set_limit(size=budget)
        with cp.cuda.using_allocator(pool.malloc):
            options = NetworkOptions(device_id=0, memory_limit=budget, logger=logger)
            if method == "path":
                return explicit_path(circuit, rails, projected, cp, pool, options, args)
            # For the product oracle, every full reflection leaves the state
            # in the span of two product states. Local gates preserve Schmidt
            # rank, and temporarily multiplying by a rank-2 MPO needs at most 4.
            config = (MPSConfig(mpo_application="exact", max_extent=args.mpo_extent, abs_cutoff=0., rel_cutoff=0.)
                      if method == "mpo" else
                      MPSConfig(mpo_application="exact", max_extent=1 << (circuit.num_qubits//2))
                      if method == "mps" else TNConfig(num_hyper_samples=args.hyper))
            start = perf_counter()
            if method == "mpo":
                state = NetworkState((2,)*circuit.num_qubits, dtype="complex128",
                                     config=config, options=options)
            else:
                state = NetworkState.from_circuit(circuit, dtype="complex128", backend="cupy",
                                                  config=config, options=options)
            with state:
                if method == "mpo":
                    apply_product_circuit(state, circuit, cp)
                cp.cuda.Device().synchronize()
                assembly = perf_counter()-start
                before = pool.total_bytes()
                times = []
                for _ in range(args.repeats):
                    start = perf_counter()
                    amplitudes, norm = state.compute_batched_amplitudes(projected, return_norm=True)
                    cp.cuda.Device().synchronize()
                    times.append(perf_counter()-start)
                after = pool.total_bytes()
                start = perf_counter()
                if not isinstance(amplitudes, cp.ndarray) or amplitudes.device.id != 0:
                    raise RuntimeError("Expected CUDA-resident amplitudes")
                data = search_order(cp.asnumpy(amplitudes), rails)
                if method == "mpo":
                    data *= np.exp(1j*float(circuit.global_phase))
                norm = float(complex(norm.item() if hasattr(norm, "item") else norm).real)
                readback = perf_counter()-start
                bonds = ([int(x.shape[-1]) for x in state.compute_output_state()[:-1]]
                         if method in {"mps", "mpo"} else None)
            return data, norm, dict(device="GPU", cuda_device=0, version=cuquantum.__version__,
                                    assembly_s=assembly, compute_s=times, readback_s=readback,
                                    pool_precontract_bytes=before, pool_postcontract_bytes=after,
                                    final_bonds=bonds, exact_mps_guard_bytes=estimate if method == "mps" else None)


def search_order(amplitudes, rails):
    order = sorted(range(len(rails)), key=lambda i: rails[i])
    return amplitudes.transpose(np.argsort(order)).ravel(order="F")


def explicit_path(circuit, rails, projected, cp, pool, options, args):
    from cuquantum.tensornet import CircuitToEinsum, Network, QiskitParserOptions

    start = perf_counter()
    parser = QiskitParserOptions(check_diagonal=args.diagonal)
    converter = CircuitToEinsum(circuit, dtype="complex128", backend=cp, options=parser)
    expression, operands = converter.batched_amplitudes({circuit.qubits[q]: v for q, v in projected.items()})
    cp.cuda.Device().synchronize()
    assembly = perf_counter()-start
    with Network(expression, *operands, options=options) as contraction:
        start = perf_counter()
        _, info = contraction.contract_path(optimize={"samples": args.hyper})
        planning = perf_counter()-start
        details = dict(operand_count=len(operands), assembly_s=assembly, planning_s=planning,
                       slices=info.num_slices, flop_estimate=info.opt_cost,
                       largest_intermediate_elements=info.largest_intermediate,
                       pool_precontract_bytes=pool.total_bytes(), diagonal_parser=args.diagonal,
                       device="GPU", cuda_device=0, norm_source="unitary circuit")
        if info.opt_cost > 3e12:
            raise AdmissionError("Contraction FLOP bound exceeded", **details)
        times = []
        for _ in range(args.repeats):
            start = perf_counter()
            output = contraction.contract(release_workspace=False)
            cp.cuda.Device().synchronize()
            times.append(perf_counter()-start)
        if not isinstance(output, cp.ndarray) or output.device.id != 0:
            raise RuntimeError("Expected a CUDA tensor contraction")
        start = perf_counter()
        data = search_order(cp.asnumpy(output), rails)
        return data, 1., dict(details, compute_s=times, readback_s=perf_counter()-start,
                              pool_postcontract_bytes=pool.total_bytes())


def product_factors(circuit):
    """Recover a reflection's product ray from the gate and its local basis changes."""
    before = [np.eye(2, dtype=complex) for _ in circuit.qubits]
    after = [mat.copy() for mat in before]
    pivot = False
    for instruction in circuit.data:
        gate = instruction.operation
        if gate.name == "mcphase" and len(instruction.qubits) == circuit.num_qubits and float(gate.params[0]) == pi:
            if pivot:
                raise ValueError("Expected one product-controlled phase gate")
            pivot = True
        elif len(instruction.qubits) == 1:
            wire = circuit.find_bit(instruction.qubits[0]).index
            local = after if pivot else before
            local[wire] = Operator(gate).data @ local[wire]
        else:
            raise ValueError("Expected a product-controlled phase with local basis changes")
    if not pivot or any(not np.allclose(a, b.conj().T, atol=1e-12, rtol=0)
                        for a, b in zip(after, before, strict=True)):
        raise ValueError("Local basis changes must be paired inverses")
    return [matrix[:, 1] for matrix in after], float(circuit.global_phase)


def projective_blocks(blocks, budget, rounds, repeats, *, phase_only=False):
    """Contract and apply each product reflection on the full CUDA state tensor."""
    from contextlib import ExitStack

    import cupy as cp
    from cuquantum.tensornet import Network, NetworkOptions

    prep = blocks["state_preparation"]
    if any(len(instruction.qubits) != 1 for instruction in prep.data):
        raise ValueError("Product contraction needs a local state preparation circuit")
    initial = [np.array([1, 0], dtype=complex) for _ in prep.qubits]
    for instruction in prep.data:
        wire = prep.find_bit(instruction.qubits[0]).index
        initial[wire] = Operator(instruction.operation).data @ initial[wire]
    names = ("phase_oracle",) if phase_only else ("phase_oracle", "diffusion")
    product = [product_factors(blocks[name]) for name in names]
    width = prep.num_qubits
    if 96*(1 << width) > budget:
        raise AdmissionError("Boundary state tensor memory guard")

    def vector(factors):
        result = cp.asarray(factors[-1])
        for factor in reversed(factors[:-1]):
            result = cp.kron(result, cp.asarray(factor))
        return result

    apply = cp.ElementwiseKernel(
        "complex128 vector, complex128 ray, complex128 projection, complex128 phase", "complex128 output",
        "output = phase * (vector - 2.0 * ray * projection);", "apply_product_reflection")
    with cp.cuda.Device(0):
        pool = cp.cuda.MemoryPool()
        pool.set_limit(size=budget)
        with cp.cuda.using_allocator(pool.malloc), ExitStack() as stack:
            start = perf_counter()
            state = vector(initial)
            if prep.global_phase:
                state *= np.exp(1j*float(prep.global_phase))
            seed = state.copy()
            rays = [(vector(factors), cp.asarray(np.exp(1j*angle))) for factors, angle in product]
            cp.cuda.Device().synchronize()
            assembly = perf_counter()-start
            start = perf_counter()
            contractions = [stack.enter_context(Network("i,i->", ray.conj(), state,
                            options=NetworkOptions(device_id=0, memory_limit=budget))) for ray, _ in rays]
            plans = [contraction.contract_path(optimize={"samples": 1})[1] for contraction in contractions]
            planning = perf_counter()-start
            before = pool.total_bytes()
            times = []
            for _ in range(repeats):
                cp.copyto(state, seed)
                cp.cuda.Device().synchronize()
                start = perf_counter()
                for _ in range(1 if phase_only else rounds):
                    for net, (ray, phase) in zip(contractions, rays, strict=True):
                        projection = net.contract(release_workspace=False)
                        apply(state, ray, projection, phase, state)
                cp.cuda.Device().synchronize()
                times.append(perf_counter()-start)
            if not isinstance(state, cp.ndarray) or state.device.id != 0:
                raise RuntimeError("Expected a CUDA state tensor")
            after = pool.total_bytes()
            start = perf_counter()
            norm = float(cp.vdot(state, state).real.item())
            data = cp.asnumpy(state)
            return data, norm, dict(device="GPU", cuda_device=0, assembly_s=assembly, planning_s=planning,
                                    compute_s=times, readback_s=perf_counter()-start,
                                    pool_precontract_bytes=before, pool_postcontract_bytes=after,
                                    contraction_plans=[dict(flops=plan.opt_cost, slices=plan.num_slices,
                                                            largest_elements=plan.largest_intermediate)
                                                       for plan in plans],
                                    tensor_reflections=(1 if phase_only else rounds*len(names)),
                                    boundary_width=width)


def matched_samples(positives, size, budget, hit):
    p = positives/size
    repeats = ceil(log1p(-hit)/log1p(-p)) if hit < 1. else None
    log_miss = 0.
    without = None
    same_cost = None
    for draw in range(1, size-positives+2):
        log_miss += log1p(-positives/(size-draw+1)) if draw <= size-positives else -np.inf
        reached = -np.expm1(log_miss)
        if draw == budget:
            same_cost = float(reached)
        if reached >= hit and without is None:
            without = draw
        if without is not None and same_cost is not None:
            break
    return dict(draws_with_replacement_to_match=repeats, draws_without_replacement_to_match=without,
                uniform_success_at_quantum_budget=float(-np.expm1(budget*log1p(-p))),
                without_replacement_success_at_quantum_budget=1. if same_cost is None else same_cost)


def circuits(args, network, target, candidates, base, ticks, value, reduced):
    if args.strategy == "product":
        phase = disjunction_phase(reduced, args.bits, target_value=value)
        diffusion = product_diffuser(args.bits)
        rails = tuple(range(args.bits))
        prep = QuantumCircuit(args.bits)
        prep.h(rails)
        search = prep.copy()
        for _ in range(args.rounds):
            search.compose(phase, inplace=True)
            search.compose(diffusion, inplace=True)
        return search, prep.compose(phase), rails, dict(state_preparation=prep, phase_oracle=phase,
                                                         diffusion=diffusion)
    if args.case == "apoptosis" and args.bits == 8:
        oracle = compile_two_tick_checkpoint(network, target, candidates, base, target_value=value)
    else:
        oracle = compile_intervention(reduced, args.bits, target_value=value)
    optimized = args.strategy == "kickback"
    phase = oracle.phase(optimized=optimized)
    prep = oracle.amplified(0)
    stages = dict(state_preparation=prep, reversible_predicate=oracle.compute,
                  phase_oracle=phase, diffusion=oracle.diffuser(optimized=optimized))
    if oracle.evolution is not None:
        stages.update(regulatory_evolution=oracle.evolution, terminal_predicate=oracle.flag_logic,
                      erase_evolution=oracle.evolution.inverse())
    if not optimized:
        mark = oracle.compute.copy_empty_like()
        mark.z(oracle.output)
        stages.update(phase_mark=mark, uncompute_predicate=oracle.compute.inverse())
    return oracle.amplified(args.rounds, optimized=optimized), prep.compose(phase), oracle.search, stages


def run(args):
    device = _device()
    if not device or device["free_mib"] < 1:
        raise RuntimeError("NVIDIA device is unavailable")
    budget = min(4096, device["free_mib"])*MIB
    stop, device_samples = Event(), [device]
    with load_case(args.model, args.case, args.bits) as (net, target, sites, base, ticks, value, context):
        start = perf_counter()
        reduced = pulse_cone(net, target, sites, base, ticks)
        symbolic = perf_counter()-start
        start = perf_counter()
        search, phase, rails, stages = circuits(args, net, target, sites, base, ticks, value, reduced)
        construction = perf_counter()-start
        start = perf_counter()
        if args.order == "grouped":
            order = [*rails, *(q for q in range(search.num_qubits) if q not in rails)]
            mapping = np.argsort(order).tolist()
            search = search.copy_empty_like().compose(search, qubits=mapping)
            phase = phase.copy_empty_like().compose(phase, qubits=mapping)
            rails = tuple(mapping[q] for q in rails)
        if args.strategy == "product" and args.backend not in {"mpo", "blocked"}:
            search, phase = lower_product_phases(search), lower_product_phases(phase)
            stages = {name: lower_product_phases(stage) if name != "state_preparation" else stage
                      for name, stage in stages.items()}
        passes = [search, phase, *stages.values()]
        compiled = [basis(circuit, args.level) for circuit in passes] if args.backend not in {"mpo", "blocked"} else passes
        search, phase, *blocks = compiled
        compilation = perf_counter()-start
        data = dict(context, case=args.case, search_bits=args.bits, strategy=args.strategy, backend=args.backend,
                    rounds=args.rounds, memory_budget_bytes=budget, device=device["name"], ordering=args.order,
                    optimization_level=args.level, symbolic_s=symbolic, construction_s=construction,
                    mpo_extent=args.mpo_extent if args.backend == "mpo" else None,
                    compilation_s=compilation, assembled=quantum_metrics(search),
                    blocks={name: quantum_metrics(block) for name, block in zip(stages, blocks, strict=True)})
        if args.plan:
            return dict(data, status="plan_only")
        run_circuit = (lambda c: dense(c, rails, budget, args.repeats, args.aer_fusion)) if args.backend == "dense" else (
            lambda c: tensor(c, rails, budget, args))
        monitor = Thread(target=monitor_gpu, args=(stop, device_samples), daemon=True)
        monitor.start()
        try:
            if args.backend == "blocked":
                actual, norm, metrics = projective_blocks(stages, budget, args.rounds, args.repeats)
                phase_check = (projective_blocks(stages, budget, 0, 1, phase_only=True)
                               if args.phase_check else None)
            else:
                actual, norm, metrics = run_circuit(search)
                phase_check = run_circuit(phase) if args.phase_check else None
            if args.profile_blocks:
                data["block_gpu"] = {
                    name: dense(block, rails, budget, 1)[2] for name, block in zip(stages, blocks, strict=True)
                }
        except AdmissionError as error:
            return dict(data, status="resource_rejected", reason=str(error), admission=error.details)
        finally:
            stop.set()
            monitor.join(timeout=3.5)
        labels = np.arange(1 << args.bits)
        start = perf_counter()
        truth = reference(net, target, sites, base, ticks, value, labels)
        enumeration = perf_counter()-start
        start = perf_counter()
        witness = structural_witness(reduced, args.bits, value)
        structure = perf_counter()-start
        start = perf_counter()
        if witness["witness"] is None or not reference(
                net, target, sites, base, ticks, value, np.array([witness["witness"]])).item():
            raise RuntimeError("Structural witness did not pass independent verification")
        verification = perf_counter()-start
        marked = int(truth.sum())
        if not 0 < marked < len(labels):
            raise RuntimeError("Expected a nonconstant benchmark predicate")
        theta = np.arcsin(np.sqrt(marked/len(labels)))
        angle = (2*args.rounds+1)*theta
        expected = np.where(truth, np.sin(angle)/np.sqrt(marked), np.cos(angle)/np.sqrt(len(labels)-marked))
        probability = float(np.sum(np.abs(actual[truth])**2))
        expected_probability = float(np.sin(angle)**2)
        try:
            parity = audit(actual, norm, expected)
            if abs(probability-expected_probability) > 1e-9:
                raise RuntimeError("Total marked probability exceeded the verification tolerance")
        except RuntimeError as error:
            return dict(data, status="verification_failed", reason=str(error), gpu=metrics,
                        measured_marked_probability=probability, ideal_marked_probability=expected_probability,
                        marked_probability_error=abs(expected_probability-probability))
        if phase_check:
            vector, phase_norm, phase_metrics = phase_check
            data["phase_control"] = dict(phase_metrics, **audit(
                vector, phase_norm, (1-2*truth.astype(np.int8))/np.sqrt(len(labels))))
        old_calls = 2*args.rounds+1
        optimized_calls = args.rounds+1
        calls = old_calls if args.strategy == "legacy" else optimized_calls
        return dict(data, status="passed", gpu=metrics, parity=parity,
                    measured_marked_probability=probability, ideal_marked_probability=expected_probability,
                    marked_probability_error=abs(expected_probability-probability), checked_amplitudes=len(labels),
                    marked=marked, truth_sha256=sha256(np.packbits(truth).tobytes()).hexdigest(),
                    phase_oracle_calls=args.rounds, final_verification_calls=1, state_preparations=1,
                    comparable_predicate_calls=calls, legacy_reference_call_budget=old_calls,
                    classical=matched_samples(marked, len(labels), calls, min(1., probability)),
                    conservative_classical=matched_samples(marked, len(labels), old_calls, min(1., probability)),
                    classical_exhaustive_s=enumeration, classical_exact_assignments=len(labels),
                    classical_structure=dict(witness, search_s=structure, verification_s=verification),
                    device_peak_sample_mib=max(row["used_mib"] for row in device_samples),
                    device_utilization_peak=max(row["utilization"] for row in device_samples))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--case", choices=("inflammation", "apoptosis"), required=True)
    parser.add_argument("--bits", type=int, choices=(4, 6, 8, 12, 16, 20), required=True)
    parser.add_argument("--rounds", type=int, choices=(1, 2, 4, 8, 16, 32), required=True)
    parser.add_argument("--backend", choices=("dense", "tensor", "mps", "mpo", "path", "blocked"), default="dense")
    parser.add_argument("--strategy", choices=("legacy", "kickback", "product"), default="legacy")
    parser.add_argument("--level", type=int, choices=(0, 1, 2, 3), default=1)
    parser.add_argument("--hyper", type=int, choices=(1, 4, 16), default=4)
    parser.add_argument("--mpo-extent", type=int, choices=(4, 16, 64), default=4)
    parser.add_argument("--repeats", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--order", choices=("interleaved", "grouped"), default="interleaved")
    parser.add_argument("--aer-fusion", choices=("default", "force", "off"), default="default")
    parser.add_argument("--diagonal", action="store_true")
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--phase-check", action="store_true")
    parser.add_argument("--profile-blocks", action="store_true")
    parser.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    if args.backend in {"mpo", "blocked"} and args.strategy != "product":
        parser.error("The product tensor methods require a product-phase circuit")
    if args.profile_blocks and (args.backend != "dense" or args.strategy == "product"):
        parser.error("Isolated block profiling uses the flag-based dense lane")
    if args.backend == "mpo" and args.mpo_extent > 4 and args.bits > 12:
        parser.error("Larger diagnostic MPO caps are bounded to at most twelve wires")
    result = run(args)
    args.output.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({key: result.get(key) for key in ("status", "rounds", "measured_marked_probability", "reason")}),
          flush=True)


if __name__ == "__main__":
    main()
