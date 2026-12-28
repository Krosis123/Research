"""Bounded coherent recurrence discovery from a supplied Boolean model."""
from dataclasses import dataclass, replace
from math import asin, ceil, sqrt
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit, transpile

from ..bnet import BnetRule
from ..model import TruthRule
from ..feedback import maximal_divisors
from .adaptive_search import adaptive_search
from .coherent_evolution import Evolution, MAX_GATES, compile_evolution
from .recurrence_cohort import affine_cohort, cohort_digest, cohort_rows, load_affine, load_points, prepare_index
from .ross.general_period import trajectory_writer, update_plan
from .recurrence_backend import BACKENDS, MAX_ELEMENTARY, MAX_SPARSE_VISITS, choose_backend, sample

MAX_INPUTS = 24
MAX_HORIZON = 16
MAX_WIRES = 384
MAX_SAMPLED_HORIZON = 200
MAX_SAMPLED_WIRES = 60_000
MAX_SAMPLED_NATIVE = 300_000
MAX_SAMPLED_ELEMENTARY = 3_000_000


class RecurrenceResourceLimit(ValueError):
    """A coherent workload exceeded construction or backend admission limits."""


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
    targets: int = 1
    sample_size: int | None = None
    cohort_seed: int | None = None
    cohort_generator: str = "table"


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


def encode_period(circuit, flags, lags, period_wires, selector, scratch, exact, excluded=()):
    """Write the smallest marked lag, or the requested exact period, into a binary register."""
    prefix = None
    history = []
    # The first earlier flag already represents an OR prefix. Build each later
    # prefix once and undo these clean Boolean writes after encoding the period.
    for i, lag in enumerate(lags[:1] if exact else lags):
        absent = (flags[1:] if exact else (() if prefix is None else (prefix,))) + excluded
        controls = (flags[i], *absent)
        if absent:
            circuit.x(absent)
        toggle(circuit, controls, selector, scratch[-1:] if not exact else scratch)
        for bit, target in enumerate(period_wires):
            if lag & (1 << bit):
                circuit.cx(selector, target)
        toggle(circuit, controls, selector, scratch[-1:] if not exact else scratch)
        if absent:
            circuit.x(absent)
        if exact or i == len(lags)-1:
            continue
        if prefix is None:
            prefix = flags[i]
        else:
            target = scratch[i-1]
            circuit.cx(prefix, target)
            circuit.cx(flags[i], target)
            circuit.ccx(prefix, flags[i], target)
            history.append((prefix, flags[i], target))
            prefix = target
    for left, right, target in reversed(history):
        circuit.ccx(left, right, target)
        circuit.cx(right, target)
        circuit.cx(left, target)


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
    oracle: QuantumCircuit | None
    diffuser: QuantumCircuit
    witness: QuantumCircuit | None
    history: tuple
    flags: tuple
    lags: tuple
    period_wires: tuple
    dynamic: tuple
    cardinality: int
    evolve: QuantumCircuit
    equality: QuantumCircuit
    selector: int
    scratch: tuple
    exact: bool
    exclusion: int | None
    rule_synthesis: str
    search: tuple
    cohort: np.ndarray | None
    loader: QuantumCircuit | None
    affine_rank: int | None
    affine_distinct: int | None

    @property
    def readout(self):
        """Measure all history rows and the separately encoded quantum period."""
        index_wires = self.search if self.cohort is not None else ()
        return tuple(q for row in self.history for q in row) + self.period_wires + index_wires

    def measured_period(self, label):
        return sum(((label >> wire) & 1) << bit for bit, wire in enumerate(self.period_wires))

    def with_exclusions(self, observed):
        """Build the next stage from measured, independently verified orbit phases."""
        if not observed:
            return self
        if self.exclusion is None:
            raise ValueError("This circuit does not reserve a coherent exclusion flag")
        membership = self.equality.copy_empty_like()
        terminal = self.history[-1]
        patterns = sorted({tuple(row[i] for i in self.dynamic) for row in observed})
        common = (tuple(i for i, bits in enumerate(zip(*patterns, strict=True)) if len(set(bits)) == 1)
                  if len(patterns) > 1 else ())
        # Share equal literals only when this removes work from the exclusion predicate.
        if len(common) < 3:
            common = ()
        common_positions = set(common)
        reduced = tuple((i, q) for i, q in enumerate(terminal) if i not in common_positions)
        common_controls = tuple(terminal[i] for i in common)
        common_zeros = tuple(terminal[i] for i in common if not patterns[0][i])
        if common_zeros:
            membership.x(common_zeros)
        if common_controls:
            toggle(membership, common_controls, self.selector, self.scratch)
        controls = tuple(q for _, q in reduced) + ((self.selector,) if common else ())
        for pattern in patterns:
            zeros = tuple(q for i, q in reduced if not pattern[i])
            if zeros:
                membership.x(zeros)
            toggle(membership, controls, self.exclusion, self.scratch)
            if zeros:
                membership.x(zeros)
        if common_controls:
            toggle(membership, common_controls, self.selector, self.scratch)
        if common_zeros:
            membership.x(common_zeros)
        return self.build_predicates(membership)

    def build_predicates(self, membership=None):
        recurrence = self.evolve.compose(self.equality)
        excluded = () if membership is None else (self.exclusion,)
        if membership is not None:
            recurrence.compose(membership, inplace=True)
        oracle = recurrence.copy()
        inverted = (self.flags if not self.exact else self.flags[1:]) + excluded
        if inverted:
            oracle.x(inverted)
        if not self.exact:
            if excluded:
                phase_all(oracle, excluded, self.selector, self.scratch)
            else:
                oracle.global_phase += np.pi
        phase_all(oracle, self.flags + excluded, self.selector, self.scratch)
        if inverted:
            oracle.x(inverted)
        oracle.compose(recurrence.inverse(), inplace=True)
        witness = recurrence.copy()
        encode_period(witness, self.flags, self.lags, self.period_wires,
                      self.selector, self.scratch, self.exact, excluded)
        if membership is not None:
            witness.compose(membership.inverse(), inplace=True)
        witness.compose(self.equality.inverse(), inplace=True)
        return replace(self, oracle=oracle, witness=witness)

    def attempt(self, rounds):
        circuit = self.initial.copy()
        for _ in range(rounds):
            circuit.compose(self.oracle, inplace=True)
            circuit.compose(self.diffuser, inplace=True)
        circuit.compose(self.witness, inplace=True)
        return circuit


