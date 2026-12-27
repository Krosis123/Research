"""Opt-in exact-period phase oracles with bounded resource admission."""
from math import pi

import numpy as np
from qiskit import QuantumCircuit

from ...feedback import canonical_cycle, maximal_divisors, residual_polynomials
from ..adapter import QuantumNetwork
from .circuits import append_rule, phase_basis_state
from .factored import _emit_terms


def _phase(compute, width, one, zero, excluded):
    """Flag predicate AND optional suppression, followed by complete cleanup."""
    excluded = tuple(excluded)
    if len(excluded) != len(set(excluded)) or any(not 0 <= i < 1 << width for i in excluded):
        raise ValueError("Invalid excluded rotation labels")
    circuit = compute.copy_empty_like()
    circuit.compose(compute, inplace=True)
    flags = [*one, *zero]
    pattern = "1"*len(one) + "0"*len(zero)
    phase_basis_state(circuit, flags, pattern, pi)
    for label in excluded:
        phase_basis_state(circuit, list(reversed(range(width)))+flags,
                          format(label,f"0{width}b")+pattern,pi)
    circuit.compose(compute.inverse(), inplace=True)
    return circuit


def trace_plan(reconstruction, period, *, block=4):
    """Return a builder and resource estimates for a generalized feedback trace."""
    divisors = maximal_divisors(period)
    k = len(reconstruction.feedback)
    n = k*period
    if not 1 <= n <= 24 or not 1 <= block <= 4:
        raise ValueError("General feedback trace requires 1–24 search bits and block size 1–4")
    scratch = min(block,n)
    blocks = tuple(range(0,n,block))
    shift_bank = max(((n-k*d+block-1)//block for d in divisors),default=0)
    residual_flags = list(range(n+scratch,n+scratch+len(blocks)))
    shift_flags = list(range(residual_flags[-1]+1,residual_flags[-1]+1+shift_bank))
    flag_start = n+scratch+len(blocks)+shift_bank
    divisor_flags = list(range(flag_start,flag_start+len(divisors)))
    width = flag_start+len(divisors)
    masks, products = residual_polynomials(reconstruction, period)
    terms = [[frozenset(i for i in range(n) if m & (1 << i)) for m in poly] for poly in masks]
    wires = dict(enumerate(range(n)))
    compute = QuantumCircuit(width,name="general_trace")

    def all_zero(body, batch, flag):
        compare = body.copy_empty_like()
        work = list(range(n,n+len(batch)))
        for poly,target in zip(batch,work,strict=True):
            _emit_terms(compare,poly,wires,target)
        body.compose(compare,inplace=True)
        body.x(work)
        body.mcx(work,flag)
        body.x(work)
        body.compose(compare.inverse(),inplace=True)

    for first,flag in zip(blocks,residual_flags,strict=True):
        all_zero(compute,terms[first:first+block],flag)
    for d,flag in zip(divisors,divisor_flags,strict=True):
        divisor_bits = d*k
        diff = [(frozenset((i,)),frozenset((i-divisor_bits,)))
                for i in range(divisor_bits,n)]
        comparison = compute.copy_empty_like()
        active = shift_flags[:(len(diff)+block-1)//block]
        for i,subflag in enumerate(active):
            all_zero(comparison,diff[i*block:(i+1)*block],subflag)
        compute.compose(comparison,inplace=True)
        compute.mcx(active,flag)
        compute.compose(comparison.inverse(),inplace=True)

    def build(excluded=()):
        return _phase(compute,n,residual_flags,divisor_flags,excluded)

    return build, dict(search_wires=n,total_wires=width, ancilla_wires=width-n,
                       divisors=divisors,symbolic_products=products,
                       residual_terms=sum(map(len,terms)),comparison_flags=len(divisor_flags))


def update_plan(network, compiler="anf", *, alternative_width=21, allow_dag_workspace=False):
    """Build reusable XOR rule writers on an unclamped dynamic register."""
    from ...bnet import BnetRule
    from ..reversible_bnet import anf_lowering, factored, select

    network.require_resolved_rules()
    if compiler not in ("anf","adaptive"):
        raise ValueError("Unsupported checkpoint rule compiler")
    fixed = {network.index(name):value for name,value in network.clamped.items()}
    dynamic = tuple(i for i in range(network.n) if i not in fixed)
    if not dynamic:
        raise ValueError("Checkpoint requires a nonempty dynamic state")
    adapted = None
    writers = []
    scratch = 0
    for i in dynamic:
        rule = network.rules[i] if network.rules is not None else None
        if isinstance(rule,BnetRule):
            try:
                base = anf_lowering(rule.sources,rule.anf(fixed=fixed,max_products=150000))
            except ValueError:
                if compiler == "anf":
                    raise
                base = None
            chosen = base
            if compiler == "adaptive" and (base is None or len(base.gates) >= 64):
                chosen,_ = select(rule,fixed,alternative_width,base)
            if chosen is None and allow_dag_workspace:
                chosen = factored(rule, fixed, len(rule.sources)+len(rule.instructions)+1)
            if chosen is None:
                raise ValueError(f"No exact reversible rule for {network.names[i]}")
            writers.append(chosen)
            scratch = max(scratch,chosen.scratch)
        else:
            if adapted is None:
                adapted = QuantumNetwork(network)
            writers.append(adapted.rules[i])
    return dynamic, writers, scratch


def checkpoint_resources(count, period, rule_scratch=0, *, full_history=False):
    divisors = maximal_divisors(period)
    if count < 1:
        raise ValueError("Checkpoint requires a nonempty dynamic state")
    levels = (period-1).bit_length()
    midpoint = period-1 if full_history else levels
    flags = 1+len(divisors)

    def cost(t):
        if t == 1:
            return 1
        a=t//2
        return 2*cost(a)+cost(t-a)

    calls = 4*sum(cost(d) if not full_history else 2*d-1 for d in (period,*divisors))
    total = count*(2+midpoint)+flags+rule_scratch
    return dict(search_wires=count,total_wires=total,ancilla_wires=total-count,
                divisors=divisors,xor_update_calls=calls,checkpoint_registers=midpoint,
                rule_scratch=rule_scratch)


def trajectory_writer(dynamic, writers, rule_work, *, full_history=False):
    """Return a clean XOR writer for a specified reversible trajectory."""
    from ..reversible_bnet import Lowering

    positions = {gene:j for j,gene in enumerate(dynamic)}

    def xor_update(body, source, target):
        for j,rule in enumerate(writers):
            if isinstance(rule,Lowering):
                rule.append(body,[source[positions[g]] for g in rule.inputs]+[target[j]]+rule_work)
            else:
                append_rule(body,rule,[source[positions[g]] if g in positions else 0 for g in rule.inputs],target[j])

    def advance(body, source, target, pool, duration):
        if duration == 1:
            xor_update(body,source,target)
            return
        if full_history:
            intermediate = body.copy_empty_like()
            chain = (source,*pool[:duration-1])
            for a,b in zip(chain,chain[1:]):
                xor_update(intermediate,a,b)
            body.compose(intermediate,inplace=True)
            xor_update(body,chain[-1],target)
            body.compose(intermediate.inverse(),inplace=True)
            return
        mid,*rest = pool
        first = body.copy_empty_like()
        a = duration//2
        advance(first,source,mid,rest,a)
        body.compose(first,inplace=True)
        advance(body,mid,target,rest,duration-a)
        body.compose(first.inverse(),inplace=True)

    return advance


def checkpoint_plan(network, period, *, compiler="anf", full_history=False, max_wires=64):
    """Check comparisons with shared workspace and nested reversible checkpoints."""
    lower = checkpoint_resources(network.n-len(network.clamped),period,full_history=full_history)
    if lower["total_wires"] > max_wires:
        raise ValueError(f"Checkpoint needs at least {lower['total_wires']} wires, above {max_wires} construction cap")
    dynamic,writers,scratch = update_plan(network,compiler)
    n = len(dynamic)
    profile = checkpoint_resources(n,period,scratch,full_history=full_history)
    if profile["total_wires"] > max_wires:
        raise ValueError(f"Checkpoint needs {profile['total_wires']} wires, above {max_wires} construction cap")
    compute = QuantumCircuit(profile["total_wires"], name="direct_history" if full_history else "checkpoint")
    states = tuple(tuple(range(i*n,(i+1)*n)) for i in range(2+profile["checkpoint_registers"]))
    start, destination,*work = states
    flag_start = states[-1][-1]+1
    flags = list(range(flag_start,flag_start+1+len(profile["divisors"])))
    rule_work = list(range(flags[-1]+1,compute.num_qubits))
    advance = trajectory_writer(dynamic,writers,rule_work,full_history=full_history)

    for duration,flag in zip((period,*profile["divisors"]),flags,strict=True):
        update = compute.copy_empty_like()
        advance(update,start,destination,work,duration)
        compute.compose(update,inplace=True)
        for a,b in zip(start,destination,strict=True):
            compute.cx(a,b)
        compute.x(destination)
        compute.mcx(list(destination),flag)
        compute.x(destination)
        for a,b in zip(start,destination,strict=True):
            compute.cx(a,b)
        compute.compose(update.inverse(),inplace=True)
        if compute.size() > 50000:
            raise ValueError("Checkpoint raw gate cap exceeded")

    def build(excluded=()):
        return _phase(compute,n,flags[:1],flags[1:],excluded)

    return build, dynamic, profile


def verify_trace(reconstruction, label, period):
    """Independently replay a trace and produce all exclusion rotations."""
    maximal_divisors(period)
    k=len(reconstruction.feedback)
    width=k*period
    if not 1 <= width <= 24 or not 0 <= label < 1 << width:
        raise ValueError("Candidate outside the admitted feedback register")
    trace = ((label >> np.arange(width)) & 1).reshape(period,k)
    rows = reconstruction.extend(trace[None])[0]
    if not np.array_equal(reconstruction.network.step(rows.copy()), np.roll(rows,-1,axis=0)):
        return None
    if any(np.array_equal(rows[0],rows[t]) for t in maximal_divisors(period)):
        return None
    weights = 1 << np.arange(width)
    return canonical_cycle(rows), tuple(sorted({int(np.roll(trace,j,axis=0).ravel()@weights)
                                               for j in range(period)}))


def verify_state(network, dynamic, label, period):
    """Replay original Boolean rules and reject any earlier return."""
    maximal_divisors(period)
    if not 0 <= label < 1 << len(dynamic):
        raise ValueError("Candidate outside the dynamic state register")
    state = np.zeros(network.n,dtype=np.uint8)
    for name,value in network.clamped.items():
        state[network.index(name)] = value
    state[list(dynamic)] = (label >> np.arange(len(dynamic))) & 1
    states = [state.copy()]
    for t in range(1,period+1):
        state = network.step(state.copy())[0]
        if np.array_equal(state,states[0]):
            if t != period:
                return None,t
            labels = np.asarray(states)[:,dynamic] @ (1 << np.arange(len(dynamic)))
            return (canonical_cycle(states), tuple(sorted(map(int,labels)))),t
        states.append(state.copy())
    return None,period
