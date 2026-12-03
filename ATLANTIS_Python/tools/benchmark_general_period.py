"""Phase 9A bounded architecture, exact simulation and rare-search experiments."""
import argparse
from collections import Counter
import io
import json
import logging
from math import asin, sin, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.exceptions import QiskitError

from atlantis.basin_trajectories import batch_cycles
from atlantis.bnet import load_bnet
from atlantis.expressions import from_expressions
from atlantis.feedback import Reconstruction, conditioned_graphs, exact_cycles, feedback_vertices
from atlantis.model import Network, TruthRule
from atlantis.quantum.ross.feedback_oracle import feedback_phase, feedback_trace_residuals
from atlantis.quantum.ross.general_period import (
    checkpoint_plan, checkpoint_resources, trace_plan, verify_state, verify_trace,
)
from atlantis.quantum.ross.grouped import amplify
from atlantis.quantum.ross.unknown_search import search
from benchmark_bnet_competitive import Monitor
from benchmark_modular import fixture

PERIODS = (1,2,3,4,5,6,8,10,20)
GPU_BUDGET = 4096 * 1024**2


def ring(n, extra=0):
    names = [f"x{i}" for i in range(n)]
    rules = dict(zip(names,[names[-1],*names[:-1]],strict=True))
    for i in range(extra):
        rules[f"copy{i}"] = names[i%n]
    return from_expressions(rules)


def counter(period):
    n = (period-1).bit_length()
    labels = np.arange(1 << n)
    successor = np.where(labels < period,(labels+1)%period,0)
    sources = list(reversed(range(n)))
    return Network([f"bit{i}" for i in range(n)],
                   rules=[TruthRule(sources,(successor>>i)&1) for i in range(n)])


def rare_shift(n):
    names = [f"x{i}" for i in range(n)]
    return from_expressions(dict(zip(names,[" & ".join(names),*names[:-1]],strict=True)))


def plan_for(network):
    graph,_,fixed = conditioned_graphs(network)
    cut,order,exact = feedback_vertices(graph)
    return Reconstruction(network,cut,order,fixed),exact


def circuits(network, reconstruction, period, architecture):
    if architecture in ("checkpoint","history","adaptive"):
        lower = checkpoint_resources(network.n-len(network.clamped),period,full_history=architecture=="history")
        if lower["total_wires"] > 64:
            return None,None,lower
        build, dynamic, profile = checkpoint_plan(network,period, full_history=architecture=="history",
                                                  compiler="adaptive" if architecture=="adaptive" else "anf")
        return build,lambda x: verify_state(network,dynamic,x,period),profile
    if architecture == "legacy":
        residuals,products = feedback_trace_residuals(reconstruction,period)
        build = lambda excluded=(): feedback_phase(residuals,excluded,period=period,share=True)
        n = len(residuals)
        width = build().num_qubits
        return build,lambda x: (verify_trace(reconstruction,x,period),period),dict(
            search_wires=n,total_wires=width,ancilla_wires=width-n,symbolic_products=products)
    n = len(reconstruction.feedback)*period
    if n < 1 or n > 24:
        return None,None,dict(search_wires=n,total_wires=None,reason="trace admission limit")
    build,profile = trace_plan(reconstruction,period)
    return build,lambda x: (verify_trace(reconstruction,x,period),period),profile


def dense_backend():
    from qiskit_aer import AerSimulator

    return AerSimulator(method="statevector",device="GPU",cuStateVec_enable=True,
                        max_memory_mb=4096,max_parallel_threads=2,max_parallel_experiments=1)


def probabilities(backend, circuit, n, *, entanglement=False):
    if 48*(1 << circuit.num_qubits)>GPU_BUDGET:
        raise ValueError("Dense working estimate exceeds 4 GiB")
    started=perf_counter()
    compiled=transpile(circuit,backend=backend,optimization_level=0,seed_transpiler=17,
                      qubits_initially_zero=False,num_processes=1)
    compilation=perf_counter()-started
    if compiled.size()>300000 or compiled.depth()>200000:
        raise ValueError("Compiled circuit exceeds the bounded gate/depth guard")
    metrics=dict(compilation_s=compilation, compiled_depth=compiled.depth(),
                 compiled_gates=compiled.size(), gate_counts=dict(compiled.count_ops()))
    compiled.save_statevector()
    started=perf_counter()
    result=backend.run(compiled,shots=1).result(timeout=50)
    metadata=result.results[0].metadata
    if not result.success or metadata.get("device")!="GPU" or not metadata.get("cuStateVec_enable"):
        raise RuntimeError(f"GPU cuStateVec metadata missing: {result.status}")
    state=np.asarray(result.get_statevector())
    values=np.abs(state)**2
    leakage=float(values[1<<n:].sum())
    assert leakage < 1e-10
    metrics.update(gpu_s=perf_counter()-started,leakage=leakage,
                   device=metadata["device"],custatevec=True)
    if entanglement:
        cuts=[]
        for cut in range(1,n):
            matrix=state[:1<<n].reshape(1<<(n-cut),1<<cut)
            weight=np.linalg.svd(matrix,compute_uv=False)**2
            weight=weight[weight>1e-20]
            cuts.append(dict(cut=cut,rank=len(weight),entropy_bits=float(-sum(weight*np.log2(weight)))))
        metrics["search_schmidt_cuts"]=cuts
    return values[:1<<n],metrics