def large_step(network):
    """Reuse exact adaptive BNET rule writers without the full-domain size admission."""
    dynamic, writers, scratch = update_plan(network, "adaptive", alternative_width=128, allow_dag_workspace=True)
    n = len(dynamic)
    wrapper = QuantumCircuit(2*n+scratch)
    source = tuple(range(n))
    target = tuple(range(n, 2*n))
    advance = trajectory_writer(dynamic, writers, list(range(2*n, wrapper.num_qubits)))
    advance(wrapper, source, target, (), 1)
    names = tuple(network.names[i] for i in dynamic)
    return Evolution(wrapper, source, target, names, names, 1, "adaptive", ())


def compile_recurrence(network, settings, *, reserve_exclusion=False, cohort=None):
    horizon, period = settings.horizon, settings.period
    sampled = settings.sample_size is not None or cohort is not None
    horizon_cap = MAX_SAMPLED_HORIZON if sampled else MAX_HORIZON
    if type(horizon) is not int or not 1 <= horizon <= horizon_cap:
        raise ValueError(f"Coherent recurrence admits horizons 1 through {horizon_cap} in this mode")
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
    if sampled and settings.distribution not in ("uniform", "threshold"):
        raise ValueError("Sampled-domain mode uses the uniform legal draw or a declared explicit cohort")
    if settings.cohort_seed is not None and (settings.sample_size is None or not 0 <= settings.cohort_seed < 1 << 32):
        raise ValueError("A cohort seed requires a generated sample and a 32-bit seed")
    if settings.cohort_generator not in ("table", "affine", "affine-mixed"):
        raise ValueError("Unknown cohort generation method")
    if settings.cohort_generator != "table" and (settings.sample_size is None or cohort is not None):
        raise ValueError("Affine generation requires --sample-size without an explicit cohort")
    cohort_seed = settings.seed if settings.cohort_seed is None else settings.cohort_seed
    affine = (affine_cohort(network, settings.sample_size, cohort_seed, mix=settings.cohort_generator == "affine-mixed")
              if settings.cohort_generator != "table" else None)
    rows = (affine.rows if affine is not None else cohort_rows(network, settings.sample_size, cohort_seed, cohort)
            ) if sampled else None
    index = tuple(range((len(rows)-1).bit_length())) if sampled else ()
    offset = len(index)
    width_cap = MAX_SAMPLED_WIRES if sampled else MAX_WIRES
    native_cap = MAX_SAMPLED_NATIVE if sampled else MAX_GATES
    if not sampled and n > MAX_INPUTS:
        raise RecurrenceResourceLimit(f"Model has {n} dynamic bits, above the {MAX_INPUTS}-bit coherent input limit")
    if offset+(horizon+1)*n > width_cap:
        raise RecurrenceResourceLimit(f"History and index need {offset+(horizon+1)*n} wires, above {width_cap}")
    validate_threshold_closure(network, groups)
    # The existing binary writer sees the identical update equations. The domain is prepared separately.
    metadata = {key: value for key, value in network.metadata.items() if key != "threshold_groups"}
    writer = None
    synthesis = "identity"
    if n:
        binary = replace(network, metadata=metadata)
        try:
            writer = large_step(binary) if sampled and n > 32 else compile_evolution(binary, 1)
            synthesis = "adaptive_reversible" if n > 32 else "shared_anf"
        except ValueError as error:
            if "budget" not in str(error).lower() and "requires" not in str(error).lower():
                raise
            try:
                # At one tick this reuses the exact adaptive rule compiler, without a history checkpoint.
                writer = large_step(binary) if sampled else compile_evolution(binary, 1, method="checkpoint")
                synthesis = "adaptive_reversible"
            except ValueError as adaptive_error:
                raise RecurrenceResourceLimit(
                    f"No one-step reversible writer admitted: shared: {error}; adaptive: {adaptive_error}"
                ) from adaptive_error
    history = tuple(tuple(range(offset+t*n, offset+(t+1)*n)) for t in range(horizon+1))
    search = index if sampled else history[0]
    lags = tuple(range(1, horizon+1)) if period is None else (period, *maximal_divisors(period))
    first_flag = offset+(horizon+1)*n
    flags = tuple(range(first_flag, first_flag+len(lags)))
    phase = flags[-1]+1
    exclusion = phase+1 if settings.targets > 1 or reserve_exclusion else None
    first_writer_scratch = phase+1+int(exclusion is not None)
    first_scratch = first_writer_scratch+(writer.scratch if writer else 0)
    writer_scratch = tuple(range(first_writer_scratch, first_scratch))
    first_period = first_scratch+max(0, n-2, len(search)-2+int(sampled), len(flags)+int(exclusion is not None)-2)
    period_wires = tuple(range(first_period, first_period+horizon.bit_length()))
    width = period_wires[-1]+1
    if width > width_cap:
        raise RecurrenceResourceLimit(f"Coherent recurrence requires {width} logical wires, above {width_cap}")
    scratch = tuple(range(first_scratch, first_period))

    evolve = QuantumCircuit(width)
    loader = None
    if sampled:
        loader = (load_affine(width, search, history[0], affine) if affine is not None
                  else load_points(width, search, history[0], rows[:, dynamic], phase, scratch, toggle,
                                   max_gates=native_cap))
        evolve.compose(loader, inplace=True)
    if writer:
        work = iter(writer_scratch)
        inputs = {wire: i for i, wire in enumerate(writer.inputs)}
        outputs = {wire: i for i, wire in enumerate(writer.outputs)}
        workspace = {q: next(work) for q in range(writer.circuit.num_qubits)
                     if q not in inputs and q not in outputs}
        # Check the full expanded writer cost before materializing H copies.
        writer_cost = sum(max(1, 2*(len(item.qubits)-1)-3) for item in writer.circuit.data)
        if horizon*writer_cost + (loader.size() if loader else 0) > native_cap:
            raise RecurrenceResourceLimit(f"Trajectory and loading exceed the {native_cap:,}-native-gate construction budget")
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
    if sampled:
        initial, cardinality = prepare_index(width, search, len(rows)), len(rows)
    else:
        initial, cardinality = prepare(network, dynamic, groups, width, settings.distribution)
    diffuser = initial.inverse()
    if search:
        diffuser.x(search)
    phase_all(diffuser, search, phase, scratch)
    if search:
        diffuser.x(search)
    diffuser.compose(initial, inplace=True)
    diffuser.global_phase += np.pi
    base = RecurrenceCircuit(initial, None, diffuser, None, history, flags, lags, period_wires,
                             dynamic, cardinality, evolve, equality, phase, scratch, period is not None, exclusion, synthesis, search, rows, loader,
                             affine.rank if affine is not None else None,
                             affine.distinct if affine is not None else None)
    return base.build_predicates()


