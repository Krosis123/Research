"""Bounded GPU evolution and Grover benchmarks on conditioned biological rules."""
import argparse
from hashlib import sha256
import json
import logging
from math import asin, cos, sin, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter

import networkx as nx
import numpy as np
from qiskit import QuantumCircuit, transpile

from atlantis.bnet import BnetRule, load_bnet
from atlantis.io import load_network
from atlantis.model import Network
from atlantis.quantum.bnet_engine import _device, _local_gpu_backend, _timed_statevectors
from atlantis.quantum.coherent_evolution import METHODS, compile_evolution
from tools.benchmark_coherent_depth import worst_case_mps_bytes
from tools.benchmark_direct_scaling import case_safe_export
from tools.resume_direct_gpu import atomic_save, unpacked


ROOT = Path(__file__).resolve().parents[1]
MIB = 1024**2
TOL = 1e-9


def conditioned_scope(network, snapshot, width, strategy):
    """Grow a connected scope on source sensitivities at the fixed boundary."""
    graph = nx.DiGraph()
    for target, rule in enumerate(network.rules):
        if rule is None or network.names[target] in network.clamped:
            continue
        sources = [i for i in rule.sources if network.rules[i] is not None and (i != target or strategy == "feedback")]
        rows = np.tile(snapshot, (len(sources)+1, 1))
        rows[np.arange(len(sources))+1, sources] ^= 1
        activity = np.broadcast_to(rule.evaluate(rows), (len(rows),))
        graph.add_edges_from((i, target) for i, changes in zip(sources, activity[1:] != activity[0]) if changes)
    connected = graph.to_undirected()
    rng = np.random.default_rng(904+width)
    if strategy == "feedback":
        # Grow only downstream of a live feedback seed. Each new target has an
        # in-scope source whose flip changed the original output at the boundary.
        seeds = [sorted(c) for c in nx.strongly_connected_components(graph)
                 if len(c) > 1 or graph.has_edge(next(iter(c)), next(iter(c)))]
        seeds.sort(key=lambda group: (-len(group), group))
        neighbor_graph = graph
    else:
        hubs = sorted(connected, key=lambda node: (-connected.degree(node), node))[:80]
        seeds = [(int(node),) for node in [*rng.permutation(hubs), *rng.permutation(hubs)]]
        neighbor_graph = connected
    for seed in seeds:
        nodes = set(seed)
        while len(nodes) < width:
            frontier = sorted({nbr for node in nodes for nbr in neighbor_graph[node]}-nodes)
            if not frontier:
                break
            nodes.add(int(rng.choice(frontier)))
        if len(nodes) != width:
            continue
        boundary = sorted({i for target in nodes for i in network.rules[target].sources}-nodes)
        held = {i: int(snapshot[i]) for i in boundary}
        effective = nx.DiGraph()
        effective.add_nodes_from(nodes)
        for target in sorted(nodes):
            rule = network.rules[target]
            masks = rule.anf(fixed=held)
            active = {i for j, i in enumerate(rule.sources) if any(t & (1 << j) for t in masks)}
            effective.add_edges_from((i, target) for i in active if i != target)
            if not active:
                break
        else:
            if all(effective.degree(i) for i in nodes) and nx.is_weakly_connected(effective):
                return sorted(nodes), held, effective
    raise ValueError(f"No connected {width}-variable scope had a nonconstant rule at every node")


