"""Phase 9C fixed-budget terminal predicates, baselines and independent audits."""
import argparse
from collections import Counter
from dataclasses import dataclass
import json
from math import asin, ceil, isqrt, sin, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from atlantis.basin_trajectories import batch_cycle_details, canonical
from atlantis.bnet import BnetRule, load_bnet
from atlantis.coverage import upper_binomial, verify_proposals
from atlantis.feedback import exact_cycles
from atlantis.quantum.bnet_engine import _unpack
from atlantis.quantum.ross.general_period import checkpoint_plan
from atlantis.quantum.ross.terminal_oracle import checkpoint_terminal, domain, symbolic_terminal
from benchmark_bnet_competitive import Monitor, cuda_boolean
from benchmark_general_period import dense_backend, fixture, plan_for, probabilities

START_SEED=4100
TRIALS=32
PROPOSALS=24
QUERY_CAP=96
UPDATE_CAP=128
WALL=.05
VERIFY_H=64
AUDIT_SIZE=512
AUDIT_SEED=198501


@dataclass(frozen=True)
class Design:
    network: object
    horizon: int
    lag: int
    panel: str
    cold_trials: int=0


def bnet_model(directory,name,rules):
    path=Path(directory)/f"{name}.bnet"
    path.write_text("targets,factors\n"+"".join(f"{k},{v}\n" for k,v in rules.items()),encoding="utf-8")
    return load_bnet(path)


def design(name,tmp):
    if name.startswith("sink"):
        n=int(name[4:])
        variables=[f"x{i}" for i in range(n)]
        return Design(bnet_model(tmp,name,dict.fromkeys(variables," & ".join(variables))),1,1,"controlled",
                      cold_trials=4 if n==7 else 0)
    if name in ("delay-short","delay-long"):
        variables=[f"x{i}" for i in range(7)]
        rules=dict(zip(variables,[" & ".join(variables),*variables[:-1]],strict=True))
        return Design(bnet_model(tmp,name,rules),2 if name=="delay-short" else 7,1,"controlled")
    if name=="toggle":
        bits=[f"x{i}" for i in range(1,6)]
        gate=" & ".join(bits)
        model=bnet_model(tmp,name,{"t":f"!t & ({gate})",**dict.fromkeys(bits,gate)})
        return Design(model,1,2,"controlled")
    if name=="modules":
        rules={}
        for prefix,n in (("a",2),("b",4)):
            names=[f"{prefix}{i}" for i in range(n)]
            rules.update(dict.fromkeys(names," & ".join(names)))
        return Design(bnet_model(tmp,name,rules),1,1,"controlled")
    if name in ("rossini4","giacomantonio5","budding-yeast-taoma15"):
        return Design(fixture(name),4,1,"biology",cold_trials=4 if name=="rossini4" else 0)
    path=Path(name)
    network=load_bnet(path)
    network=load_bnet(path,inputs=dict.fromkeys(network.metadata["external_inputs"],0))
    return Design(network,4,1,"heldout_biology")


def prepared(network):
    start=perf_counter()
    dynamic,held,_,_=domain(network,[])
    n=len(dynamic)
    def starts(labels):
        labels=np.asarray(labels,dtype=np.int64).reshape(-1)
        rows=np.zeros((len(labels),network.n),dtype=np.uint8)
        rows[:,dynamic]=(labels[:,None]>>np.arange(n))&1
        for i,bit in held.items():
            rows[:,i]=bit
        return rows
    initial=starts([0])[0]
    known,_,_,_=trace(network,initial,1)
    if known is None:
        raise RuntimeError("The prespecified bootstrap start was unresolved")
    frozen=[_unpack(known,network.n)]
    verified,rejected=verify_proposals(network,frozen)
    assert not rejected and verified==(known,)
    return n,starts,frozen,known,perf_counter()-start


