"""Public bounded GPU execution for imported synchronous BNET networks."""
from collections import Counter
from dataclasses import asdict, dataclass
from importlib.util import find_spec
import shutil
import subprocess
from threading import Event, Thread
from time import perf_counter
from types import SimpleNamespace

import networkx as nx
import numpy as np

from ..basin_trajectories import batch_cycle_details, canonical
from ..bnet import BnetRule, regulatory_edges
from ..coverage import Stratum, audit, verify_proposals
from ..feedback import Reconstruction, conditioned_graphs, feedback_vertices

COMPILERS = ("auto", "anf", "adaptive")
MODES = ("auto", "direct", "tables", "grouped", "dense", "tensor", "mps")


@dataclass(frozen=True)
class BnetSettings:
    mode: str = "auto"
    allow_classical_rules: bool = False
    starts: int = 8
    horizon: int = 256
    distribution: str = "uniform"
    seed: int = 42
    memory_mib: int = 4096
    timeout: int = 240
    period: int = 1
    circuit_budget: int = 12000
    audit_samples: int = 0
    compiler: str = "anf"
    confidence: float = .95
    direct_batch_size: int = 16
    direct_alternative_width: int = 21
    retain_fixed_controls: bool = False
    direct_pack_width: int = 0


# The dataclass defaults stay frozen so archived scripts replay unchanged. The desktop
# and command line start from this profile and record every setting in the result.
INTERACTIVE_PROFILE = dict(compiler="auto", circuit_budget=50000, direct_batch_size=128,
                           direct_pack_width=12, timeout=290)


class ExecutionUnavailable(RuntimeError):
    """A request yielded no admissible GPU execution."""


def _device():
    smi = shutil.which("nvidia-smi") or "/usr/lib/wsl/lib/nvidia-smi"
    try:
        rows = subprocess.check_output(
            [smi, "--query-gpu=name,memory.free,memory.used,utilization.gpu",
             "--format=csv,noheader,nounits", "-i", "0"],
            text=True, timeout=3, stderr=subprocess.DEVNULL
        ).splitlines()
        name, free, used, utilization = rows[0].rsplit(",", 3)
        return dict(name=name.strip(), free_mib=int(free), used_mib=int(used),
                    utilization=int(utilization))
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def _validate(network, settings):
    s = settings
    if s.mode not in MODES or s.distribution not in ("uniform", "zero", "boolean", "threshold"):
        raise ValueError("Unsupported execution mode or initial distribution")
    if s.compiler not in COMPILERS:
        raise ValueError("Unsupported BNET compiler policy")
    if not .5 <= s.confidence < 1:
        raise ValueError("Confidence must be at least 0.5 and below 1")
    if s.distribution == "threshold" and not network.metadata.get("threshold_groups"):
        raise ValueError("Threshold sampling requires a declared encoding")
    limits = {"starts": (1, 256), "horizon": (1, 4096), "memory_mib": (1, 4096),
              "timeout": (1, 295), "period": (1, 4), "circuit_budget": (1, 50000),
              "audit_samples": (0, 10000), "seed": (0, (1 << 32)-1),
              "direct_batch_size": (1, 128), "direct_alternative_width": (1, 26)}
    for name, (lo, hi) in limits.items():
        value = getattr(s, name)
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError(f"{name} must be an integer in [{lo}, {hi}]")
    if type(s.direct_pack_width) is not int or s.direct_pack_width not in (0, *range(2, 13)):
        raise ValueError("direct_pack_width must be 0 or an integer in [2, 12]")
    if s.starts * s.horizon * network.n > 32 * 1024**2:
        raise ValueError("Trajectory history exceeds the admission budget")
    if network.weights is not None or any(r is not None and not isinstance(r, BnetRule)
                                          for r in network.rules):
        raise ValueError("Load this network with the BNET importer")
    missing = [name for name, rule in zip(network.names, network.rules, strict=True)
               if rule is None and name not in network.clamped]
    if missing:
        raise ValueError("Provide explicit fixed input values for: " + ", ".join(missing))


