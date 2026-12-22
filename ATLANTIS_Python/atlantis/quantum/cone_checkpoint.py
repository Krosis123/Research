"""Clean target writers with space-constrained, variable-size temporal slices."""
from dataclasses import dataclass
from functools import lru_cache

from qiskit import QuantumCircuit

from .coherent_evolution import Evolution, MAX_GATES
from .reversible_bnet import Lowering, anf_lowering
from .ross.general_period import update_plan


@dataclass(frozen=True)
class Schedule:
    gates: int
    peak: int
    split: int | None = None
    left: "Schedule | None" = None
    right: "Schedule | None" = None


def schedule_checkpoint(sizes, step_costs, limit):
    """Find a minimum-gate recursive clean schedule at a midpoint-width limit.

    The modeled schedules retain the selected midpoint across both child
    executions and erase it by the inverse left schedule. The least peak
    width breaks ties. Endpoints and reusable one-rule scratch are excluded.
    """
    @lru_cache(None)
    def plan(start, end, available):
        if end == start + 1:
            return Schedule(step_costs[start], 0)
        best = None
        for split in range(start+1, end):
            remaining = available-sizes[split]
            if remaining < 0:
                continue
            left, right = plan(start, split, remaining), plan(split, end, remaining)
            if left is None or right is None:
                continue
            option = Schedule(2*left.gates+right.gates, sizes[split]+max(left.peak, right.peak),
                              split, left, right)
            if best is None or (option.gates, option.peak) < (best.gates, best.peak):
                best = option
        return best
    return plan(0, len(sizes)-1, limit)


def cone_checkpoint(network, horizon, *, readouts=None, max_wires=256, trim_initial=False):
    """Compile the clean XOR of a terminal projection under fixed inputs."""
    if type(horizon) is not int or not 1 <= horizon <= 16 or not 2 <= max_wires <= 512:
        raise ValueError("Expected 1 to 16 updates and a bounded wire budget")
    if network.weights is not None or network.metadata.get("threshold_groups"):
        raise ValueError("Temporal checkpointing requires explicit unrestricted Boolean rules")
    dynamic, writers, _ = update_plan(network, "adaptive")
    targets = dynamic if readouts is None else tuple(network.index(name) for name in readouts)
    if not targets or len(set(targets)) != len(targets) or set(targets)-set(dynamic):
        raise ValueError("Readouts must be distinct dynamic variables")
    lowerings = {g: writer if isinstance(writer, Lowering) else
                 anf_lowering(writer.inputs, writer.anf_terms)
                 for g, writer in zip(dynamic, writers, strict=True)}
    cones = [targets]
    for _ in range(horizon):
        cones.append(tuple(sorted({parent for gene in cones[-1] for parent in lowerings[gene].inputs})))
    cones.reverse()
    inputs = cones[0] if trim_initial else dynamic
    steps = [sum(len(lowerings[g].gates) for g in genes) for genes in cones[1:]]
    scratch = max((lowerings[g].scratch for genes in cones[1:] for g in genes), default=0)
    base = len(inputs)+len(targets)+scratch
    if base > max_wires:
        raise ValueError("Endpoints and rule scratch exceed the wire budget")
    schedule = schedule_checkpoint(tuple(map(len, cones)), steps, max_wires-base)
    if schedule is None or schedule.gates > MAX_GATES:
        raise ValueError("No recursive checkpoint schedule within the native gate and width budgets")
    width = base+schedule.peak
    input_wires = tuple(range(len(inputs)))
    output_wires = tuple(range(len(inputs), len(inputs)+len(targets)))
    scratch_wires = list(range(len(inputs)+len(targets), base))
    body = QuantumCircuit(width, name="temporal_cone_checkpoint")

    def emit(out, start, end, schedule, old, new, free):
        split = schedule.split
        if split is None:
            for gene in cones[end]:
                rule = lowerings[gene]
                wires = [old[parent] for parent in rule.inputs] + [new[gene]] + scratch_wires[:rule.scratch]
                rule.append(out, wires)
            return
        count = len(cones[split])
        middle = dict(zip(cones[split], free[:count], strict=True))
        remaining = free[count:]
        left = out.copy_empty_like()
        emit(left, start, split, schedule.left, old, middle, remaining)
        out.compose(left, inplace=True)
        emit(out, split, end, schedule.right, middle, new, remaining)
        out.compose(left.inverse(), inplace=True)

    emit(body, 0, horizon, schedule, dict(zip(inputs, input_wires, strict=True)),
         dict(zip(targets, output_wires, strict=True)), tuple(range(base, width)))
    if body.size() != schedule.gates:
        raise AssertionError("Emitted native gate count differs from the checkpoint recurrence")
    evolution = Evolution(body, input_wires, output_wires, tuple(network.names[g] for g in inputs),
                          tuple(network.names[g] for g in targets), horizon, "cone_checkpoint",
                          tuple(map(len, cones)))
    return evolution, dict(slice_widths=evolution.layers, step_gates=steps, midpoint_peak=schedule.peak,
                           rule_scratch=scratch, root_split=schedule.split, initial_dependencies=len(cones[0]))