def trace(network,initial,horizon):
    """Independent first recurrence replay. Verification work is charged explicitly."""
    old=initial.copy()
    seen={old.tobytes():0}
    states=[old.copy()]
    for tick in range(1,VERIFY_H+1):
        old=network.step(old.copy())[0]
        key=old.tobytes()
        if key in seen:
            first=seen[key]
            cycle=np.asarray(states[first:])
            verified,rejected=verify_proposals(network,[cycle.copy()])
            if rejected:
                raise AssertionError("Trajectory recurrence did not verify")
            if horizon>=tick:
                terminal=cycle[(horizon-first)%len(cycle)]
            else:
                terminal=states[horizon]
            return verified[0],tick+len(cycle),first,terminal.tobytes()
        states.append(old.copy())
        seen[key]=tick
    return None,VERIFY_H,None,states[horizon].tobytes()


def grover(oracle,n,rounds):
    """Native-controlled-X diffusion up to one unobservable global sign per round."""
    if rounds == 0:
        from qiskit import QuantumCircuit
        qc=QuantumCircuit(n)
        qc.h(list(range(n)))
        return qc
    qc=oracle.copy_empty_like()
    wires=list(range(n))
    reflector=qc.copy_empty_like()
    reflector.h(wires)
    reflector.x(wires)
    if n==1:
        reflector.z(0)
    else:
        reflector.h(n-1)
        reflector.mcx(wires[:-1],n-1)
        reflector.h(n-1)
    reflector.x(wires)
    reflector.h(wires)
    qc.h(wires)
    for _ in range(rounds):
        qc.compose(oracle,inplace=True)
        qc.compose(reflector,inplace=True)
    return qc


class Sampler:
    def __init__(self,oracle,n,backend):
        self.oracle=oracle
        self.n=n
        self.backend=backend
        self.cache={}
        self.profile={}

    def draw(self,count,rng):
        actual=0.
        if count not in self.cache:
            tick=perf_counter()
            qc=grover(self.oracle,self.n,count)
            construction=perf_counter()-tick
            p,row=probabilities(self.backend,qc,self.n)
            actual=perf_counter()-tick
            self.profile[count]=dict(row,rounds=count,assembly_s=construction,acquisition_s=actual,
                                     diffusion=count,preparation_h=self.n,wires=qc.num_qubits)
            self.cache[count]=p/p.sum()
        start=perf_counter()
        label=int(rng.choice(1<<self.n,p=self.cache[count]))
        return label,perf_counter()-start,actual


def trial(network,starts,n,known,h,seed,method,*,sampler=None,charge=0):
    rng=np.random.default_rng(seed)
    events=[]
    rounds_spent=updates=0
    wall=warm=0.
    window=1.
    pivot=0
    order=None
    tick=perf_counter()
    if method=="permutation":
        order=iter(rng.permutation(1<<n))
    elif method=="stratified":
        pivots=min(2,n)
        pattern=rng.permutation(1<<pivots)
    initial=perf_counter()-tick
    for i in range(PROPOSALS if method!="permutation" else min(PROPOSALS,1<<n)):
        tick=perf_counter()
        acquisition=0.
        rounds=0
        if sampler:
            remaining=QUERY_CAP-rounds_spent
            rounds=int(rng.integers(min(ceil(window),remaining+1)))
            label,_,acquisition=sampler.draw(rounds,rng)
        elif method=="permutation":
            label=int(next(order))
        elif method=="stratified":
            label=int(pattern[i%len(pattern)]) | (int(rng.integers(1 << (n-pivots))) << pivots)
        elif method=="adaptive" and events and i%2:
            # Retain a previously interesting candidate, without access to truth labels or basin sizes.
            label=int(pivot ^ (1<<int(rng.integers(n))))
        else:
            label=int(rng.integers(1<<n))
        before=perf_counter()
        cycle,used,transient,terminal=trace(network,starts([label])[0],h)
        verification_s=perf_counter()-before
        rounds_spent+=rounds
        updates+=used
        novel=cycle is not None and cycle!=known
        if method=="adaptive":
            if not events or novel or transient is None or transient>(events[-1]["transient"] or 0):
                pivot=label
        if sampler:
            window=1. if novel else min(1+isqrt(1<<n),window*1.35)
        elapsed=perf_counter()-tick
        wall+=elapsed
        warm+=max(0.,elapsed-acquisition)
        events.append(dict(label=label,cycle=cycle,novel=novel,transient=transient,
                           unresolved=cycle is None,terminal=terminal.hex(),
                           proposal=i+1,rounds=rounds,phase_queries=rounds_spent,
                           verification_transitions=updates,
                           work=updates+charge*rounds_spent,
                           verification_s=verification_s,warm_s=warm+initial,wall_s=wall+initial))
    return events