def _local_plan(network, max_width=16, *, compiler="anf", alternative_width=21, retain_fixed_controls=False):
    from .ross.grouped import grouped_plan
    from .ross.model import Rule
    from .ross.modular import Module, graph_from_supports, supports
    from .reversible_bnet import anf_lowering, select
    from .staged import stages

    fixed = {network.names.index(name): bit for name, bit in network.clamped.items()}
    folded_inputs = {} if retain_fixed_controls else fixed
    rules, fallback, alternatives, decisions = [], {}, {}, {}
    levels, wires = {}, network.n  # Indices from network.n are measured intermediate bits.
    for target, rule in enumerate(network.rules):
        if target in fixed:
            rules.append(Rule("", (), (), (0,) if fixed[target] else ()))
            continue
        try:
            terms = rule.anf(fixed=folded_inputs, max_products=150000)
            mask = 0
            for term in terms:
                mask |= term
            if mask.bit_count() >= max_width:
                raise ValueError(f"Local support exceeds {max_width-1} inputs")
        except ValueError as error:
            fallback[target] = str(error)
            terms = ()
        if compiler == "adaptive" and (target in fallback or len(terms) >= 64):
            baseline = None if target in fallback else anf_lowering(rule.sources, terms)
            choice, profile = select(rule, folded_inputs, alternative_width, baseline)
            decisions[network.names[target]] = dict(
                profile, anf_rejection=fallback.get(target),
                selected=choice.strategy if choice else "classical")
            if choice and choice.strategy != "anf":
                alternatives[target] = choice
                fallback.pop(target, None)
                terms = ()
        if compiler == "auto" and target in fallback:
            started = perf_counter()
            profile = dict(anf_rejection=fallback[target])
            try:
                compiled = stages(target, rule, folded_inputs, alternative_width, wires)
            except ValueError as error:
                fallback[target] = str(error)
                profile.update(selected="classical", rejected={"staged": str(error)})
            else:
                fallback.pop(target)
                for stage in compiled:
                    alternatives[stage.output] = stage.lowering
                    if stage.level:
                        levels[stage.output] = stage.level
                    wires = max(wires, stage.output+1)
                profile.update(selected="esop", stages=len(compiled),
                               stage_levels=1+max(stage.level for stage in compiled),
                               wires=max(stage.lowering.width for stage in compiled),
                               gates=sum(len(stage.lowering.gates) for stage in compiled),
                               controlled=sum(len(g) > 1 for stage in compiled for g in stage.lowering.gates),
                               live_nodes=max(stage.lowering.symbolic_size for stage in compiled))
            profile["seconds"] = perf_counter()-started
            decisions[network.names[target]] = profile
        rules.append(Rule("", tuple(rule.sources), (), terms))
    net = SimpleNamespace(rules=rules, n=network.n, alternatives=alternatives, levels=levels, wires=wires)
    modules = tuple(m for m in grouped_plan(net, max_width=max_width)
                    if all(i not in fixed and i not in fallback and i not in alternatives for i in m.outputs))
    modules += tuple(Module(rule.inputs, (i,)) for i, rule in alternatives.items())
    deps = list(supports(net))
    for i, rule in alternatives.items():
        if i < network.n:
            pending, reached = list(rule.inputs), set()
            while pending:
                source = pending.pop()
                if source < network.n:
                    reached.add(source)
                else:
                    pending.extend(alternatives[source].inputs)
            deps[i] = frozenset(reached)
    for i in fallback:
        deps[i] = frozenset(network.rules[i].sources)-fixed.keys()
    graph = graph_from_supports(deps)
    graph.remove_nodes_from(fixed)
    cut, _, _ = feedback_vertices(graph, exact_limit=0)
    stats = dict(
        largest_scc=max(map(len, nx.strongly_connected_components(graph)), default=0),
        feedback_candidate_size=len(cut),
        max_fanin=max(map(len, deps), default=0),
        max_two_tick_cone=max((len(cs.union(*(deps[i] for i in cs))) for cs in deps), default=0),
        module_count=len(modules), max_module_wires=max(
            max((r.width for r in alternatives.values()), default=0),
            min(max_width, max((m.width+1 for m in modules if m.outputs[0] not in alternatives), default=0))),
        module_width_limit=max_width,
        compiler_policy=compiler, compiler_decisions=decisions,
        intermediate_bits=wires-network.n, stage_levels=1+max(levels.values(), default=0),
        retain_fixed_controls=retain_fixed_controls,
        fixed_input_controls=sum(len(set(module.inputs) & fixed.keys()) for module in modules),
        local_anf_terms=sum(len(r.anf_terms) for r in rules),
    )
    return net, modules, fallback, stats


