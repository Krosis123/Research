"""Independent classical BNET reference. It shares no parser, evaluator or tracer with ATLANTIS."""
import re

import numpy as np

NAME = re.compile(r"`[^`]+`|[^\s!~&|^()`]+")


def _pieces(expression):
    """Split at top-level disjunctions so Python never compiles one huge expression."""
    depth, start = 0, 0
    for i, char in enumerate(expression):
        depth += (char == "(")-(char == ")")
        if char == "|" and depth == 0:
            yield expression[start:i]
            start = i+1
    yield expression[start:]


class Reference:
    def __init__(self, path, inputs, names):
        self.names = list(names)
        self.index = {name: i for i, name in enumerate(self.names)}
        self.fixed = {self.index[name]: bool(bit) for name, bit in inputs.items()}
        self.rules = {}
        with open(path, encoding="utf-8-sig") as handle:
            for line in handle:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                target, expression = (part.strip() for part in line.split(",", 1))
                if (target.lower(), expression.lower()) == ("targets", "factors") or not expression:
                    continue
                self.rules[self.index[target.strip("`")]] = [
                    compile(self._translate(piece), target, "eval") for piece in _pieces(expression)]

    def _translate(self, text):
        def operand(match):
            token = match[0]
            return {"0": "F", "1": "T"}.get(token) or f"s[{self.index[token.strip('`')]}]"
        # In Python ~, &, ^ and | have the same relative precedence as in BNET.
        return NAME.sub(operand, text).replace("!", "~").strip()

    def evaluate(self, target, rows):
        columns = np.asarray(rows, dtype=bool).T
        scope = {"s": columns, "T": np.ones(len(rows), bool), "F": np.zeros(len(rows), bool)}
        result = np.zeros(len(rows), dtype=bool)
        for code in self.rules[target]:
            result |= eval(code, {"__builtins__": {}}, scope)
        return result.astype(np.uint8)

    def step(self, rows):
        result = np.empty_like(rows)
        for target in range(len(self.names)):
            result[:, target] = (self.fixed[target] if target in self.fixed
                                 else self.evaluate(target, rows))
        return result

    def trace(self, start, horizon):
        """Return (transient length, set of cycle states), or None when unresolved."""
        path, seen, state = [], {}, np.asarray(start, dtype=np.uint8)[None]
        for tick in range(horizon+1):
            key = tuple(state[0].tolist())
            if key in seen:
                return seen[key], path[seen[key]:]
            seen[key] = tick
            path.append(key)
            state = self.step(state)
        return None

    def assignments(self, inputs):
        """Every setting of ``inputs`` with external inputs held and other nodes zero."""
        labels = np.arange(1 << len(inputs))
        rows = np.zeros((len(labels), len(self.names)), dtype=np.uint8)
        for i, bit in self.fixed.items():
            rows[:, i] = bit
        for j, source in enumerate(inputs):
            rows[:, source] = (labels >> j) & 1
        return rows