def reference(verify,width):
    hits={}
    for x in range(1 << width):
        candidate,_=verify(x)
        if candidate is not None:
            hits[x]=candidate[0]
    return hits


def matrix_case(case,network,period,backend,methods):
    started=perf_counter()
    reconstruction,minimal=plan_for(network)
    resource_s=perf_counter()-started
    records=[]
    for method in methods:
        record=dict(architecture=method)
        try:
            start=perf_counter()
            build,verify,profile=circuits(network,reconstruction,period,method)
            record.update(profile, oracle_planning_s=perf_counter()-start)
            if build is None:
                record.update(status="resource_rejected",reason=record.get("reason","64-wire construction cap"))
                records.append(record)
                continue
            start=perf_counter()
            oracle=build()
            record.update(oracle_build_s=perf_counter()-start,raw_gates=oracle.size(),raw_depth=oracle.depth(),
                          dense_working_bytes=48*(1<<oracle.num_qubits))
            start=perf_counter()
            options = ({"backend": backend} if oracle.num_qubits <= backend.num_qubits else
                       {"basis_gates": ["u","cx"]})
            native=transpile(oracle,optimization_level=0,qubits_initially_zero=False,**options)
            record.update(profile_compile_s=perf_counter()-start,oracle_gates=native.size(),
                          oracle_depth=native.depth(),oracle_operations=dict(native.count_ops()),
                          profile_basis="aer-native" if "backend" in options else "u,cx")
            if native.num_qubits>22 or profile["search_wires"]>12:
                record.update(status="compiled_only",reason="22-wire/12-search-bit pilot execution envelope")
            else:
                n=profile["search_wires"]
                started=perf_counter()
                marked=reference(verify,n)
                ref_s=perf_counter()-started
                with Monitor(True) as monitor:
                    values,execution=probabilities(backend,amplify(oracle,n,1),n)
                mass=len(marked)/(1<<n)
                target=sin(3*asin(sqrt(mass)))**2 if 0<mass<1 else mass
                expected=np.full(1<<n,(1-target)/((1<<n)-len(marked)) if mass<1 else 0.)
                if marked:
                    expected[list(marked)]=target/len(marked)
                np.testing.assert_allclose(values,expected,atol=1e-10,rtol=0)
                record.update(status="executed",reference_s=ref_s,marked=len(marked),
                              cycles=len(set(marked.values())), marked_fraction=mass,
                              cycle_identities=sorted(set(marked.values())),
                              amplified_mass=float(values[list(marked)].sum()),
                              max_probability_error=float(np.max(np.abs(values-expected))),
                              **execution,**monitor.report())
        except (RuntimeError,ValueError,TimeoutError,QiskitError) as error:
            record.update(status="rejected_or_failed",reason=str(error))
        records.append(record)
    hits=[r["cycle_identities"] for r in records if r.get("status")=="executed"]
    assert not hits or all(candidate==hits[0] for candidate in hits)
    return dict(case=case,variables=network.n,period=period,feedback=len(reconstruction.feedback),
                minimum_feedback=minimal,structural_s=resource_s, rows=records)


def matrix(output):
    backend=dense_backend()
    def report(name,network,p,methods):
        row=matrix_case(name,network,p,backend,methods)
        output.write(json.dumps(row)+"\n")
        output.flush()
        print(name,p,[(r["architecture"],r["status"]) for r in row["rows"]],flush=True)

    for p in PERIODS:
        methods=("trace","checkpoint","history")+(("legacy",) if p<=4 else ())
        report("shift_ring",ring(p),p,methods)
    for p in (5,6,8,10,20):
        report("binary_counter",counter(p),p,("trace","checkpoint","history"))
    for name,p in (("rossini4",1),("giacomantonio5",2),("budding-yeast-taoma15",3)):
        report(name,fixture(name),p,("trace","legacy","checkpoint","history"))
    report("ring_with_feedforward",ring(6,12),6,("trace","checkpoint"))
    report("independent_period_2_and_3",from_expressions(
        {"a":"b","b":"a","c":"e","d":"c","e":"d"}),6,("trace","checkpoint","history"))
    with TemporaryDirectory() as directory:
        path=Path(directory)/"dense_heldout.bnet"
        names=[f"x{i}" for i in range(8)]
        path.write_text("targets,factors\n"+ "".join(f"{a},{b}\n" for a,b in
                        zip(names,[" | ".join(names),*names[:-1]],strict=True)),encoding="utf-8")
        report("dense_bnet_shift",load_bnet(path),1,("trace","checkpoint","adaptive"))


