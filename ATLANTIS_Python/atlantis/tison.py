"""Safe TISON interchange for the existing ATLANTIS Boolean Network model."""
import csv
from dataclasses import dataclass, replace
from hashlib import sha256
from io import StringIO
import math
from pathlib import Path
import re

import numpy as np

from .bnet import parse_bnet

MAX_BYTES = 4 * 1024**2
NODE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
TOKEN = re.compile(r"\s|&&|\|\||[!()]|[01]|[A-Za-z_$][A-Za-z0-9_$]*")
LITERALS = re.compile(r"(?<![\w$])(true|false)(?![\w$])")


def decode(data):
    if len(data) > MAX_BYTES:
        raise ValueError("Input exceeds 4 MiB")
    return data.decode("utf-8-sig")


def read_input(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Input exceeds 4 MiB")
    return data


def csv_rows(data):
    try:
        return [[cell.strip() for cell in row] for row in
                csv.reader(StringIO(decode(data)), strict=True) if any(cell.strip() for cell in row)]
    except csv.Error as error:
        raise ValueError("Invalid CSV input") from error


def tison_rules(data):
    rules = {}
    section = "rules"
    for line in decode(data).splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "//")):
            continue
        if line.lower() == "rules based":
            section = "finished"
            continue
        if all(cell == "" for cell in line.split(",")):
            if rules and section == "rules":
                section = "layout"
            continue
        if section == "layout":
            fields = next(csv.reader([line]))
            if (len(fields) != 4 or fields[0] not in rules
                    or not all(math.isfinite(float(value)) for value in fields[1:3])):
                raise ValueError("Invalid TISON drawing metadata")
            continue
        if section != "rules":
            raise ValueError("Unexpected data after TISON network footer")
        if "=" in line and "," not in line and not line.startswith('"'):
            target, _, expr = line.partition("=")
        else:
            try:
                cells = next(csv.reader([line], strict=True))
            except csv.Error as error:
                raise ValueError("Invalid TISON rule row") from error
            if len(cells) == 1:
                target, _, expr = cells[0].partition("=")
            elif len(cells) == 2:
                target, expr = cells
                if not rules and (target.strip().lower(), expr.strip().lower()) == ("target", "rule"):
                    continue
            else:
                raise ValueError("TISON rules require target = expression")
        target, expr = target.strip(), expr.strip().removesuffix(";").strip()
        if not NODE.fullmatch(target) or target in ("true", "false", "undefined") or target in rules:
            raise ValueError(f"Invalid or duplicate TISON target {target!r}")
        if not expr:
            raise ValueError(f"Missing rule for {target!r}; declare external inputs as undefined")
        if expr == "undefined":
            rules[target] = ""
            continue
        tokens = TOKEN.findall(expr)
        if "".join(tokens) != expr:
            raise ValueError(f"Unsupported TISON rule syntax for {target!r}")
        expr = LITERALS.sub(lambda match: "1" if match[1] == "true" else "0", expr)
        # Token boundaries are preserved; the BNET parser checks operand and operator order.
        rules[target] = expr.replace("&&", "&").replace("||", "|")
    if not rules:
        raise ValueError("TISON network has no rules")
    return rules


def network_format(name):
    label = name.lower()
    if label.endswith((".bnet", ".bnet.txt")):
        return "bnet"
    if label.endswith((".csv", ".txt")):
        return "tison"
    raise ValueError("Use a BNET or a TISON rules CSV/TXT file")


def load_network(data, *, format="bnet", name="network.bnet", inputs=None,
                 threshold_groups=(), encoding=None):
    if format == "bnet":
        return parse_bnet(data, basename=name, inputs=inputs, threshold_groups=threshold_groups, encoding=encoding)
    if format != "tison":
        raise ValueError("Unsupported regulatory input format")
    if encoding is not None:
        raise ValueError("Fingerprint-bound encoding manifests apply to original BNET files only")
    rules = tison_rules(data)
    text = "".join(f"{target},{expr}\n" for target, expr in rules.items())
    net = parse_bnet(text.encode(), basename=name, inputs=inputs, threshold_groups=threshold_groups)
    if extras := set(net.names) - rules.keys():
        raise ValueError("Undeclared TISON regulators: " + ", ".join(sorted(extras)))
    net.metadata["source"] = {"format": "tison", "basename": name, "sha256": sha256(data).hexdigest()}
    return net