def gate_profile(circuit, *, compact=False):
    if compact:
        # Enumerate the local u,cx template counts, and schedule each template as a block.
        # This is an elementary-depth upper bound, without allocating a giant lowered circuit.
        templates = {}
        indices = {q: i for i, q in enumerate(circuit.qubits)}
        depths = [0]*circuit.num_qubits
        total = cx = toffolis = 0
        for item in circuit.data:
            op = item.operation
            key = op.name, op.num_qubits, tuple(op.params)
            if key not in templates:
                unit = QuantumCircuit(op.num_qubits)
                unit.append(op, range(op.num_qubits))
                lowered = transpile(unit, basis_gates=["u", "cx"], optimization_level=0)
                templates[key] = lowered.size(), lowered.depth(), lowered.count_ops().get("cx", 0)
            gates, depth, cxs = templates[key]
            wires = [indices[q] for q in item.qubits]
            end = max(depths[q] for q in wires)+depth
            for q in wires:
                depths[q] = end
            total += gates
            cx += cxs
            toffolis += op.name == "ccx"
        return dict(gates=total, depth=max(depths, default=0), cx=cx, native_gates=circuit.size(),
                    native_depth=circuit.depth(), toffolis=toffolis, depth_is_upper_bound=True)
    lowered = transpile(circuit, basis_gates=["u", "cx"], optimization_level=0)
    return dict(gates=lowered.size(), depth=lowered.depth(), cx=lowered.count_ops().get("cx", 0),
                native_gates=circuit.size(), toffolis=circuit.count_ops().get("ccx", 0))