def search_case(architecture,network,plan,backend,period=1):
    # Prior truths are used only after all campaigns complete.
    started=perf_counter()
    build,verify,profile=circuits(network,plan,period,architecture)
    construction=perf_counter()-started
    n=profile["search_wires"]
    cache={}
    records={}
    for method in ("cached","uncached","uniform","permutation"):
        trials=[]
        for seed in range(810,818):
            rng=np.random.default_rng(seed)
            options=iter(rng.permutation(1<<n)) if method=="permutation" else None
            circuits_run=[]
            measurement_s=0.
            verifier_s=0.

            def audited(label):
                nonlocal verifier_s
                start=perf_counter()
                hit,cost=verify(label)
                verifier_s+=perf_counter()-start
                return (hit[1] if hit else None),cost

            def propose(rounds,excluded,rng):
                nonlocal measurement_s
                if method=="uniform":
                    return int(rng.integers(1<<n))
                if method=="permutation":
                    return int(next(options))
                key=(rounds,excluded if rounds else ())
                if method=="uncached" or key not in cache:
                    begin=perf_counter()
                    if rounds:
                        circuit=amplify(build(excluded),n,rounds)
                    else:
                        circuit=QuantumCircuit(n)
                        circuit.h(range(n))
                    build_s=perf_counter()-begin
                    values,metrics=probabilities(backend,circuit,n)
                    circuits_run.append(dict(metrics,rounds=rounds,build_s=build_s,
                                            preparation_h=n,diffusion_calls=rounds,
                                            width=circuit.num_qubits))
                    if method=="cached":
                        cache[key]=values
                else:
                    values=cache[key]
                start=perf_counter()
                label=rng.choice(1<<n,p=values/values.sum())
                measurement_s+=perf_counter()-start
                return int(label)

            begin=perf_counter()
            result=search(SimpleNamespace(n=n),period,propose,rng,proposal_budget=min(12,1<<n),
                          oracle_budget=32,randomized=method in ("cached","uncached"),
                          candidate_verifier=audited)
            trials.append(dict(seed=seed,cycles=result.cycles,proposals=len(result.events),events=result.events,
                               oracle_calls=result.oracle_queries,verification_updates=result.verification_steps,
                               wall_s=perf_counter()-begin,measurement_s=measurement_s,
                               verification_s=verifier_s,gpu_circuits=circuits_run))
        records[method]=trials
    start=perf_counter()
    hit_labels=reference(verify,n)
    exact_s=perf_counter()-start
    starts=((np.arange(1<<network.n)[:,None]>>np.arange(network.n))&1).astype(np.uint8)
    cycles,_=batch_cycles(network,starts,32)
    masses=Counter(cycles)
    cycle_mass={x:masses[tuple(np.packbits(row).tobytes().hex() for row in cycle)]/len(starts)
                for x,cycle in hit_labels.items()}
    rare=min(cycle_mass.values())
    rare_labels={x for x,mass in cycle_mass.items() if mass==rare}
    for trials in records.values():
        for trial in trials:
            assert len(trial["cycles"])==len({hit_labels[rotations[0]] for rotations in trial["cycles"]})
    summary={method:dict(hit_trials=sum(any(set(c)&rare_labels for c in t["cycles"]) for t in trials),
        wall_s=sum(t["wall_s"] for t in trials), oracle_calls=sum(t["oracle_calls"] for t in trials),
        gpu_circuits=sum(len(t["gpu_circuits"]) for t in trials),
        distinct_per_trial=[len(t["cycles"]) for t in trials]) for method,trials in records.items()}
    return dict(architecture=architecture,period=period,profile=profile,oracle_construction_s=construction,
                exact_reference_s=exact_s, marked_count=len(hit_labels), marked_fraction=len(hit_labels)/(1<<n),
                rare_basin_mass=rare,summary=summary,trials=records)


