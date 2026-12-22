"""Exact conditioned structure and a narrowly scoped coherent evolution replay."""
import argparse
from collections import Counter
import json
from pathlib import Path
from types import SimpleNamespace
from time import perf_counter

import networkx as nx
import numpy as np

from atlantis.quantum.bnet_engine import _device, _local_plan, plan_bnet, BnetSettings
from atlantis.quantum.cone_checkpoint import cone_checkpoint
from tools.benchmark_ecoli924 import open_model, draw
from tools.benchmark_final_quantum import exact_support
from tools.verify_ecoli924_certificate import independent_rules


def histogram(counts):
    return dict(sorted(Counter(counts).items()))


def parents(terms):
    union = 0
    for term in terms:
        union |= term
    return {i for i in range(union.bit_length()) if union & (1 << i)}


def compose(rule, values):
    result = set()
    for mask in rule:
        poly = {0}
        for gene in parents([mask]):
            nxt = set()
            for p in poly:
                for q in values[gene]:
                    nxt.symmetric_difference_update((p|q,))
            if len(nxt) > 4096:
                raise ValueError("Conditioned temporal ANF composition exceeds its term guard")
            poly = nxt
        result.symmetric_difference_update(poly)
    return result


def local_pattern_ceiling(modules, values, nominal_inputs_only=False):
    """Bound per-step local basis assignments across every possible initial state."""
    maximum = 0
    n_exact = 0
    support_sizes = []
    for module in modules:
        inputs = tuple(module.inputs)
        supports = sorted(set().union(*(parents(values[g]) for g in inputs)))
        support_sizes.append(len(supports))
        cap = min(len(inputs),len(supports))
        if nominal_inputs_only or len(supports)>12:
            maximum += 1 << cap
            continue
        positions = {gene:j for j,gene in enumerate(supports)}
        labels = np.arange(1 << len(supports),dtype=np.uint16)
        encoded = np.zeros(len(labels),dtype=np.uint16)
        for index,gene in enumerate(inputs):
            bit = np.zeros_like(encoded)
            for monomial in values[gene]:
                mask = sum(1 << positions[parent] for parent in parents([monomial]))
                bit ^= ((labels & mask)==mask)
            encoded |= bit << index
        maximum += len(np.unique(encoded))
        n_exact += 1
    return dict(maximum_local_circuit_instances=int(maximum), exact_modules=n_exact,
                module_count=len(modules), joint_cone_histogram=histogram(support_sizes))


