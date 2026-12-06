"""Reproduce the published aerobic-glucose regulatory evaluation on cuStateVec."""
import argparse
import ast
from collections import Counter
import csv
from importlib.metadata import version
import io
import json
import operator
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter
from xml.etree import ElementTree as ET

import numpy as np

from atlantis.bnet import BnetRule, load_bnet
from atlantis.quantum.bnet_engine import BnetSettings, _device, _encoding, _plan, _prepare_hybrid
from tools.prepare_imc1010 import annotation, pinned
from tools.resume_direct_gpu import atomic_save


SOURCE_COMMIT = "01d975f5a6c1dfd86b3768e8b29728d2d426c1e0"
FINGERPRINTS = {
    "iMC1010.csv": "f9fe0247d7a67eb83682879ec1cb3c7b16fafc4a05a48b08ea93157149a9f1da",
    "delta_gene_rules_normalized_v2.csv": "e68152802fc244023a904a3595bd11ec53ab18960555b0865a781a5c5535af7a",
    "multi_carbon_gene_activity.csv": "a97200ab4d3b3bda3845b7177f39970dea827421e6cb345e1b5ace99b255ce27",
    "01_rfba_multi_carbon.py": "8606891e0e4cdbc6e490dc6a50ef80c3a269fb5c55713cf56155454d5281dadf",
    "iML1515.xml": "9c772d44ca43350e40dc7ee86c7aa148796856be1eea45e5406c6df8f7dcde28",
}
LOCUS = re.compile(r"\bb\d{4,5}\b")
COMPARISON = re.compile(r"([\w-]+)\s*([<>])\s*(-?[\d.]+)")
TOKEN = re.compile(COMPARISON.pattern + r"|[\w-]+|[()]")
OPERATORS = {"AND": "&", "OR": "|", "NOT": "!", "(": "(", ")": ")",
             "TRUE": "1", "FALSE": "0", "ON": "1", "OFF": "0"}


def source_bytes(directory, name):
    return pinned(directory / name, FINGERPRINTS[name])


def csv_rows(directory, name):
    return csv.DictReader(io.StringIO(source_bytes(directory, name).decode("utf-8-sig")))


def load_rules(directory):
    original = {r["Alias_3"]: r["Rule"] for r in csv_rows(directory, "iMC1010.csv")}
    extension = {r["bnumber"]: r["normalized_rule_v2"]
                 for r in csv_rows(directory, "delta_gene_rules_normalized_v2.csv")
                 if r["has_rule"] == "True"}
    rules = {g: expr for g, expr in (original | extension).items() if expr not in OPERATORS}
    if (len(original), len(extension), len(rules)) != (1010, 352, 935):
        raise ValueError("Published rule counts changed")
    if any(not LOCUS.fullmatch(g) or not v for g, v in rules.items()):
        raise ValueError("Unexpected empty rule or target")
    return rules, extension, set(original) & extension.keys()


def author_reference(directory):
    """Load only the three reviewed, fingerprinted reference functions and their constants."""
    tree = ast.parse(source_bytes(directory, "01_rfba_multi_carbon.py"))
    names = {"BASE_SIGNALS", "ALWAYS_OPEN"}
    namespace = {"re": re}
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and isinstance(statement.targets[0], ast.Name):
            key = statement.targets[0].id
            if key in names:
                namespace[key] = ast.literal_eval(statement.value)
    functions = {"make_signals", "eval_rule", "precompute_tf_activity"}
    selected = [s for s in tree.body if isinstance(s, ast.FunctionDef) and s.name in functions]
    if {s.name for s in selected} != functions or not names.issubset(namespace):
        raise ValueError("Published verifier functions or constants are missing")
    exec(compile(ast.Module(body=selected, type_ignores=[]), "published_reference", "exec"), namespace)
    return namespace


