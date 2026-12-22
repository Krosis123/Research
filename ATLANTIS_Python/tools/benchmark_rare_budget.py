"""Rare shift-and-lock controls with separate measured and logical budgets."""
import argparse
from hashlib import sha256
import json
from math import asin, ceil, floor, log1p, sin, sqrt
from pathlib import Path
import resource
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from atlantis.bnet import load_bnet
from atlantis.feedback import exact_cycles
from tools.attractor_benchmark_panel import feedback_plan
from tools.benchmark_attractor_sampling import binomial_interval
from tools.benchmark_bnet_competitive import Monitor
from tools.benchmark_rare_basin_search import grover

TIME_LIMITS = (.001, .01, .1, 1.)
CALL_LIMITS = (24, 96, 384, 1536)
MEMORY_LIMITS = (256, 1024, 4096)
CONFIDENCE_TARGETS = (.5, .9, .99)
SHOTS = 2048


def model(width, seed):
    rng = np.random.default_rng(seed)
    flip = rng.integers(0, 2, size=width, dtype=np.uint8)
    flip[0] = 0
    expressions = [" & ".join(("!" if bit else "")+f"x{i}" for i, bit in enumerate(flip))]
    expressions.extend(("!" if flip[g-1] != flip[g] else "")+f"x{g-1}" for g in range(1,width))
    data = ("targets,factors\n"+"\n".join(f"x{g},{rule}" for g, rule in enumerate(expressions))+"\n").encode()
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"signed.bnet"
        path.write_bytes(data)
        return load_bnet(path), sha256(data).hexdigest(), flip


def literals(rule):
    """Extract a flat signed conjunction from original rule bytecode."""
    parsed = []
    for op, a, *rest in rule.instructions:
        if op == "input":
            branch = ((a, 1),)
        elif op == "!" and len(parsed[a]) == 1:
            i, bit = parsed[a][0]
            branch = ((i, 1-bit),)
        elif op == "&":
            branch = parsed[a]+parsed[rest[0]]
        else:
            raise ValueError("The pilot requires a signed conjunctive gate")
        parsed.append(branch)
    result = parsed[rule.result]
    if dict(result).keys() != set(rule.sources) or len(result) != len(rule.sources):
        raise ValueError("The compiled gate requires distinct signed literals")
    return dict(result)


def replay(network, candidate):
    """Verify the first recurrence directly on the original synchronous map."""
    data = candidate.copy().reshape(1,-1)
    seen = {}
    trail = []
    for step in range(network.n+2):
        label = tuple(map(int, data[0]))
        if label in seen:
            first = seen[label]
            return tuple(trail[first:]), step
        seen[label] = step
        trail.append(label)
        data = network.step(data)
    raise AssertionError("A signed shift control did not converge by the proved horizon")


def iid_cost(p, goal):
    if p <= 0:
        return None
    if p >= 1:
        return 1
    return ceil(log1p(-goal)/log1p(-p))