def fixture(args):
    if args.model is None:
        fixture_name = getattr(args, "fixture", "budding-yeast-taoma15")
        path = ROOT/"examples"/"quantum"/f"{fixture_name}.json"
        if fixture_name == "budding-yeast-taoma15":
            network = load_network(path)
            model_name = "Budding yeast Taoma 15"
        else:
            from tools.attractor_benchmark_panel import source

            with TemporaryDirectory() as directory:
                network, _ = source((fixture_name, "fixture", fixture_name), None, Path(directory))
            model_name = fixture_name
        return network, dict(published_model=model_name, source_sha256=sha256(path.read_bytes()).hexdigest(),
                             source=network.metadata, dynamic_names=network.names, fixed_boundary={})
    identity = json.loads(args.history.read_text(encoding="utf-8"))
    with TemporaryDirectory() as directory:
        path = Path(directory)/"source.bnet"
        symbols, fingerprint = case_safe_export(args.model, path)
        network = load_bnet(path, **identity["identity"]["config"])
    key = identity["identity"]
    if (fingerprint != key["source_sha256"] or network.metadata["source"]["sha256"] != key["executable_sha256"]
            or [symbols[name] for name in network.names] != key["state_order"]):
        raise ValueError("Archived boundary trajectory and published source differ")
    snapshot = unpacked([identity["history"][args.boundary]], network.n)[0]
    nodes, held, effective = conditioned_scope(network, snapshot, args.width, args.scope_strategy)
    dynamic = [network.names[i] for i in nodes]
    names = dynamic+[network.names[i] for i in held]
    fixed = {network.names[i]: bit for i, bit in held.items()}
    rules = [BnetRule(network.rules[i].expression, names) for i in nodes]+[None]*len(held)
    module = Network(names, rules=rules, clamped=fixed)
    return module, dict(published_model="BBM 243 multicellular rheumatoid arthritis", source_sha256=fingerprint,
                        boundary_state_index=args.boundary, dynamic_names=[symbols[g] for g in dynamic],
                        fixed_boundary={symbols[g]: v for g, v in fixed.items()},
                        largest_effective_scc=max(map(len, nx.strongly_connected_components(effective))),
                        effective_edges=effective.number_of_edges())


def bits(labels, count):
    return ((np.asarray(labels, dtype=np.int64)[:, None] >> np.arange(count)) & 1).astype(np.uint8)


def original_evolution(network, labels, evolution):
    """Evaluate the imported source equations, after quantum execution or for terminal probes."""
    initial = np.zeros((len(labels), network.n), dtype=np.uint8)
    inputs = [network.index(gene) for gene in evolution.input_genes]
    outputs = [network.index(gene) for gene in evolution.genes]
    initial[:, inputs] = bits(labels, len(inputs))
    state = initial
    for _ in range(evolution.horizon):
        state = network.step(state)
    return state[:, outputs]


def preparation(evolution):
    circuit = evolution.circuit.copy_empty_like()
    circuit.h(list(evolution.inputs))
    circuit.s(list(evolution.inputs[::2]))
    return circuit


def phase_weights(labels, n):
    return 1j**bits(labels, n)[:, ::2].sum(axis=1) / sqrt(1 << n)


def terminal_support(network, evolution):
    n = len(evolution.inputs)
    exhaustive = n <= 15
    labels = (np.arange(1 << n) if exhaustive else
              np.random.default_rng(91).integers(0, 1 << n, 32))
    reference = original_evolution(network, labels, evolution)
    active = []
    for i, gene in enumerate(evolution.input_genes):
        other = reference[labels ^ (1 << i)] if exhaustive else original_evolution(network, labels ^ (1 << i), evolution)
        if np.any(other != reference):
            active.append(gene)
    return dict(terminal_influential_initial_variables=len(active), support_exact=exhaustive,
                influential_inputs=active, contrast_pairs_per_input=len(labels))


def full_check(actual, network, evolution, *, interference=False):
    """Check all amplitudes, including every forbidden output and workspace basis state."""
    n = len(evolution.inputs)
    labels = np.arange(1 << n)
    terminal = original_evolution(network, labels, evolution)
    phases = phase_weights(labels, n)
    indices = bits(labels, n) @ (1 << np.asarray(evolution.inputs))
    if interference:
        # U^† Z U maps the terminal phenotype to phase. The final H tests its interference.
        signed = phases*(1-2*terminal[:, 0].astype(int))
        for j in range(n):
            half = 1 << j
            shaped = signed.reshape(-1, 2, half)
            a, b = shaped[:, 0].copy(), shaped[:, 1].copy()
            shaped[:, 0], shaped[:, 1] = (a+b)/sqrt(2), (a-b)/sqrt(2)
        values = signed
    else:
        indices += terminal @ (1 << np.asarray(evolution.outputs))
        values = phases
    return vector_check(actual, indices, values, terminal if not interference else None)


