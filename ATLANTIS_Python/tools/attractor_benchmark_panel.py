"""Frozen panel, synchronous rule adapters and structural measurements."""
from hashlib import sha256
from pathlib import Path

import networkx as nx
import numpy as np

from atlantis.bnet import load_bnet
from atlantis.feedback import Reconstruction, feedback_vertices

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "competitive-attractors"


def synthetic(family, n, seed):
    rng = np.random.default_rng(seed)
    for g in range(n):
        prev = (g - 1) % n
        if family == "feedforward":
            expr = "0" if g == 0 else f"!x{prev}"
        elif family == "long-transient":
            expr = "0" if g == 0 else f"x{prev}"
        elif family == "rotation":
            expr = f"x{prev}"
        elif family == "rare":
            # All-ones is the only member of its basin. Other states shift to zero.
            expr = " & ".join(f"x{i}" for i in range(n)) if g == 0 else f"x{prev}"
        elif family == "modular":
            low = g // 4 * 4
            partner = low + (g - low + 1) % min(4, n - low)
            expr = f"x{partner}" if low == 0 else f"(x{partner} | x{low-1}) & !x{low-1}"
        elif family == "affine":
            other = int(rng.integers(n))
            expr = f"x{prev} ^ x{other} ^ {int(rng.integers(2))}"
        elif family == "shared":
            expr = f"(x0 & x1) | (x{prev} & !x2)"
        elif family == "scale-free":
            a, b = rng.zipf(1.7, size=2) % n
            expr = f"(!x{a} & x{prev}) | x{b}"
        elif family == "small-world":
            a = int(rng.integers(n)) if rng.random() < .12 else (g+1) % n
            expr = f"(x{prev} & x{a}) | !x{(g+2)%n}"
        elif family == "dense":
            sources = rng.choice(n, size=min(n, 8), replace=False)
            a, b, c, d, e, f, h, i = (f"x{j}" for j in sources)
            expr = f"(({a} & !{b}) | ({c} & {d})) ^ ((!{e} | {f}) & ({h} ^ {i}))"
        else:
            raise ValueError(f"Unknown synthetic family {family}")
        yield f"x{g},{expr}"


def cases(registry, stage):
    if stage == "pilot":
        for fixture in registry["fixtures"]:
            yield fixture, "fixture", fixture
        yield "rare-8-17", "synthetic", ("rare", 8, 17)
        return
    for model, name, digest in registry["bbm"]:
        yield "bbm-" + model, "external", (model, name, digest)
    for panel in ("small_synthetic", "large_synthetic"):
        group = registry[panel]
        for family in group["families"]:
            for size in group["sizes"]:
                for seed in group["seeds"]:
                    yield f"{family}-{size}-{seed}", "synthetic", (family, size, seed)


def source(case, bbm, generated):
    import json

    case_id, origin, spec = case
    if origin == "external":
        model, _, expected = spec
        path, = bbm.glob(f"models/[[]id-{model}[]]*/model.bnet")
        digest = sha256(path.read_bytes()).hexdigest()
        if digest != expected:
            raise ValueError(f"Fingerprint mismatch for BBM {model}")
        model = load_bnet(path)
        inputs = dict.fromkeys(model.metadata["external_inputs"], 0)
        for gene, rule in enumerate(model.rules):
            if rule is not None and rule.instructions == [("input", gene)]:
                inputs[model.names[gene]] = 0
        # A missing rule and an explicitly exported identity are different source
        # cases. Intervene through a clamp for the latter, retaining its rule.
        model.clamped.update(inputs)
        return model, digest
    if origin == "fixture":
        record = json.loads((ROOT / f"examples/quantum/{spec}.json").read_text())
        names = record["names"]
        rows = []
        for name, rule in zip(names, record["rules"], strict=True):
            if "expression" in rule:
                expr = rule["expression"]
            else:
                sources = [names[g] for g in rule["sources"]]
                clauses = [
                    "(" + (" & ".join(f"{'' if (label >> j) & 1 else '!'}{g}"
                                      for j, g in enumerate(reversed(sources))) or "1") + ")"
                    for label, output in enumerate(rule["outputs"]) if output
                ]
                expr = " | ".join(clauses) or "0"
            rows.append(f"{name},{expr}")
    else:
        rows = list(synthetic(*spec))
    data = ("targets,factors\n" + "\n".join(rows) + "\n").encode()
    path = generated / (case_id + ".bnet")
    path.write_bytes(data)
    return load_bnet(path), sha256(data).hexdigest()


