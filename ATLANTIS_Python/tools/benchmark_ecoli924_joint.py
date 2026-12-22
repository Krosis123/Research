"""Exact coherent evolution of the full nonconstant output projection."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit

from atlantis.quantum.bnet_engine import _device
from atlantis.quantum.cone_checkpoint import cone_checkpoint
from atlantis.quantum.sparse_statevector import run_sparse, sparse_program
from tools.benchmark_ecoli924 import open_model
from tools.benchmark_ecoli924_structure import compose, parents


def temporal_polynomials(network, horizon):
    fixed = {network.index(name):bit for name,bit in network.clamped.items()}
    base = {}
    for i, rule in enumerate(network.rules):
        if i not in fixed:
            terms = rule.anf(fixed=fixed,max_products=150000)
            base[i] = {sum(1<<g for j,g in enumerate(rule.sources) if mask & (1<<j))
                       for mask in terms}
    current = {i:{1<<i} for i in base}
    for _ in range(horizon):
        current = {i:compose(rule,current) for i,rule in base.items()}
    return current, fixed


def gate_writer(polynomials, sources, outputs):
    wires = {gene:i for i,gene in enumerate(sources)}
    n = len(sources)
    circuit = QuantumCircuit(n+len(outputs),name="joint_temporal_anf")
    for offset, gene in enumerate(outputs):
        for mask in sorted(polynomials[gene]):
            controls = [wires[g] for g in sorted(parents([mask]))]
            if controls:
                circuit.mcx(controls,n+offset)
            else:
                circuit.x(n+offset)
    return circuit


def check(network, horizon, indices, amplitudes, sources, outputs, constants, fixed,
          input_wires, output_wires, width):
    n = len(sources)
    err = 0.
    for left in range(0,len(amplitudes),4096):
        labels = np.arange(left,min(len(amplitudes),left+4096),dtype=np.uint64)
        rows = np.zeros((len(labels),network.n),np.uint8)
        bits = ((labels[:,None] >> np.arange(n,dtype=np.uint64)) & 1).astype(np.uint8)
        rows[:,sources] = bits
        rows[:,list(fixed)] = list(fixed.values())
        for _ in range(horizon):
            rows = network.step(rows)
        if not np.all(rows[:,list(constants)] == np.asarray(list(constants.values()),np.uint8)):
            raise AssertionError("A factored constant output varied in the independent replay")
        wanted = np.zeros((len(labels),width),np.uint8)
        wanted[:,input_wires] = bits
        wanted[:,output_wires] = rows[:,outputs]
        expected = np.zeros((len(labels),indices.shape[1]),np.uint64)
        for start in range(0,width,64):
            window = wanted[:,start:start+64].astype(np.uint64)
            expected[:,start//64] = window @ (np.uint64(1) << np.arange(window.shape[1],dtype=np.uint64))
        if not np.array_equal(indices[left:left+len(labels)],expected):
            raise AssertionError("Coherent basis indices differ from original equations")
        phase = (1j ** np.sum(bits[:,::2],axis=1))/np.sqrt(len(amplitudes))
        err = max(err,float(np.max(abs(phase-amplitudes[left:left+len(labels)]))))
    if err > 1e-9:
        raise AssertionError("Relative phases differ from the independent reference")
    return err


def run(network, horizon, method):
    tick = perf_counter()
    polynomials, fixed = temporal_polynomials(network,horizon)
    sources = sorted(set().union(*(parents(poly) for poly in polynomials.values())))
    outputs = sorted(g for g,poly in polynomials.items() if parents(poly))
    constants = {g:int(0 in poly) for g,poly in polynomials.items() if g not in outputs}
    synthesis_s = perf_counter()-tick
    profile = dict(horizon=horizon, writer=method, input_support=len(sources), projected_outputs=len(outputs),
                   factored_constant_outputs=len(constants), fixed_inputs=len(fixed),
                   synthesis_s=synthesis_s, active_input_names=[network.names[i] for i in sources])
    if not sources:
        return dict(profile,status="certified_constant",reason="This update has an empty coherent initial cone")
    if len(sources)>18 or len(sources)+len(outputs)>512:
        return dict(profile,status="width_rejected",reason="Exact sparse full-support admission envelope")
    tick = perf_counter()
    if method == "composed":
        writer = gate_writer(polynomials,sources,outputs)
        input_wires = list(range(len(sources)))
        output_wires = list(range(len(sources),len(sources)+len(outputs)))
    else:
        readouts = tuple(network.names[g] for g in outputs)
        evolution, checkpoint_profile = cone_checkpoint(network,horizon,readouts=readouts,
                                                       trim_initial=True,max_wires=512)
        writer = evolution.circuit
        # The exact temporal support proves the other original inputs are
        # spectators of this projection. Prepare the same active state in both
        # arms and keep those omitted wires at zero in this experiment.
        available = dict(zip(evolution.input_genes,evolution.inputs,strict=True))
        input_wires = [available[network.names[g]] for g in sources]
        output_wires = list(evolution.outputs)
        profile["checkpoint"] = checkpoint_profile
    profile["writer_emission_s"] = perf_counter()-tick
    circuit = writer.copy_empty_like()
    circuit.h(input_wires)
    if input_wires[::2]:
        circuit.s(input_wires[::2])
    circuit.compose(writer,inplace=True)
    program = sparse_program(circuit)
    profile.update(total_simulated_wires=circuit.num_qubits,native_writer_gates=writer.size(),
                   support_size=program.support, estimated_working_bytes=program.estimated_bytes)
    device = _device()
    if not device:
        raise RuntimeError("The NVIDIA device is unavailable")
    indices, amplitudes, execution = run_sparse(program,min(4096,device["free_mib"]),repeats=2)
    start = perf_counter()
    max_error = check(network,horizon,indices,amplitudes,sources,outputs,constants,fixed,
                      input_wires,output_wires,circuit.num_qubits)
    return dict(profile,status="verified_gpu",execution=execution,verification_s=perf_counter()-start,
                complete_support_checked=len(amplitudes),max_amplitude_error=max_error,
                separate_constant_verification=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("horizon",type=int,choices=(1,2,3,4))
    parser.add_argument("output",type=Path)
    parser.add_argument("--writer",choices=("composed","checkpoint"),default="composed")
    args = parser.parse_args()
    with args.output.open("x",encoding="utf-8") as stream:
        try:
            record = run(open_model(args.source),args.horizon,args.writer)
        except (AssertionError,RuntimeError,ValueError,MemoryError,TimeoutError) as error:
            record = dict(status="failed_or_censored",horizon=args.horizon,reason=f"{type(error).__name__}: {error}")
        json.dump(record,stream,indent=2)
        stream.write("\n")


if __name__=="__main__":
    main()
