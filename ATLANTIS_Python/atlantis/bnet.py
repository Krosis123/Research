"""Bounded, order-preserving import of BNET regulatory rules."""
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
import re

import numpy as np

from .expressions import ExpressionRule
from .model import Network

TOKEN = re.compile(r"\x60[^\x60]+\x60|[!~&|^()]|[^\s!~&|^()\x60]+|[^\s]")
PRECEDENCE = {"!": 4, "~": 4, "&": 3, "^": 2, "|": 1}
OPERATIONS = {"&": np.bitwise_and, "|": np.bitwise_or, "^": np.bitwise_xor}


class BnetRule(ExpressionRule):
    def __init__(self, expression, names):
        if not isinstance(expression, str):
            raise ValueError("BNET rule must be text")
        self.expression = expression
        indices = {name: i for i, name in enumerate(names)}
        self.instructions = []
        interned = {}
        operands, operators = [], []
        sources = set()
        expect_operand = True

        def emit(instruction):
            if instruction not in interned:
                interned[instruction] = len(self.instructions)
                self.instructions.append(instruction)
            operands.append(interned[instruction])

        def reduce_operator():
            operator = operators.pop()
            right = operands.pop()
            if operator in ("!", "~"):
                emit(("!", right))
            else:
                left = operands.pop()
                emit((operator, left, right))

        for token in TOKEN.findall(expression):
            if expect_operand:
                if token in ("(", "!", "~"):
                    operators.append(token)
                    continue
                if token in ("0", "1"):
                    emit(("constant", int(token)))
                else:
                    name = token.strip(chr(96))
                    if name not in indices:
                        raise ValueError(f"Invalid operand {token!r}")
                    sources.add(indices[name])
                    emit(("input", indices[name]))
                expect_operand = False
            elif token == ")":
                while operators and operators[-1] != "(":
                    reduce_operator()
                if not operators:
                    raise ValueError("Unmatched closing parenthesis")
                operators.pop()
            elif token in OPERATIONS:
                while operators and PRECEDENCE.get(operators[-1], 0) >= PRECEDENCE[token]:
                    reduce_operator()
                operators.append(token)
                expect_operand = True
            else:
                raise ValueError(f"Unexpected operator {token!r}")
        if expect_operand:
            raise ValueError("Incomplete expression")
        while operators:
            if operators[-1] == "(":
                raise ValueError("Unmatched opening parenthesis")
            reduce_operator()
        self.result, = operands
        self.sources = sorted(sources)

    def without_input(self, source, names):
        """Apply ATLANTIS link deletion by replacing that input with zero."""
        expression = " ".join("0" if token.strip(chr(96)) == source else token
                              for token in TOKEN.findall(self.expression))
        return BnetRule(expression, names)

    def evaluate(self, states):
        values = []
        for instruction in self.instructions:
            op, first = instruction[:2]
            if op == "input":
                value = states[:, first]
            elif op == "constant":
                value = first
            elif op == "!":
                value = values[first] ^ 1
            else:
                value = OPERATIONS[op](values[first], values[instruction[2]])
            values.append(value)
        return values[self.result]

    def anf(self, max_terms=4096, max_products=100000, *, fixed=None):
        """Expand to a bounded ANF using the original source positions."""
        fixed = fixed or {}
        masks = {i: 1 << bit for bit, i in enumerate(self.sources)}
        values = []
        products = 0
        for instruction in self.instructions:
            op, first = instruction[:2]
            if op == "input":
                value = ({0} if fixed[first] else set()) if first in fixed else {masks[first]}
            elif op == "constant":
                value = {0} if first else set()
            elif op == "!":
                value = values[first] ^ {0}
            else:
                a, b = values[first], values[instruction[2]]
                value = a ^ b if op != "&" else set()
                if op != "^":
                    products += len(a) * len(b)
                    if products > max_products:
                        raise ValueError("Symbolic ANF product budget exceeded")
                    for left in a:
                        for right in b:
                            term = left | right
                            if term in value:
                                value.remove(term)
                            else:
                                value.add(term)
            if len(value) > max_terms:
                raise ValueError("Symbolic ANF term budget exceeded")
            values.append(value)
        return tuple(sorted(values[self.result]))