def _coherent_plan(network, period, memory, mode):
    from .ross.feedback_oracle import feedback_phase, feedback_trace_residuals

    if network.metadata.get("threshold_groups"):
        raise ExecutionUnavailable("Explicit threshold groups require hybrid execution; the coherent oracle scans unrestricted feedback bits")
    graph, _, fixed = conditioned_graphs(network)
    cut, order, _ = feedback_vertices(graph, exact_limit=0)
    trace_width = len(cut) * period
    limit = 24 if period == 4 else 20
    if not 1 <= trace_width <= limit:
        raise ExecutionUnavailable(f"Verified feedback cut needs {trace_width} trace bits; compiler accepts 1–{limit}")
    plan = Reconstruction(network, cut, order, fixed)
    residuals, products = feedback_trace_residuals(plan, period)
    oracle = feedback_phase(residuals, period=period, share=True)
    width = oracle.num_qubits
    estimate = 48 * (1 << width)
    if mode == "dense" and estimate > memory * 1024**2:
        raise ExecutionUnavailable(f"Dense coherent working estimate {estimate/1024**2:.2f} MiB exceeds {memory} MiB")
    if mode == "mps" and width > 21:
        raise ExecutionUnavailable("Exact GPU MPS is admitted through 21 circuit qubits")
    if mode == "tensor" and (width > 28 or oracle.size() > 2000):
        raise ExecutionUnavailable("No validated tensor admission estimate for this circuit size")
    if mode == "mps":
        # Worst-case resident MPS tensor payload. Workspace is admitted separately by cuTensorNet.
        bonds = [1 << min(cut, width-cut) for cut in range(width+1)]
        payload = 32 * sum(a*b for a, b in zip(bonds, bonds[1:]))
        if 3*payload > memory * 1024**2:
            raise ExecutionUnavailable("Exact MPS resident estimate exceeds the GPU memory budget")
    return plan, residuals, dict(trace_bits=trace_width, oracle_wires=width,
                                 raw_oracle_gates=oracle.size(), symbolic_products=products,
                                 dense_working_bytes=estimate,
                                 mps_resident_bytes=payload if mode == "mps" else None)


def _mib(width):
    return round(48*(1 << width)/1024**2, 3)


def _diagnose(network, fallback, stats, s, memory, alternative_width):
    """Explain each rejected function and probe the compiler that would admit it."""
    from .staged import stages

    fixed = {} if s.retain_fixed_controls else {network.names.index(k): v for k, v in network.clamped.items()}
    available = stats["module_width_limit"] if s.compiler == "anf" else alternative_width
    records, unresolved = [], []
    for target, reason in fallback.items():
        rule, name = network.rules[target], network.names[target]
        record = dict(rule=name, reason=reason, fan_in=len(rule.sources),
                      category="symbolic compiler budget" if "budget" in reason else "circuit width",
                      available_wires=available, available_memory_mib=memory)
        rejected = stats["compiler_decisions"].get(name, {}).get("rejected")
        if rejected:
            record["strategies_rejected"] = rejected
        if s.compiler != "auto":
            try:
                compiled = stages(target, rule, fixed, alternative_width, network.n)
                width = max(stage.lowering.width for stage in compiled)
                record.update(required_wires=width, required_memory_mib=_mib(width), stages=len(compiled))
            except ValueError as error:
                record["auto_rejection"] = str(error)
        if "required_wires" not in record:
            unresolved.append(name)
        records.append(record)
    suggestions = {}
    if len(unresolved) < len(records):
        suggestions["compiler"] = "auto"
    if unresolved:
        suggestions["memory_mib"] = "Increase the GPU memory limit or free GPU memory"
    return records, suggestions


def rejection_message(plan):
    """Readable, complete explanation of a rejected plan."""
    lines = [*plan["rejection_reasons"]]
    records = plan.get("rejected_rules", ())
    if records:
        lines += ["", f"{len(records)} regulatory function(s) have no circuit under the "
                      f"'{plan['compiler_policy']}' compiler:"]
        for row in records:
            needed = (f"needs {row['required_wires']} wires (~{row['required_memory_mib']} MiB)"
                      + (f" in {row['stages']} stages" if row["stages"] > 1 else "")
                      if "required_wires" in row else "no admissible circuit found")
            lines.append(f"  {row['rule']} (fan-in {row['fan_in']}): {row['reason']} [{row['category']}]; "
                         f"{needed}, {row['available_wires']} wires and {row['available_memory_mib']} MiB available")
        suggested = plan.get("suggested_settings", {})
        if suggested.get("compiler"):
            lines += ["", "Suggested setting: Reversible compiler = auto (--compiler auto). It compiled "
                          f"{sum('required_wires' in row for row in records)} of these "
                          f"{len(records)} functions as exact quantum circuits during this check."]
        if suggested.get("memory_mib"):
            lines += ["", suggested["memory_mib"]+"."]
    return "\n".join(lines)


def plan_bnet(network, settings=BnetSettings()):
    """Return estimates and rejection reasons without launching quantum circuits."""
    _validate(network, settings)
    device = _device()
    memory = min(settings.memory_mib, device["free_mib"]) if device else settings.memory_mib
    return _plan(network, settings, device, memory)[0]


