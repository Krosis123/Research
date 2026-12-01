"""Symbolic estimates for feedback consistency. Emits no quantum circuits."""
import ast
from collections import Counter
from math import ceil

import numpy as np

from atlantis.expressions import ExpressionRule


class BudgetExceeded(ValueError):
    pass


def layout(plan, period, block=4):
    width = period*len(plan.feedback)
    scratch = min(block, width)
    flags = (1 + (period > 1))*ceil(width/block)
    return dict(trace_bits=width, reusable_block_scratch=scratch, flags=flags,
                direct_total_wires=width+scratch+flags,
                materialized_value_wires=period*len(plan.order),
                materialized_total_wires=period*len(plan.order)+width+scratch+flags)


def residual_polynomials(plan, period):
    """Compose exact GF(2) residuals with bounded symbolic cone substitution."""
    states = [{g: {0} if bit else set() for g, bit in plan.fixed.items()} for _ in range(period)]
    k = len(plan.feedback)
    for t, state in enumerate(states):
        state.update({g: {1 << (t*k+i)} for i, g in enumerate(plan.feedback)})
    products = 0
    rule_tables = {}

    def multiply(left, right):
        nonlocal products
        products += len(left)*len(right)
        if products > 300_000:
            raise BudgetExceeded('Monomial product budget exceeded')
        result = set()
        for a in left:
            for b in right:
                mask = a | b
                if mask in result:
                    result.remove(mask)
                else:
                    result.add(mask)
        return bounded(result)

    def bounded(result):
        if len(result) > 4096:
            raise BudgetExceeded('Intermediate ANF term budget exceeded')
        return result

    def values(gene, old):
        rule = plan.network.rules[gene]
        if rule is None:
            return old.get(gene, set())
        if isinstance(rule, ExpressionRule):
            def synth(node):
                if isinstance(node, ast.Name):
                    # A missing value is outside the conditioned essential support.
                    return old.get(int(node.id[6:]), set())
                if isinstance(node, ast.Constant):
                    return {0} if node.value else set()
                if isinstance(node, ast.UnaryOp):
                    return synth(node.operand) ^ {0}
                a, b = synth(node.left), synth(node.right)
                if isinstance(node.op, ast.BitAnd):
                    return multiply(a, b)
                if isinstance(node.op, ast.BitOr):
                    return bounded(a ^ b ^ multiply(a, b))
                return bounded(a ^ b)
            return synth(rule.tree)
        if gene not in rule_tables:
            terms = rule.outputs.copy()
            for bit in range(len(rule.sources)):
                pairs = terms.reshape(-1, 2, 1 << bit)
                pairs[:, 1] ^= pairs[:, 0]
            rule_tables[gene] = np.flatnonzero(terms)
        result = set()
        for mask in rule_tables[gene]:
            term = {0}
            for bit, source in enumerate(reversed(rule.sources)):
                if mask & (1 << bit):
                    term = multiply(term, old.get(source, set()))
            result = bounded(result ^ term)
        return result

    for gene in plan.order:
        for t, state in enumerate(states):
            state[gene] = values(gene, states[t-1])
    residuals = []
    for t, state in enumerate(states):
        for gene in plan.feedback:
            residuals.append(bounded(state[gene] ^ values(gene, states[t-1])))
    return residuals, products


def resource_estimates(plan):
    results = []
    for period in range(1, 5):
        row = dict(period=period, **layout(plan, period))
        row['dense_working_bytes'] = 48*(1 << row['direct_total_wires'])
        row['dense_budget_eligible'] = row['dense_working_bytes'] <= 4*1024**3
        if row['trace_bits'] > 26:
            row['status'] = 'trace exceeds dense budget before ancillary allocation'
            results.append(row)
            continue
        try:
            polys, products = residual_polynomials(plan, period)
        except BudgetExceeded as exc:
            row['status'] = str(exc)
            results.append(row)
            continue
        width = row['trace_bits']
        rng = np.random.default_rng(73+period)
        traces = rng.integers(0, 2, size=(128, period, len(plan.feedback)), dtype=np.uint8)
        states, _ = plan.reconstruct(traces)
        expected = states[..., plan.feedback] ^ np.roll(
            plan.network.step(states.reshape(-1, plan.network.n)).reshape(states.shape)[..., plan.feedback],
            1, axis=1)
        labels = traces.reshape(len(traces), width) @ (1 << np.arange(width))
        actual = np.zeros((len(labels), width), dtype=np.uint8)
        degrees = Counter()
        for i, poly in enumerate(polys):
            for mask in poly:
                actual[:, i] ^= (labels & mask == mask)
                degrees[mask.bit_count()] += 1
        np.testing.assert_array_equal(actual, expected.reshape(actual.shape))
        support_sizes = [(0 if not poly else int(np.bitwise_or.reduce(list(poly))).bit_count())
                         for poly in polys]
        row.update(status='verified_symbolic_estimate', monomial_products=products,
                   monomials=sum(degrees.values()), max_cone_width=max(support_sizes, default=0),
                   degree_counts=dict(sorted(degrees.items())), residual_native_toggles=4*sum(degrees.values()),
                   period_comparison_native_toggles=8*width if period > 1 else 0,
                   validation_traces=len(labels))
        results.append(row)
    return results
