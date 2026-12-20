"""Run the bounded Phase 9B structural reduction, search and accuracy panels."""
import argparse
from collections import Counter
import json
from math import asin, sin, sqrt
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import numpy as np
from qiskit import QuantumCircuit, transpile

from atlantis.bnet import load_bnet
from atlantis.expressions import from_expressions
from atlantis.feedback import exact_cycles
from atlantis.quantum.ross.grouped import amplify
from atlantis.quantum.ross.reduced_trace import probability_admission, reduce_trace, reduced_phase
from atlantis.quantum.ross.unknown_search import search
from benchmark_bnet_competitive import Monitor
from benchmark_general_period import (
    circuits, counter, dense_backend, fixture, plan_for, probabilities, reference, ring,
)


def affine_product():
    return from_expressions({
        "a0":"!a0", "a1":"a0 ^ a1",
        "b0":"b1", "b1":"b2", "b2":"b3", "b3":"b0 ^ b1 ^ b2 ^ b3",
    })


def coupled_latches(n=7):
    names=[f"x{i}" for i in range(n)]
    return from_expressions(dict.fromkeys(names," & ".join(names)))


def heldout_random():
    rng=np.random.default_rng(97032)
    names=[f"x{i}" for i in range(6)]
    rules={}
    for i,name in enumerate(names):
        a,b,c=rng.choice(names,size=3,replace=False)
        rules[name]=f"({a} & {b}) ^ {c}" if i%2 else f"(!{a} & {b}) | {c}"
    return from_expressions(rules)


def panel(heldout=()):
    yield "ring10",ring(10),10
    yield "ring20",ring(20),20
    yield "counter6",counter(6),6
    yield "counter20",counter(20),20
    yield "affine_4x5",affine_product(),20
    yield "nonlinear_coupled_latches",coupled_latches(),1
    yield "heldout_synthetic",heldout_random(),3
    for name,p in (("rossini4",1),("giacomantonio5",2),("budding-yeast-taoma15",1),
                   ("budding-yeast-taoma15",2),("budding-yeast-taoma15",3)):
        yield name,fixture(name),p
    for path in heldout:
        raw=load_bnet(path)
        net=load_bnet(path,inputs=dict.fromkeys(raw.metadata["external_inputs"],0))
        yield path.stem,net,1


def run_dense(build,n,profile,verify,backend):
    started=perf_counter()
    oracle=build()
    shape=oracle.num_qubits
    record=dict(profile,total_wires=shape,raw_gates=oracle.size(),raw_depth=oracle.depth(),
                dense_working_bytes=48*(1<<shape),oracle_build_s=perf_counter()-started)
    if shape>28:
        return dict(record,status="constructed_only",reason="width exceeds Aer target")
    tick=perf_counter()
    compiled=transpile(oracle,backend=backend,optimization_level=0,qubits_initially_zero=False)
    record.update(oracle_compilation_s=perf_counter()-tick, oracle_gates=compiled.size(),
                  oracle_depth=compiled.depth(), oracle_cx=compiled.count_ops().get("cx",0),
                  oracle_mcx=compiled.count_ops().get("mcx",0))
    if shape>22 or n>12:
        return dict(record,status="compiled_only",reason="22-wire/12-input dense pilot guard")
    with Monitor(True) as monitor:
        values,execution=probabilities(backend,amplify(oracle,n,1),n)
    before_reference=perf_counter()-started
    tick=perf_counter()
    marked=reference(verify,n)
    reference_s=perf_counter()-tick
    fraction=len(marked)/(1<<n)
    amplified=sin(3*asin(sqrt(fraction)))**2 if 0<fraction<1 else fraction
    want=np.full(1<<n,(1-amplified)/((1<<n)-len(marked)) if fraction<1 else 0.)
    if marked:
        want[list(marked)]=amplified/len(marked)
    np.testing.assert_allclose(values,want,atol=1e-10,rtol=0)
    return dict(record,status="executed",reference_s=reference_s,measured_pipeline_s=before_reference,
                marked_count=len(marked),marked_fraction=fraction,amplified_mass=float(values[list(marked)].sum()),
                verified_cycles=sorted(set(marked.values())),max_error=float(max(abs(values-want))),
                oracle_invocations=1,**execution,**monitor.report())