def vector_check(actual, indices, expected, terminal=None, *, full_norm=None):
    actual_support = actual[indices]
    alignment = np.vdot(expected, actual_support)
    phase = np.exp(1j*np.angle(alignment))
    norm = float(np.vdot(actual, actual).real) if full_norm is None else full_norm
    amplitude_error = float(np.max(np.abs(actual_support-expected*phase)))
    outside = abs(norm-float(np.vdot(actual_support, actual_support).real))
    result = dict(amplitude_error=amplitude_error, norm_error=abs(norm-1), off_support_weight=outside,
                  amplitudes_checked=len(indices), verification="full vector" if full_norm is None else "all projected amplitudes and full norm")
    if terminal is not None:
        outcomes = terminal @ (1 << np.arange(terminal.shape[1]))
        _, inverse = np.unique(outcomes, return_inverse=True)
        spectrum = np.bincount(inverse, weights=abs(actual_support)**2)
        nonzero = spectrum[spectrum > 0]
        result.update(input_output_schmidt_rank=len(nonzero), entanglement_entropy_bits=float(-np.sum(nonzero*np.log2(nonzero))))
    return result


def grover_verify(amplitudes, network, evolution, target, value, rounds, norm=None):
    n = len(evolution.inputs)
    terminal = original_evolution(network, np.arange(1 << n), evolution)
    marked = terminal[:, evolution.genes.index(target)] == value
    count = int(marked.sum())
    size = len(marked)
    angle = (2*rounds+1)*asin(sqrt(count/size))
    expected = np.where(marked, sin(angle)/sqrt(max(1, count)),
                        cos(angle)/sqrt(max(1, size-count)))
    projected = norm is not None
    indices = (np.arange(size) if projected else
               bits(np.arange(size), n) @ (1 << np.asarray(evolution.inputs)))
    record = vector_check(amplitudes, indices, expected, full_norm=norm)
    probability = float(np.sum(abs(amplitudes[indices[marked]])**2))
    return dict(record, marked_count=count, marked_fraction=count/size, measured_success=probability,
                theoretical_success=sin(angle)**2, probability_error=abs(probability-sin(angle)**2))