def topology(network, fixed):
    graph = nx.DiGraph()
    graph.add_nodes_from(g for g in range(network.n) if g not in fixed)
    for g in graph:
        graph.add_edges_from((a, g) for a in network.rules[g].sources if a in graph)
    return graph


def feedback_plan(network, fixed):
    graph = topology(network, fixed)
    cut, order, exact = feedback_vertices(graph, exact_limit=8)
    assert nx.is_directed_acyclic_graph(graph.subgraph(order))
    return Reconstruction(network, cut, order, fixed), exact


def structure(network, fixed):
    from collections import Counter

    graph = topology(network, fixed)
    plan, exact = feedback_plan(network, fixed)
    sccs = sorted((len(c) for c in nx.strongly_connected_components(graph)), reverse=True)
    cones = {g: {g} for g in graph}
    growth = []
    for _ in range(4):
        cones = {g: set().union(*(cones[a] for a in graph.predecessors(g))) for g in graph}
        growth.append(max(map(len, cones.values()), default=0))
    interned = set()
    operations = anf = anf_skipped = canalizing = checked = 0
    for g in graph:
        rule = network.rules[g]
        values = []
        for op, a, *rest in rule.instructions:
            if op in ("input", "constant"):
                key = (op, a)
            else:
                key = (op, values[a], *(values[b] for b in rest))
                operations += 1
            values.append(key)
        interned.update(key for key in values if key[0] not in ("input", "constant"))
        try:
            anf += len(rule.anf(max_terms=1024, max_products=4096, fixed=fixed))
        except ValueError:
            anf_skipped += 1
        parents = tuple(graph.predecessors(g))
        if 1 <= len(parents) <= 8:
            checked += 1
            labels = np.arange(1 << len(parents))
            states = np.zeros((len(labels), network.n), dtype=np.uint8)
            if fixed:
                states[:, list(fixed)] = list(fixed.values())
            states[:, parents] = (labels[:, None] >> np.arange(len(parents))) & 1
            outputs = rule.evaluate(states)
            # Constant functions and vacuous conditional inputs do not count.
            canalizing += int(outputs.min() != outputs.max() and any(
                np.all(outputs[(labels >> j) & 1 == value] ==
                       outputs[(labels >> j) & 1 == value][0])
                for j in range(len(parents)) for value in (0, 1)))
    indegree = [d for _, d in graph.in_degree()]
    return dict(variables=network.n, dynamic_variables=len(graph), distinct_genes=None,
                edges=graph.number_of_edges(), density=nx.density(graph),
                max_indegree=max(indegree, default=0),
                mean_indegree=graph.number_of_edges()/max(1, len(graph)),
                indegree_histogram=dict(Counter(indegree)),
                largest_scc=max(sccs, default=0), scc_size_histogram=dict(Counter(sccs)),
                fvs=len(plan.feedback), exact_fvs_on_syntactic_graph=exact,
                fvs_vertices=plan.feedback, dag_depth=nx.dag_longest_path_length(graph.subgraph(plan.order)),
                maximum_cone_by_horizon=growth,
                anf_terms_partial=anf, anf_budget_rejected_rules=anf_skipped,
                canalizing_rules=canalizing, canalization_checked_rules=checked,
                Boolean_operations=operations, repeated_operations=operations-len(interned))


def normalized_bnet(network, fixed):
    """Emit a namesafe Boolean function for the external symbolic solver."""
    lines = ["targets,factors"]
    for gene, rule in enumerate(network.rules):
        if gene in fixed:
            expr = str(fixed[gene])
        else:
            values = []
            for op, first, *rest in rule.instructions:
                if op in ("input", "constant"):
                    expr = f"x{first}" if op == "input" else str(first)
                elif op == "!":
                    expr = f"!({values[first]})"
                elif op == "^":
                    a, b = values[first], values[rest[0]]
                    expr = f"(({a} & !({b})) | (!({a}) & {b}))"
                else:
                    expr = f"({values[first]} {op} {values[rest[0]]})"
                if len(expr) > 262144:
                    raise ValueError("External Boolean expression translation exceeded its budget")
                values.append(expr)
            expr = values[rule.result]
        lines.append(f"x{gene},{expr}")
    return "\n".join(lines) + "\n"
