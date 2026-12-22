"""Independent constructive certificate for the pinned 924-gene benchmark."""
import argparse
import ast
from graphlib import TopologicalSorter
from hashlib import sha256
import json
from pathlib import Path
import re

MODEL_HASH = "367856fad5b0b9a361b51791b544371469a2eeaa9ecf7c7ff2668ff1b0e7308a"
INPUT_HASH = "a9b7d922d433aa4420d8007d38516c83443a74327ed80670bcc4ee1793feb241"
MODEL_NAME = "ecoli-924-aerobic-glucose.bnet"
INPUT_NAME = "ecoli-924-aerobic-glucose.inputs.json"


def pinned_paths(folder):
    model, inputs = (Path(folder)/part for part in (MODEL_NAME, INPUT_NAME))
    if sha256(model.read_bytes()).hexdigest() != MODEL_HASH:
        raise ValueError("The flagship BNET SHA-256 differs from the pinned model")
    if sha256(inputs.read_bytes()).hexdigest() != INPUT_HASH:
        raise ValueError("The flagship boundary SHA-256 differs from the pinned inputs")
    return model, inputs


def independent_rules(folder):
    model, inputs = pinned_paths(folder)
    fixed = json.loads(inputs.read_text(encoding="utf-8"))["inputs"]
    names, rules = set(fixed), {}
    rows = [line for line in model.read_text(encoding="utf-8-sig").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]
    if tuple(s.strip().lower() for s in rows[0].split(",")) != ("targets","factors"):
        raise ValueError("Expected BNET targets/factors header")
    for line in rows[1:]:
        if not line.strip():
            continue
        gene, expression = map(str.strip, line.split(",",1))
        if not re.fullmatch(r"[A-Za-z_]\w*",gene) or gene in names:
            raise ValueError("Duplicate or unsupported target")
        logical = expression.replace("!"," not ").replace("&"," and ").replace("|"," or ")
        root = ast.parse(logical.strip(),mode="eval").body
        rules[gene] = root
        names.add(gene)
    deps = {target:{node.id for node in ast.walk(rule) if isinstance(node,ast.Name)}
            for target,rule in rules.items()}
    missing = set().union(*deps.values())-names
    if missing:
        raise ValueError(f"Unresolved rule references: {sorted(missing)}")
    if len(fixed)!=152 or len(rules)!=935 or any(type(bit) is not int or bit not in (0,1) for bit in fixed.values()):
        raise ValueError("Unexpected count or fixed bits")
    return rules, fixed, deps


def evaluate(rule, state):
    if isinstance(rule,ast.Constant) and type(rule.value) is int and rule.value in (0,1):
        return rule.value
    if isinstance(rule,ast.Name):
        return state[rule.id]
    if isinstance(rule,ast.UnaryOp) and isinstance(rule.op,ast.Not):
        return 1-evaluate(rule.operand,state)
    if isinstance(rule,ast.BoolOp):
        values = [evaluate(node,state) for node in rule.values]
        if isinstance(rule.op,ast.And):
            return int(all(values))
        if isinstance(rule.op,ast.Or):
            return int(any(values))
    raise ValueError(f"Unexpected Boolean operator: {type(rule).__name__}")


def generate(folder):
    rules, fixed, deps = independent_rules(folder)
    dynamic = {name:deps[name]-fixed.keys() for name in rules}
    order = tuple(TopologicalSorter({name: sorted(deps) for name, deps in dynamic.items()}).static_order())
    state = fixed.copy()
    for gene in order:
        state[gene] = evaluate(rules[gene],state)
    return dict(model_sha256=MODEL_HASH, input_sha256=INPUT_HASH,
                order=order, assignment={g:state[g] for g in order})


def verify(folder, certificate):
    rules, fixed, deps = independent_rules(folder)
    if certificate["model_sha256"] != MODEL_HASH or certificate["input_sha256"] != INPUT_HASH:
        raise AssertionError("Certificate input fingerprints differ")
    order, assignment = certificate["order"],certificate["assignment"]
    if len(order)!=len(rules) or set(order)!=rules.keys() or assignment.keys()!=rules.keys():
        raise AssertionError("Certificate must list each target exactly once")
    accepted = fixed.copy()
    layers = {}
    for name in order:
        if not deps[name] <= accepted.keys():
            raise AssertionError("Dependency not already certified")
        value = evaluate(rules[name],accepted)
        if type(assignment[name]) is not int or value != assignment[name]:
            raise AssertionError(f"Wrong fixed-point value at {name}")
        accepted[name] = value
        layers[name] = 1+max((layers.get(src,0) for src in deps[name]),default=0)
    return dict(unique_fixed_point=True, no_other_synchronous_cycles=True,
                all_initial_states_at_fixed_point_by_update=max(layers.values()),
                verified_equations=len(rules), active_dynamic=sum(assignment.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("certificate",type=Path)
    parser.add_argument("--create",action="store_true")
    args = parser.parse_args()
    if args.create:
        proof = generate(args.source)
        with args.certificate.open("x",encoding="utf-8") as out:
            json.dump(proof,out,indent=2)
            out.write("\n")
    proof = json.loads(args.certificate.read_text(encoding="utf-8"))
    print(json.dumps(verify(args.source,proof)))


if __name__ == "__main__":
    main()
