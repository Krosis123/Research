"""Bounded coherent recurrence discovery from a supplied Boolean model."""
from dataclasses import dataclass, replace
from math import asin, ceil, sqrt

import numpy as np
from qiskit import QuantumCircuit, transpile

from ..bnet import BnetRule
from ..model import TruthRule
from ..feedback import maximal_divisors
from .adaptive_search import adaptive_search
from .coherent_evolution import MAX_GATES, compile_evolution
from .recurrence_backend import BACKENDS, MAX_ELEMENTARY, MAX_SPARSE_VISITS, choose_backend, sample

MAX_INPUTS = 24
MAX_HORIZON = 16
MAX_WIRES = 256


@dataclass(frozen=True)
class RecurrenceSettings:
    horizon: int
    period: int | None = None
    distribution: str = "uniform"
    backend: str = "auto"
    memory_mib: int = 128
    attempts: int = 8
    oracle_budget: int = 8
    seed: int = 42


def toggle(circuit, controls, target, scratch):
    """Exact positive-control X with clean ladder workspace."""
    size = len(controls)
    if size < 3:
        (circuit.x, circuit.cx, circuit.ccx)[size](*controls, target)
        return
    chain = [(controls[0], controls[1], scratch[0])]
    chain += [(controls[i], scratch[i-2], scratch[i-1]) for i in range(2, size-1)]
    for gate in chain:
        circuit.ccx(*gate)
    circuit.ccx(controls[-1], scratch[size-3], target)
    for gate in reversed(chain):
        circuit.ccx(*gate)


def compare(circuit, left, right, flag, scratch):
    """XOR a full-state equality into a flag without retaining any garbage."""
    for source, target in zip(right, left, strict=True):
        circuit.cx(source, target)
    if left:
        circuit.x(left)
    toggle(circuit, left, flag, scratch)
    if left:
        circuit.x(left)
    for source, target in zip(right, left, strict=True):
        circuit.cx(source, target)


def phase_all(circuit, controls, target, scratch):
    toggle(circuit, controls, target, scratch)
    circuit.z(target)
    toggle(circuit, controls, target, scratch)


def encode_period(circuit, flags, lags, period_wires, selector, scratch, exact):
    """Write the smallest marked lag, or the requested exact period, into a binary register."""
    for i, lag in enumerate(lags[:1] if exact else lags):
        absent = flags[1:] if exact else flags[:i]
        controls = (flags[i], *absent)
        if absent:
            circuit.x(absent)
        toggle(circuit, controls, selector, scratch)
        for bit, target in enumerate(period_wires):
            if lag & (1 << bit):
                circuit.cx(selector, target)
        toggle(circuit, controls, selector, scratch)
        if absent:
            circuit.x(absent)


def validate_threshold_closure(network, groups):
    """Prove implication of every next-state encoding inequality from the legal inputs."""
    if not groups:
        return
    import z3

    bits = [z3.Bool(f"x{i}") for i in range(network.n)]
    fixed = {network.index(name): z3.BoolVal(bit) for name, bit in network.clamped.items()}
    operations = {"&": z3.And, "|": z3.Or, "^": z3.Xor}
    next_bits = {}
    for i in {i for group in groups for i in group}:
        if i in fixed:
            next_bits[i] = fixed[i]
            continue
        rule = network.rules[i]
        if not isinstance(rule, BnetRule):
            raise ValueError("Threshold closure certification requires imported BNET expressions")
        nodes = []
        for op, *args in rule.instructions:
            first = args[0]
            if op == "input":
                node = bits[first]
            elif op == "constant":
                node = z3.BoolVal(first)
            elif op == "!":
                node = z3.Not(nodes[first])
            else:
                node = operations[op](nodes[first], nodes[args[1]])
            nodes.append(node)
        next_bits[i] = nodes[rule.result]
    pairs = [(lo, hi) for group in groups for lo, hi in zip(group, group[1:])]
    solver = z3.Solver()
    solver.set(timeout=1000)
    solver.add(*(bits[i] == value for i, value in fixed.items()))
    solver.add(*(z3.Implies(bits[hi], bits[lo]) for lo, hi in pairs))
    solver.add(z3.Or(*(z3.And(next_bits[hi], z3.Not(next_bits[lo])) for lo, hi in pairs)))
    result = solver.check()
    if result != z3.unsat:
        detail = "rules leave the declared legal encoding" if result == z3.sat else solver.reason_unknown()
        raise ValueError(f"Threshold closure could not be certified: {detail}")