def batch_trials(network,starts,n,known,step=None):
    from types import SimpleNamespace
    proxy=(SimpleNamespace(names=network.names,clamped=network.clamped,step=step) if step else network)
    records=[]
    for seed in range(START_SEED,START_SEED+TRIALS):
        tick=perf_counter()
        labels=np.random.default_rng(seed).integers(1<<n,size=PROPOSALS)
        found,_,entries=batch_cycle_details(proxy,starts(labels),VERIFY_H)
        candidates={c for c in found if c is not None}
        verified,rejected=verify_proposals(network,[_unpack(c,network.n) for c in candidates])
        assert not rejected and set(verified)==candidates
        elapsed=perf_counter()-tick
        transitions=0
        events=[]
        for i,(label,cycle,entry) in enumerate(zip(labels,found,entries,strict=True),1):
            used=entry+len(cycle) if cycle else VERIFY_H
            # Conservatively charge independent cycle replay per proposed cycle.
            transitions+=used+(len(cycle) if cycle else 0)
            events.append(dict(label=int(label),cycle=cycle,novel=cycle is not None and cycle!=known,
                unresolved=cycle is None,transient=entry,proposal=i,rounds=0,phase_queries=0,
                verification_transitions=transitions,work=transitions,warm_s=elapsed,wall_s=elapsed))
        records.append(events)
    return records


def wilson(hits,count):
    z=1.959963984540054
    center=(hits+z*z/2)/(count+z*z)
    step=z*sqrt(hits*(count-hits)/count+z*z/4)/(count+z*z)
    return [max(0.,center-step),min(1.,center+step)]


def exact_reference(network,starts,n,known):
    clock=perf_counter()
    counts=Counter()
    by_label=[]
    for first in range(0,1<<n,512):
        outcomes,_=batch_cycle_details(network,starts(np.arange(first,min(first+512,1<<n))),VERIFY_H)[:2]
        counts.update(outcomes)
        by_label.extend(outcomes)
    novel={cycle:count for cycle,count in counts.items() if cycle is not None and cycle!=known}
    smallest=min(novel.values(),default=0)
    rare={cycle for cycle,count in novel.items() if count==smallest}
    return counts,rare,by_label,perf_counter()-clock


def freeze_prefixes(records,known,setup,*,cold_cost=True):
    limits={"proposals":lambda row: row["proposal"]<=PROPOSALS,
            "work128":lambda row: row["work"]<=UPDATE_CAP,
            "warm50ms":lambda row: row["warm_s"]<=WALL,
            "cold50ms":lambda row: row["wall_s"]+setup<=WALL}
    if not cold_cost:
        del limits["cold50ms"]
    frozen={}
    for name,admits in limits.items():
        groups=[]
        for events in records:
            accepted=[row for row in events if admits(row)]
            candidates=frozenset({known,*[row["cycle"] for row in accepted if row["novel"]]})
            groups.append((accepted,candidates))
        frozen[name]=groups
    return frozen


def split_metrics(prefixes,rare,audit,setup):
    metrics={}
    for name,groups in prefixes.items():
        successes=[]
        coverage=[]
        unresolved=0
        distinct=0
        first_wall=[]
        for accepted,frozen in groups:
            first=next((row for row in accepted if row["cycle"] in rare),None)
            successes.append(first is not None)
            if first:
                first_wall.append(first["warm_s"] if name=="warm50ms" else first["wall_s"]+setup)
            misses=sum(count for cycle,count in audit.items() if cycle not in frozen)
            coverage.append(1-upper_binomial(misses,AUDIT_SIZE,.05))
            unresolved+=sum(row["unresolved"] for row in accepted)
            distinct+=len(frozen)-1
        hits=sum(successes)
        metrics[name]=dict(hits=hits,trials=len(groups),ci95=wilson(hits,len(groups)),
            median_first_success_s=float(np.median(first_wall)) if first_wall else None,
            average_distinct=distinct/len(groups),unresolved=unresolved,
            mean_coverage_lower=float(np.mean(coverage)))
    return metrics