def regulatory_edges(network):
    """Regulator and target indices in BNET model order."""
    return [[source, target] for target, rule in enumerate(network.rules) if rule is not None
            for source in rule.sources]


def load_bnet(path, *, inputs=None, threshold_groups=(), encoding=None):
    """Load rules and record missing inputs. A fixed configuration is explicit."""
    path = Path(path)
    with path.open("rb") as handle:
        data = handle.read(4 * 1024**2 + 1)
    return parse_bnet(data, basename=path.name, inputs=inputs, threshold_groups=threshold_groups, encoding=encoding)


def parse_bnet(data, *, basename="network.bnet", inputs=None, threshold_groups=(), encoding=None):
    """Parse uploaded BNET bytes using the same importer as local files."""
    if len(data) > 4 * 1024**2:
        raise ValueError("BNET exceeds the 4 MiB import limit")
    fingerprint = sha256(data).hexdigest()
    encoding_provenance = None
    if encoding is not None:
        if threshold_groups or not isinstance(encoding, dict):
            raise ValueError("Use a single threshold declaration")
        if encoding.get("scheme") != "van-ham" or encoding.get("model_sha256") != fingerprint:
            raise ValueError("Encoding manifest scheme or BNET fingerprint does not match")
        if not encoding.get("source") or not encoding.get("threshold_groups"):
            raise ValueError("Encoding manifest requires a source and ordered threshold groups")
        threshold_groups = encoding["threshold_groups"]
        encoding_provenance = {key: value for key, value in encoding.items()
                               if key != "threshold_groups"}
    # Split only on the target separator. Boolean expressions contain no CSV fields.
    rules = {}
    first = True
    for number, raw in enumerate(StringIO(data.decode("utf-8-sig")), 1):
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        try:
            row = next(csv.reader([raw], strict=True)) if '"' in raw else raw.split(",", 1)
            target, expression = (cell.strip() for cell in row)
        except (ValueError, csv.Error) as error:
            raise ValueError(f"Invalid BNET row {number}") from error
        if first and (target.lower(), expression.lower()) == ("targets", "factors"):
            first = False
            continue
        first = False
        if not target or target in rules or target in ("0", "1") or chr(96) in target:
            raise ValueError(f"Missing, reserved or duplicate target at row {number}")
        rules[target] = expression
    if not rules:
        raise ValueError("BNET contains no variables")
    references = dict.fromkeys(token.strip(chr(96))
                               for rule in rules.values() for token in TOKEN.findall(rule)
                               if token not in PRECEDENCE and token not in ("(", ")", "0", "1", chr(96)))
    missing = [name for name, rule in rules.items() if not rule]
    missing += [name for name in references if name not in rules]
    names = [*rules, *(name for name in references if name not in rules)]
    if len(names) > 4096:
        raise ValueError("BNET exceeds the 4,096-variable import limit")
    fixed = dict(inputs or {})
    if fixed.keys() - set(missing):
        raise ValueError("External settings refer to a variable that has an update rule or is absent")
    groups = [list(group) for group in threshold_groups]
    members = [name for group in groups for name in group]
    if any(len(group) < 2 for group in groups) or len(set(members)) != len(members) or set(members)-set(names):
        raise ValueError("Threshold groups must be disjoint ordered lists of known variables")
    for group in groups:
        values = [fixed[name] for name in group if name in fixed]
        if any(a < b for a, b in zip(values, values[1:])):
            raise ValueError("External inputs conflict with the threshold encoding")
    compiled = []
    for name in names:
        try:
            compiled.append(BnetRule(rules[name], names) if rules.get(name) else None)
        except ValueError as error:
            raise ValueError(f"Invalid rule for {name}: {error}") from error
    return Network(names, rules=compiled, name=basename, clamped=fixed,
                   metadata={"external_inputs": missing, "unspecified_rules": missing,
                             "threshold_groups": groups, "encoding_provenance": encoding_provenance,
                             "source": {"format": "bnet", "basename": basename, "sha256": fingerprint}})
