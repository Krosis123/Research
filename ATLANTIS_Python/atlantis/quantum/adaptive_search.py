"""Bounded BBHT and pi/3 fixed-point search for clean trajectory predicates."""
from dataclasses import dataclass
from math import ceil, pi, sqrt

from .coherent_evolution import MAX_GATES
from .ross.circuits import phase_basis_state


@dataclass(frozen=True)
class Attempt:
    depth: int
    oracle_calls: int


def adaptive_search(method, wires, measure, verify, rng, *, call_budget=80, attempt_budget=12,
                    continue_at_zero=False):
    """Use only the domain size, budgets, sampled candidates and their verification."""
    if method not in ("bbht", "fixed-point") or not 1 <= wires <= 24:
        raise ValueError("Choose an adaptive method and 1 to 24 search wires")
    if not 0 <= call_budget <= 4096 or not 1 <= attempt_budget <= 128:
        raise ValueError("Adaptive search budgets exceed the pilot limits")
    window, calls, history = 1., 0, []
    for index in range(attempt_budget):
        if method == "bbht":
            # Integer j in [0,m), capped by the unspent oracle budget.
            depth = int(rng.integers(min(ceil(window), call_budget-calls+1)))
            attempt = Attempt(depth, depth)
            window = min(window*8/7, sqrt(1 << wires))
        else:
            depth = index
            attempt = Attempt(depth, (3**depth-1)//2)
            if depth > 5 or calls+attempt.oracle_calls > call_budget:
                break
        label = int(measure(attempt))
        if not 0 <= label < (1 << wires):
            raise ValueError("Quantum measurement was outside the search domain")
        found = bool(verify(label))
        calls += attempt.oracle_calls
        history.append(dict(depth=attempt.depth, oracle_calls=attempt.oracle_calls, label=label, verified=found))
        if found or (calls == call_budget and not continue_at_zero):
            break
    return dict(success=bool(history and history[-1]["verified"]), oracle_calls=calls,
                verifications=len(history), attempts=history)


def fixed_point_circuit(evolution, target, value, level):
    """Implement U_(k+1) = U_k R_0 U_k† R_good U_k with pi/3 selective phases."""
    if type(level) is not int or not 0 <= level <= 5:
        raise ValueError("The pi/3 circuit admits levels 0 through 5")
    if not evolution.inputs or evolution.genes != (target,) or value not in (0, 1):
        raise ValueError("Fixed-point search requires one clean Boolean readout")
    writer = evolution.circuit
    result = writer.copy_empty_like()
    result.h(evolution.inputs)
    if level == 0:
        return result
    zero = writer.copy_empty_like()
    phase_basis_state(zero, list(evolution.inputs), "0"*len(evolution.inputs), pi/3)
    good = writer.copy()
    output = evolution.outputs[0]
    if value == 0:
        good.x(output)
    good.p(pi/3, output)
    if value == 0:
        good.x(output)
    good.compose(writer.inverse(), inplace=True)
    if 3**level*result.size()+((3**level-1)//2)*(zero.size()+good.size()) > MAX_GATES:
        raise ValueError("Fixed-point circuit exceeds the native gate limit")
    for _ in range(level):
        child = result.copy()
        result.compose(good, inplace=True)
        result.compose(child.inverse(), inplace=True)
        result.compose(zero, inplace=True)
        result.compose(child, inplace=True)
    return result
