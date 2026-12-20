"""Verify the historical rules and create two fixed-flux regulatory input manifests."""
import argparse
import ast
from collections import Counter
import csv
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter

import numpy as np
import networkx as nx
from scipy.optimize import linprog
from scipy.sparse import coo_matrix

from atlantis.bnet import load_bnet
from atlantis.imc1010 import RegulatoryModel, STIMULI, THRESHOLD, WORKBOOK_SHA256, read_workbook, tokens


METABOLIC_SHA = "94aac2f6a6d3a1b6e7e8c2f824381d4e4c5900b8b0401fb9a0841996bb3eb071"
ANNOTATION_SHA = "4d10f03a9620e8e5c8433906bbb7d37f10dad868c7015bd5b455c9305302c6f0"
INORGANIC = ("nh4", "so4", "pi", "h", "fe2", "k", "na1", "h2o")
RETIRED_GATR = {"b2087", "b2090"}
EPS = 1e-7


def pinned(path, fingerprint):
    content = path.read_bytes()
    if sha256(content).hexdigest() != fingerprint:
        raise ValueError(f"Unexpected input fingerprint for {path.name}")
    return content


class SourceReference:
    """Independent Python Boolean grammar and vector interpreter for the raw cells."""

    def __init__(self, model):
        self.model = model
        self.symbols = {}
        translator = {"OR": "or", "AND": "and", "NOT": "not", "(": "(", ")": ")"}

        def convert(token):
            if token in translator:
                return translator[token]
            return self.symbols.setdefault(token, f"atom_{len(self.symbols)}")

        self.rules = {name: ast.parse(" ".join(convert(token) for token in tokens(text)), mode="eval").body
                      for name, text in (model.table.expressions | model.table.macros).items()}
        self.reverse = {encoded: token for token, encoded in self.symbols.items()}

    def evaluate(self, old_genes, inputs, targets):
        @lru_cache(None)
        def macro(name):
            return evaluate(self.rules[name])

        def evaluate(tree):
            if isinstance(tree, ast.Name):
                atom = self.reverse[tree.id]
                if atom in self.model.table.macros:
                    return macro(atom)
                if atom in self.model.regulators:
                    return np.logical_and.reduce([old_genes[tag] for tag in self.model.regulators[atom]])
                return atom == "on" if atom in {"on", "off"} else inputs[atom]
            if isinstance(tree, ast.UnaryOp) and isinstance(tree.op, ast.Not):
                return np.logical_not(evaluate(tree.operand))
            if isinstance(tree, ast.BoolOp):
                operator = np.logical_and if isinstance(tree.op, ast.And) else np.logical_or
                return operator.reduce(np.broadcast_arrays(*(evaluate(node) for node in tree.values)))
            raise ValueError(f"Unexpected independent Boolean node {type(tree).__name__}")

        return [evaluate(self.rules[target]) for target in targets]


def exhaustive_check(model, network):
    """Compare each output over its complete, unconditioned local support."""
    source = SourceReference(model)
    indices = {name: i for i, name in enumerate(network.names)}
    count, max_width = 0, 0
    for target in model.table.expressions:
        genes, boundary = map(sorted, model.sources(target))
        names = [*genes, *(model.input_symbols[atom] for atom in boundary)]
        rule = network.rules[indices[target]]
        if set(rule.sources) != {indices[name] for name in names}:
            raise ValueError(f"Imported dependencies do not match the source for {target}")
        width = len(names)
        if width > 16:
            raise ValueError("Exhaustive rule verification exceeds its local support guard")
        size = 1 << width
        bits = ((np.arange(size)[:, None] >> np.arange(width)) & 1).astype(np.uint8)
        rows = np.zeros((size, network.n), dtype=np.uint8)
        rows[:, [indices[name] for name in names]] = bits
        original, = source.evaluate({g: bits[:, i] for i, g in enumerate(genes)},
                                    {a: bits[:, i+len(genes)] for i, a in enumerate(boundary)}, [target])
        if not np.array_equal(np.broadcast_to(rule.evaluate(rows), (size,)), np.broadcast_to(original, (size,))):
            raise ValueError(f"Exhaustive imported truth disagrees with the source for {target}")
        count += size
        max_width = max(width, max_width)
    return dict(exhaustive_assignments=count, maximum_local_inputs=max_width, rules=len(model.table.expressions))


