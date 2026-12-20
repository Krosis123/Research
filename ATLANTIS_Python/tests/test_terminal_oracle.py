import numpy as np
import pytest
from qiskit.quantum_info import Statevector

from atlantis.bnet import load_bnet
from atlantis.expressions import from_expressions
from atlantis.quantum.ross.terminal_oracle import checkpoint_terminal, symbolic_terminal


def signs(circuit, marked, width):
    incoming=np.zeros(1<<circuit.num_qubits,dtype=complex)
    incoming[:1<<width]=np.exp(1j*np.arange(1<<width)/5)/np.sqrt(1<<width)
    expected=incoming.copy()
    expected[np.flatnonzero(marked)] *= -1
    actual=Statevector(incoming).evolve(circuit)
    np.testing.assert_allclose(actual.data,expected,atol=1e-12)
    np.testing.assert_allclose(actual.evolve(circuit.inverse()).data,incoming,atol=1e-12)


def test_terminal_and_return_predicates_on_identical_starts():
    net=from_expressions({"a":"a & b & c","b":"a","c":"b"})
    reference=np.array([[0,0,0]],dtype=np.uint8)
    starts=((np.arange(8)[:,None]>>np.arange(3))&1).astype(np.uint8)
    terminal=net.step(starts.copy())
    novel=np.any(terminal,axis=1)
    closed=np.all(net.step(terminal.copy())==terminal,axis=1)
    for build,options,expected in (
        (symbolic_terminal,{},novel),(symbolic_terminal,{"return_lag":1},novel & closed),
        (checkpoint_terminal,{},novel)):
        circuit,profile=build(net,1,[reference],**options)
        signs(circuit,expected,3)
        assert profile["search_wires"]==3
    assert novel.sum()>1 and (novel & closed).sum()==1


def test_known_period_two_freeze_accepts_rotations_and_cleans_workspace(tmp_path):
    file=tmp_path/"controlled.bnet"
    file.write_text("I,\nA,!A & I\nB,A\n",encoding="utf-8")
    net=load_bnet(file,inputs={"I":1})
    known=np.array([[1,0,1],[1,1,0]],dtype=np.uint8)
    circuits=[build(net,2,[known])[0] for build in (symbolic_terminal,checkpoint_terminal)]
    for circuit in circuits:
        signs(circuit,np.zeros(4,dtype=bool),2)
    with pytest.raises(ValueError,match="failed original-rule replay"):
        symbolic_terminal(net,1,[np.array([[1,0,0]])])


def test_threshold_declared_domain_is_protected(tmp_path):
    path=tmp_path/"test.bnet"
    path.write_text("L,L\nH,H\n",encoding="utf-8")
    model=load_bnet(path,threshold_groups=[["L","H"]])
    with pytest.raises(ValueError,match="unrestricted Boolean"):
        symbolic_terminal(model,1,[])