def summarize_case(name,config,engine):
    network=config.network
    n,starts,frozen,known,bootstrap_s=prepared(network)
    backends={}
    profiles={}
    records={}
    setup={}
    for method in ("uniform","stratified","adaptive","permutation"):
        records[method]=[trial(network,starts,n,known,config.horizon,seed,method)
                         for seed in range(START_SEED,START_SEED+TRIALS)]
        setup[method]=bootstrap_s
    records["vector_cpu"]=batch_trials(network,starts,n,known)
    setup["vector_cpu"]=bootstrap_s
    if engine=="cuda":
        if all(isinstance(rule,BnetRule) or rule is None for rule in network.rules):
            with Monitor(True) as monitor:
                tick=perf_counter()
                update,pool=cuda_boolean(network,4096,PROPOSALS)
                setup["native_cuda"]=perf_counter()-tick+bootstrap_s
                records["native_cuda"]=batch_trials(network,starts,n,known,update)
                profiles["native_cuda"]=dict(pool_reserved_bytes=pool.total_bytes(),**monitor.report())
        else:
            profiles["native_cuda"]=dict(status="rejected",reason="Native comparator supports imported BNET rules")
    else:
        backend=dense_backend()
        choices={"terminal":lambda: symbolic_terminal(network,config.horizon,frozen),
                 "return_witness":lambda: symbolic_terminal(network,config.horizon,frozen,return_lag=config.lag),
                 "checkpoint":lambda: checkpoint_terminal(network,config.horizon,frozen)}
        if n<=7 and config.lag==1:
            def on_cycle():
                before=perf_counter()
                build,_,profile=checkpoint_plan(network,1,compiler="adaptive")
                return build(),dict(profile,horizon=1,construction_s=perf_counter()-before,
                                    live_reversible_updates=profile["xor_update_calls"])
            choices["on_cycle"]=on_cycle
        for mode,build in choices.items():
            if mode=="checkpoint" and name not in ("sink3","delay-short","rossini4","toggle"):
                continue
            try:
                qc,profile=build()
                if qc.num_qubits>22:
                    raise ValueError("Phase 9C pilot declines GPU execution above 22 wires")
                cost=(profile.get("live_reversible_updates") or 2*(profile["horizon"]+
                      (profile.get("return_lag") or 0)))
                setup[mode]=bootstrap_s+profile["construction_s"]
                sampler=Sampler(qc,n,backend)
                with Monitor(True) as monitor:
                    rows=[trial(network,starts,n,known,config.horizon,seed,mode,sampler=sampler,charge=cost)
                          for seed in range(START_SEED,START_SEED+TRIALS)]
                    profiles[mode]=dict(profile,circuits=sampler.profile,**monitor.report(),
                                        logical_updates_per_phase=cost,cache_amortized=True)
                records[mode]=rows
                if config.cold_trials and mode=="terminal":
                    cold=[]
                    per_trial=[]
                    for seed in range(START_SEED,START_SEED+config.cold_trials):
                        isolated=Sampler(qc,n,backend)
                        cold.append(trial(network,starts,n,known,config.horizon,seed,mode,
                                          sampler=isolated,charge=cost))
                        per_trial.append(isolated.profile)
                    records["terminal_cold"]=cold
                    setup["terminal_cold"]=setup[mode]
                    profiles["terminal_cold"]=dict(profile,per_trial_circuits=per_trial,cache_amortized=False)
                backends[mode]=sampler
            except (ValueError,RuntimeError,TimeoutError) as error:
                profiles[mode]=dict(status="rejected_or_failed",reason=str(error))

    # No scoring labels enter discovery. All prefixes are frozen before new draws.
    prefixes={method:freeze_prefixes(rows,known,setup[method],cold_cost=method not in backends)
              for method,rows in records.items()}
    counts,rare,by_label,exact_s=exact_reference(network,starts,n,known)
    audit_labels=np.random.default_rng(AUDIT_SEED).integers(1<<n,size=AUDIT_SIZE)
    audit_cycles,_=batch_cycle_details(network,starts(audit_labels),VERIFY_H)[:2]
    audit=Counter(audit_cycles)
    result={method:split_metrics(groups,rare,audit,setup[method])
            for method,groups in prefixes.items()}
    crosscheck={}
    if backends:
        # Analytical Grover laws checked against the original classical equations.
        rows=starts(np.arange(1<<n))
        terminal=rows.copy()
        for _ in range(config.horizon):
            terminal=network.step(terminal)
        member={row.tobytes() for row in frozen[0]}
        outside=np.array([row.tobytes() not in member for row in terminal])
        for mode,sampler in backends.items():
            mask=outside.copy()
            if mode=="return_witness":
                next_state=terminal.copy()
                for _ in range(config.lag):
                    next_state=network.step(next_state)
                mask &= np.all(next_state==terminal,axis=1)
            if mode=="on_cycle":
                mask=np.all(network.step(rows.copy())==rows,axis=1)
            m=int(mask.sum())
            largest=0.
            for rounds,values in sampler.cache.items():
                mass=sin((2*rounds+1)*asin(sqrt(m/(1<<n))))**2
                expected=np.zeros_like(values)
                if m:
                    expected[mask]=mass/m
                if (~mask).any():
                    expected[~mask]=(1-mass)/sum(~mask)
                np.testing.assert_allclose(values,expected,atol=1e-9,rtol=0)
                largest=max(largest,float(np.max(abs(values-expected))))
            outcomes=Counter("unresolved" if by_label[j] is None else "known" if by_label[j]==known
                             else "outside" for j in np.flatnonzero(mask))
            crosscheck[mode]=dict(marked=m,marked_fraction=m/(1<<n),max_discrepancy=largest,
                                  marked_outcomes=outcomes)
    return dict(case=name,panel=config.panel,variables=network.n,search_wires=n,horizon=config.horizon,
                return_lag=config.lag,expected_law="uniform Boolean given clamps",frozen_known=known,
                bootstrap_s=bootstrap_s,exact_s=exact_s,basins=[(k,v) for k,v in counts.items()],
                rare_cycles=sorted(rare),audit_seed=AUDIT_SEED,audit_draws=AUDIT_SIZE,
                audit_basins=list(audit.items()),profiles=profiles,exact_oracle_checks=crosscheck,
                budgets=dict(proposals=PROPOSALS,logical_updates=UPDATE_CAP,wall_seconds=WALL),
                results=result,events=records)


