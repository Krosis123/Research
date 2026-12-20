"""Small gate-level reproduction of the one-call QiGA construction.

Stoudenmire and Waintal: phase oracle, subtract uniform state, then sample
the residual MPS. This reproduces the generic construction, with Aer gates
in lieu of the paper's specialized 3-SAT clause MPO.
"""
import argparse
import json
import math
from pathlib import Path
from time import perf_counter

import numpy as np
from qiskit import transpile
from qiskit_aer import AerSimulator

from benchmark_general_period import circuits,plan_for
from benchmark_phase11a import label_projection,load_case
from phase11a_reference import BinaryTable,projected_labels


def cores_from_aer(saved, width):
    gammas,lambdas=saved
    cores=[np.asarray(sites,dtype=complex).copy() for sites in gammas]
    for i,values in enumerate(lambdas):
        cores[i] *= np.asarray(values)[None,None,:]
    suffix=np.ones(1,dtype=complex)
    for core in reversed(cores[width:]):
        suffix=core[0] @ suffix
    active=cores[:width]
    active[-1]=np.einsum("dlr,r->dl",active[-1],suffix)[...,None]
    return active


def subtract_uniform(cores):
    scalar=1/math.sqrt(2)
    if len(cores)==1:
        return [cores[0]-scalar]
    result=[np.concatenate((cores[0],np.full((2,1,1),-scalar)),axis=2)]
    for core in cores[1:-1]:
        _,left,right=core.shape
        block=np.zeros((2,left+1,right+1),dtype=complex)
        block[:,:left,:right]=core
        block[:,left,right]=scalar
        result.append(block)
    result.append(np.concatenate((cores[-1],np.full((2,1,1),scalar)),axis=1))
    return result


def one_sample(cores,rng):
    right=[None]*len(cores)+[np.ones((1,1),dtype=complex)]
    for i in reversed(range(len(cores))):
        right[i]=sum(A @ right[i+1] @ A.conj().T for A in cores[i])
    norm=float(right[0].item().real)
    if norm < 1e-13:
        return norm,None
    prefix=np.ones(1,dtype=complex)
    value=0
    for i,core in enumerate(cores):
        vectors=[prefix @ matrix for matrix in core]
        masses=[max(0.,float((v @ right[i+1] @ v.conj()).real)) for v in vectors]
        bit=int(rng.random() >= masses[0]/sum(masses))
        prefix=vectors[bit]
        value |= bit<<i
    return norm,value


def qiga(case):
    net,period=load_case(case)
    tick=perf_counter()
    plan,_=plan_for(net)
    build,_,shape=circuits(net,plan,period,"trace")
    if build is None or shape["total_wires"]>16:
        return dict(status="guarded",reason="16-wire exact MPS pilot",shape=shape)
    n=shape["search_wires"]
    oracle=build()
    qc=oracle.copy_empty_like()
    qc.h(range(n))
    qc.compose(oracle,inplace=True)
    synthesis_s=perf_counter()-tick
    backend=AerSimulator(method="matrix_product_state",device="CPU",max_parallel_threads=2,
                         matrix_product_state_max_bond_dimension=256,
                         matrix_product_state_truncation_threshold=0)
    tick=perf_counter()
    compiled=transpile(qc,backend=backend,optimization_level=0,seed_transpiler=17,
                      qubits_initially_zero=False,num_processes=1)
    compiled.save_matrix_product_state()
    compilation_s=perf_counter()-tick
    tick=perf_counter()
    result=backend.run(compiled,shots=1).result(timeout=35)
    if not result.success:
        raise RuntimeError(result.status)
    saved=result.data(0)["matrix_product_state"]
    mps_s=perf_counter()-tick
    tick=perf_counter()
    active=cores_from_aer(saved,n)
    residual=subtract_uniform(active)
    norm,label=one_sample(residual,np.random.default_rng(11))
    extraction=perf_counter()-tick
    table=BinaryTable.build(net,plan.fixed)
    paths=table.exact_period(period)
    traces=projected_labels(paths,plan,period)
    marked=label_projection(paths,plan,period,"trace",None,traces)
    expected=4*len(marked)/(1<<n)
    assert abs(expected-norm)<1e-9
    assert (label is None and not marked) or label in marked
    return dict(status="exhaustive_reference_agreement",device="CPU",search_wires=n,total_wires=oracle.num_qubits,
                measured_final_bond=max((len(s) for s in saved[1]),default=1),produced_label=label,
                residual_squared_norm=norm,residual_error=abs(expected-norm),reference_marked=len(marked),
                oracle_simulations=1,synthesis_s=synthesis_s,compilation_s=compilation_s,
                mps_s=mps_s,extraction_s=extraction)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel",type=Path)
    parser.add_argument("case")
    args=parser.parse_args()
    case=next(item for item in json.loads(args.panel.read_bytes())["cases"] if item["id"]==args.case)
    print(json.dumps(dict(case=args.case,**qiga(case))))


if __name__=="__main__":
    main()