def plan_recurrence(network, settings, *, reserve_exclusion=False, cohort=None):
    if (settings.backend not in BACKENDS or not 1 <= settings.memory_mib <= 4096
            or not 1 <= settings.attempts <= 32 or not 0 <= settings.oracle_budget <= 64
            or not 0 <= settings.seed < 1 << 32 or not 1 <= settings.targets <= 16):
        raise ValueError("Use a supported backend, 1–4096 MiB, 1–32 attempts and 0–64 oracle calls")
    circuits = compile_recurrence(network, settings, reserve_exclusion=reserve_exclusion, cohort=cohort)
    return circuits, plan_stage(network, settings, circuits, MAX_SPARSE_VISITS)


def plan_stage(network, settings, circuits, sparse_budget):
    sampled = circuits.cohort is not None
    input_wires = len(circuits.search)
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
    native_cap = MAX_SAMPLED_NATIVE if sampled else MAX_GATES
    if worst_size > native_cap:
        raise RecurrenceResourceLimit(f"Largest attempt would contain {worst_size:,} native gates, above {native_cap:,}")
    worst = circuits.attempt(rounds)
    resources = gate_profile(worst, compact=sampled)
    elementary_cap = MAX_SAMPLED_ELEMENTARY if sampled else MAX_ELEMENTARY
    if resources["gates"] > elementary_cap:
        raise RecurrenceResourceLimit(f"Largest attempt has {resources['gates']:,} elementary gates, above {elementary_cap:,}")
    # After a zero-round preparation the witness uses only monomial gates and
    # cannot increase support. Charge the padded dimension during preparation.
    visit_bound = None
    if sampled and not rounds:
        visit_bound = settings.attempts * (
            (1 << input_wires)*circuits.initial.size()+circuits.cardinality*circuits.witness.size()
        )
    selected, decisions, visits = choose_backend(
        worst, input_wires, settings.memory_mib, "sparse" if sampled and settings.backend == "auto" else settings.backend,
        settings.attempts, resources["gates"],
        campaign_gates, sparse_budget=sparse_budget, sparse_only=sampled, visit_bound=visit_bound,
    )
    if sampled and settings.backend not in ("sparse", "auto"):
        raise ValueError("Sampled-domain discovery currently admits only the packed sparse backend")
    steps = settings.horizon if circuits.dynamic else 0
    task = "find_one_bounded_recurrence_witness" if settings.targets == 1 else "find_distinct_bounded_recurrence_witnesses"
    plan = dict(task=task, target_attractors=settings.targets, source=network.metadata.get("source"),
                names=network.names, fixed_inputs=network.clamped, horizon=settings.horizon,
                requested_period=settings.period, distribution=settings.distribution,
                prepared_labels=circuits.cardinality, dynamic_bits=len(circuits.dynamic), search_bits=input_wires,
                initialization_domain="sampled" if sampled else "full", rule_synthesis=circuits.rule_synthesis,
                threshold_closure="proved" if network.metadata.get("threshold_groups") else "not_required",
                logical_wires=worst.num_qubits, terminal_measurement_bits=len(circuits.readout),
                quantum_period_bits=len(circuits.period_wires),
                initial=gate_profile(circuits.initial, compact=sampled), oracle=gate_profile(circuits.oracle, compact=sampled),
                diffuser=gate_profile(circuits.diffuser, compact=sampled), witness=gate_profile(circuits.witness, compact=sampled),
                largest_attempt=resources, max_rounds_per_attempt=rounds,
                max_attempts=settings.attempts, oracle_budget=settings.oracle_budget,
                campaign_phase_calls_bound=call_bound, campaign_native_gates_bound=campaign_gates,
                sparse_campaign_support_visits_bound=visits, backend=selected, backends=decisions,
                transition_calls_per_oracle={"forward": steps, "inverse": steps},
                transition_calls_per_witness=steps)
    if sampled:
        plan.update(cohort_size=len(circuits.cohort), cohort_sha256=cohort_digest(circuits.cohort),
                    cohort_origin="generated" if settings.sample_size is not None else "explicit",
                    cohort_generator=settings.cohort_generator, affine_rank=circuits.affine_rank,
                    distinct_configurations=circuits.affine_distinct,
                    affine_parameter_bytes=(len(circuits.dynamic)*(input_wires+1)
                                            if circuits.affine_rank is not None else None),
                    host_cohort_bytes=circuits.cohort.nbytes,
                    duplicate_configurations=(len(circuits.cohort)-circuits.affine_distinct
                                              if circuits.affine_distinct is not None else None),
                    cohort_seed=(settings.cohort_seed if settings.cohort_seed is not None else settings.seed)
                                if settings.sample_size is not None else None,
                    loader=gate_profile(circuits.loader, compact=True))
    return plan