def dense(circuit, budget, repeats, fusion, native):
    simulator = _local_gpu_backend(budget//MIB)
    if fusion:
        simulator.set_options(fusion_enable=True, fusion_threshold=1)
    started = perf_counter()
    if native:
        circuit = transpile(circuit, backend=simulator, optimization_level=0, num_processes=1)
    native_compile = perf_counter()-started if native else 0.
    if native and circuit.size() > 50_000:
        raise ValueError("Aer-native submission exceeds the operation budget")
    with_readout = circuit.copy()
    with_readout.save_statevector()
    stats = dict(circuits=0, gpu_seconds=0., budget=repeats)
    times = []
    for _ in range(repeats):
        start = perf_counter()
        result = _timed_statevectors(simulator, [with_readout], lambda: 105., stats)
        actual = np.asarray(result.get_statevector())
        times.append(perf_counter()-start)
    return actual, dict(run_readback_seconds=times, metadata=stats["metadata"],
                        native_compile_seconds=native_compile, executed_gate_types=dict(circuit.count_ops()),
                        executed_gates=circuit.size(), executed_depth=circuit.depth())


def tensor(circuit, method, budget, repeats, evolution, task, network, trace):
    import cupy as cp
    import cuquantum
    from cuquantum.tensornet import NetworkOptions
    from cuquantum.tensornet.experimental import MPSConfig, NetworkState, TNConfig

    pool = cp.cuda.MemoryPool()
    pool.set_limit(size=budget)
    logger = logging.getLogger("evolution.tensornet")
    if trace:
        logger.setLevel(logging.INFO)
        logger.addHandler(logging.StreamHandler())
    config = (MPSConfig(mpo_application="exact", max_extent=1 << (circuit.num_qubits//2),
                        rel_cutoff=0., abs_cutoff=0.) if method == "mps" else TNConfig(num_hyper_samples=4))
    with cp.cuda.Device(0), cp.cuda.using_allocator(pool.malloc):
        started = perf_counter()
        options = NetworkOptions(device_id=0, memory_limit=budget, logger=logger)
        with NetworkState.from_circuit(circuit, dtype="complex128", backend="cupy", config=config,
                                       options=options) as state:
            assembly = perf_counter()-started
            times, norms = [], None
            if task == "evolve" and circuit.num_qubits > 20:
                labels = np.array([0, (1 << len(evolution.inputs))-1, 37, 139]) % (1 << len(evolution.inputs))
                outputs = original_evolution(network, labels, evolution)
                positions = np.zeros((len(labels), circuit.num_qubits), dtype=np.uint8)
                positions[:, evolution.inputs] = bits(labels, len(evolution.inputs))
                positions[:, evolution.outputs] = outputs
                probes = ["".join(map(str, row)) for row in positions]
                wrong = positions[2].copy()
                wrong[evolution.outputs[0]] ^= 1
                probes.append("".join(map(str, wrong)))
                wrong_index = len(probes)-1
                scratch = sorted(set(range(circuit.num_qubits))-set(evolution.inputs)-set(evolution.outputs))
                if scratch:
                    dirty = positions[0].copy()
                    dirty[scratch[0]] = 1
                    probes.append("".join(map(str, dirty)))
                distinct = next((i for i, row in enumerate(outputs) if np.any(row != outputs[0])), None)
                if distinct is not None:
                    for first, second in ((0, distinct), (distinct, 0)):
                        crossed = positions[first].copy()
                        crossed[list(evolution.outputs)] = outputs[second]
                        probes.append("".join(map(str, crossed)))
                expected = np.pad(phase_weights(labels, len(evolution.inputs)), (0, len(probes)-len(labels)))
                for _ in range(repeats):
                    start = perf_counter()
                    values = [state.compute_amplitude(key, return_norm=(i == 0)) for i, key in enumerate(probes)]
                    first, norm = values[0]
                    actual = np.array([complex(x) for x in [first, *values[1:]]])
                    cp.cuda.Device().synchronize()
                    times.append(perf_counter()-start)
                norms = float(complex(norm).real)
                error = float(np.max(abs(actual-expected*np.exp(1j*np.angle(np.vdot(expected, actual))))))
                checked = dict(verification="selected complex amplitudes and full norm", amplitude_error=error,
                               norm_error=abs(norms-1), amplitudes_checked=len(probes), probe_labels=labels.tolist(),
                               probe_states=probes, wrong_output_amplitude=abs(actual[wrong_index]),
                               wrong_scratch_amplitude=abs(actual[wrong_index+1]) if scratch else None)
                if distinct is not None:
                    determinant = abs(actual[0]*actual[distinct]-actual[-2]*actual[-1])
                    checked["sampled_entanglement_minor_abs"] = determinant
                    if determinant > 1e-14:
                        checked["input_output_schmidt_rank_lower_bound"] = 2
            else:
                for _ in range(repeats):
                    start = perf_counter()
                    if task == "evolve":
                        values = state.compute_state_vector()
                    else:
                        fixed = {i: 0 for i in range(circuit.num_qubits) if i not in evolution.inputs}
                        values, norm = state.compute_batched_amplitudes(fixed, return_norm=True)
                        norms = float(complex(norm).real)
                    if not isinstance(values, cp.ndarray) or values.device.id != 0:
                        raise RuntimeError("Tensor backend did not return CUDA amplitudes")
                    actual = cp.asnumpy(values).ravel(order="F")
                    times.append(perf_counter()-start)
                checked = None
            bonds = ([int(a.shape[-1]) for a in state.compute_output_state()[:-1]]
                     if method == "mps" else None)
        reserved = pool.total_bytes()
    pool.free_all_blocks()
    return actual, norms, checked, dict(device="GPU", device_id=0, cuquantum=cuquantum.__version__,
                                        assembly_seconds=assembly, run_readback_seconds=times,
                                        reserved_pool_bytes=reserved, stored_bonds=bonds)


def experiment(args, row):
    network, model = fixture(args)
    row.update(model=model)
    names = [name for name in network.names if name not in network.clamped]
    if args.target:
        lookup = dict(zip(model["dynamic_names"], names, strict=True))
        target = lookup.get(args.target, args.target)
    else:
        target = names[0]
    started = perf_counter()
    evolution = compile_evolution(network, args.horizon, method=args.method, layout=args.layout,
                                  readouts=(target,) if args.compact else None, trim_initial=args.trim_initial)
    row.update(writer_seconds=perf_counter()-started, variables=len(names), terminal_readouts=len(evolution.outputs),
               independent_qubits=len(evolution.inputs), wires=evolution.circuit.num_qubits,
               prepared_initial_variables=evolution.input_genes,
               scratch=evolution.scratch, writer_gates=evolution.circuit.size(),
               writer_depth=evolution.circuit.depth(), unique_nodes_per_tick=evolution.layers)
    device = _device()
    if not device or not device["free_mib"]:
        raise ValueError("GPU telemetry unavailable")
    budget = min(4096, device["free_mib"])*MIB
    width = evolution.circuit.num_qubits
    row["memory_budget_mib"] = budget//MIB
    if args.backend == "dense" and (48*(1 << width) > budget or width > 24):
        raise ValueError(f"Dense memory or full-vector verification guard for {width} wires")
    if args.backend == "mps" and worst_case_mps_bytes(width) > budget:
        raise ValueError(f"Worst-case exact MPS storage {worst_case_mps_bytes(width)} bytes exceeds budget")
    if args.backend == "tensor" and width > 120:
        raise ValueError("Bounded exact contraction pilot admits up to 120 wires")
    if args.task == "grover":
        if not evolution.inputs:
            raise ValueError("The terminal predicate has no dependence on the initial state")
        row["phase_oracle_gates"] = (evolution.circuit.size() if args.kickback else
                                    evolution.phase(target, args.value).size())
        human = dict(zip(names, model["dynamic_names"], strict=True))
        row.update(target=human[target], search_variables=[human[g] for g in evolution.input_genes],
                   value=args.value, kickback=args.kickback)
        circuit = evolution.grover(target, args.value, args.rounds, kickback=args.kickback)
    else:
        circuit = preparation(evolution)
        if args.task == "interference":
            circuit.compose(evolution.phase(target), inplace=True)
            circuit.h(list(evolution.inputs))
        else:
            circuit.compose(evolution.circuit, inplace=True)
    started = perf_counter()
    compiled = transpile(circuit, basis_gates=["u", "cx"], optimization_level=args.optimization,
                         seed_transpiler=19)
    row.update(compile_seconds=perf_counter()-started, gates=compiled.size(),
               depth=compiled.depth(), cx=compiled.count_ops().get("cx", 0))
    if compiled.size() > 100_000 and not args.aer_native:
        raise ValueError("Compiled circuit exceeds the pilot gate budget")
    atomic_save(args.output, dict(row, status="running"))
    if args.backend == "dense":
        actual, performance = dense(circuit if args.aer_native else compiled, budget, args.repeats,
                                    args.fusion, args.aer_native)
        norm, checked = None, None
    else:
        actual, norm, checked, performance = tensor(compiled, args.backend, budget, args.repeats, evolution,
                                                     args.task, network, args.trace)
    if args.task == "grover":
        checked = grover_verify(actual, network, evolution, target, args.value, args.rounds, norm)
    elif checked is None and norm is None:
        checked = full_check(actual, network, evolution, interference=args.task == "interference")
    elif checked is None:
        raise ValueError("Use dense GPU for this pilot's interference readout")
    row.update(verification=checked, performance=performance)
    if args.task == "evolve":
        row["causal_scope"] = terminal_support(network, evolution)
    errors = [value for key, value in checked.items() if key.endswith("_error") or key == "off_support_weight"]
    if not errors or any(not np.isfinite(x) or x > TOL for x in errors):
        raise RuntimeError(f"Quantum verification failed: {checked}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--fixture", choices=("budding-yeast-taoma15", "rossini4", "giacomantonio5"),
                        default="budding-yeast-taoma15")
    parser.add_argument("--history", type=Path, default=ROOT/"docs/biological-gpu-scaling/results/ra1076-trajectory.json")
    parser.add_argument("--boundary", type=int, default=25)
    parser.add_argument("--width", type=int, choices=(8, 12, 16, 20, 32), default=8)
    parser.add_argument("--scope-strategy", choices=("connected", "feedback"), default="connected")
    parser.add_argument("--horizon", type=int, choices=(1, 2, 4, 8, 16), default=1)
    parser.add_argument("--method", choices=METHODS, default="shared")
    parser.add_argument("--layout", choices=("paired", "registers"), default="paired")
    parser.add_argument("--backend", choices=("dense", "tensor", "mps"), default="dense")
    parser.add_argument("--task", choices=("evolve", "interference", "grover"), default="evolve")
    parser.add_argument("--target")
    parser.add_argument("--value", type=int, choices=(0, 1), default=1)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--compact", action="store_true", help="Use only the selected terminal and its actual cone")
    parser.add_argument("--kickback", action="store_true", help="Keep the selected output in its phase eigenstate")
    parser.add_argument("--trim-initial", action="store_true", help="Omit unused initial rails from shared evolution")
    parser.add_argument("--repeats", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--optimization", type=int, choices=(0, 1, 2), default=1)
    parser.add_argument("--fusion", action="store_true")
    parser.add_argument("--aer-native", action="store_true",
                        help="Run native Aer gates and report u,cx resources separately")
    parser.add_argument("--trace", action="store_true")
    args = parser.parse_args()
    if args.task == "interference" and (args.target or args.backend != "dense"):
        parser.error("Interference uses the first gene and dense GPU in this pilot")
    if args.compact and args.task != "grover":
        parser.error("Selective terminal readout is a Grover experiment option")
    if args.kickback and not args.compact:
        parser.error("Kickback requires a compact terminal readout")
    if args.aer_native and args.backend != "dense":
        parser.error("Native Aer gates require the dense backend")
    readings, stop = [], Event()

    def monitor():
        while not stop.wait(.2):
            if current := _device():
                readings.append(current)

    thread = Thread(target=monitor, daemon=True)
    initial = _device()
    started = perf_counter()
    thread.start()
    row = dict(task=args.task, backend=args.backend, method=args.method, layout=args.layout,
               scope_strategy=args.scope_strategy, trim_initial=args.trim_initial, aer_native=args.aer_native,
               horizon=args.horizon, rounds=args.rounds if args.task == "grover" else None,
               requested_variables=args.width if args.model else
               {"rossini4": 4, "giacomantonio5": 5, "budding-yeast-taoma15": 15}[args.fixture])
    try:
        experiment(args, row)
        row.update(status="passed")
    except ValueError as error:
        row.update(status="rejected", reason=str(error))
    except Exception as error:
        row.update(status="failed", reason=f"{type(error).__name__}: {error}")
    finally:
        stop.set()
        thread.join(timeout=3)
    row.update(wall_seconds=perf_counter()-started, baseline=initial,
               device_peak_mib=max((item["used_mib"] for item in readings), default=None),
               device_peak_utilization=max((item["utilization"] for item in readings), default=None),
               telemetry_samples=len(readings))
    atomic_save(args.output, row)
    print(json.dumps({k: row[k] for k in ("status", "task", "backend", "horizon", "wires", "wall_seconds", "reason")
                      if k in row}), flush=True)


if __name__ == "__main__":
    main()