def prepare_boundary(directory, path):
    """Perform only the unperturbed aerobic-glucose FBA step specified by the study."""
    from scipy.optimize import linprog
    from scipy.sparse import coo_matrix

    started = perf_counter()
    reference = author_reference(directory)
    model = ET.fromstring(source_bytes(directory, "iML1515.xml")).find("{*}model")
    fbc = "{http://www.sbml.org/sbml/level3/version1/fbc/version2}"
    parameters = {p.attrib["id"]: float(p.attrib["value"]) for p in model.findall("{*}listOfParameters/{*}parameter")}
    species = {s.attrib["id"]: i for i, s in enumerate(model.findall("{*}listOfSpecies/{*}species"))}
    reactions = model.findall("{*}listOfReactions/{*}reaction")
    ids = {r.attrib["id"].removeprefix("R_"): i for i, r in enumerate(reactions)}
    entries, rows, cols, bounds = [], [], [], []
    for reaction in reactions:
        name = reaction.attrib["id"].removeprefix("R_")
        lower = parameters[reaction.attrib[fbc+"lowerFluxBound"]]
        upper = parameters[reaction.attrib[fbc+"upperFluxBound"]]
        if name.startswith("EX_") and name not in reference["ALWAYS_OPEN"]:
            lower = max(0., lower)
        lower = {"EX_o2_e": -15., "EX_glc__D_e": -10.}.get(name, lower)
        bounds.append((lower, upper))
        for side, sign in (("listOfReactants", -1), ("listOfProducts", 1)):
            for ref in reaction.findall(f"{{*}}{side}/{{*}}speciesReference"):
                entries.append(sign * float(ref.attrib["stoichiometry"]))
                rows.append(species[ref.attrib["species"]])
                cols.append(ids[name])
    objectives = model.find(fbc+"listOfObjectives")
    active, = [obj for obj in objectives if obj.attrib[fbc+"id"] == objectives.attrib[fbc+"activeObjective"]]
    if active.attrib[fbc+"type"] != "maximize":
        raise ValueError("Unexpected biomass objective")
    objective = np.zeros(len(reactions))
    for entry in active.findall(f".//{fbc}fluxObjective"):
        objective[ids[entry.attrib[fbc+"reaction"].removeprefix("R_")]] = float(entry.attrib[fbc+"coefficient"])
    matrix = coo_matrix((entries, (rows, cols)), shape=(len(species), len(reactions))).tocsc()
    result = linprog(-objective, A_eq=matrix, b_eq=np.zeros(len(species)), bounds=bounds,
                     method="highs", options={"time_limit": 25})
    if not result.success or result.fun >= 0:
        raise ValueError("Wild-type aerobic glucose FBA failed")
    residual = float(np.max(np.abs(matrix @ result.x)))
    if residual > 1e-6:
        raise ValueError("The aerobic glucose solution violates steady state")
    rules, _, _ = load_rules(directory)
    flux_names = {name for expression in rules.values() for name, _, _ in COMPARISON.findall(expression)
                  if re.fullmatch(r"[A-Z][A-Z0-9_]+", name)}
    fluxes = {name: float(result.x[ids[name]]) for name in sorted(flux_names) if name in ids}
    fluxes["GLCpts"] = abs(float(result.x[ids["EX_glc__D_e"]]))
    signals = reference["make_signals"]("EX_glc__D_e")
    signals.update({f"_flux_{name}": value for name, value in fluxes.items()})
    atomic_save(path, dict(source_commit=SOURCE_COMMIT, solver="HiGHS", scipy=version("scipy"),
                           mass_balance_residual=residual, wild_type_growth=float(-result.fun),
                           condition="aerobic glucose", signals=signals, preparation_seconds=perf_counter()-started,
                           missing_flux_signals=sorted(flux_names-fluxes.keys())))