def exact_baselines(config):
    from atlantis.quantum.ross.reduced_trace import reduce_trace
    from atlantis.synchronous_sat import enumerate_cycles
    net=config.network
    tick=perf_counter()
    plan,exact=plan_for(net)
    structure=perf_counter()-tick
    sat=[]
    enumerated=[]
    reduced=[]
    for period in (1,2):
        sat.append(dict(period=period,**enumerate_cycles(net,period,plan.fixed,seconds=1,cap=32)))
        if period*len(plan.feedback)<=14:
            tick=perf_counter()
            found,_=exact_cycles(plan,period)
            enumerated.append(dict(period=period,cycles=len(found),seconds=perf_counter()-tick))
        try:
            tick=perf_counter()
            reduction=reduce_trace(plan,period)
            if reduction.width<=14:
                verified={hit[0] for label in range(1<<reduction.width)
                          if (hit:=reduction.verify(label)[0]) is not None}
                if sat[-1]["status"] in ("exhausted","unsat"):
                    assert sorted(verified)==sat[-1]["cycles"]
                reduced.append(dict(period=period,cycles=len(verified),bits=reduction.width,
                                    seconds=perf_counter()-tick))
        except ValueError as error:
            reduced.append(dict(period=period,rejected=str(error)))
    return dict(structure_s=structure,cut=len(plan.feedback),minimum_cut=exact,
                sat=sat,feedback_enumeration=enumerated,reduced_enumeration=reduced)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("aer","cuda","classical"))
    parser.add_argument("case")
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    with TemporaryDirectory() as directory:
        config=design(args.case,directory)
        if args.mode=="classical":
            result=exact_baselines(config)
        else:
            try:
                domain(config.network,[])
            except ValueError as error:
                result=dict(case=Path(args.case).stem,panel=config.panel,
                            variables=config.network.n,status="rejected",reason=str(error))
            else:
                result=summarize_case(Path(args.case).stem,config,args.mode)
        args.output.write_text(json.dumps(result,separators=(",",":"))+"\n",encoding="utf-8")
        print(args.case,args.mode,args.output,flush=True)


if __name__=="__main__":
    main()
