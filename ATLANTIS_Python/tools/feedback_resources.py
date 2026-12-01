"""Symbolic estimates for feedback consistency. Emits no quantum circuits."""
from collections import Counter
from math import ceil

import numpy as np

from atlantis.feedback import BudgetExceeded, residual_polynomials


def layout(plan, period, block=4):
    width = period*len(plan.feedback)
    scratch = min(block, width)
    flags = (1 + (period > 1))*ceil(width/block)
    return dict(trace_bits=width, reusable_block_scratch=scratch, flags=flags,
                direct_total_wires=width+scratch+flags,
                materialized_value_wires=period*len(plan.order),
                materialized_total_wires=period*len(plan.order)+width+scratch+flags)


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