def tensor(output):
    from benchmark_grn_ordering import gpu_marginal

    for name,network,period,architecture in (
        ("composite_ring",ring(6),6,"trace"),("rare_shift",rare_shift(5),1,"checkpoint")):
        plan,_=plan_for(network)
        build,verify,profile=circuits(network,plan,period,architecture)
        n=profile["search_wires"]
        hits=reference(verify,n)
        marks=list(hits)
        marked=len(marks)/(1<<n)
        target=sin(3*asin(sqrt(marked)))**2
        expected=np.full(1<<n,(1-target)/((1<<n)-len(marks)))
        expected[marks]=target/len(marks)
        start=perf_counter()
        compiled=transpile(amplify(build(),n,1),basis_gates=["u","cx"],optimization_level=0)
        compile_s=perf_counter()-start
        modes=tuple(reversed(range(n)))
        rows=[]
        for method in ("contraction","mps_uncapped","mps_cap4"):
            logger=logging.Logger(method, logging.INFO)
            stream=io.StringIO()
            logger.addHandler(logging.StreamHandler(stream))
            try:
                with Monitor(True) as monitor:
                    measured=gpu_marginal(compiled,modes,method,expected,logger=logger)
                values=np.asarray(measured.pop("probabilities"))
                rows.append(dict(measured, status="executed", marked_mass=float(values[marks].sum()),
                                 per_marked=values[marks].tolist(), **monitor.report(),
                                 workspace_log=[line for line in stream.getvalue().splitlines()
                                                if " flop " in line.lower() or "workspace size" in line.lower()]))
            except (ValueError,RuntimeError) as error:
                rows.append(dict(method=method,status="failed",reason=str(error)))
        output.write(json.dumps(dict(case=name,profile=profile,compiled_cx=compiled.count_ops().get("cx",0),
                         compiled_depth=compiled.depth(),compilation_s=compile_s, exact_marked_mass=target,
                         marked_labels=marks,expected_per_marked=expected[marks].tolist(),rows=rows))+"\n")
        output.flush()


def entanglement(output):
    backend=dense_backend()
    for name,network,p,method in (
        ("composite_ring",ring(6),6,"trace"),("rare_shift",rare_shift(5),1,"checkpoint")):
        plan,_=plan_for(network)
        build,verify,profile=circuits(network,plan,p,method)
        n=profile["search_wires"]
        hits=list(reference(verify,n))
        with Monitor(True) as monitor:
            values,metrics=probabilities(backend,amplify(build(),n,1),n,entanglement=True)
        output.write(json.dumps(dict(case=name, profile=profile, marked_labels=hits,
                    per_marked=values[hits].tolist(),**metrics,**monitor.report()))+"\n")
        output.flush()


def classical(output):
    from atlantis.synchronous_sat import enumerate_cycles

    for name,network,p in (
        ("rare_shift",rare_shift(7),1),("ring6",ring(6),6),("binary_counter20",counter(20),20),
        ("rossini4",fixture("rossini4"),1),("giacomantonio5",fixture("giacomantonio5"),2)):
        started=perf_counter()
        plan,_=plan_for(network)
        plan_s=perf_counter()-started
        sat=enumerate_cycles(network,p,plan.fixed,cap=64,seconds=2.)
        projected=enumerate_cycles(network,p,plan.fixed,plan=plan,cap=64,seconds=2.)
        if sat["status"] in ("exhausted","unsat") and projected["status"] in ("exhausted","unsat"):
            assert sat["cycles"]==projected["cycles"]
        start=perf_counter()
        exact=None
        if 0 < len(plan.feedback)*p <= 16:
            found,_=exact_cycles(plan,p)
            exact=dict(cycles=len(found),seconds=perf_counter()-start)
            if sat["status"] in ("exhausted","unsat"):
                assert found==set(sat["cycles"])
            else:
                assert set(sat["cycles"]) <= found
        output.write(json.dumps(dict(case=name,period=p,plan_s=plan_s,sat=sat,
                                     projected_sat=projected,feedback_enumeration=exact))+"\n")
        output.flush()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment",choices=["matrix","search","periodic_search","tensor","classical","entanglement"])
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    with args.output.open("w",encoding="utf-8") as output:
        if args.experiment in ("search","periodic_search"):
            p=1 if args.experiment=="search" else 6
            net=rare_shift(7) if p==1 else ring(6)
            plan,_=plan_for(net)
            backend=dense_backend()
            for design in (("trace","checkpoint") if p==1 else ("trace",)):
                with Monitor(True) as monitor:
                    result=search_case(design,net,plan,backend,p)
                output.write(json.dumps(dict(result,**monitor.report()))+"\n")
                output.flush()
        else:
            {"matrix":matrix,"tensor":tensor,"classical":classical,
             "entanglement":entanglement}[args.experiment](output)


if __name__=="__main__":
    main()
