import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector

from atlantis.bnet import load_bnet
from atlantis.expressions import from_expressions
from atlantis.feedback import Reconstruction, exact_cycles, maximal_divisors
from atlantis.quantum.ross.general_period import (
    checkpoint_plan, checkpoint_resources, trace_plan, verify_state, verify_trace,
)
from atlantis.synchronous_sat import enumerate_cycles


def assert_sign(circuit, labels, wires):
    size = 1 << wires
    initial = np.zeros(1 << circuit.num_qubits, dtype=complex)
    phase = np.arange(size)/size
    initial[:size] = np.exp(1j*phase)/np.sqrt(size)
    expected = initial.copy()
    expected[labels] *= -1
    simulated = Statevector(initial).evolve(circuit)
    np.testing.assert_allclose(simulated.data, expected, atol=1e-12)
    np.testing.assert_allclose(simulated.evolve(circuit.inverse()).data, initial, atol=1e-12)


def test_composite_period_divisor_cover():
    for p in range(1,21):
        factors = maximal_divisors(p)
        assert all(d < p for d in factors)
        assert all(any(d % q == 0 for d in factors) for q in range(1,p) if p%q==0)
    assert maximal_divisors(6) == (3,2)
    assert maximal_divisors(20) == (10,4)


def test_composite_feedback_phase_matches_original_replay():
    n = 6
    names = [f"x{i}" for i in range(n)]
    model = from_expressions(dict(zip(names,[names[-1],*names[:-1]])))
    plan = Reconstruction(model,(0,),tuple(range(1,n)),{})
    build,profile = trace_plan(plan,6)
    hits = [i for i in range(64) if verify_trace(plan,i,6)]
    assert len(hits)==54 and len(exact_cycles(plan,6)[0])==9
    assert set(enumerate_cycles(model,6,{},plan=plan)["cycles"])==exact_cycles(plan,6)[0]
    assert_sign(build(),hits,profile["search_wires"])
    _, rotations = verify_trace(plan,hits[0],6)
    assert len(rotations)==6
    assert_sign(build(rotations),sorted(set(hits)-set(rotations)),profile["search_wires"])


def test_checkpoint_and_full_history_are_clean_with_external_input(tmp_path):
    p=tmp_path/"period.bnet"
    p.write_text("I,\nY,!X & !Y & I\nX,!X & Y & I\n",encoding="utf-8")
    model=load_bnet(p,inputs={"I":1})
    for history in (False,True):
        # The opt-in adaptive path supplies exact reversible rule writers.
        build,dynamic,resource=checkpoint_plan(model,3,compiler="adaptive",full_history=history)
        hits=[i for i in range(4) if verify_state(model,dynamic,i,3)[0]]
        assert hits == [0,1,2]
        assert_sign(build(),hits,len(dynamic))
        assert_sign(build(hits),[],len(dynamic))
        assert resource == checkpoint_resources(2,3,full_history=history)


def test_controlled_oracle_relative_phase():
    model=from_expressions({"a":"a"})
    build,_,profile=checkpoint_plan(model,1)
    circuit=QuantumCircuit(profile["total_wires"]+1)
    circuit.h(0)
    circuit.compose(build().control(),range(circuit.num_qubits),inplace=True)
    expected=np.zeros(1 << circuit.num_qubits,dtype=complex)
    expected[:2] = [2**-.5,-2**-.5]
    np.testing.assert_allclose(Statevector.from_instruction(circuit).data,expected,atol=1e-12)
