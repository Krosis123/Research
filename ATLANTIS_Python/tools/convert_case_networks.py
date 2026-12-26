"""Convert ATLANTIS/FPGA network CSV files to exact BNET rules and input JSON files.

Weighted networks: next(x) is 1 when basal + sum(weight * source) is positive, 0 when it is
negative, and keeps its previous value when the sum is exactly zero (ATLANTIS semantics).
Rule networks: && and || become & and |. Nodes marked "undefined" become external inputs.
"""
import argparse
import csv
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
import re


def sections(path):
    result = [[]]
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.reader(handle):
            if any(cell.strip() for cell in row):
                result[-1].append([cell.strip() for cell in row])
            else:
                result.append([])
    return [part for part in result if part]


def read(path):
    """Return (kind, names, basal, edges) or (kind, names, rules, inputs)."""
    parts = sections(path)
    label = parts[-1][0][0]
    if label == "Weight Based":
        names = [row[0] for row in parts[0]]
        basal = {row[0]: Fraction(row[1]) for row in parts[0]}
        edges = [(source, Fraction(weight), target) for source, weight, target in parts[1]]
        unknown = {x for s, _, t in edges for x in (s, t)}-set(names)
        if unknown or len(set(names)) != len(names):
            raise ValueError(f"Unknown or duplicate nodes: {sorted(unknown)}")
        return "weighted", names, basal, edges
    if label == "Rules Based":
        rules, inputs = {}, []
        for row in parts[0]:
            target, expression = ",".join(row).split("=", 1)
            if expression == "undefined":
                inputs.append(target)
            rules[target] = expression
        return "rules", list(rules), rules, inputs
    header = parts[0][0][1:]  # Labelled square matrix with a final basal row.
    basal = {name: Fraction(v) for name, v in zip(header, parts[0][len(header)+1][1:])}
    edges = [(row[0], Fraction(v), target) for row in parts[0][1:len(header)+1]
             for target, v in zip(header, row[1:]) if Fraction(v)]
    return "weighted", header, basal, edges


def minimal_sum(true, variables):
    """Quine-McCluskey prime implicants with an exact-as-needed greedy cover."""
    n = len(variables)
    if not true:
        return "0"
    if len(true) == 1 << n:
        return "1"
    level, primes = {(m, 0) for m in true}, set()  # (value, don't-care mask)
    while level:
        merged, following = set(), set()
        for value, mask in level:
            for bit in range(n):
                other = (value ^ (1 << bit), mask)
                if not mask >> bit & 1 and other in level:
                    merged.add((value, mask))
                    following.add((value & ~(1 << bit), mask | 1 << bit))
        primes |= level-merged
        level = following
    cover, left = [], set(true)
    options = {p: {m for m in true if m & ~p[1] == p[0]} for p in primes}
    for m in sorted(true):
        owners = [p for p in primes if m in options[p]]
        if len(owners) == 1 and owners[0] not in cover:
            cover.append(owners[0])
    for p in cover:
        left -= options[p]
    while left:
        best = min(primes, key=lambda p: (-len(options[p] & left), -bin(p[1]).count("1"), p))
        cover.append(best)
        left -= options[best]
    terms = []
    for value, mask in sorted(cover, key=lambda p: (-bin(p[1]).count("1"), p)):
        literals = [("" if value >> i & 1 else "!")+name for i, name in enumerate(variables) if not mask >> i & 1]
        terms.append(" & ".join(literals))
    return terms[0] if len(terms) == 1 else " | ".join(f"({t})" if "&" in t else t for t in terms)


def threshold_rule(target, basal, incoming):
    """Exact Boolean form of one weighted node, including the hold-on-zero case."""
    sources = list(incoming)
    low = basal+sum(w for w in incoming.values() if w < 0)
    high = basal+sum(w for w in incoming.values() if w > 0)
    if low > 0 or high < 0:
        return "1" if low > 0 else "0"
    variables = sources+([target] if target not in sources else [])
    true = set()
    for label, bits in enumerate(product((0, 1), repeat=len(variables))):
        state = dict(zip(variables, bits))
        total = basal+sum(w*state[s] for s, w in incoming.items())
        if total > 0 or (total == 0 and state[target]):
            true.add(sum(bit << i for i, bit in enumerate(bits)))
    used = [i for i in range(len(variables))
            if any((m ^ 1 << i) not in true for m in true)]
    reduced = {sum((m >> i & 1) << j for j, i in enumerate(used)) for m in true}
    return minimal_sum(reduced, [variables[i] for i in used])


def convert(path, basal_override=None):
    kind, names, first, second = read(path)
    if kind == "rules":
        lines = [(name, "" if name in second else
                  re.sub(r"\s+", " ", first[name].replace("&&", "&").replace("||", "|"))) for name in names]
        return lines, second
    incoming = {name: {} for name in names}
    for source, weight, target in second:
        incoming[target][source] = incoming[target].get(source, 0)+weight
    return [(name, threshold_rule(name, first[name] if basal_override is None else Fraction(basal_override),
                                  incoming[name])) for name in names], []


def write(path, output, *, basal_override=None):
    lines, inputs = convert(path, basal_override)
    text = "targets, factors\n"+"".join(f"{name}, {rule}\n" for name, rule in lines if rule)
    Path(output).write_text(text, encoding="utf-8")
    return inputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("bnet", type=Path)
    parser.add_argument("--basal", help="Replace every basal value")
    parser.add_argument("--inputs-json", type=Path, help="Write external inputs with the value 0")
    args = parser.parse_args()
    inputs = write(args.csv, args.bnet, basal_override=args.basal)
    print("External inputs:", ", ".join(inputs) or "none")
    if args.inputs_json and inputs:
        args.inputs_json.write_text(json.dumps({"inputs": dict.fromkeys(inputs, 0)}, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