def backend_rejection(plan, requested):
    candidates = tuple(plan["backends"]) if requested == "auto" else (requested,)
    reasons = "; ".join(f"{key}: {plan['backends'][key]['reason']}" for key in candidates)
    return f"No coherent simulation backend admitted this workload ({reasons})"


def verify_witness(network, circuits, label, period):
    row = [network.clamped.get(name, 0) for name in network.names]
    trajectory = [row.copy() for _ in circuits.history]
    for state, wires in zip(trajectory, circuits.history, strict=True):
        for i, q in zip(circuits.dynamic, wires, strict=True):
            state[i] = (label >> q) & 1
    cycle = trajectory[-period-1:-1]
    index = None
    if circuits.cohort is not None:
        index = sum(((label >> wire) & 1) << bit for bit, wire in enumerate(circuits.search))
        if index >= len(circuits.cohort) or trajectory[0] != circuits.cohort[index].tolist():
            raise RuntimeError("Measured cohort index and loaded initial state disagree")
    # The measured history and period specify the orbit before replay.
    expected = network.step(np.asarray(trajectory[:-1], dtype=np.uint8))
    if expected.tolist() != trajectory[1:] or trajectory[-1] != cycle[0] or len(set(map(tuple, cycle))) != period:
        raise RuntimeError("Independent source-rule replay rejected the measured recurrence witness")
    first = min(range(period), key=cycle.__getitem__)
    return dict(initial_state=trajectory[0], trajectory=trajectory, quantum_period=period, quantum_cycle=cycle,
                attractor=cycle[first:]+cycle[:first], period=period, verification_steps=len(trajectory)-1, cohort_index=index)


