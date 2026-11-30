import math

import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector

from tools.compression_pilot import BudgetExceeded, simulate


def test_rare_event_budget_and_rejection():
    qc = QuantumCircuit(2)
    qc.ry(2*math.asin(.01), 0)
    qc.cx(0, 1)
    for budget, cap, expected in [(.011, 1, 0), (.001, 2, .0001)]:
        p, info = simulate(qc, [1, 0], policy='adaptive', budget=budget, cap=cap)
        assert p[3] == pytest.approx(expected)
        assert abs(p[3]-.0001) <= info['trace_bound_estimate']+1e-15
    with pytest.raises(BudgetExceeded):
        simulate(qc, [1, 0], policy='adaptive', budget=.001, cap=1)


def test_center_motion_and_operand_order():
    qc = QuantumCircuit(5)
    for step in range(24):
        i = [0, 3, 1, 2][step % 4]
        qc.u(.32+step, .21, .46, i)
        qc.cx(i, i+1) if step % 2 else qc.cx(i+1, i)
    ref = Statevector.from_instruction(qc).probabilities([3, 1, 0])
    for policy in ('exact', 'threshold', 'fixed_cap', 'adaptive'):
        p, info = simulate(qc, [0, 1, 3], policy=policy, budget=.03,
                           cap=2 if policy == 'fixed_cap' else 16)
        assert sum(abs(ref-p))/2 <= info['trace_bound_estimate']+1e-12