def prepare(network, dynamic, groups, width, distribution):
    """Uniform product of independent bits and legal unary levels, or the minimum legal row."""
    circuit = QuantumCircuit(width)
    wires = {i: q for q, i in enumerate(dynamic)}
    fixed = {network.index(name): bit for name, bit in network.clamped.items()}
    grouped = {i for group in groups for i in group}
    free = [wires[i] for i in dynamic if i not in grouped]
    cardinality = 1 if distribution == "zero" else 1 << len(free)
    if free and distribution != "zero":
        circuit.h(free)
    for group in groups:
        low = max((j+1 for j, i in enumerate(group) if fixed.get(i) == 1), default=0)
        high = min((j for j, i in enumerate(group) if fixed.get(i) == 0), default=len(group))
        if low > high:
            raise ValueError("Fixed inputs leave no legal threshold level")
        for i in group[:low]:
            if i in wires:
                circuit.x(wires[i])
        if distribution == "zero":
            continue
        cardinality *= high-low+1
        variable = [wires[i] for i in group[low:high]]
        for j, wire in enumerate(variable):
            remaining = len(variable)-j
            angle = 2*asin(sqrt(remaining/(remaining+1)))
            if j == 0:
                circuit.ry(angle, wire)
            else:
                circuit.cry(angle, variable[j-1], wire)
    return circuit, cardinality


@dataclass
class RecurrenceCircuit:
    initial: QuantumCircuit
    oracle: QuantumCircuit
    diffuser: QuantumCircuit
    witness: QuantumCircuit
    history: tuple
    flags: tuple
    lags: tuple
    period_wires: tuple
    dynamic: tuple
    cardinality: int

    @property
    def readout(self):
        """Measure all history rows and the separately encoded quantum period."""
        return tuple(q for row in self.history for q in row) + self.period_wires

    def measured_period(self, label):
        return sum(((label >> wire) & 1) << bit for bit, wire in enumerate(self.period_wires))

    def attempt(self, rounds):
        circuit = self.initial.copy()
        for _ in range(rounds):
            circuit.compose(self.oracle, inplace=True)
            circuit.compose(self.diffuser, inplace=True)
        circuit.compose(self.witness, inplace=True)
        return circuit


def compile_recurrence(network, settings):
    horizon, period = settings.horizon, settings.period
    if type(horizon) is not int or not 1 <= horizon <= MAX_HORIZON:
        raise ValueError(f"Coherent recurrence admits horizons 1 through {MAX_HORIZON}")
    if period is not None and (type(period) is not int or not 1 <= period <= horizon):
        raise ValueError("Requested period must be between 1 and the horizon")
    if settings.distribution not in ("uniform", "zero", "threshold", "boolean"):
        raise ValueError("Unsupported initial-state law")
    if network.weights is not None or network.rules is None:
        raise ValueError("Coherent recurrence requires explicit Boolean regulatory rules")
    if any(rule is None and name not in network.clamped
           for name, rule in zip(network.names, network.rules, strict=True)):
        raise ValueError("Provide explicit fixed values for every input without an update rule")
    if any(rule is not None and not isinstance(rule, (BnetRule, TruthRule)) for rule in network.rules):
        raise ValueError("Use the BNET importer or an authored truth-rule model")
    groups = tuple(tuple(network.index(name) for name in group)
                   for group in network.metadata.get("threshold_groups", ()))
    if settings.distribution == "boolean" and groups:
        raise ValueError("Independent Boolean starts would violate the declared threshold domain")
    if settings.distribution == "threshold" and not groups:
        raise ValueError("Threshold sampling requires a declared encoding")
    dynamic = tuple(i for i, name in enumerate(network.names) if name not in network.clamped)
    n = len(dynamic)
    if n > MAX_INPUTS or (horizon+1)*n > MAX_WIRES:
        raise ValueError(f"Full history admits at most {MAX_INPUTS} dynamic bits and {MAX_WIRES} wires")
    validate_threshold_closure(network, groups)
    # The existing binary writer sees the identical update equations. The domain is prepared separately.
    metadata = {key: value for key, value in network.metadata.items() if key != "threshold_groups"}
    writer = compile_evolution(replace(network, metadata=metadata), 1) if n else None
    history = tuple(tuple(range(t*n, (t+1)*n)) for t in range(horizon+1))
    lags = tuple(range(1, horizon+1)) if period is None else (period, *maximal_divisors(period))
    first_flag = (horizon+1)*n
    flags = tuple(range(first_flag, first_flag+len(lags)))
    phase = flags[-1]+1
    writer_scratch = tuple(range(phase+1, phase+1+(writer.scratch if writer else 0)))
    first_scratch = phase+1+len(writer_scratch)
    first_period = first_scratch+max(0, n-2, len(flags)-2)
    period_wires = tuple(range(first_period, first_period+horizon.bit_length()))
    width = period_wires[-1]+1
    if width > MAX_WIRES:
        raise ValueError(f"Coherent recurrence requires {width} logical wires, above {MAX_WIRES}")
    scratch = tuple(range(first_scratch, first_period))

    evolve = QuantumCircuit(width)
    if writer:
        work = iter(writer_scratch)
        inputs = {wire: i for i, wire in enumerate(writer.inputs)}
        outputs = {wire: i for i, wire in enumerate(writer.outputs)}
        workspace = {q: next(work) for q in range(writer.circuit.num_qubits)
                     if q not in inputs and q not in outputs}
        # Check the full expanded writer cost before materializing H copies.
        writer_cost = sum(max(1, 2*(len(item.qubits)-1)-3) for item in writer.circuit.data)
        if horizon*writer_cost > MAX_GATES:
            raise ValueError("Full-history writer exceeds the native gate budget")
        for previous, following in zip(history[:-1], history[1:], strict=True):
            mapping = workspace | {q: previous[i] for q, i in inputs.items()}
            mapping.update({q: following[i] for q, i in outputs.items()})
            for item in writer.circuit.data:
                wires = tuple(mapping[writer.circuit.find_bit(q).index] for q in item.qubits)
                if item.operation.name not in ("x", "cx", "ccx", "mcx"):
                    raise ValueError(f"Unsupported reversible writer gate {item.operation.name}")
                toggle(evolve, wires[:-1], wires[-1], scratch)

    equality = QuantumCircuit(width)
    for lag, flag in zip(lags, flags, strict=True):
        compare(equality, history[-1], history[horizon-lag], flag, scratch)
    recurrence = evolve.compose(equality)
    oracle = recurrence.copy()
    inverted = flags if period is None else flags[1:]
    if inverted:
        oracle.x(inverted)
    phase_all(oracle, flags, phase, scratch)
    if inverted:
        oracle.x(inverted)
    if period is None:
        oracle.global_phase += np.pi
    oracle.compose(recurrence.inverse(), inplace=True)
    witness = recurrence.copy()
    encode_period(witness, flags, lags, period_wires, phase, scratch, period is not None)
    witness.compose(equality.inverse(), inplace=True)

    initial, cardinality = prepare(network, dynamic, groups, width, settings.distribution)
    diffuser = initial.inverse()
    if history[0]:
        diffuser.x(history[0])
    phase_all(diffuser, history[0], phase, scratch)
    if history[0]:
        diffuser.x(history[0])
    diffuser.compose(initial, inplace=True)
    diffuser.global_phase += np.pi
    return RecurrenceCircuit(initial, oracle, diffuser, witness, history, flags, lags, period_wires, dynamic, cardinality)


