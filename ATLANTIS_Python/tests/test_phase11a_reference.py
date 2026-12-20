import itertools

import pytest

from atlantis.expressions import from_expressions
from atlantis.feedback import Reconstruction, conditioned_graphs, feedback_vertices
from tools.phase11a_certificate import residual_cnf, verify_proof
from tools.phase11a_reference import BinaryTable, affine_period, gf2_space, projected_labels, verify_lift


def test_gf2_against_all_two_row_systems():
    for a,b in itertools.product(range(8),repeat=2):
        expected={x for x in range(4) if all(
            (row & x).bit_count()%2 == row>>2 for row in (a,b))}
        result=gf2_space([a,b],2)
        if result is None:
            assert not expected
            continue
        start,basis=result
        found={start}
        for direction in basis:
            found.update({x ^ direction for x in found})
        assert found==expected


def test_affine_counts_handle_transients_and_offsets():
    model=from_expressions({"a":"!a","b":"0","c":"a ^ c"})
    table=BinaryTable.build(model,{})
    for period in range(1,7):
        result=affine_period(model,{},period)
        assert result["status"]=="exact_affine"
        assert set(result["exact_labels"])==set(table.exact_period(period))
    assert affine_period(model,{},4)["cycles"]==1


def test_lift_with_nonlinear_delay_and_clamped_input():
    model=from_expressions({"a":"b ^ c","b":"!a","c":"b & b","u":"u","y":"a & u"})
    model.clamped["u"]=1
    graph,_,fixed=conditioned_graphs(model)
    cut,order,_=feedback_vertices(graph)
    plan=Reconstruction(model,cut,order,fixed)
    table=BinaryTable.build(model,fixed)
    for period in range(1,5):
        paths=table.exact_period(period)
        assert verify_lift(table,plan,period,projected_labels(paths,plan,period))["status"]=="checked"


def test_certificate_accepts_conflict_and_rejects_false_assertion():
    assert verify_proof([[1],[-1]],["0"])==1
    assert verify_proof([[1,1],[-1]],["0"])==1
    with pytest.raises(ValueError,match="not RUP"):
        verify_proof([[1]],["-1 0","0"])
    with pytest.raises(ValueError,match="terminal"):
        verify_proof([[1]],["1 0"])


def test_cnf_exact_cycle_exclusion_by_exhaustion():
    model=from_expressions({"x":"!x","y":"x & y"})
    table=BinaryTable.build(model,{})
    for p in (1,2,3):
        clauses,n=residual_cnf(table,p,[])
        sat=[label for label in itertools.product([False,True],repeat=n)
             if all(any(label[abs(lit)-1]==(lit>0) for lit in clause) for clause in clauses)]
        assert len(sat)==len(table.exact_period(p))
        blocked,n=residual_cnf(table,p,set(table.exact_period(p).values()))
        assert all(not all(any(label[abs(lit)-1]==(lit>0) for lit in clause)
                       for clause in blocked)
                   for label in itertools.product([False,True],repeat=n))