def lower_rule(expression, signals, atoms):
    """Keep every source condition as a fixed circuit input and preserve gene controls."""
    expression = expression.replace("(Stress)-(Stress)", "FALSE")
    result = []
    for match in TOKEN.finditer(expression):
        token = match[0]
        if match[1]:
            name, op, level = match.groups()
            if (name.endswith("_e") and op == ">") or name in {"pH", "BiomassEcoli"}:
                measured = signals.get(name, 0)
            elif re.fullmatch(r"[A-Z][A-Z0-9_]+", name):
                measured = signals.get(f"_flux_{name}", 0)
            else:
                # The published evaluator substitutes True for a remaining bare name.
                measured = True
            value = (operator.gt if op == ">" else operator.lt)(measured, float(level))
            token = f"{name} {op} {level}"
        elif token in OPERATORS:
            result.append(OPERATORS[token])
            continue
        elif LOCUS.fullmatch(token):
            result.append(token)
            continue
        else:
            normalized = token
            for name, value in signals.items():
                if type(value) is bool:
                    normalized = re.sub(r"\b" + re.escape(name) + r"\b", str(value), normalized)
            value = normalized != "False"
        if token not in atoms:
            atoms[token] = (f"bound_{len(atoms)}", int(value))
        result.append(atoms[token][0])
    if re.sub(r"\s+", "", TOKEN.sub("", expression)):
        raise ValueError(f"Unsupported source syntax in {expression}")
    return " ".join(result)


def dependencies(rules):
    remaining = {target: set(LOCUS.findall(expression)) for target, expression in rules.items()}
    seen = set()
    while remaining:
        layer = [target for target, inputs in remaining.items() if inputs <= seen]
        if not layer:
            raise ValueError("A feedback cycle or missing gene input blocks source evaluation")
        yield layer
        seen.update(layer)
        remaining = {target: inputs for target, inputs in remaining.items() if target not in seen}


def execute_layer(layer, rules, inputs, path, settings, device, wait):
    path.write_text("targets, factors\n" + "".join(f"{g}, {rules[g]}\n" for g in layer), encoding="utf-8")
    names = {token for g in layer for token in rules[g].split()}
    used = {k: v for k, v in inputs.items() if k in names}
    network = load_bnet(path, inputs=used)
    memory = min(settings.memory_mib, device["free_mib"])
    plan, local, _ = _plan(network, settings, device, memory)
    if plan["rejection_reasons"] or plan["classical_rules"]:
        raise RuntimeError(str(plan))
    validate, _ = _encoding(network)
    stats = dict(circuits=0, budget=settings.circuit_budget, gpu_seconds=0., max_output_probability_error=0.)
    transition = _prepare_hybrid(network, local, "direct", memory, validate, wait, stats,
                                 settings.direct_batch_size, pack_width=12)
    row = np.array([[used.get(name, 0) for name in network.names]], dtype=np.uint8)
    result = transition(row)
    if set(stats["gpu_rules"]) != set(layer) or not stats["circuits"]:
        raise RuntimeError("GPU accounting does not include every target")
    order = {name: k for k, name in enumerate(network.names)}
    return {g: int(result[0, order[g]]) for g in layer}, stats