def gate_profile(circuit):
    lowered = transpile(circuit, basis_gates=["u", "cx"], optimization_level=0)
    return dict(gates=lowered.size(), depth=lowered.depth(), cx=lowered.count_ops().get("cx", 0),
                native_gates=circuit.size())


def plan_recurrence(network, settings):
    if (settings.backend not in BACKENDS or not 1 <= settings.memory_mib <= 4096
            or not 1 <= settings.attempts <= 32 or not 0 <= settings.oracle_budget <= 64
            or not 0 <= settings.seed < 1 << 32):
        raise ValueError("Use a supported backend, 1–4096 MiB, 1–32 attempts and 0–64 oracle calls")
    circuits = compile_recurrence(network, settings)
    input_wires = len(circuits.dynamic)
    search_wires = max(1, input_wires)
    window = 1.
    round_bounds = []
    for _ in range(settings.attempts):
        round_bounds.append(ceil(window)-1)
        window = min(window*8/7, sqrt(1 << search_wires))
    call_bound = min(settings.oracle_budget, sum(round_bounds)) if circuits.cardinality > 1 else 0
    rounds = min(call_bound, max(round_bounds))
    per_attempt = circuits.initial.size()+circuits.witness.size()
    per_round = circuits.oracle.size()+circuits.diffuser.size()
    worst_size = per_attempt+rounds*per_round
    campaign_gates = settings.attempts*per_attempt+call_bound*per_round
    if worst_size > MAX_GATES:
        raise ValueError(f"Largest attempt would contain {worst_size:,} native gates, above {MAX_GATES:,}")
    worst = circuits.attempt(rounds)
    resources = gate_profile(worst)
    if resources["gates"] > MAX_ELEMENTARY:
        raise ValueError(f"Largest attempt exceeds {MAX_ELEMENTARY:,} elementary gates")
    selected, decisions, visits = choose_backend(
        worst, input_wires, settings.memory_mib, settings.backend, settings.attempts, resources["gates"],
        campaign_gates,
    )
    steps = settings.horizon if input_wires else 0
    plan = dict(task="find_one_bounded_recurrence_witness", source=network.metadata.get("source"),
                names=network.names, fixed_inputs=network.clamped, horizon=settings.horizon,
                requested_period=settings.period, distribution=settings.distribution,
                prepared_labels=circuits.cardinality, dynamic_bits=input_wires,
                threshold_closure="proved" if network.metadata.get("threshold_groups") else "not_required",
                logical_wires=worst.num_qubits, terminal_measurement_bits=len(circuits.readout),
                quantum_period_bits=len(circuits.period_wires),
                initial=gate_profile(circuits.initial), oracle=gate_profile(circuits.oracle),
                diffuser=gate_profile(circuits.diffuser), witness=gate_profile(circuits.witness),
                largest_attempt=resources, max_rounds_per_attempt=rounds,
                max_attempts=settings.attempts, oracle_budget=settings.oracle_budget,
                campaign_phase_calls_bound=call_bound, campaign_native_gates_bound=campaign_gates,
                sparse_campaign_support_visits_bound=visits, backend=selected, backends=decisions,
                transition_calls_per_oracle={"forward": steps, "inverse": steps},
                transition_calls_per_witness=steps)
    return circuits, plan