def execute_stage(network, settings, circuits, plan, rng):
    outcome = {}
    profiles = {}
    simulation = []
    compilation_s = 0.

    def measure(attempt):
        nonlocal compilation_s
        started = perf_counter()
        circuit = circuits.attempt(attempt.depth)
        if attempt.depth not in profiles:
            profiles[attempt.depth] = gate_profile(circuit, compact=circuits.cohort is not None)
        compilation_s += perf_counter()-started
        label, stats = sample(circuit, plan["backend"], len(circuits.search), settings.memory_mib, rng, circuits.readout)
        simulation.append(stats)
        period = circuits.measured_period(label)
        if period > settings.horizon or (settings.period is not None and period not in (0, settings.period)):
            raise RuntimeError(f"Invalid quantum period readout: {period}")
        outcome.update(label=label, period=period)
        return label & ((1 << len(circuits.search))-1)

    controller = adaptive_search(
        "bbht", max(1, len(circuits.search)), measure, lambda _: outcome["period"] != 0, rng,
        call_budget=settings.oracle_budget if circuits.cardinality > 1 else 0,
        attempt_budget=settings.attempts, continue_at_zero=circuits.exclusion is not None,
    )
    attempts = controller["attempts"]
    for row in attempts:
        row["marked_by_circuit"] = row.pop("verified")
    verify_started = perf_counter()
    witness = (verify_witness(network, circuits, outcome["label"], outcome["period"])
               if controller["success"] else None)
    return dict(plan=plan, attempts=attempts, phase_oracle_calls=controller["oracle_calls"], simulation=simulation,
                compilation_seconds=compilation_s+sum(row.get("transpilation_s", 0) for row in simulation),
                simulation_seconds=sum(row.get("execution_s", row.get("seconds", 0)) for row in simulation),
                verification_seconds=perf_counter()-verify_started if witness is not None else 0.,
                executed_gate_profiles=profiles,
                toffoli_total=sum(profiles[row["depth"]]["toffolis"] for row in attempts),
                elementary_gate_equivalent_total=sum(profiles[row["depth"]]["gates"] for row in attempts),
                executed_depth_by_rounds={depth: profile["depth"] for depth, profile in profiles.items()},
                witness=witness)


def run_recurrence(network, settings, *, planning=False, cohort=None):
    return _run_recurrence(network, settings, set(), planning=planning, cohort=cohort)


def run_recurrence_series(network, schedule):
    """Carry only in-process verified quantum witnesses across increasing unknown-period cutoffs."""
    schedule = tuple(schedule)
    if (not schedule or any(item.period is not None or item.distribution != schedule[0].distribution
                            for item in schedule)
            or any(a.horizon >= b.horizon for a, b in zip(schedule, schedule[1:]))):
        raise ValueError("Use increasing unknown-period horizons with one unchanged starting law")
    observed = set()
    results = []
    for settings in schedule:
        try:
            results.append(_run_recurrence(network, settings, observed))
        except RecurrenceResourceLimit as error:
            results.append(dict(horizon=settings.horizon, status="not_admitted", stop_reason="resource_limit",
                                resource_limitation=str(error), preexisting_excluded_orbit_states=len(observed)))
    return results


