"""Profile frozen reversible BNET policies and exhaustively check rescued GPU maps."""
import argparse
from collections import Counter
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit_aer import AerSimulator

from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import BnetSettings, _local_plan, run_bnet
from atlantis.quantum.reversible_bnet import anf_lowering, decision, factored


def exhaustive_gpu(network, lowering, target, backend):
    n = len(lowering.inputs)
    circuit = QuantumCircuit(lowering.width)
    for i in range(n):
        circuit.h(i)
    lowering.append(circuit,tuple(range(lowering.width)))
    started = perf_counter()
    circuit = transpile(circuit,backend=backend,optimization_level=0)
    compilation = perf_counter()-started
    circuit.save_statevector()
    started = perf_counter()
    result = backend.run(circuit,shots=1).result(timeout=90)
    runtime = perf_counter()-started
    metadata = result.results[0].metadata
    assert result.success and metadata.get("device") == "GPU" and metadata.get("cuStateVec_enable")
    amplitudes = np.asarray(result.get_statevector(), dtype=complex)
    size = 1 << n
    exact = np.zeros(size,dtype=np.uint8)
    fixed = [(network.index(name), bit) for name,bit in network.clamped.items() if bit]
    for offset in range(0,size,2048):
        labels=np.arange(offset,min(size,offset+2048))
        rows=np.zeros((len(labels),network.n),dtype=np.uint8)
        rows[:, lowering.inputs]=(labels[:,None]>>np.arange(n))&1
        rows[:, [i for i,_ in fixed]]=1
        exact[labels]=network.rules[target].evaluate(rows)
    expected = np.zeros_like(amplitudes)
    expected[np.arange(size)+exact.astype(np.int64)*size] = 1/np.sqrt(size)
    error=float(np.max(np.abs(amplitudes-expected)))
    assert error < 1e-10
    counts=circuit.count_ops()
    return dict(target=network.names[target], strategy=lowering.strategy, ordering=lowering.variant,
                assignments=size, width=lowering.width, scratch=lowering.scratch,
                compiled_gates=circuit.size()-1, compiled_depth=circuit.depth()-1,
                cx=counts.get("cx",0), mcx=counts.get("mcx",0),
                compilation_seconds=compilation,gpu_seconds=runtime,max_complex_error=error,
                device=metadata["device"], custatevec=metadata["cuStateVec_enable"])


def compare_rescues(path, config):
    network=load_bnet(path,**config)
    _,_,fallback,_=_local_plan(network)
    net,_,remaining,plan=_local_plan(network,compiler="adaptive")
    if remaining:
        raise ValueError(f"Remaining fallback: {remaining}")
    backend=AerSimulator(device="GPU",method="statevector",cuStateVec_enable=True,
                         max_memory_mb=4096,max_parallel_threads=2,max_parallel_experiments=1)
    return [dict(exhaustive_gpu(network,net.alternatives[i],i,backend),
                 solver_profile=plan["compiler_decisions"][network.names[i]])
            for i in fallback]


def heldout_models(paths):
    for path in paths:
        network = load_bnet(path)
        network = load_bnet(path,inputs=dict.fromkeys(network.metadata["external_inputs"],0))
        rows=[]
        for compiler in ("anf","adaptive"):
            result=run_bnet(network,BnetSettings(mode="tables",compiler=compiler,starts=16,seed=8643,
                                                allow_classical_rules=True))
            row={key:result[key] for key in ("backend","circuits","compiled_gates","compiled_cx",
                 "compiled_mcx","compiled_max_depth","max_wires","cpu_rules","compilation_seconds",
                 "gpu_seconds","total_seconds","attractors","transient_lengths","sampled_gpu_peak_mib")}
            row["gpu_rules"]=len(result["gpu_rules"])
            row["compiler"]=compiler
            row["decisions"]=dict(Counter(r["selected"] for r in
                                  result["resource_plan"]["compiler_decisions"].values()))
            rows.append(row)
        assert rows[0]["attractors"]==rows[1]["attractors"]
        assert rows[0]["transient_lengths"]==rows[1]["transient_lengths"]
        yield dict(model=network.metadata["source"], variables=network.n, rows=rows)


def expression_panel():
    from atlantis.bnet import BnetRule

    rng=np.random.default_rng(48601)
    names=list("ABCDEFGH")
    expressions={
        "sparse":"A & !(C ^ E)",
        "dense":" | ".join(names),
        "modular":"((A | B) ^ (C & D)) & ((A | B) | (E ^ F))",
        "nonlinear":"(A & B & C) ^ ((B | G) & !F) ^ (D & E & H)",
    }
    for i in range(4):
        expr=names[i]
        for _ in range(10):
            expr=f"({expr} {rng.choice(['&','|','^'])} {rng.choice(names)})"
        expressions[f"random-{i}"]=expr
    backend=AerSimulator(device="GPU",method="statevector",cuStateVec_enable=True,
                         max_memory_mb=4096,max_parallel_threads=2,max_parallel_experiments=1)
    for case, expression in expressions.items():
        rule=BnetRule(expression,names)
        network=type("Fixture",(),{"n":len(names),"names":names,"rules":[rule],"clamped":{}})()
        rows=[]
        for build in (lambda: anf_lowering(rule.sources,rule.anf()),
                      lambda: factored(rule,{},16),
                      lambda: factored(rule,{},16,recycle=True),
                      lambda: decision(rule,{},16)):
            tick=perf_counter()
            try:
                lowering=build()
            except ValueError as error:
                rows.append(dict(rejected=str(error)))
                continue
            symbolic=perf_counter()-tick
            rows.append(dict(exhaustive_gpu(network,lowering,0,backend),symbolic_seconds=symbolic))
        yield dict(case=case,expression=expression,rows=rows)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model",type=Path)
    parser.add_argument("config",type=Path)
    parser.add_argument("--heldout",type=Path,nargs="*",default=[])
    parser.add_argument("--transfer-only",action="store_true")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    config=json.loads(args.config.read_text(encoding="utf-8-sig"))
    rows=dict(heldout=list(heldout_models(args.heldout)))
    if not args.transfer_only:
        rows.update(rescues=compare_rescues(args.model,config), expressions=list(expression_panel()))
    args.output.write_text(json.dumps(rows,indent=2)+"\n", encoding="utf-8")


if __name__=="__main__":
    main()