def annotation(path, targets):
    text = gzip.decompress(pinned(path, ANNOTATION_SHA)).decode("utf-8")
    genes = {r["locus_tag"]: r for r in csv.DictReader(text.splitlines(), delimiter="\t") if r["# feature"] == "gene"}
    matched = {tag: {key: genes[tag][key] for key in ("GeneID", "class", "symbol", "genomic_accession")}
               for tag in targets if tag in genes}
    if any(v["genomic_accession"] != "NC_000913.3" or not v["GeneID"] for v in matched.values()):
        raise ValueError("The feature table does not match the declared K-12 chromosome")
    stable_coding = sorted({v["GeneID"] for v in matched.values() if v["class"] == "protein_coding"})
    return dict(sha256=ANNOTATION_SHA, refseq_assembly="GCF_000005845.2", chromosome="NC_000913.3",
                verified_protein_coding_genes=len(stable_coding), exact_tag_matches=len(matched),
                exact_tag_class_counts=dict(Counter(v["class"] for v in matched.values())),
                unique_ncbi_gene_ids=len({v["GeneID"] for v in matched.values()}),
                uncounted_legacy_tags=sorted(set(targets)-matched.keys()),
                retired_gatr_fragments=sorted(RETIRED_GATR & set(targets)),
                direct_locus_to_refseq=matched)


def conditioned_dependency_audit(network, gene_annotation):
    """Build the exact effective dependency graph after fixing the declared inputs."""
    fixed = {i: network.clamped[name] for i, name in enumerate(network.names) if name in network.clamped}
    graph = nx.DiGraph()
    graph.add_nodes_from(set(range(network.n))-fixed.keys())
    for output in tuple(graph.nodes):
        rule = network.rules[output]
        mask = 0
        for term in rule.anf(fixed=fixed):
            mask |= term
        graph.add_edges_from((source, output) for i, source in enumerate(rule.sources) if mask & (1 << i))
    inputs_matters = {network.names[node] for node in graph if graph.in_degree(node)}
    matched = gene_annotation["direct_locus_to_refseq"]
    variable_ids = {matched[tag]["GeneID"] for tag in inputs_matters & matched.keys()
                    if matched[tag]["class"] == "protein_coding"}
    acyclic = nx.is_directed_acyclic_graph(graph)
    depth = nx.dag_longest_path_length(graph) if acyclic else None
    return dict(acyclic=acyclic, longest_dependency_path_edges=depth,
                fixed_point_convergence_bound=depth+1 if acyclic else None,
                dependency_edges=graph.number_of_edges(), nonconstant_gene_rules=len(inputs_matters),
                conditioned_constant_rules=graph.number_of_nodes()-len(inputs_matters),
                nonconstant_verified_protein_coding_genes=len(variable_ids),
                largest_scc=max(map(len, nx.strongly_connected_components(graph))))


def flux_snapshot(metabolic, missing_oxygen, required):
    """Solve a steady-state biomass optimum and bracket the relevant optimal fluxes."""
    reactions = metabolic["reactions"]
    reaction_ids = {entry["id"].casefold(): i for i, entry in enumerate(reactions)}
    species = {entry["id"]: i for i, entry in enumerate(metabolic["metabolites"])}
    active_exchanges = {f"EX_{name}_e" for name in INORGANIC} | {"EX_glc__D_e"}
    if not missing_oxygen:
        active_exchanges.add("EX_o2_e")
    if not all(name.casefold() in reaction_ids for name in active_exchanges):
        raise ValueError("A declared environmental exchange is missing from iJR904")
    left, right, weights = [], [], []
    bounds = []
    objective = np.zeros(len(reactions))
    for i, reaction in enumerate(reactions):
        name = reaction["id"]
        lower, upper = reaction["lower_bound"], reaction["upper_bound"]
        if name.startswith("EX_") and name not in active_exchanges:
            lower = max(0., lower)
        bounds.append((lower, upper))
        objective[i] = reaction.get("objective_coefficient", 0.)
        for metabolite, coefficient in reaction["metabolites"].items():
            left.append(species[metabolite])
            right.append(i)
            weights.append(coefficient)
    matrix = coo_matrix((weights, (left, right)), shape=(len(species), len(reactions))).tocsc()
    zero = np.zeros(len(species))

    def optimize(cost, constraints=None, rhs=None):
        result = linprog(cost, A_eq=matrix, b_eq=zero, A_ub=constraints, b_ub=rhs, bounds=bounds,
                         method="highs", options={"time_limit": 20})
        if not result.success:
            raise ValueError(f"The iJR904 linear program failed: {result.message}")
        return result.x

    flux = optimize(-objective)
    growth = float(objective @ flux)
    error = float(max(abs(matrix @ flux)))
    if growth <= EPS or error > 1e-6:
        raise ValueError("The declared environment lacks a verified positive-growth steady state")
    rows = {}
    for name in sorted(required):
        if name not in reaction_ids:
            raise ValueError(f"The source flux {name!r} has no iJR904 reaction")
        index = reaction_ids[name]
        unit = np.zeros(len(reactions))
        unit[index] = 1
        # Allow only numerical tolerance around the primary optimum.
        a, b = -objective[None, :], np.array([-growth+EPS])
        minimum, maximum = optimize(unit, a, b)[index], optimize(-unit, a, b)[index]
        rows[name] = dict(reaction=reactions[index]["id"], value=float(flux[index]),
                          optimal_interval=[float(minimum), float(maximum)])
    return dict(growth=growth, mass_balance_error=error, fluxes=rows, sign_tolerance=EPS,
                admitted_uptake_bounds={name: list(bounds[reaction_ids[name.casefold()]])
                                        for name in sorted(active_exchanges)})


