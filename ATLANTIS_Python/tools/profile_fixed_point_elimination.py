"""Bounded exact substitution in fixed-point equations over GF(2)."""
import argparse
import json
from pathlib import Path
from random import Random
from time import perf_counter

import networkx as nx

from atlantis.bnet_archive import load_archive
from atlantis.feedback import conditioned_graphs, cycle_packing, feedback_vertices


def residuals(net, extra=None):
    fixed = {net.names.index(name): bit for name, bit in net.clamped.items()}
    equations = []
    for target, rule in enumerate(net.rules):
        if target not in fixed:
            terms = rule.anf(fixed=fixed, max_products=150000)
            equations.append(frozenset(sum(1 << gene for i,gene in enumerate(rule.sources) if mask & (1 << i))
                                       for mask in terms) ^ {1 << target})
    for index, bit in (extra or {}).items():
        equations.append(frozenset({1 << index, 0} if bit else {1 << index}))
    return equations, set(range(net.n))-fixed.keys()


def eliminate(equations, variables, local_cap=768, work_cap=300_000):
    """Substitute isolated variables and retain witnesses for reconstruction."""
    equations = list(dict.fromkeys(eq for eq in equations if eq))
    variables = set(variables)
    witness = []
    work = 0
    while {0} not in equations:
        support = {term.bit_length()-1 for eq in equations for term in eq if term.bit_count()==1}
        pivots = []
        for pos, eq in enumerate(equations):
            for v in support:
                mask = 1 << v
                if mask not in eq or sum(bool(x & mask) for x in eq)!=1:
                    continue
                replacement = eq-{mask}
                affected = [(i, sum(bool(x & mask) for x in e), len(e)) for i,e in enumerate(equations) if i!=pos]
                affected = [(i,h,size) for i,h,size in affected if h]
                cost = len(replacement)*sum(h for _,h,_ in affected)
                if work+cost<=work_cap and all(size-h+h*len(replacement)<=local_cap for _,h,size in affected):
                    pivots.append((cost,len(replacement),v,pos,affected,replacement))
        if not pivots:
            break
        cost, _, v, pos, affected, replacement = min(pivots,key=lambda x:x[:4])
        mask = 1 << v
        for i,_,_ in affected:
            new = set()
            for term in equations[i]:
                if term & mask:
                    for product in replacement:
                        new.symmetric_difference_update({(term ^ mask) | product})
                else:
                    new.symmetric_difference_update({term})
            equations[i] = frozenset(new)
        del equations[pos]
        equations = list(dict.fromkeys(eq for eq in equations if eq))
        witness.append((v, replacement))
        variables.remove(v)
        work += cost
    return equations, variables, witness, work


def predicate(poly, label):
    return sum((term & label)==term for term in poly) & 1


def exact_dependency_graph(net, fixed):
    graph = nx.DiGraph()
    graph.add_nodes_from(set(range(net.n))-fixed.keys())
    for target in graph:
        rule = net.rules[target]
        support = 0
        for term in rule.anf(fixed=fixed, max_products=150000):
            support |= term
        graph.add_edges_from((gene,target) for i,gene in enumerate(rule.sources) if support & (1 << i))
    return graph


def bounded_cut(graph):
    initial, _, _ = feedback_vertices(graph, exact_limit=0)
    best = set(initial)
    loops = set(nx.nodes_with_selfloops(graph))
    for seed in range(24):
        rng = Random(seed)
        remaining = graph.copy()
        remaining.remove_nodes_from(loops)
        cut = loops.copy()
        stack = [remaining]
        while stack:
            block = stack.pop()
            for scc in nx.strongly_connected_components(block):
                if len(scc)>1:
                    part = block.subgraph(scc).copy()
                    target = max(sorted(scc),key=lambda i: part.in_degree(i)*part.out_degree(i)*(1+rng.random()))
                    cut.add(target)
                    part.remove_node(target)
                    stack.append(part)
        if len(cut)<len(best):
            best = cut
    if not nx.is_directed_acyclic_graph(graph.subgraph(set(graph)-best)):
        raise RuntimeError("Heuristic output is not a feedback vertex set")
    return sorted(best)