def reduced_reference(reduction):
    if reduction.width>14:
        return None
    started=perf_counter()
    found=reference(reduction.verify,reduction.width)
    return dict(labels=1<<reduction.width,marked=len(found),cycles=sorted(set(found.values())),
                seconds=perf_counter()-started)


def matrix(output,heldout):
    backend=dense_backend()
    for case,network,p in panel(heldout):
        tick=perf_counter()
        plan,minimum=plan_for(network)
        planning=perf_counter()-tick
        rows={}
        for method in ("trace","checkpoint","reduced"):
            tick=perf_counter()
            try:
                if method=="reduced":
                    reduced=reduce_trace(plan,p)
                    profile=reduced.profile
                    if reduced.width==0 or reduced.empty:
                        result=dict(profile,status="algebraically_resolved",
                                    classical=reduced_reference(reduced))
                    else:
                        build,profile=reduced_phase(reduced)
                        result=run_dense(build,reduced.width,profile,reduced.verify,backend)
                        result["classical"]=reduced_reference(reduced)
                else:
                    build,verify,profile=circuits(network,plan,p,method)
                    result=(dict(profile,status="resource_rejected") if build is None else
                            run_dense(build,profile["search_wires"],profile,verify,backend))
                rows[method]=dict(result,wall_s=perf_counter()-tick)
            except (RuntimeError,TimeoutError,ValueError) as error:
                rows[method]=dict(status="rejected_or_failed",reason=str(error),wall_s=perf_counter()-tick)
        verified=[r["verified_cycles"] for r in rows.values() if r["status"]=="executed"]
        if rows["reduced"].get("classical"):
            verified.append(rows["reduced"]["classical"]["cycles"])
        assert not verified or all(row==verified[0] for row in verified)
        info=dict(case=case,period=p,variables=network.n,feedback=len(plan.feedback),minimum_feedback=minimum,
                  planning_s=planning,rows=rows)
        if "source" in network.metadata:
            info["model_source"]=network.metadata["source"]
        output.write(json.dumps(info)+"\n")
        output.flush()
        print(case,p,len(plan.feedback),[(key,row["status"],row.get("search_wires"))
                                        for key,row in rows.items()],flush=True)


def classical(output,heldout):
    from atlantis.synchronous_sat import enumerate_cycles
    for case,network,p in panel(heldout):
        t=perf_counter()
        plan,_=plan_for(network)
        prep=perf_counter()-t
        sat=enumerate_cycles(network,p,plan.fixed,seconds=1.5,cap=128)
        answer=None
        try:
            reduction=reduce_trace(plan,p)
            answer=reduced_reference(reduction)
            if answer and sat["status"] in ("exhausted","unsat"):
                assert answer["cycles"]==sat["cycles"] or answer["cycles"]==[tuple(c) for c in sat["cycles"]]
        except ValueError:
            pass
        prior=None
        if len(plan.feedback)*p <= 15:
            now=perf_counter()
            found,_=exact_cycles(plan,p)
            prior=dict(cycles=len(found),seconds=perf_counter()-now)
            if answer:
                assert sorted(found)==answer["cycles"]
        output.write(json.dumps(dict(case=case,period=p,plan_s=prep,sat=sat,
                                     reduced=answer,unreduced=prior))+"\n")
        output.flush()


def wilson(hits,n):
    z=1.959963984540054
    p=hits/n
    denominator=1+z*z/n
    center=(p+z*z/(2*n))/denominator
    radius=z*sqrt((p*(1-p)+z*z/(4*n))/n)/denominator
    return [max(0.,center-radius),min(1.,center+radius)]


