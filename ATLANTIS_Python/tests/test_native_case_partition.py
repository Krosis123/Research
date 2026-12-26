"""Correctness checks for research scheduling and fixed-point elimination."""
import numpy as np
import networkx as nx
import pytest
from qiskit import QuantumCircuit

from atlantis.basin_trajectories import attractor_id
from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import BnetSettings, _validate
from atlantis.quantum.native_batches import reversible_template
from atlantis.quantum.native_schedule import partitions, project, shifted
from tools.profile_fixed_point_elimination import certify_budget, eliminate, predicate, verify_infeasibility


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


def test_exact_substitution_recovers_original_fixed_solutions():
    equations = [frozenset((1,6)), frozenset((2,4,0)), frozenset((4,3))]
    reduced, free, trace, _ = eliminate(equations, range(3))
    result = set()
    for label in range(8):
        if label & ~sum(1 << v for v in free) or any(predicate(p,label) for p in reduced):
            continue
        for v, equation in reversed(trace):
            label |= predicate(equation,label) << v
        result.add(label)
    assert result == {label for label in range(8) if not any(predicate(p,label) for p in equations)}


def test_cycle_labels_do_not_depend_on_order_or_rotation():
    cycle = [[1,0,1],[0,1,1],[1,0,0]]
    assert attractor_id(cycle)==attractor_id(cycle[1:]+cycle[:1])
    assert attractor_id(cycle)!=attractor_id([cycle[0]])


def test_feedback_budget_certificate_covers_every_cycle_branch():
    graph = nx.DiGraph([(3,3),(0,1),(1,0),(0,2),(2,0),(1,2),(2,1)])
    negative = certify_budget(graph,2)
    assert negative["status"]=="infeasible" and negative["nodes_explored"]>1
    verify_infeasibility(graph,negative)
    positive = certify_budget(graph,3)
    assert positive["status"]=="feasible" and len(positive["cut"])==3


def test_native_admission_rejects_fallback_and_aer_overrides(tmp_path):
    path = tmp_path/"toggle.bnet"
    path.write_text("targets, factors\nA, !A\n",encoding="utf-8")
    net = load_bnet(path)
    _validate(net,BnetSettings(mode="native",starts=10000,horizon=200),archived=True)
    with pytest.raises(ValueError,match="strict exact auto or ANF"):
        _validate(net,BnetSettings(mode="native",allow_classical_rules=True))
    with pytest.raises(ValueError,match="own calibration"):
        _validate(net,BnetSettings(mode="native",direct_pack_width=8))