def condition_bits(model, metabolic, anaerobic):
    tested = {atom: re.fullmatch(THRESHOLD, atom, flags=re.I) for atom in model.input_symbols}
    flux_terms = {atom: part for atom, part in tested.items()
                  if part and not part["entity"].endswith("(e)") and part["entity"] not in {"ph", "growth"}}
    snapshot = flux_snapshot(metabolic, anaerobic, {m["entity"] for m in flux_terms.values()})
    explicit_thresholds = {"k(e)>1": 1, "nh4(e)>2": 1, "phe-l(e)>10": 0, "pi(e)<0.000000004m": 0}
    present = set(INORGANIC) | {"glc-d"} | (set() if anaerobic else {"o2"})
    bits, categories = {}, {}
    for atom, test in tested.items():
        if atom in STIMULI:
            bit, kind = 0, "absent_stimulus"
        elif atom in explicit_thresholds:
            bit, kind = explicit_thresholds[atom], "declared_concentration_threshold"
        elif atom in {"ph<4", "ph<7"}:
            bit, kind = int(6.5 < float(test["value"])), "declared_pH"
        elif atom == "growth>0":
            bit, kind = int(snapshot["growth"] > EPS), "fixed_growth_status"
        elif atom in flux_terms:
            if float(test["value"]) != 0:
                raise ValueError(f"Unsupported nonzero internal flux threshold {atom}")
            value = snapshot["fluxes"][test["entity"]]["value"]
            bit, kind = int(value > EPS if test["sign"] == ">" else value < -EPS), "fixed_signed_flux"
        elif test["entity"].endswith("(e)") and atom.endswith(")>0"):
            bit, kind = int(test["entity"][:-3] in present), "buffered_presence"
        else:
            raise ValueError(f"Condition {atom!r} lacks independent semantics")
        bits[atom], categories[atom] = bit, kind
    return bits, dict(snapshot, presence=sorted(present), pH=6.5, categories=categories,
                      external_numeric_thresholds=explicit_thresholds)


def prepare(source, metabolism, refseq, output):
    output.mkdir(exist_ok=True, parents=True)
    started = perf_counter()
    model = RegulatoryModel.compile(read_workbook(source))
    metabolic = json.loads(gzip.decompress(pinned(metabolism, METABOLIC_SHA)))
    if metabolic["id"] != "iJR904":
        raise ValueError("Unexpected metabolic model identifier")
    mapped = annotation(refseq, model.table.expressions)
    bnet = output/"imc1010v1.bnet"
    profiles = {}
    for name, anaerobic in (("glucose-aerobic", False), ("glucose-anaerobic", True)):
        before = perf_counter()
        atoms, evidence = condition_bits(model, metabolic, anaerobic)
        fixed = model.export(bnet, atoms)
        config = dict(inputs=fixed)
        (output/f"{name}-config.json").write_text(json.dumps(config, indent=2)+"\n", encoding="utf-8")
        network = load_bnet(bnet, **config)
        profiles[name] = dict(evidence, conditions=atoms, fixed_inputs=len(fixed),
                              dynamics=conditioned_dependency_audit(network, mapped),
                              wall_seconds=perf_counter()-before)
    network = load_bnet(bnet)
    verified = exhaustive_check(model, network)
    result = dict(workbook_sha256=WORKBOOK_SHA256, metabolic_sha256=METABOLIC_SHA,
                  imported_bnet_sha256=network.metadata["source"]["sha256"], source_loci=len(model.table.genes),
                  macro_count=len(model.table.macros), regulator_symbols=len(model.regulators),
                  regulator_loci=len({tag for tags in model.regulators.values() for tag in tags}),
                  physical_boundary_atoms=len(network.metadata["external_inputs"]),
                  fixed_aliases=dict(model.regulators), boundary_names=dict(model.input_symbols),
                  source_literal_outputs=sorted(tag for tag in model.table.expressions if model.trees[tag] in ("on", "off")),
                  annotation=mapped, verification=verified,
                  environments=profiles, wall_seconds=perf_counter()-started)
    (output/"source-audit.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("source", "metabolism", "refseq", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    result = prepare(args.source, args.metabolism, args.refseq, args.output)
    print(json.dumps(result["verification"]), flush=True)


if __name__ == "__main__":
    main()