def predicate_budget_baseline(verify,n,target,*,budget=24):
    """Spend the fixed phase-query cap on classical candidate evaluations."""
    arms={}
    for policy in ("uniform","permutation"):
        ticks=perf_counter()
        hits=calls=updates=0
        for seed in range(2500,2532):
            rng=np.random.default_rng(seed)
            labels=(rng.integers(1<<n,size=budget) if policy=="uniform" else
                    rng.permutation(1<<n)[:budget])
            found=set()
            for label in labels:
                result,cost=verify(int(label))
                updates+=cost
                calls+=1
                if result:
                    found.add(frozenset(result[1]))
            hits+=int(target in found)
        arms[policy]=dict(trials=32,hits=hits,interval=wilson(hits,32),
                          evaluations=calls,classical_updates=updates,seconds=perf_counter()-ticks)
    return arms


def campaign(build,verify,n,p,backend):
    cache={}
    summary={}
    for method in ("cached","uncached","uniform","permutation"):
        trials=[]
        repetitions=8 if method=="uncached" else 32
        for seed in range(2500,2500+repetitions):
            rng=np.random.default_rng(seed)
            ordered=iter(rng.permutation(1<<n)) if method=="permutation" else None
            runs=[]
            construction_s=verification_s=sampling_s=0.

            def propose(rounds,excluded,prng):
                nonlocal construction_s,sampling_s
                if method=="uniform":
                    return int(prng.integers(1<<n))
                if method=="permutation":
                    return int(next(ordered))
                key=(rounds,excluded if rounds else ())
                if method=="uncached" or key not in cache:
                    tick=perf_counter()
                    if rounds:
                        qc=amplify(build(excluded),n,rounds)
                    else:
                        qc=QuantumCircuit(n)
                        qc.h(range(n))
                    construction_s+=perf_counter()-tick
                    distribution,metrics=probabilities(backend,qc,n)
                    runs.append(metrics)
                    if method=="cached":
                        cache[key]=distribution
                else:
                    distribution=cache[key]
                tick=perf_counter()
                label=int(prng.choice(1<<n,p=distribution/distribution.sum()))
                sampling_s+=perf_counter()-tick
                return label

            def verified(label):
                nonlocal verification_s
                tick=perf_counter()
                hit,cost=verify(label)
                verification_s+=perf_counter()-tick
                return (hit[1] if hit else None),cost

            tick=perf_counter()
            result=search(SimpleNamespace(n=n),p,propose,rng,proposal_budget=min(12,1<<n),
                          oracle_budget=24,randomized=method in ("cached","uncached"),candidate_verifier=verified)
            trials.append(dict(seed=seed, cycles=result.cycles, proposals=len(result.events),
                               oracle_invocations=result.oracle_queries, verification_updates=result.verification_steps,
                               construction_s=construction_s, verification_s=verification_s,sampling_s=sampling_s,
                               circuits=runs,seconds=perf_counter()-tick))
        summary[method]=trials
    return summary


def compare_search(output):
    backend=dense_backend()
    for name,net,p in (("affine_4x5",affine_product(),20),("coupled_latches",coupled_latches(),1)):
        tick=perf_counter()
        plan,_=plan_for(net)
        plan_s=perf_counter()-tick
        reduction=reduce_trace(plan,p)
        build,profile=reduced_phase(reduction)
        scopes=[("reduced",build,reduction.verify,reduction.width)]
        if p==1:
            old,verify,shape=circuits(net,plan,p,"trace")
            scopes.append(("unreduced_trace",old,verify,shape["search_wires"]))
        for scope,build,verify,n in scopes:
            with Monitor(True) as monitor:
                trials=campaign(build,verify,n,p,backend)
            tick=perf_counter()
            known=reference(verify,n)
            exact_s=perf_counter()-tick
            expected={frozenset(d) for d in ([x for x,cy in known.items() if cy==target]
                                            for target in set(known.values()))}
            target=(max(expected,key=lambda c:max(c)) if name=="coupled_latches" else
                    min(expected,key=lambda c:min(c)))
            summary={}
            for mode,records in trials.items():
                hits=0
                for r in records:
                    matches=[frozenset(c) for c in r["cycles"]]
                    assert set(matches)<=expected and len(set(matches))==len(matches)
                    hits+=int(target in matches)
                summary[mode]=dict(trials=len(records),hits=hits,interval=wilson(hits,len(records)),
                                   queries=sum(r["oracle_invocations"] for r in records),
                                   circuits=sum(len(r["circuits"]) for r in records),
                                   seconds=sum(r["seconds"] for r in records))
            output.write(json.dumps(dict(case=name, scope=scope,period=p,search_wires=n,
                structure_s=plan_s,reduction_s=reduction.profile["preprocessing_s"],exact_seconds=exact_s,
                exact_cycles=len(set(known.values())),marked=len(known),target_labels=len(target),
                original_uniform_target_basin=1/(1<<net.n) if name=="coupled_latches" else 20/(1<<net.n),
                summary=summary,trials=trials, matched_evaluation_cap=24,
                classical_evaluation_cap=predicate_budget_baseline(verify,n,target),
                **monitor.report()))+"\n")
            output.flush()