def named_columns(headers, network):
    names = [network.names[network.index(name)] for name in headers]
    if len(set(names)) != len(names):
        raise ValueError("TISON CSV contains duplicate node columns")
    return names


def binary_table(data, network):
    rows = csv_rows(data)
    if len(rows) < 2:
        raise ValueError("TISON CSV requires a node header and at least one row")
    names = named_columns(rows[0], network)
    if any(len(row) != len(names) or set(row) - {"0", "1"} for row in rows[1:]):
        raise ValueError("TISON state and fixed-node CSV values must be binary 0 or 1")
    return names, rows[1:]


def with_fixed_nodes(network, data):
    names, rows = binary_table(data, network)
    if len(rows) != 1:
        raise ValueError("Provide one binary fixed-node condition per run")
    fixed = dict(zip(names, map(int, rows[0]), strict=True))
    if any(name in network.clamped and network.clamped[name] != bit for name, bit in fixed.items()):
        raise ValueError("Fixed-node CSV conflicts with explicit model inputs")
    combined = {**network.clamped, **fixed}
    for group in network.metadata.get("threshold_groups", ()):
        bits = [combined[name] for name in group if name in combined]
        if any(left < right for left, right in zip(bits, bits[1:])):
            raise ValueError("Fixed-node CSV conflicts with threshold encoding")
    return replace(network, clamped=combined)


def initial_states(network, data):
    names, rows = binary_table(data, network)
    missing = set(network.names) - set(names) - network.clamped.keys()
    if missing:
        raise ValueError("Custom states are missing free nodes: " + ", ".join(sorted(missing)))
    supplied = np.array(rows, dtype=np.uint8)
    states = np.empty((len(rows), network.n), dtype=np.uint8)
    columns = {name: index for index, name in enumerate(names)}
    for index, name in enumerate(network.names):
        if name in columns:
            states[:, index] = supplied[:, columns[name]]
            if name in network.clamped and np.any(states[:, index] != network.clamped[name]):
                raise ValueError(f"Custom states conflict with fixed node {name}")
        else:
            states[:, index] = network.clamped[name]
    return states


@dataclass(frozen=True)
class TisonFates:
    nodes: tuple
    conditions: tuple

    def classify(self, cycle):
        states = np.asarray(cycle, dtype=np.int64)
        length = len(states)
        percent = (200 * states[:, self.nodes].sum(axis=0) + length) // (2 * length)
        categories = np.where(percent <= 19, 0, np.where(percent >= 81, 1, 2))
        return list(dict.fromkeys(label for label, values in self.conditions
                                 if all(choices is None or activity in choices
                                        for activity, choices in zip(categories, values))))

    def annotate(self, attractors, allocation):
        propensities = {label: 0.0 for label, _ in self.conditions}
        for attractor in attractors:
            matches = self.classify(attractor["states"])
            attractor["cell_fates"] = matches
            if matches:
                mass = attractor["sampled_frequency"]
                if allocation == "non_mutual":
                    mass /= len(matches)
                for label in matches:
                    propensities[label] += mass
        return {"allocation": allocation, "propensities": propensities,
                "denominator": "all initial-state proposals"}


def cell_fates(network, data):
    rows = csv_rows(data)
    if len(rows) < 2 or len(rows[0]) < 2 or rows[0][0]:
        raise ValueError("TISON fate CSV begins with a blank cell and named node columns")
    names = named_columns(rows[0][1:], network)
    conditions = []
    for row in rows[1:]:
        if len(row) != len(names) + 1 or not row[0]:
            raise ValueError("TISON fate rows require a label and must match the header")
        states = [frozenset(value.strip() for value in cell.split(";")) if cell else None for cell in row[1:]]
        if any(value is not None and value - {"0", "1", "2"} for value in states):
            raise ValueError("TISON fate CSV uses 0, 1, 2, semicolon alternatives, or blank wildcards")
        conditions.append((row[0], tuple(None if value is None else frozenset(map(int, value)) for value in states)))
    return TisonFates(tuple(network.index(name) for name in names), tuple(conditions))
