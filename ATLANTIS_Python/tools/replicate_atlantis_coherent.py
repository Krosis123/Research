"""Verify exact coherent terminal evolution of the two small original models."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from atlantis.model import Network, TruthRule
from atlantis.quantum.bnet_engine import _device
from atlantis.quantum.cone_checkpoint import cone_checkpoint
from atlantis.quantum.sparse_statevector import run_sparse, sparse_program
from tools.replicate_atlantis_cases import load_case, table, signatures


def run(case, condition, horizon):
    spec = load_case(case, condition, 2, 0)
    original = spec.model
    begin = perf_counter()
    rules = Network(original.names, rules=[TruthRule(*table(original,i)) for i in range(original.n)])
    evolution, profile = cone_checkpoint(rules,horizon,max_wires=256)
    writer = evolution.circuit
    circuit = writer.copy_empty_like()
    circuit.h(evolution.inputs)
    circuit.s(evolution.inputs[::2])
    circuit.compose(writer,inplace=True)
    program = sparse_program(circuit)
    setup = perf_counter() - begin
    device = _device()
    if not device:
        raise ValueError("No NVIDIA GPU detected")
    indices, amplitudes, metadata = run_sparse(program, min(4096, device["free_mib"]))

    def columns(wires):
        words = np.asarray(wires,dtype=np.uint64)
        return ((indices[:,words//64] >> (words%64)) & 1).astype(np.uint8)

    old = columns(evolution.inputs)
    current = old.copy()
    for _ in range(horizon):
        current = original.step(current)
    np.testing.assert_array_equal(columns(evolution.outputs),current)
    used = set(evolution.inputs).union(evolution.outputs)
    workspace = [i for i in range(circuit.num_qubits) if i not in used]
    if workspace and np.any(columns(workspace)):
        raise AssertionError("Coherent workspace was not uncomputed")
    phase = 1j**old[:,::2].sum(axis=1) / np.sqrt(program.support)
    error = float(np.max(np.abs(amplitudes-phase)))
    assert error <= 1e-10 and len(np.unique(old,axis=0)) == program.support
    starts, _ = signatures(original,spec.states,original.step,200)
    lookup = {bit_string:i for i,cycle in enumerate(sorted(starts)) for bit_string in cycle}
    counts = np.zeros(len(starts),dtype=int)
    unresolved = 0
    for row in current:
        index = lookup.get(row.tobytes())
        if index is None:
            unresolved += 1
        else:
            counts[index] += 1
    reference_counts = [len(starts[k]) for k in sorted(starts)]
    return dict(case=case,condition=spec.condition,horizon=horizon,status="complete",wires=circuit.num_qubits,
                independent_initial_wires=len(evolution.inputs),logical_writer_gates=writer.size(),
                logical_writer_depth=writer.depth(),profile=profile,execution=metadata,setup_s=setup,
                amplitudes_checked=len(amplitudes),max_amplitude_error=error,
                terminal_basin_counts=counts.tolist(),reference_basin_counts=reference_counts,
                terminal_states_not_on_attractor=unresolved,
                all_basin_counts_match=counts.tolist()==reference_counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=int, choices=(1,2))
    parser.add_argument("condition", type=int)
    parser.add_argument("horizon", type=int)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        row = run(args.case,args.condition,args.horizon)
    except (ValueError, RuntimeError, TimeoutError, MemoryError, AssertionError) as exc:
        row = dict(case=args.case,condition=args.condition,horizon=args.horizon,
                   status="failed_or_censored",reason=f"{type(exc).__name__}: {exc}")
    with args.output.open("x",encoding="utf-8") as stream:
        json.dump(row,stream,indent=2)
        stream.write("\n")
    print(row["status"],args.output.name,flush=True)


if __name__ == "__main__":
    main()