def _plan(network, s, device, memory):
    mode = {"auto": "direct", "grouped": "tables"}.get(s.mode, s.mode)
    coherent = None
    local = None
    reasons = []
    details = {"requested_mode": s.mode, "selected_mode": mode, "device": device,
               "effective_memory_mib": memory, "rejection_reasons": reasons,
               "selection_policy": "Auto executes grouped GPU circuits directly. Table execution requires an explicit mode.",
               "tensor_complexity": "Contraction workspace and MPS rank depend on the compiled circuit."}
    if device is None:
        reasons.append("NVIDIA device telemetry is unavailable")
    if memory < 1:
        reasons.append("No available GPU working memory")
    dependencies = ("cupy", "cuquantum") if mode in ("tensor", "mps") else ("qiskit_aer",)
    if any(find_spec(name) is None for name in dependencies):
        reasons.append(f"Install the existing isolated GPU environment with {', '.join(dependencies)}")
    if mode in ("direct", "tables"):
        budget_width = max(1, (memory*1024**2//48).bit_length()-1)
        max_width = min(16, budget_width)
        alternative_width = min(s.direct_alternative_width if mode == "direct" else 21, budget_width)
        local = _local_plan(network, max_width, compiler=s.compiler,
                            alternative_width=alternative_width,
                            retain_fixed_controls=s.retain_fixed_controls)
        _, modules, fallback, stats = local
        details.update(stats, alternative_width_limit=alternative_width,
                       classical_rules={network.names[i]: reason for i, reason in fallback.items()})
        if not modules:
            reasons.append("No regulatory rule passed grouped GPU compilation")
        if fallback and not s.allow_classical_rules:
            reasons.append("Partial classical regulatory evaluation is prohibited")
            details["rejected_rules"], details["suggested_settings"] = _diagnose(
                network, fallback, stats, s, memory, alternative_width)
        if len(modules) > s.circuit_budget:
            reasons.append("Grouped compilation exceeds the requested circuit budget")
        if 48 * (1 << stats["max_module_wires"]) > memory * 1024**2:
            reasons.append("Local statevector estimate exceeds the GPU memory budget")
    else:
        details["classical_rules"] = {}
        try:
            coherent = _coherent_plan(network, s.period, memory, mode)
            details.update(coherent[2])
        except (ValueError, ExecutionUnavailable) as error:
            reasons.append(str(error))
    return details, local, coherent


def _encoding(network, distribution="uniform"):
    declared = distribution != "boolean"
    groups = [tuple(network.names.index(name) for name in group)
              for group in network.metadata.get("threshold_groups", ()) if declared]
    fixed = {network.names.index(name): bit for name, bit in network.clamped.items()}

    def validate(rows):
        for group in groups:
            if np.any(rows[:, group[1:]] > rows[:, group[:-1]]):
                raise ValueError(f"Original update or provided state violates the explicit threshold encoding at {network.names[group[0]]}")
        return rows

    def draw(rng, count, zero=False):
        rows = (np.zeros((count, network.n), dtype=np.uint8) if zero else
                rng.integers(0, 2, size=(count, network.n), dtype=np.uint8))
        for group in groups:
            lo = max((i+1 for i, g in enumerate(group) if fixed.get(g) == 1), default=0)
            hi = min((i for i, g in enumerate(group) if fixed.get(g) == 0), default=len(group))
            levels = np.full(count, lo) if zero else rng.integers(lo, hi+1, size=count)
            rows[:, group] = levels[:, None] > np.arange(len(group))
        for i, bit in fixed.items():
            rows[:, i] = bit
        return validate(rows)

    return validate, draw


def _timed_statevectors(backend, circuits, wait, stats):
    if stats["circuits"] + len(circuits) > stats["budget"]:
        raise ExecutionUnavailable(
            f"GPU circuit budget reached after {stats['circuits']} of {stats['budget']} circuits. "
            "Raise the circuit budget (--circuit-budget, at most 50000), pack independent circuits "
            "(--direct-pack-width 12), or reduce the number of starts")
    timeout = wait()
    started = perf_counter()
    job = backend.run(circuits, shots=1)
    submitted = perf_counter()
    try:
        result = job.result(timeout=timeout)
    except TimeoutError as error:
        job.cancel()
        raise ExecutionUnavailable("GPU job exceeded the deadline") from error
    stats["gpu_seconds"] += perf_counter()-started
    stats["gpu_submit_seconds"] = stats.get("gpu_submit_seconds", 0.) + submitted-started
    if not result.success or len(result.results) != len(circuits):
        raise ExecutionUnavailable(f"Aer GPU execution failed: {result.status}")
    by_width = stats.setdefault("gpu_experiments_by_width", {})
    for item in result.results:
        meta = item.metadata or {}
        if meta.get("device") != "GPU" or meta.get("cuStateVec_enable") is not True:
            raise ExecutionUnavailable("Aer metadata did not confirm GPU cuStateVec execution")
        width = str(meta.get("num_qubits", "unknown"))
        bucket = by_width.setdefault(width, dict(circuits=0, reported_seconds=0., timed=0, reported_memory_mib=0))
        bucket["circuits"] += 1
        bucket["reported_memory_mib"] = max(bucket["reported_memory_mib"], meta.get("required_memory_mb") or 0)
        duration = getattr(item, "time_taken", None)
        if duration is not None:
            bucket["timed"] += 1
            bucket["reported_seconds"] += duration
    stats["metadata"] = result.results[0].metadata
    stats["circuits"] += len(circuits)
    stats["gpu_jobs"] = stats.get("gpu_jobs", 0) + 1
    stats["largest_gpu_batch"] = max(stats.get("largest_gpu_batch", 0), len(circuits))
    return result


def _local_gpu_backend(memory):
    from qiskit_aer import AerSimulator

    return AerSimulator(method="statevector", device="GPU", cuStateVec_enable=True,
                        max_memory_mb=memory, max_parallel_threads=2, max_parallel_experiments=1)


def _pack_direct_circuits(queue, pack_width):
    """Combine independent local circuits and make each output marginal addressable."""
    from qiskit import QuantumCircuit

    if not pack_width:
        circuits = []
        for prepared, module, _ in queue:
            prepared.save_probabilities(list(range(len(module.inputs), module.width)))
            circuits.append(prepared)
        return circuits, [(i, "probabilities") for i in range(len(circuits))]
    groups = []
    for prepared, module, _ in queue:
        width = prepared.num_qubits
        if not groups or groups[-1][0] + width > pack_width:
            groups.append((width, [(prepared, module)]))
        else:
            prior_width, bodies = groups[-1]
            bodies.append((prepared, module))
            groups[-1] = (prior_width + width, bodies)
    circuits, locations = [], []
    for slot, (width, bodies) in enumerate(groups):
        combined = QuantumCircuit(width)
        offset = 0
        for group, (prepared, module) in enumerate(bodies):
            combined.compose(prepared, qubits=range(offset, offset+prepared.num_qubits), inplace=True)
            label = f"group_{group}"
            combined.save_probabilities(list(range(offset+len(module.inputs), offset+module.width)), label=label)
            locations.append((slot, label))
            offset += prepared.num_qubits
        circuits.append(combined)
    return circuits, locations


def _prepare_hybrid(network, local, mode, memory, validate, wait, stats, direct_batch_size=16, *, pack_width=0):
    from qiskit import QuantumCircuit, transpile
    from .ross.grouped import grouped_circuit
    from .ross.modular import decode_joint, step

    net, modules, fallback, plan = local
    levels, total_wires = getattr(net, "levels", {}), getattr(net, "wires", network.n)
    written = [i for module in modules for i in module.outputs]
    planned_targets = [i for i in written if i < network.n]
    held = {i: network.clamped[name] for i, name in enumerate(network.names) if name in network.clamped}
    if Counter(written + list(fallback) + list(held)) != Counter(range(total_wires)):
        raise ExecutionUnavailable("The circuit plan must account for every regulatory target exactly once")
    if pack_width and (mode != "direct" or not 2 <= pack_width <= 12 or 48 * (1 << pack_width) > memory*1024**2):
        raise ExecutionUnavailable("Product packing exceeds the direct mode width or memory budget")
    backend = _local_gpu_backend(memory)
    if "GPU" not in backend.available_devices():
        raise ExecutionUnavailable("Qiskit Aer GPU is unavailable in this environment")
    started = perf_counter()
    circuits = []
    for module in modules:
        lowering = net.alternatives.get(module.outputs[0])
        if lowering is None:
            circuits.append(grouped_circuit(net, module, max_width=plan["module_width_limit"]))
            continue
        circuit = QuantumCircuit(lowering.width)
        for i in range(len(lowering.inputs)):
            circuit.h(i)
        lowering.append(circuit, tuple(range(lowering.width)))
        circuits.append(circuit)
    if mode == "direct":
        for circuit, m in zip(circuits, modules, strict=True):
            del circuit.data[:len(m.inputs)]
    circuits = transpile(circuits, backend=backend, num_processes=1, optimization_level=0)
    stats["compilation_seconds"] = perf_counter()-started
    if any(c.depth() > 200000 or c.size() > 500000 for c in circuits):
        raise ExecutionUnavailable("A grouped circuit exceeds the existing depth/gate budget")
    stats["max_wires"] = max(c.num_qubits for c in circuits)
    stats["compiled_gates"] = sum(c.size() for c in circuits)
    stats["compiled_cx"] = sum(c.count_ops().get("cx", 0) for c in circuits)
    stats["compiled_mcx"] = sum(c.count_ops().get("mcx", 0) for c in circuits)
    stats["compiled_gate_types"] = dict(sum((Counter(c.count_ops()) for c in circuits), Counter()))
    stats["compiled_max_depth"] = max(c.depth() for c in circuits)
    stats["gpu_rules"] = [network.names[i] for i in planned_targets]
    schedule = {}
    for i, module in enumerate(modules):
        schedule.setdefault(levels.get(module.outputs[0], 0), []).append(i)
    tables = None
    if mode == "tables":
        tables = []
        for offset in range(0, len(circuits), 16):
            batch = [c.copy() for c in circuits[offset:offset+16]]
            for c in batch:
                c.save_statevector()
            result = _timed_statevectors(backend, batch, wait, stats)
            for j, m in enumerate(modules[offset:offset+16]):
                values = result.get_statevector(j).probabilities(qargs=list(range(m.width)))
                tables.append(decode_joint(values, m))

    def transition(rows):
        wait()
        # Every stage reads the old state. Later stages also read earlier measured bits.
        source = rows
        if total_wires > network.n:
            source = np.zeros((len(rows), total_wires), dtype=rows.dtype)
            source[:, :network.n] = rows
        if mode == "tables":
            result = np.empty_like(source)
            for _, chosen in sorted(schedule.items()):
                partial = step(source, [modules[i] for i in chosen], [tables[i] for i in chosen])
                outputs = [j for i in chosen for j in modules[i].outputs]
                result[:, outputs] = partial[:, outputs]
                intermediate = [j for j in outputs if j >= network.n]
                source[:, intermediate] = result[:, intermediate]
        else:
            result = np.empty_like(source)
            queue = []
            pending = perf_counter()

            def flush():
                nonlocal pending
                packed, locations = _pack_direct_circuits(queue, pack_width)
                stats["direct_prepare_seconds"] = stats.get("direct_prepare_seconds", 0.) + perf_counter()-pending
                values = _timed_statevectors(backend, packed, wait, stats)
                received = perf_counter()
                stats["local_group_instances"] = stats.get("local_group_instances", 0) + len(queue)
                stats["max_submitted_wires"] = max(stats.get("max_submitted_wires", 0),
                                                   max(circuit.num_qubits for circuit in packed))
                if plan.get("retain_fixed_controls"):
                    for circuit in packed:
                        counts = stats.setdefault("submitted_gate_types", Counter())
                        counts.update({name: count for name, count in circuit.count_ops().items()
                                       if not name.startswith("save_")})
                        depth = circuit.depth(lambda instruction: not instruction.operation.name.startswith("save_"))
                        stats["submitted_max_depth"] = max(depth, stats.get("submitted_max_depth", 0))
                payload = 0
                for (slot, label), (_, module, indices) in zip(locations, queue, strict=True):
                    probabilities = values.data(slot)[label]
                    payload += np.asarray(probabilities).nbytes
                    label = int(np.argmax(probabilities))
                    error = abs(float(probabilities[label])-1)
                    if not np.isfinite(error) or error > 1e-9:
                        raise RuntimeError("Grouped direct result is not a deterministic update")
                    stats["max_output_probability_error"] = max(stats["max_output_probability_error"], error)
                    result[np.ix_(indices, module.outputs)] = (label >> np.arange(len(module.outputs))) & 1
                queue.clear()
                pending = perf_counter()
                stats["direct_decode_seconds"] = stats.get("direct_decode_seconds", 0.) + pending-received
                stats["host_probability_bytes"] = stats.get("host_probability_bytes", 0) + payload

            for _, chosen in sorted(schedule.items()):
                for circuit, m in ((circuits[i], modules[i]) for i in chosen):
                    local_inputs = source[:, m.inputs]
                    if len(rows) == 1:
                        combinations, inverse = local_inputs, (0,)
                    else:
                        combinations, inverse = np.unique(local_inputs, axis=0, return_inverse=True)
                    for i, assignment in enumerate(combinations):
                        prepared = circuit.copy_empty_like()
                        wires = np.flatnonzero(assignment).tolist()
                        if wires:
                            prepared.x(wires)
                        prepared.compose(circuit, inplace=True)
                        queue.append((prepared, m, (0,) if len(rows) == 1 else np.flatnonzero(inverse == i)))
                        if len(queue) == direct_batch_size:
                            flush()
                if queue:
                    flush()
                intermediate = [j for i in chosen for j in modules[i].outputs if j >= network.n]
                source[:, intermediate] = result[:, intermediate]
        result = result[:, :network.n]
        for target in fallback:
            result[:, target] = network.rules[target].evaluate(rows)
        for target, bit in held.items():
            result[:, target] = bit
        return validate(result)

    return transition


def _hybrid(network, local, mode, s, memory, initial, validate, wait, stats, verify_transitions):
    gpu_transition = _prepare_hybrid(network, local, mode, memory, validate, wait, stats,
                                     s.direct_batch_size, pack_width=s.direct_pack_width if mode == "direct" else 0)

    def transition(rows):
        result = gpu_transition(rows)
        if verify_transitions:
            started = perf_counter()
            expected = network.step(rows)
            if not np.array_equal(result, expected):
                raise RuntimeError("Independent replay disagrees with a GPU synchronous transition")
            stats["verified_transition_rows"] += len(rows)
            stats["transition_verification_seconds"] += perf_counter()-started
        return result

    started = perf_counter()
    proxy = SimpleNamespace(step=transition, clamped=network.clamped, names=network.names)
    cycles, updates, transients = batch_cycle_details(proxy, initial, s.horizon)
    stats["trajectory_seconds"] = perf_counter()-started
    stats["updates"] = updates
    resolved = [value for value in transients if value is not None]
    stats["transient_lengths"] = transients
    stats["transient_summary"] = dict(minimum=min(resolved, default=None),
                                      mean=sum(resolved)/len(resolved) if resolved else None,
                                      maximum=max(resolved, default=None))
    found = Counter(cycle for cycle in cycles if cycle is not None)
    rows = [_unpack(cycle, network.n) for cycle in found]
    result, rejected = verify_proposals(network, rows)
    if rejected or set(result) != set(found):
        raise RuntimeError("Independent attractor verification failed")
    indices = {cycle: index for index, cycle in enumerate(found)}
    stats["discovery_samples"] = [
        dict(state_hex=state.tobytes().hex(), attractor_index=indices.get(cycle))
        for state, cycle in zip(np.packbits(initial, axis=1), cycles, strict=True)
    ]
    return rows, list(found.values()), len(cycles)-sum(found.values())


def _unpack(cycle, width):
    return np.asarray([np.unpackbits(np.frombuffer(bytes.fromhex(row), dtype=np.uint8),
                                    count=width) for row in cycle])


def _coherent(network, plan, mode, s, memory, rng, validate, wait, stats):
    from qiskit import ClassicalRegister
    from .ross.circuits import qiskit_counts
    from .ross.feedback_oracle import feedback_phase, reconstruct_trace_candidate
    from .ross.grouped import amplify
    from .ross.unknown_search import search
    from .tensornet import tensornet_counts

    reconstruction, residuals, _ = plan
    found = {}

    def verify(label):
        outcome = reconstruct_trace_candidate(reconstruction, label, s.period)
        if outcome is None:
            return None, s.period
        rows, rotations = outcome
        rows = np.asarray(rows, dtype=np.uint8)
        try:
            validate(rows)
        except ValueError:
            return None, s.period
        found[canonical(rows)] = rows
        return rotations, s.period

    def propose(rounds, excluded, proposal_rng):
        wait()
        oracle = feedback_phase(residuals, excluded, period=s.period, share=True)
        circuit = amplify(oracle, len(residuals), rounds)
        circuit.add_register(ClassicalRegister(len(residuals)))
        circuit.measure(range(len(residuals)), range(len(residuals)))
        seed = int(proposal_rng.integers(1, 1 << 31))
        if mode == "dense":
            counts, meta = qiskit_counts(circuit, 1, device="GPU", seed=seed, max_memory_mb=memory)
        else:
            counts, meta = tensornet_counts(circuit, 1, seed=seed, max_memory_mb=memory,
                                            mps=mode == "mps")
            if meta.get("device") != "GPU":
                raise ExecutionUnavailable("Tensor backend did not report a GPU")
        stats["metadata"] = meta
        stats["circuits"] += 1
        stats["gpu_seconds"] += meta["execution_s"]
        stats["compilation_seconds"] += meta["transpilation_s"]
        stats["max_wires"] = max(stats["max_wires"], meta["transpiled_qubits"])
        stats["compiled_gates"] += meta["compiled_size"]
        stats["compiled_cx"] += meta["compiled_2q_count"]
        if meta.get("mps_final_bonds") is not None:
            stats["max_mps_bond"] = max(stats.get("max_mps_bond", 0), *meta["mps_final_bonds"])
        return int(next(iter(counts)), 2)

    result = search(SimpleNamespace(n=len(residuals)), 1, propose, rng,
                    proposal_budget=min(s.starts, s.circuit_budget, 32), oracle_budget=40,
                    candidate_verifier=verify)
    stats.update(oracle_queries=result.oracle_queries, verification_steps=result.verification_steps,
                 stop_reason=result.exhausted, proposals=len(result.events))
    return list(found.values()), [None]*len(found), None


def run_bnet(network, settings=BnetSettings(), *, initial_states=None, verify_transitions=False):
    """Run strict GPU discovery with an explicit partial-classical policy."""
    started = perf_counter()
    _validate(network, settings)
    device = _device()
    memory = min(settings.memory_mib, device["free_mib"]) if device else settings.memory_mib
    plan, local, coherent = _plan(network, settings, device, memory)
    if plan["rejection_reasons"]:
        raise ExecutionUnavailable(rejection_message(plan))
    planned = perf_counter()
    deadline = started + settings.timeout

    def wait():
        remaining = deadline-perf_counter()
        if remaining <= 0:
            raise ExecutionUnavailable("Quantum execution deadline reached")
        return remaining

    validate, draw = _encoding(network, settings.distribution)
    law = ("threshold" if network.metadata.get("threshold_groups") else "boolean") if settings.distribution == "uniform" else settings.distribution
    discovery_seed, audit_seed = np.random.SeedSequence(settings.seed).spawn(2)
    rng = np.random.default_rng(discovery_seed)
    mode = plan["selected_mode"]
    if verify_transitions and mode != "direct":
        raise ValueError("Independent per-update replay requires direct execution")
    if initial_states is not None and mode not in ("direct", "tables"):
        raise ValueError("Explicit initial states require a hybrid execution mode")
    if initial_states is None:
        initial = draw(rng, settings.starts, settings.distribution == "zero")
    else:
        initial = np.asarray(initial_states)
        if (initial.shape != (settings.starts, network.n)
                or np.any((initial != 0) & (initial != 1))):
            raise ValueError("Initial states must contain the requested number of binary network rows")
        if any(np.any(initial[:, network.names.index(name)] != bit)
               for name, bit in network.clamped.items()):
            raise ValueError("Initial states conflict with the fixed inputs")
        initial = validate(initial.astype(np.uint8))
    stats = dict(circuits=0, budget=settings.circuit_budget, max_wires=0, compiled_gates=0,
                 compiled_cx=0, gpu_rules=[], gpu_seconds=0., compilation_seconds=0.,
                 max_output_probability_error=0., verified_transition_rows=0,
                 transition_verification_seconds=0.)
    stop = Event()
    samples = [device]
    def sample_device():
        while not stop.wait(.1):
            row = _device()
            if row:
                samples.append(row)

    monitor = Thread(target=sample_device, daemon=True)
    monitor.start()
    try:
        if mode in ("direct", "tables"):
            cycles, counts, unresolved = _hybrid(network, local, mode, settings,
                                                 memory, initial, validate, wait, stats, verify_transitions)
        else:
            cycles, counts, unresolved = _coherent(network, coherent, mode, settings,
                                                   memory, rng, validate, wait, stats)
        wait()
    finally:
        stop.set()
        monitor.join(timeout=3.5)
    if not stats["circuits"]:
        raise ExecutionUnavailable("No verified GPU circuits executed")
    dynamic = [name for name in network.names if name not in network.clamped]
    covered = set(stats["gpu_rules"]) if local else set(dynamic)
    if not settings.allow_classical_rules and (covered != set(dynamic) or plan["classical_rules"]):
        raise RuntimeError("Strict execution did not cover every dynamic regulatory function")
    coverage = None
    if settings.audit_samples:
        def audited_step(rows):
            wait()
            return validate(network.step(rows))
        audited = SimpleNamespace(**vars(network), n=network.n, step=audited_step,
                                  require_resolved_rules=network.require_resolved_rules)
        coverage = audit(audited, cycles,
                         [Stratum(law, 1., settings.audit_samples, 1.,
                                  lambda r, n: draw(r, n, settings.distribution == "zero"))],
                         np.random.default_rng(audit_seed), horizon=settings.horizon,
                         delta=1-settings.confidence)
    return dict(requested_mode=settings.mode, actual_mode=mode, resource_plan=plan,
                settings=asdict(settings),
                execution=("hybrid trajectories" if local else "global coherent proposals"),
                backend={"dense": "Aer cuStateVec", "tensor": "cuTensorNet", "mps": "cuTensorNet MPS"}
                        .get(mode, "Aer cuStateVec"),
                provenance=network.metadata.get("source"), state_order=network.names,
                regulatory_edges=regulatory_edges(network),
                sampling_law=law, encoding_provenance=network.metadata.get("encoding_provenance"),
                fixed_inputs=network.clamped, gpu_device=device["name"],
                cpu_rules=plan["classical_rules"],
                quantum_regulatory_coverage=dict(
                    dynamic_rules=len(dynamic), gpu_rules=len(covered), classical_rules=len(plan["classical_rules"]),
                    strict=not plan["classical_rules"] and len(covered) == len(dynamic)),
                planning_seconds=planned-started, sampled_gpu_baseline_mib=device["used_mib"],
                sampled_gpu_peak_mib=max(sample["used_mib"] for sample in samples),
                sampled_gpu_utilization=max(sample["utilization"] for sample in samples),
                unresolved_trajectories=unresolved, coverage=coverage, **stats,
                verification="Classical replay of original synchronous regulatory rules",
                attractors=[dict(period=len(cycle), states=cycle.tolist(), verified=True,
                                 sampled_starts=count,
                                 sampled_frequency=count/settings.starts if count is not None else None)
                            for cycle, count in zip(cycles, counts, strict=True)],
                total_seconds=perf_counter()-started)
