"""Independent synchronous Boolean attractor enumeration using Z3's SAT tactic."""
import ast
from time import perf_counter

import numpy as np
import z3

from .bnet import BnetRule
from .expressions import ExpressionRule
from .feedback import canonical_cycle, maximal_divisors


def rule_formula(network, gene, old):
    rule = network.rules[gene]
    if rule is None:
        return old[gene]
    if isinstance(rule, BnetRule):
        values = []
        for op, a, *rest in rule.instructions:
            if op == 'input':
                value = old[a]
            elif op == 'constant':
                value = z3.BoolVal(bool(a))
            elif op == '!':
                value = z3.Not(values[a])
            else:
                value = {'&': z3.And, '|': z3.Or, '^': z3.Xor}[op](values[a], values[rest[0]])
            values.append(value)
        return values[rule.result]
    if isinstance(rule, ExpressionRule):
        def convert(node):
            if isinstance(node, ast.Name):
                return old[int(node.id[6:])]
            if isinstance(node, ast.Constant):
                return z3.BoolVal(bool(node.value))
            if isinstance(node, ast.UnaryOp):
                return z3.Not(convert(node.operand))
            left, right = convert(node.left), convert(node.right)
            operation = {ast.BitAnd: z3.And, ast.BitOr: z3.Or, ast.BitXor: z3.Xor}[type(node.op)]
            return operation(left, right)
        return convert(rule.tree)

    def decision(table, bit):
        if not table.any():
            return z3.BoolVal(False)
        if table.all():
            return z3.BoolVal(True)
        low, high = np.split(table, 2)
        return z3.If(old[rule.sources[bit]], decision(high, bit+1), decision(low, bit+1))
    return decision(rule.outputs, 0)


def enumerate_cycles(network, period, fixed, *, plan=None, cap=32, seconds=3., seed=17):
    """Return independently replayed witnesses and the terminal solver status."""
    divisors = maximal_divisors(period)
    if period*network.n > 8000 or cap < 1 or seconds <= 0:
        raise ValueError('Invalid SAT period, witness cap or deadline')
    network.require_resolved_rules()
    if network.weights is not None:
        raise ValueError('SAT baseline expects a Boolean rule-based network')
    if plan is not None and (plan.network is not network or plan.fixed != fixed):
        raise ValueError('Reconstruction plan does not match the SAT model')
    if any(type(gene) is not int or not 0 <= gene < network.n for gene in fixed):
        raise ValueError('Invalid held variable index')
    for gene, bit in fixed.items():
        name = network.names[gene]
        if bit not in (0, 1) or network.clamped.get(name, bit) != bit:
            raise ValueError('Inconsistent held value')
        if name not in network.clamped and network.rules[gene] is not None:
            raise ValueError('Only identity inputs or clamps can be held')
    if any(fixed.get(network.names.index(name)) != bit for name, bit in network.clamped.items()):
        raise ValueError('SAT constraints must include all model clamps')

    started = perf_counter()
    genes = plan.feedback if plan is not None else tuple(g for g in range(network.n) if g not in fixed)
    projected = [[z3.Bool(f's{t}_{g}') for g in genes] for t in range(period)]
    states = []
    for t in range(period):
        state = [z3.BoolVal(bool(fixed.get(g, 0))) for g in range(network.n)]
        for g, variable in zip(genes, projected[t], strict=True):
            state[g] = variable
        states.append(state)

    # Acyclic elimination has a shared Boolean DAG. No ANF expansion or
    # enumeration of satisfying feedback labels is required.
    if plan is not None:
        for g in plan.order:
            for t in range(period):
                states[t][g] = z3.simplify(rule_formula(network, g, states[t-1]))
    solver = z3.Then('simplify', 'tseitin-cnf', 'sat').solver()
    solver.set(random_seed=seed)
    for t in range(period):
        for g in genes:
            solver.add(states[t][g] == rule_formula(network, g, states[t-1]))
    for d in divisors:
        frames = range(period-d) if plan is not None else range(1)
        solver.add(z3.Or(*[u != v for t in frames
                           for u, v in zip(projected[t], projected[t+d], strict=True)]))

    construction_s = perf_counter()-started
    deadline = perf_counter()+seconds
    cycles = set()
    checks = 0
    solve_s = verify_s = 0.
    stop = 'witness_cap'
    reason = None
    while len(cycles) < cap:
        remaining_ms = int(1000*(deadline-perf_counter()))
        if remaining_ms <= 0:
            stop = 'timeout'
            break
        solver.set(timeout=remaining_ms)
        start = perf_counter()
        status = solver.check()
        solve_s += perf_counter()-start
        checks += 1
        if status == z3.unsat:
            stop = 'exhausted' if cycles else 'unsat'
            break
        if status == z3.unknown:
            reason = solver.reason_unknown()
            stop = 'timeout' if 'timeout' in reason or 'canceled' in reason else 'unknown'
            break
        solution = solver.model()
        sampled = np.asarray([[int(z3.is_true(solution.eval(v, model_completion=True))) for v in phase]
                              for phase in projected], dtype=np.uint8)
        start = perf_counter()
        if plan is None:
            witness = np.zeros((period, network.n), np.uint8)
            witness[:, genes] = sampled
            for gene, bit in fixed.items():
                witness[:, gene] = bit
        else:
            witness = plan.extend(sampled[None, ...])[0]
        if (not np.array_equal(network.step(witness), np.roll(witness, -1, axis=0))
                or len(np.unique(witness, axis=0)) != period):
            raise AssertionError('SAT witness failed independent Boolean replay')
        cycle = canonical_cycle(witness)
        if cycle in cycles:
            raise AssertionError('Rotation blocking failed')
        cycles.add(cycle)
        verify_s += perf_counter()-start
        for shift in range(period):
            rotated = np.roll(sampled, shift, axis=0)
            solver.add(z3.Or(*[v != bool(bit) for phase, values in zip(projected, rotated, strict=True)
                               for v, bit in zip(phase, values, strict=True)]))

    stats = dict(list(solver.statistics()))
    return dict(status=stop, reason=reason, cycles=sorted(cycles), checks=checks,
                search_bits=period*len(genes), construction_s=construction_s, solve_s=solve_s,
                verify_s=verify_s, wall_s=perf_counter()-started,
                solver_memory_mib=stats.get('memory'), solver_max_memory_mib=stats.get('max memory'))