def certify_budget(graph, limit, seconds=4):
    """Exhaust the branches that delete one vertex from a witnessed cycle."""
    deadline = perf_counter()+seconds
    explored = 0
    loops = set(nx.nodes_with_selfloops(graph))
    def visit(remaining, budget):
        nonlocal explored
        explored += 1
        if explored>5000 or perf_counter()>deadline:
            raise TimeoutError
        cycles = cycle_packing(remaining)
        if not cycles:
            return set(), None
        if len(cycles)>budget:
            return None, {"disjoint_cycles":cycles}
        cycle = min(cycles,key=len)
        children = []
        for v in cycle:
            cut, proof = visit(remaining.subgraph(set(remaining)-{v}).copy(),budget-1)
            if cut is not None:
                return cut | {v}, None
            children.append(proof)
        return None, {"branch_cycle":cycle,"children":children}

    try:
        cut, proof = (visit(graph.subgraph(set(graph)-loops).copy(),limit-len(loops)) if limit>=len(loops)
                      else (None,{"disjoint_cycles":[]}))
        if cut is not None:
            cut |= loops
            if not nx.is_directed_acyclic_graph(graph.subgraph(set(graph)-cut)):
                raise RuntimeError("Certification found an invalid feedback set")
        certificate = dict(status="feasible" if cut is not None else "infeasible", budget=limit,
                           nodes_explored=explored, cut=sorted(cut) if cut is not None else None,
                           mandatory_loops=sorted(loops),proof=proof)
        if cut is None:
            verify_infeasibility(graph,certificate)
        return certificate
    except TimeoutError:
        return dict(status="bounded", budget=limit, nodes_explored=explored)


def verify_infeasibility(graph, certificate):
    """Check a proof using only directed edges, forced vertices and budgets."""
    def check_cycle(cycle, live):
        assert cycle and len(set(cycle))==len(cycle) and set(cycle)<=live
        assert all(graph.has_edge(a,b) for a,b in zip(cycle, (*cycle[1:],cycle[0]), strict=True))

    def check(node, live, budget):
        if "disjoint_cycles" in node:
            witnesses = node["disjoint_cycles"]
            used = set()
            for cycle in witnesses:
                check_cycle(cycle,live-used)
                used.update(cycle)
            assert len(witnesses)>budget
            return
        cycle = node["branch_cycle"]
        check_cycle(cycle,live)
        for deleted, child in zip(cycle,node["children"],strict=True):
            check(child,live-{deleted},budget-1)

    loops = set(certificate["mandatory_loops"])
    assert all(graph.has_edge(i,i) for i in loops)
    check(certificate["proof"],set(graph)-loops,certificate["budget"]-len(loops))


def profile(path):
    data, net, _, fate, _ = load_archive(path)
    graph, witnessed, fixed = conditioned_graphs(net)
    cut, _, minimum = feedback_vertices(graph, exact_limit=0)
    exact_graph = exact_dependency_graph(net,fixed)
    tuned = bounded_cut(exact_graph)
    loops = set(nx.nodes_with_selfloops(exact_graph))
    lower = len(loops)+len(cycle_packing(exact_graph.subgraph(set(exact_graph)-loops)))
    certification = certify_budget(exact_graph,len(tuned)-1)
    if certification["status"]=="feasible":
        tuned = certification["cut"]
    inputs = dict(case=data["case"], condition=data["condition"], dynamic=net.n-len(fixed),
                  scc_sizes=sorted(map(len,nx.strongly_connected_components(graph)),reverse=True),
                  feedback_upper_bound=len(cut), feedback_minimum_proven=minimum,
                  disjoint_cycle_lower_bound=len(cycle_packing(witnessed)),
                  exact_support_edges=exact_graph.number_of_edges(),
                  verified_exact_support_cut=tuned, improved_feedback_upper_bound=len(tuned),
                  final_disjoint_cycle_lower_bound=lower, feedback_certification=certification,
                  exact_support_fvs_minimum_proven=lower==len(tuned) or certification["status"]=="infeasible",
                  mandatory_self_loops=len(loops),
                  acyclic_after_removal=nx.is_directed_acyclic_graph(graph.subgraph(set(graph)-set(cut))))
    variants = [("all fixed points",{})]
    for label in sorted(set(fate.labels))[:2]:
        for name,pattern in zip(fate.labels,fate.patterns,strict=True):
            known = {i: int(v) for i,v in zip(fate.nodes,pattern,strict=True) if v in (0,1) and i not in fixed}
            if label==name and known and 2 not in pattern and not any(i in fixed and v in (0,1) and v!=fixed[i]
                                                for i,v in zip(fate.nodes,pattern,strict=True)):
                variants.append((f"{label} specified row literals",known))
                break
    result = []
    for goal, extra in variants:
        rules, dynamic = residuals(net,extra)
        eqs, free, witness, work = eliminate(rules,dynamic)
        mask = 0
        for rule in eqs:
            for mono in rule:
                mask |= mono
        result.append(dict(goal=goal,pinned=dict((net.names[i],v) for i,v in extra.items()),
                           eliminated=len(witness), free_bits=len(free), residual_support=mask.bit_count(),
                           residuals=len(eqs), largest_polynomial=max(map(len,eqs),default=0),
                           monomials=sum(map(len,eqs)), substitution_work=work,
                           contradiction=frozenset({0}) in eqs,
                           clean_oracle_compiled=False))
    return dict(**inputs,variants=result)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output",type=Path)
    cli.add_argument("manifests",type=Path,nargs="+")
    args = cli.parse_args()
    args.output.write_text(json.dumps([profile(path) for path in args.manifests],indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