def analyse(network, folder):
    tick = perf_counter()
    _, _, syntax = independent_rules(folder)
    fixed = {network.index(name):bit for name,bit in network.clamped.items()}
    dynamic = [i for i in range(network.n) if i not in fixed]
    syntactic = nx.DiGraph()
    syntactic.add_nodes_from(dynamic)
    syntactic.add_edges_from((network.index(a),network.index(g)) for g, names in syntax.items()
                             for a in names if a not in network.clamped)
    layer = {}
    canalizing = {}
    with_essential = nx.DiGraph()
    with_essential.add_nodes_from(dynamic)
    constants = {}
    for i in dynamic:
        rule = network.rules[i]
        terms = rule.anf(fixed=fixed,max_products=150000)
        polynomial = {sum(1 << gene for b,gene in enumerate(rule.sources) if mask & (1<<b))
                      for mask in terms}
        layer[i] = polynomial
        essential = parents(polynomial)
        with_essential.add_edges_from((gene,i) for gene in essential)
        if not essential:
            constants[network.names[i]] = int(0 in polynomial)
            continue
        for gene in sorted(essential):
            for bit in (0,1):
                restricted = rule.anf(fixed=fixed|{gene:bit},max_products=150000)
                if all(mask==0 for mask in restricted):
                    canalizing.setdefault(network.names[i], []).append(
                        (network.names[gene],bit,int(0 in restricted)))
    if not nx.is_directed_acyclic_graph(syntactic) or not nx.is_directed_acyclic_graph(with_essential):
        raise AssertionError("The pinned flagship's dependency graph acquired feedback")

    states = draw(network,4)
    seeds = [sum(int(bit) << i for i,bit in enumerate(row)) for row in states]
    temporal = []
    values = {i:{1<<i} for i in dynamic}
    _, modules, fallback, _ = _local_plan(network,compiler="adaptive")
    if fallback:
        raise AssertionError("Unexpected underspecified local compiler plan")
    pattern_bounds = [dict(state_tick=0, **local_pattern_ceiling(modules,values,True))]
    for tick_index in range(1,6):
        values = {i: compose(poly,values) for i,poly in layer.items()}
        supports = {i:parents(poly) for i,poly in values.items()}
        if tick_index<=4:
            pattern_bounds.append(dict(state_tick=tick_index, **local_pattern_ceiling(modules,values)))
        whole = set().union(*supports.values())
        states = network.step(states)
        for row, seed in zip(states,seeds,strict=True):
            for i,poly in values.items():
                expected = sum(term & seed == term for term in poly) % 2
                if row[i] != expected:
                    raise AssertionError("Temporal dependency polynomial disagrees with original replay")
        max_width = max(map(len,supports.values()))
        candidate = min(network.names[i] for i in supports if len(supports[i])==max_width)
        temporal.append(dict(tick=tick_index, max_target_active_inputs=max_width,
                             widest_target=candidate, whole_map_active_inputs=len(whole),
                             nonconstant_targets=sum(bool(x) for x in supports.values()),
                             support_size_histogram=histogram(map(len,supports.values())),
                             time_s=perf_counter()-tick))
    coherent_plan = plan_bnet(network,BnetSettings(mode="dense",memory_mib=4096))
    return dict(syntactic_dynamic_edges=syntactic.number_of_edges(),
                essential_dynamic_edges=with_essential.number_of_edges(),
                syntactic_max_fanin=max(dict(syntactic.in_degree()).values()),
                essential_fanin=histogram(d for _,d in with_essential.in_degree()),
                largest_scc=max(len(c) for c in nx.strongly_connected_components(with_essential)),
                scc_count=nx.number_strongly_connected_components(with_essential),
                minimum_fvs=[], acyclic=True,
                longest_effective_path_edges=nx.dag_longest_path_length(with_essential),
                constant_rules=len(constants), constant_rule_values=histogram(constants.values()),
                canalizing_nonconstant_rules=len(canalizing),
                canalizing_literals=canalizing, temporal=temporal,
                full_search_register_bits=len(dynamic), feedback_reduced_search_register_bits=0,
                five_tick_pattern_bounds=pattern_bounds,
                coherent_plan_rejection=coherent_plan["rejection_reasons"])


def coherent(network, structure, horizon):
    # Pick a reproducible readout with the widest exact two-update cone.
    target = structure["temporal"][1]["widest_target"]
    started = perf_counter()
    evolution, profile = cone_checkpoint(network,horizon,readouts=(target,),trim_initial=True,max_wires=32)
    gpu = _device()
    if not gpu:
        raise RuntimeError("NVIDIA device unavailable")
    result = exact_support(SimpleNamespace(factor_idle=True),network,evolution,min(4096,gpu["free_mib"]))
    return dict(status="verified_gpu",target=target,horizon=horizon,wires=evolution.circuit.num_qubits,
                coherent_input_count=len(evolution.inputs), gate_count=evolution.circuit.size(),
                specialization="fixed-boundary terminal readout", compiled_cone=profile,
                wall_s=perf_counter()-started, **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--structure",type=Path)
    parser.add_argument("--horizon",type=int,choices=(1,2,4),default=2)
    args = parser.parse_args()
    network = open_model(args.source)
    with args.output.open("x",encoding="utf-8") as out:
        try:
            if args.structure:
                structure = json.loads(args.structure.read_text(encoding="utf-8"))
                record = coherent(network,structure,args.horizon)
            else:
                record = analyse(network,args.source)
        except (RuntimeError,ValueError,TimeoutError,AssertionError) as error:
            record = dict(status="failed_or_censored",reason=f"{type(error).__name__}: {error}")
        json.dump(record,out,indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