def _run_recurrence(network, settings, observed, *, planning=False, cohort=None):
    started = perf_counter()
    base, plan = plan_recurrence(network, settings, reserve_exclusion=bool(observed), cohort=cohort)
    planning_s = perf_counter()-started
    if planning:
        return plan
    if plan["backend"] is None:
        raise RecurrenceResourceLimit(backend_rejection(plan, settings.backend))

    rng = np.random.default_rng(settings.seed)
    stages, witnesses = [], []
    initial_exclusions = len(observed)
    attempts_left, calls_left, sparse_left = settings.attempts, settings.oracle_budget, MAX_SPARSE_VISITS
    stop, limitation, blocked_stage_plan = "search_budget", None, None
    for _ in range(settings.targets):
        if not attempts_left:
            break
        residual = replace(settings, attempts=attempts_left, oracle_budget=calls_left)
        if observed:
            try:
                plan_started = perf_counter()
                try:
                    circuits = base.with_exclusions(observed)
                    stage_plan = plan_stage(network, residual, circuits, sparse_left)
                finally:
                    planning_s += perf_counter()-plan_started
            except RecurrenceResourceLimit as error:
                stop = "resource_limit"
                limitation = str(error)
                break
            if stage_plan["backend"] is None:
                stop = "resource_limit"
                limitation = backend_rejection(stage_plan, settings.backend)
                blocked_stage_plan = stage_plan
                break
        else:
            circuits, stage_plan = base, plan
        stage = execute_stage(network, residual, circuits, stage_plan, rng)
        stage["excluded_orbit_states"] = len(observed)
        stages.append(stage)
        attempts_left -= len(stage["attempts"])
        calls_left -= stage["phase_oracle_calls"]
        sparse_left -= sum(row.get("support_visits", 0) for row in stage["simulation"])
        if sparse_left < 0:
            raise RuntimeError("Sparse execution exceeded its admitted campaign work limit")
        if stage["witness"] is None:
            break
        witness = stage["witness"]
        states = set(map(tuple, witness["quantum_cycle"]))
        if states & observed:
            raise RuntimeError("Coherent exclusion returned a previously measured cycle")
        witnesses.append(witness)
        observed.update(states)

    attempts = [row for stage in stages for row in stage["attempts"]]
    queries = settings.oracle_budget-calls_left
    steps = plan["transition_calls_per_witness"]
    complete = len(witnesses) == settings.targets
    if complete:
        status = "verified_witness" if settings.targets == 1 else "target_reached"
    elif witnesses:
        status = "partial_witnesses"
    else:
        status = "not_admitted" if stop == "resource_limit" and not stages else "not_found_within_budget"
    result = dict(plan, status=status, stop_reason="requested_count" if complete else stop,
                  preexisting_excluded_orbit_states=initial_exclusions,
                  attempts=attempts, phase_oracle_calls=queries,
                  simulation=[row for stage in stages for row in stage["simulation"]],
                  forward_transition_calls=steps*(queries+len(attempts)), inverse_transition_calls=steps*queries,
                  verification_steps=sum(item["verification_steps"] for item in witnesses),
                  compilation_seconds=planning_s+sum(stage["compilation_seconds"] for stage in stages),
                  simulation_seconds=sum(stage["simulation_seconds"] for stage in stages),
                  verification_seconds=sum(stage["verification_seconds"] for stage in stages),
                  toffoli_total=sum(stage["toffoli_total"] for stage in stages),
                  elementary_gate_equivalent_total=sum(stage["elementary_gate_equivalent_total"] for stage in stages),
                  max_executed_depth=max((max(stage["executed_depth_by_rounds"].values(), default=0)
                                          for stage in stages), default=0))
    if settings.targets == 1:
        result["executed_depth_by_rounds"] = stages[0]["executed_depth_by_rounds"] if stages else {}
        if witnesses:
            result.update(witnesses[0])
    else:
        result.update(witnesses=witnesses, stages=stages, found_attractors=len(witnesses))
    if limitation is not None:
        result["resource_limitation"] = limitation
    if blocked_stage_plan is not None:
        result["blocked_stage_plan"] = blocked_stage_plan
    if base.cohort is not None:
        result.update(forward_load_calls=queries+len(attempts), inverse_load_calls=queries)
    result["end_to_end_seconds"] = perf_counter()-started
    return result