def tensor(output):
    from benchmark_grn_ordering import gpu_marginal
    from benchmark_modular import gpu_profile
    # Keep the prior Phase 9A rare-event failure and test the same guard on a
    # freshly constructed coherent register with exact structural reduction.
    source=Path(__file__).resolve().parents[1]/"docs"/"PHASE9A_TENSOR.jsonl"
    prior=next(json.loads(line) for line in source.read_text().splitlines() if '"rare_shift"' in line)
    capped=next(row for row in prior["rows"] if row["method"]=="mps_cap4")
    full=next(row for row in prior["rows"] if row["method"]=="mps_uncapped")
    exact=prior["expected_per_marked"][1]
    output.write(json.dumps(dict(case="phase9a_rare_replay",exact=exact,approximate=capped["per_marked"][1],
        cap_to_uncapped_difference=abs(capped["per_marked"][1]-full["per_marked"][1]),
        exact_screen=probability_admission(capped["per_marked"][1],reference=exact),
        no_bound_screen=probability_admission(capped["per_marked"][1])))+"\n")
    plan,_=plan_for(affine_product())
    reduction=reduce_trace(plan,20)
    build,_=reduced_phase(reduction)
    n=reduction.width
    marked=reference(reduction.verify,n)
    fraction=len(marked)/(1<<n)
    hit=sin(3*asin(sqrt(fraction)))**2
    distribution=np.full(1<<n,(1-hit)/((1<<n)-len(marked)))
    distribution[list(marked)]=hit/len(marked)
    qc=transpile(amplify(build(),n,1),basis_gates=["u","cx"],optimization_level=0)
    diagnostics=[]
    for mode in ("contraction","mps_uncapped","mps_cap4"):
        values=gpu_profile(lambda: gpu_marginal(qc,tuple(reversed(range(n))),mode,distribution))
        measured=np.asarray(values.pop("probabilities"))
        label=min(marked)
        diagnostics.append(dict(values,target_label=label,event=float(measured[label]),
                           exact=float(distribution[label]),
                           screen=probability_admission(float(measured[label]),reference=float(distribution[label]))))
    convergence=abs(diagnostics[1]["event"]-diagnostics[2]["event"])
    output.write(json.dumps(dict(case="reduced_period20",width=qc.num_qubits,rows=diagnostics,
                                 cap_to_uncapped_difference=convergence))+"\n")
    output.flush()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task",choices=("matrix","classical","search","tensor"))
    parser.add_argument("output",type=Path)
    parser.add_argument("--heldout",type=Path,nargs="*",default=[])
    args=parser.parse_args()
    with args.output.open("w",encoding="utf-8") as output:
        if args.task in ("matrix","classical"):
            {"matrix":matrix,"classical":classical}[args.task](output,args.heldout)
        else:
            {"search":compare_search,"tensor":tensor}[args.task](output)


if __name__=="__main__":
    main()