def run_recurrence(network, settings, *, planning=False):
    circuits, plan = plan_recurrence(network, settings)
    if planning:
        return plan
    backend = plan["backend"]
    if backend is None:
        allowed = BACKENDS[1:] if settings.backend == "auto" else (settings.backend,)
        reasons = "; ".join(f"{key}: {plan['backends'][key]['reason']}" for key in allowed)
        raise ValueError(f"No coherent simulation backend admitted this workload ({reasons})")

    rng = np.random.default_rng(settings.seed)
    outcome = {}
    profiles = {}
    simulation = []
    sparse_visits = 0

    def measure(attempt):
        nonlocal sparse_visits
        circuit = circuits.attempt(attempt.depth)
        if attempt.depth not in profiles:
            profiles[attempt.depth] = gate_profile(circuit)
        label, stats = sample(circuit, backend, len(circuits.dynamic), settings.memory_mib, rng, circuits.readout)
        simulation.append(stats)
        sparse_visits += stats.get("support_visits", 0)
        if sparse_visits > MAX_SPARSE_VISITS:
            raise RuntimeError("Sparse execution exceeded its admitted campaign work limit")
        period = circuits.measured_period(label)
        if period > settings.horizon or (settings.period is not None and period not in (0, settings.period)):
            raise RuntimeError(f"Invalid quantum period readout: {period}")
        outcome.update(label=label, period=period)
        return label & ((1 << len(circuits.dynamic))-1)

    controller = adaptive_search(
        "bbht", max(1, len(circuits.dynamic)), measure, lambda _: outcome["period"] != 0, rng,
        call_budget=settings.oracle_budget if circuits.cardinality > 1 else 0,
        attempt_budget=settings.attempts,
    )
    attempts = controller["attempts"]
    for row in attempts:
        row["marked_by_circuit"] = row.pop("verified")
    queries = controller["oracle_calls"]
    steps = plan["transition_calls_per_witness"]
    result = dict(plan, status="not_found_within_budget", attempts=attempts, phase_oracle_calls=queries, simulation=simulation,
                  forward_transition_calls=steps*(queries+len(attempts)),
                  inverse_transition_calls=steps*queries, verification_steps=0,
                  elementary_gate_equivalent_total=sum(profiles[row["depth"]]["gates"] for row in attempts),
                  executed_depth_by_rounds={depth: profile["depth"] for depth, profile in profiles.items()})
    if controller["success"]:
        period = outcome["period"]
        row = [network.clamped.get(name, 0) for name in network.names]
        trajectory = [row.copy() for _ in circuits.history]
        for state, wires in zip(trajectory, circuits.history, strict=True):
            for i, q in zip(circuits.dynamic, wires, strict=True):
                state[i] = (outcome["label"] >> q) & 1
        cycle = trajectory[-period-1:-1]
        # The measured period and history already specify the orbit. Replay only verifies it.
        expected = network.step(np.asarray(trajectory[:-1], dtype=np.uint8))
        if expected.tolist() != trajectory[1:] or trajectory[-1] != cycle[0] or len(set(map(tuple, cycle))) != period:
            raise RuntimeError("Independent source-rule replay rejected the measured recurrence witness")
        first = min(range(period), key=cycle.__getitem__)
        result.update(status="verified_witness", initial_state=trajectory[0], trajectory=trajectory,
                      quantum_period=period, quantum_cycle=cycle,
                      attractor=cycle[first:]+cycle[:first], period=period,
                      verification_steps=settings.horizon)
    return result