def run(directory, annotation_path, boundary_path, output):
    started = perf_counter()
    rules, extension, overlap = load_rules(directory)
    ids = annotation(annotation_path, rules)
    boundary = json.loads(boundary_path.read_text(encoding="utf-8"))
    if boundary["source_commit"] != SOURCE_COMMIT or boundary["condition"] != "aerobic glucose":
        raise ValueError("Boundary manifest provenance differs from the rule source")
    signals = boundary["signals"]
    atoms = {}
    lowered = {g: lower_rule(expr, signals, atoms) for g, expr in rules.items()}
    input_bits = dict(atoms.values())
    variable = {}
    for target, expression in lowered.items():
        names = sorted((set(expression.split())-set(OPERATORS.values())))
        rule = BnetRule(expression, names)
        variable[target] = [any(rule.anf(max_terms=32768, max_products=200000, fixed=fixed))
                            for fixed in ({}, {i: input_bits[k] for i, k in enumerate(names) if k in input_bits})]

    settings = BnetSettings(mode="direct", starts=1, horizon=1, timeout=240, compiler="adaptive",
                            direct_batch_size=128, direct_alternative_width=25, retain_fixed_controls=True)
    device = _device()
    if not device:
        raise RuntimeError("The NVIDIA GPU is unavailable")

    def wait():
        remaining = settings.timeout - (perf_counter()-started)
        if remaining <= 0:
            raise TimeoutError("The strict GPU experiment exceeded its deadline")
        return remaining

    def monitor():
        while not stop.wait(.15):
            if sample := _device():
                samples.append(sample)

    stop = Event()
    samples = [device]
    observer = Thread(target=monitor, daemon=True)
    observer.start()
    activity, stages = {}, []
    try:
        with TemporaryDirectory() as work:
            for layer in dependencies(rules):
                bits, stage = execute_layer(layer, lowered, input_bits | activity, Path(work) / "layer.bnet",
                                            settings, device, wait)
                activity.update(bits)
                stages.append(stage)
    finally:
        stop.set()
        observer.join(timeout=3)
    gpu_finished = perf_counter()
    reference = author_reference(directory)["precompute_tf_activity"](signals, rules)
    mismatches = sorted(g for g, bit in activity.items() if bit != reference[g])
    published = {r["bnumber"]: int(float(r["Glucose"]))
                 for r in csv_rows(directory, "multi_carbon_gene_activity.csv")}
    shared = activity.keys() & published.keys()
    published_mismatches = sorted(g for g in shared if activity[g] != published[g])
    mapping = ids["direct_locus_to_refseq"]
    coding = {g for g, row in mapping.items() if row["class"] == "protein_coding"}
    if len(coding) != ids["verified_protein_coding_genes"]:
        raise ValueError("Two rule targets map to the same protein-coding Gene ID")
    counts = dict(rules=len(activity), coding=len(coding), inherited_coding=len(coding-extension.keys()),
                  extended_coding=len(coding & extension.keys()), published_intersection=len(shared),
                  published_coding=len(shared & coding),
                  nonconstant_with_independent_inputs=sum(variable[g][0] for g in coding),
                  nonconstant_with_glucose_signals=sum(variable[g][1] for g in coding))
    result = dict(source_commit=SOURCE_COMMIT, source_fingerprints=FINGERPRINTS, annotation=ids,
                  boundary=boundary, input_bits={k: bit for k, (_, bit) in atoms.items()},
                  rule_sources={g: "extension" if g in extension else "iMC1010v2" for g in rules},
                  overlap=sorted(overlap), activity=activity, counts=counts, stages=stages,
                  start_device=device, device_samples=samples, memory_budget_mib=settings.memory_mib,
                  peak_device_mib=max(s["used_mib"] for s in samples),
                  peak_utilization=max(s["utilization"] for s in samples),
                  software={name: version(name) for name in ("qiskit", "qiskit-aer-gpu", "numpy")},
                  evaluation_wall_seconds=gpu_finished-started, wall_seconds=perf_counter()-started,
                  gpu_job_seconds=sum(s["gpu_seconds"] for s in stages),
                  compilation_seconds=sum(s["compilation_seconds"] for s in stages),
                  independent_mismatches=mismatches, published_mismatches=published_mismatches,
                  classical_regulatory_rule_fallback=0, transition_tables_used=False,
                  submitted_circuits=sum(s["circuits"] for s in stages),
                  submitted_gate_types=dict(sum((Counter(s["submitted_gate_types"]) for s in stages), Counter())),
                  max_submitted_wires=max(s["max_submitted_wires"] for s in stages),
                  max_submitted_depth=max(s["submitted_max_depth"] for s in stages))
    atomic_save(output, result)
    if mismatches or published_mismatches:
        raise RuntimeError(f"Regulatory verification failed: {mismatches=}, {published_mismatches=}")
    print(json.dumps(result["counts"]), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("boundary", type=Path)
    parser.add_argument("--annotation", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.annotation is None and args.output is None:
        prepare_boundary(args.source, args.boundary)
    elif args.annotation is not None and args.output is not None:
        run(args.source, args.annotation, args.boundary, args.output)
    else:
        parser.error("Supply both --annotation and --output for GPU execution")


if __name__ == "__main__":
    main()
