import numpy as np
import pytest
from qiskit.quantum_info import Statevector

from atlantis.expressions import from_expressions
from atlantis.feedback import BudgetExceeded, Reconstruction, exact_cycles
from atlantis.quantum.ross.reduced_trace import (
    Work, eliminate, probability_admission, reduce_trace, reduced_phase,
)
from atlantis.quantum.ross.general_period import verify_trace


def evaluate(row, value):
    return sum((value & term) == term for term in row) % 2


def test_functional_affine_and_contradiction_equivalence():
    cases = [
        [{1,6}, {2,4}, {8,0}],
        [{1,2,4}, {1,2,0}],
        [{1,2}, {1,2,0}],
        [{1,3}]
    ]
    for rows in cases:
        system=eliminate(rows,4,Work())
        original={x for x in range(16) if not any(evaluate(row,x) for row in rows)}
        reduced={system.expand(label) for label in range(1<<len(system.free))
                 if not any(evaluate(row,system.expand(label)) for row in system.residuals)}
        assert original==reduced
        assert all(system.expand(system.project(x))==x for x in original)


def test_random_boolean_systems_preserve_all_solutions():
    rng=np.random.default_rng(925)
    for _ in range(50):
        original=[set(map(int,rng.choice(32,5,replace=False))) for _ in range(5)]
        system=eliminate(original,5,Work())
        full={n for n in range(32) if not any(evaluate(row,n) for row in original)}
        mapped={x for n in range(1 << len(system.free)) for x in [system.expand(n)]
                if not any(evaluate(row,x) for row in system.residuals)}
        assert full==mapped


def test_cap_limits_symbolic_products():
    with pytest.raises(BudgetExceeded,match="product cap"):
        Work(max_products=0).substitute(frozenset({3}),1,frozenset({4}))


def test_periodic_reduction_phase_cleanup_and_rotations():
    net=from_expressions({"a":"!a","b":"a ^ b","c":"c"})
    plan=Reconstruction(net,(0,1,2),(),{})
    reduced=reduce_trace(plan,4)
    build,profile=reduced_phase(reduced)
    assert profile["search_wires"]==3 and profile["original_trace_bits"]==12
    reference,_=exact_cycles(plan,4)
    outcomes=[reduced.verify(x)[0] for x in range(8)]
    assert set(outcome[0] for outcome in outcomes if outcome)==reference
    for x,hit in enumerate(outcomes):
        original=verify_trace(plan,reduced.system.expand(x),4)
        assert (hit is None)==(original is None)
        if hit:
            assert hit[0]==original[0]
            assert set(hit[1])=={reduced.system.project(label) for label in original[1]}
    for exclude in ((), outcomes[0][1]):
        circuit=build(exclude)
        state=np.zeros(1<<circuit.num_qubits,dtype=complex)
        state[:8]=np.exp(1j*np.arange(8)/8)/np.sqrt(8)
        expected=state.copy()
        for x in range(8):
            if outcomes[x] and x not in exclude:
                expected[x]*=-1
        actual=Statevector(state).evolve(circuit)
        np.testing.assert_allclose(actual.data,expected,atol=1e-12)
        np.testing.assert_allclose(actual.evolve(circuit.inverse()).data,state,atol=1e-12)


def test_tensor_event_guard_fails_closed():
    assert not probability_admission(.000791,reference=.236328)["accepted"]
    assert not probability_admission(.2)["accepted"]
    assert not probability_admission(.001,certified_total_variation=.001)["accepted"]
    assert probability_admission(.1,certified_total_variation=.005)["accepted"]
    assert probability_admission(.1,reference=.099)["accepted"]


def test_acyclic_conditioned_network_uses_no_search_bits():
    net=from_expressions({"a":"1","b":"a"})
    plan=Reconstruction(net,(),(0,1),{})
    fixed=reduce_trace(plan,1)
    assert fixed.width==0 and not fixed.empty
    assert fixed.verify(0)[0] == (((1,1),),(0,))
    period_two=reduce_trace(plan,2)
    assert period_two.empty and period_two.verify(0)[0] is None
