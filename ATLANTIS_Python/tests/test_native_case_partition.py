"""Correctness checks for native GPU circuit scheduling."""
import numpy as np
import pytest
from qiskit import QuantumCircuit

from atlantis.basin_trajectories import attractor_id
from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import BnetSettings, _validate
from atlantis.quantum.native_batches import reversible_template
from atlantis.quantum.native_schedule import partitions, project, shifted


def test_set_partition_choices_cover_each_target_once():
    entries = list(partitions((0,1,2,3)))
    assert len(entries) == len(set(entries)) == 15
    assert all(sorted(x for block in choice for x in block)==list(range(4)) for choice in entries)


def test_native_gate_lowering_retains_register_roles():
    circuit = QuantumCircuit(4)
    circuit.h([0,1])
    circuit.ccx(0,1,2)
    assert reversible_template(circuit,2,2)==((2,(0,1),"x"),(3,(),"i"))
    assert shifted(((2,(0,1),"x"),),4)==((6,(4,5),"x"),)
    bits = np.array([[1,1,0],[0,1,1]],dtype=np.uint8)
    assert project(bits,(0,2)).tolist()==[1,2]


def test_cycle_labels_do_not_depend_on_order_or_rotation():
    cycle = [[1,0,1],[0,1,1],[1,0,0]]
    assert attractor_id(cycle)==attractor_id(cycle[1:]+cycle[:1])
    assert attractor_id(cycle)!=attractor_id([cycle[0]])


def test_native_admission_rejects_fallback_and_aer_overrides(tmp_path):
    path = tmp_path/"toggle.bnet"
    path.write_text("targets, factors\nA, !A\n",encoding="utf-8")
    net = load_bnet(path)
    _validate(net,BnetSettings(mode="native",starts=10000,horizon=200),archived=True)
    with pytest.raises(ValueError,match="strict exact auto or ANF"):
        _validate(net,BnetSettings(mode="native",allow_classical_rules=True))
    with pytest.raises(ValueError,match="own calibration"):
        _validate(net,BnetSettings(mode="native",direct_pack_width=8))