def profile_budget(p, elapsed, per, rounds, peak):
    def chance(draws):
        return 1-(1-p)**max(0, draws)
    return dict(success_by_cold_time={str(b): chance(floor((b-elapsed)/per)) for b in TIME_LIMITS},
                success_by_predicate_budget={str(b): chance(b//(rounds+1)) for b in CALL_LIMITS},
                success_by_restricted_update_budget={str(b): chance(b//(2*rounds+1)) for b in CALL_LIMITS},
                supported_peak_memory_mib={str(b): bool(peak <= b) for b in MEMORY_LIMITS},
                draws_for_goal={str(q): iid_cost(p,q) for q in CONFIDENCE_TARGETS})


def scored_blocks(flags, unit_cost):
    """Partition actual independent outcomes into full budget-sized trials."""
    result = {}
    for budget in CALL_LIMITS:
        draws = budget//unit_cost
        trials = len(flags)//draws
        complete = np.asarray(flags[:trials*draws]).reshape(trials,draws)
        hits = int(np.any(complete,axis=1).sum())
        result[str(budget)] = dict(completed_trials=trials, hits=hits, draws_per_trial=draws,
                                   interval_95=binomial_interval(hits,trials) if trials else None)
    return result


def classical_draw(rng, count, guided, importance):
    shape = (count,len(guided))
    if not importance:
        return rng.integers(0,2,size=shape,dtype=np.uint8)
    states = (rng.random(shape) < .9).astype(np.uint8) ^ (guided^1)
    uniform_rows = rng.random(count) < .05
    states[uniform_rows] = rng.integers(0,2,size=(sum(uniform_rows),len(guided)),dtype=np.uint8)
    return states


def deadline_trials(network, guided, importance, seed, setup_s, known):
    output = {}
    for limit in (.001,.01,.1):
        records = []
        for index in range(6):
            rng = np.random.default_rng([seed,index,901,int(importance)])
            begun = perf_counter()
            evaluated = 0
            found = False
            while perf_counter()-begun+setup_s < limit:
                batch = classical_draw(rng,128,guided,importance)
                hits = np.flatnonzero(network.rules[0].evaluate(batch))
                evaluated += len(batch)
                if len(hits):
                    found = replay(network,batch[hits[0]])[0] != known
                    break
            charged = perf_counter()-begun+setup_s
            records.append(dict(evaluated=evaluated, elapsed_s=charged,
                                verified_within_budget=found and charged <= limit))
        output[str(limit)] = records
    return output


def cpu(network, flip, seed):
    width = network.n
    tick = perf_counter()
    known, _ = replay(network, flip)
    boot = perf_counter()-tick
    tick = perf_counter()
    signs = literals(network.rules[0])
    guided = np.array([signs[i] for i in range(width)], dtype=np.uint8)
    structural_setup = perf_counter()-tick
    assert np.array_equal(guided, flip^1)
    candidate = flip.copy()
    evaluations = 0
    for gene in signs:
        candidate[gene] = signs[gene]
        evaluations += 1
        if network.rules[0].evaluate(candidate[None,:])[0]:
            break
    adaptive_cycle, adaptive_steps = replay(network, candidate)
    adaptive_time = perf_counter()-tick
    assert adaptive_cycle != known

    # The direct FVS solver gets the original rules and the same known basin.
    tick = perf_counter()
    plan, minimum = feedback_plan(network,{})
    found, _ = exact_cycles(plan,1)
    fvs_time = perf_counter()-tick
    eligible = found-{known}
    assert len(eligible) == 1
    replay_tick = perf_counter()
    _, fvs_steps = replay(network, np.array(next(iter(eligible))[0], dtype=np.uint8))

    fvs_replay_s = perf_counter()-replay_tick

    from atlantis.synchronous_sat import enumerate_cycles

    tick = perf_counter()
    sat = enumerate_cycles(network, 1, {}, cap=3, seconds=2.)
    sat_time = perf_counter()-tick
    assert eligible <= set(sat["cycles"])

    result = dict(fvs=dict(wall_s=fvs_time+boot+fvs_replay_s, feedback_size=len(plan.feedback), exact_minimum=minimum,
                           original_replay_updates=fvs_steps, complete_fixed_points=len(found)),
                  sat=dict(sat, method_wall_s=sat_time+boot),
                  adaptive_literal_ascent=dict(wall_s=adaptive_time+boot, predicate_evaluations=evaluations,
                                               original_replay_updates=adaptive_steps,
                                               certified_by_signed_literals=True))
    observed = {}
    for arm in ("uniform", "importance"):
        init = boot + (structural_setup if arm == "importance" else 0)
        runs = []
        all_flags = []
        for block in range(12):
            rng = np.random.default_rng([seed,block,arm=="importance"])
            tick = perf_counter()
            states = classical_draw(rng,4096,guided,arm=="importance")
            flags = network.rules[0].evaluate(states)
            all_flags.extend(flags.tolist())
            hits = np.flatnonzero(flags)
            verification = 0.
            if len(hits):
                t = perf_counter()
                witness, _ = replay(network, states[hits[0]])
                verification = perf_counter()-t
                assert witness != known
            runs.append(dict(batch=block, draws=len(states), hits=len(hits),
                             first=int(hits[0])+1 if len(hits) else None,
                             wall_s=perf_counter()-tick, verification_s=verification))
        p = 2.**-width if arm=="uniform" else .95*.9**width+.05*2.**-width
        per = float(np.median([r["wall_s"]/r["draws"] for r in runs]))
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
        observed[arm] = dict(runs=runs, success_probability_exact=p, median_batch_s=per*4096,
                             peak_rss_mib=peak, likelihood_weight=(2.**-width)/p,
                             budgets=profile_budget(p,init,per,0,peak),
                             actual_batch_hits_within_s={str(b): sum(r["wall_s"]+init <= b and r["hits"] > 0
                                                                    for r in runs) for b in TIME_LIMITS},
                             observed_predicate_budgets=scored_blocks(all_flags,1),
                             observed_soft_deadlines=deadline_trials(network,guided,arm=="importance",seed,init,known),
                             analytical=True)
    result["proposals"] = observed
    return result


def gpu(network, flip, seed, rounds, memory, lowering):
    from qiskit import QuantumCircuit, transpile
    from qiskit_aer import AerSimulator
    from atlantis.quantum.bnet_engine import _device

    width = network.n
    device = _device()
    wires = width + (lowering == "flag")
    footprint = 48*(1 << wires)
    if not device or footprint > min(memory,device["free_mib"])*(1 << 20):
        return dict(status="memory_rejected", working_estimate_bytes=footprint, budget_mib=memory)
    began = perf_counter()
    signs = literals(network.rules[0])
    negative = [i for i in signs if signs[i]==0]
    circuit = QuantumCircuit(wires)
    if negative:
        circuit.x(negative)
    if lowering == "flag":
        circuit.mcx(list(range(width)),width)
        circuit.z(width)
        circuit.mcx(list(range(width)),width)
    else:
        # Controlled phase on the gate's original inputs. The extracted
        # conjunction determines the controls without enumerating any states.
        circuit.h(width-1)
        circuit.mcx(list(range(width-1)),width-1)
        circuit.h(width-1)
    if negative:
        circuit.x(negative)
    search = grover(circuit,width,rounds)
    search.measure_all()
    construction = perf_counter()-began
    backend = AerSimulator(method="statevector", device="GPU", cuStateVec_enable=True,
                           max_memory_mb=memory, max_parallel_threads=2,
                           max_parallel_experiments=1, fusion_enable=False)
    with Monitor(True) as monitor:
        tick = perf_counter()
        compiled = transpile(search,backend=backend,optimization_level=0,num_processes=1,seed_transpiler=17)
        compile_s = perf_counter()-tick
        tick = perf_counter()
        first = backend.run(compiled, shots=1, seed_simulator=seed+1).result(timeout=95)
        first_s = perf_counter()-tick
        tick = perf_counter()
        result = backend.run(compiled, shots=SHOTS, memory=True, seed_simulator=seed+2).result(timeout=95)
        batch_s = perf_counter()-tick
    for job in (first,result):
        meta = job.results[0].metadata
        if not job.success or meta.get("device")!="GPU" or meta.get("cuStateVec_enable") is not True:
            raise RuntimeError("Required positive GPU cuStateVec execution evidence was absent")

    tick = perf_counter()
    oracle_witness = tuple(map(int,flip^1))
    hit_counts = []
    for job in (first,result):
        count = 0
        for word, multiplicity in job.get_counts().items():
            bits = np.array(list(map(int,word.replace(" ","")[::-1])),dtype=np.uint8)
            if len(bits) > width and bits[width]:
                raise AssertionError("Quantum scratch wire was dirty")
            if network.rules[0].evaluate(bits[None,:width])[0]:
                witness,_ = replay(network,bits[:width])
                assert witness==(oracle_witness,)
                count += multiplicity
        hit_counts.append(count)
    verification = perf_counter()-tick
    observed_flags = [int(word.replace(" ",""),2) == sum(bit << i for i,bit in enumerate(oracle_witness))
                      for word in result.get_memory()]
    if sum(observed_flags) != hit_counts[-1]:
        raise AssertionError("GPU measurement ordering and reported counts disagree")
    theta = asin(sqrt(2.**-width))
    target = sin((2*rounds+1)*theta)**2
    ci = binomial_interval(hit_counts[1],SHOTS,alpha=.0001)
    if not ci[0]-1e-12 <= target <= ci[1]+1e-12:
        raise AssertionError("GPU shot outcomes disagree with exact amplitude-amplification probability")
    return dict(status="verified_gpu", width=search.num_qubits, rounds=rounds, shots=SHOTS,
                first_hit=bool(hit_counts[0]), hits=hit_counts[1], shot_interval_99_99=ci,
                device=monitor.report(), custatevec=True, working_estimate_bytes=footprint,
                actual_compiled_gates=compiled.size(), compiled_depth=compiled.depth(),
                construction_s=construction, compilation_s=compile_s,
                first_gpu_s=first_s, batch_gpu_s=batch_s, all_distinct_proposals_verification_s=verification,
                analytical_marked_probability=target,
                observed_predicate_budgets=scored_blocks(observed_flags,rounds+1),
                observed_restricted_update_budgets=scored_blocks(observed_flags,2*rounds+1),
                predicted_not_measured_budgets=profile_budget(target,construction+compile_s,
                                                             first_s,rounds,footprint/(1<<20)),
                observed_first_batch_within_time={str(t): bool(hit_counts[0] and construction+compile_s+
                                                               first_s+verification <= t) for t in TIME_LIMITS})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("width", type=int, choices=(8, 12, 16, 20, 24, 28))
    parser.add_argument("mode", choices=("cpu", "gpu"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--rounds", type=int, choices=(1, 8, 32), default=8)
    parser.add_argument("--seed", type=int, default=54)
    parser.add_argument("--memory", type=int, choices=MEMORY_LIMITS, default=4096)
    parser.add_argument("--lowering", choices=("flag", "phase"), default="flag")
    args = parser.parse_args()
    network, digest, flip = model(args.width,args.seed)
    base = dict(variables=args.width, model_sha256=digest, seed=args.seed, memory_limit_mib=args.memory,
                mode=args.mode, lowering=args.lowering, original_basin_mass=2.**-args.width, rounds=args.rounds)
    with args.output.open("x",encoding="utf-8") as out:
        try:
            result = cpu(network,flip,args.seed) if args.mode=="cpu" else gpu(network,flip,args.seed,args.rounds,args.memory,args.lowering)
        except (ValueError,RuntimeError,TimeoutError) as error:
            result = dict(status="rejected_or_failed",reason=f"{type(error).__name__}: {error}")
        json.dump(dict(base, record=result),out,indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
