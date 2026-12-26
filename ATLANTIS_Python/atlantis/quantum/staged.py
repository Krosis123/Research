"""Exact ESOP synthesis with bounded live symbolic state and multi-stage lowering.

Every step here is classical circuit synthesis. No network state is evaluated.

1. ``normalize`` folds fixed inputs and rebalances associative chains, so that a
   sum of thousands of products is combined pairwise instead of left to right.
2. ``Diagram`` builds a reduced ordered decision diagram whose budget applies to
   the *live* nodes. Unreachable intermediate nodes are collected.
3. ``esop`` chooses Shannon, positive Davio or negative Davio expansion at every
   diagram node and emits the smallest exclusive sum of products for that order.
4. ``stages`` splits a rule that does not fit one circuit into a sequence of
   reversible circuits. Each stage writes one intermediate bit, which is measured
   (it is a deterministic basis state) and supplied to later stages.
"""
from dataclasses import dataclass

from .reversible_bnet import Lowering

MAX_LIVE_NODES = 20000
MAX_OPERATIONS = 600000
MAX_FUNCTIONS = 60000
MAX_CUBES = 4096
MAX_SUPPORT = 128


@dataclass(frozen=True)
class Expression:
    """A topologically ordered instruction DAG in the BnetRule convention."""
    instructions: tuple
    result: int
    sources: tuple


@dataclass(frozen=True)
class Stage:
    output: int  # A network index for the last stage, otherwise a virtual wire.
    level: int
    lowering: Lowering


def _reachable(instructions, root):
    seen, pending = set(), [root]
    while pending:
        node = pending.pop()
        if node not in seen:
            seen.add(node)
            op, *args = instructions[node]
            if op not in ("input", "constant"):
                pending.extend(args)
    return seen


def normalize(rule, fixed):
    """Substitute fixed inputs and rebalance chains without changing the function."""
    used = _reachable(rule.instructions, rule.result)
    parents = {}
    for i in used:
        op, *args = rule.instructions[i]
        if op not in ("input", "constant"):
            for child in args:
                parents.setdefault(child, []).append(op)
    nodes, unique = [], {}

    def intern(node):
        if node not in unique:
            unique[node] = len(nodes)
            nodes.append(node)
        return unique[node]

    def invert(a):
        op, arg = nodes[a][:2]
        return intern(("constant", 1 ^ arg)) if op == "constant" else arg if op == "!" else intern(("!", a))

    def join(op, a, b):
        x, y = nodes[a], nodes[b]
        if y[0] == "constant":
            a, b, x, y = b, a, y, x
        if x[0] == "constant":
            if op == "^":
                return invert(b) if x[1] else b
            return (b if x[1] else a) if op == "&" else (a if x[1] else b)
        if a == b:
            return intern(("constant", 0)) if op == "^" else a
        if x == ("!", b) or y == ("!", a):
            return intern(("constant", 0 if op == "&" else 1))
        return intern((op, a, b) if a < b else (op, b, a))

    # A node absorbed by its only parent, which has the same operator, stays a list.
    values, chains = {}, {}
    for i in sorted(used):
        op, *args = rule.instructions[i]
        if op == "input":
            values[i] = intern(("constant", fixed[args[0]])) if args[0] in fixed else intern((op, args[0]))
        elif op == "constant":
            values[i] = intern((op, args[0]))
        elif op == "!":
            values[i] = invert(values[args[0]])
        else:
            operands = []
            for child in args:
                # Popping keeps a long chain linear overall.
                operands = (_extend(operands, chains.pop(child)) if child in chains
                            else _extend(operands, [values[child]]))
            if i != rule.result and parents[i] == [op]:
                chains[i] = operands
                continue
            while len(operands) > 1:
                pairs = [join(op, a, b) for a, b in zip(operands[::2], operands[1::2])]
                operands = pairs + operands[len(operands) & ~1:]
            values[i] = operands[0]
    root = values[rule.result]
    kept = sorted(_reachable(nodes, root))
    position = {node: i for i, node in enumerate(kept)}
    instructions = tuple(nodes[i] if nodes[i][0] in ("input", "constant")
                         else (nodes[i][0], *(position[a] for a in nodes[i][1:])) for i in kept)
    return Expression(instructions, position[root],
                      tuple(sorted(args for op, args, *_ in instructions if op == "input")))


def _extend(left, right):
    if not left:
        return right
    left.extend(right)
    return left


class Diagram:
    def __init__(self, order):
        self.order = tuple(order)
        self.rank = {source: i for i, source in enumerate(self.order)}
        self.nodes = {}
        self.unique = {}
        self.cache = {}
        self.next = 2
        self.operations = 0
        self.peak = 0
        self.limit = MAX_LIVE_NODES

    def make(self, rank, low, high):
        if low == high:
            return low
        key = (rank, low, high)
        node = self.unique.get(key)
        if node is None:
            node = self.unique[key] = self.next
            self.nodes[node] = key
            self.next += 1
        return node

    def apply(self, op, a, b):
        if a == b:
            return 0 if op == "^" else a
        if a > b:
            a, b = b, a
        if a == 0:
            return 0 if op == "&" else b
        if a == 1 and op != "^":
            return b if op == "&" else 1
        key = (op, a, b)
        found = self.cache.get(key)
        if found is None:
            self.operations += 1
            if self.operations > MAX_OPERATIONS:
                raise ValueError("Decision diagram operation budget exceeded")
            ra, al, ah = self.nodes.get(a, (len(self.order), a, a))
            rb, bl, bh = self.nodes.get(b, (len(self.order), b, b))
            rank = min(ra, rb)
            if ra != rank:
                al = ah = a
            if rb != rank:
                bl = bh = b
            found = self.cache[key] = self.make(rank, self.apply(op, al, bl), self.apply(op, ah, bh))
        return found

    def collect(self, roots):
        """Discard intermediate functions that no pending operand can reach."""
        live, pending = set(), list(roots)
        while pending:
            node = pending.pop()
            if node > 1 and node not in live:
                live.add(node)
                pending.extend(self.nodes[node][1:])
        self.peak = max(self.peak, len(live))
        if len(live) > MAX_LIVE_NODES:
            raise ValueError("Decision diagram live-node budget exceeded")
        self.nodes = {node: self.nodes[node] for node in live}
        self.unique = {key: node for node, key in self.nodes.items()}
        self.cache.clear()
        self.limit = max(MAX_LIVE_NODES, 2*len(live))

    def build(self, expression):
        remaining = [0]*len(expression.instructions)
        for op, *args in expression.instructions:
            if op not in ("input", "constant"):
                for child in args:
                    remaining[child] += 1
        remaining[expression.result] += 1
        values = {}
        for i, (op, *args) in enumerate(expression.instructions):
            if op == "input":
                values[i] = self.make(self.rank[args[0]], 0, 1)
                continue
            if op == "constant":
                values[i] = args[0]
                continue
            values[i] = (self.apply("^", 1, values[args[0]]) if op == "!"
                         else self.apply(op, values[args[0]], values[args[1]]))
            for child in args:
                remaining[child] -= 1
                if not remaining[child]:
                    values.pop(child, None)
            if len(self.nodes) > self.limit:
                self.collect(values.values())
        root = values[expression.result]
        self.collect((root,))
        return root

    def support(self):
        return tuple(sorted({self.order[rank] for rank, _, _ in self.nodes.values()}))


def _cubes(diagram, root):
    """Minimum pseudo-Kronecker exclusive sum of products for this variable order."""
    best = {0: (0, 0, None), 1: (1, 0, None)}

    def cost(node):
        if node in best:
            return best[node]
        if len(best) > MAX_FUNCTIONS:
            raise ValueError("ESOP expansion budget exceeded")
        _, low, high = diagram.nodes[node]
        change = diagram.apply("^", low, high)
        parts = {0: cost(low), 1: cost(high), 2: cost(change)}
        # The omitted function is the one with the largest cover.
        # f = !x f0 ^ x f1 = f0 ^ x f2 = f1 ^ !x f2, with f2 = f0 ^ f1.
        choices = []
        for name, pair, literals in (("shannon", (0, 1), (0, 1)), ("positive", (0, 2), (2,)),
                                     ("negative", (1, 2), (2,))):
            choices.append((sum(parts[p][0] for p in pair),
                            sum(parts[p][1] for p in pair) + sum(parts[p][0] for p in literals), name))
        best[node] = min(choices)
        return best[node]

    if cost(root)[0] > MAX_CUBES:
        raise ValueError(f"ESOP needs {best[root][0]} products; the limit is {MAX_CUBES}")
    cubes = []

    def emit(node, literals):
        if node < 2:
            if node:
                cubes.append(literals)
            return
        rank, low, high = diagram.nodes[node]
        source, name = diagram.order[rank], best[node][2]
        if name == "shannon":
            emit(low, literals + ((source, 0),))
            emit(high, literals + ((source, 1),))
        else:
            emit(low if name == "positive" else high, literals)
            emit(diagram.apply("^", low, high), literals + ((source, int(name == "positive")),))

    emit(root, ())
    return cubes


def esop(expression, width):
    """One clean X/MCX circuit |x,y> -> |x,y^f(x)>, without scratch qubits."""
    if len(expression.sources) > MAX_SUPPORT:
        raise ValueError(f"Decision ordering accepts at most {MAX_SUPPORT} inputs")
    first_use = tuple(dict.fromkeys(args[0] for op, *args in expression.instructions if op == "input"))
    choice, failure = None, None
    for name, order in (("forward", expression.sources), ("reverse", expression.sources[::-1]),
                        ("expression", first_use)):
        diagram = Diagram(order)
        try:
            root = diagram.build(expression)
            support = diagram.support()
            if len(support)+1 > width:
                # Support is a property of the function, so other orders cannot help.
                raise WidthExceeded(len(support)+1, width)
            cubes = _cubes(diagram, root)
        except WidthExceeded:
            raise
        except ValueError as error:
            failure = failure or error
            continue
        rank = (len(cubes), sum(map(len, cubes)))
        if choice is None or rank < choice[0]:
            choice = rank, cubes, support, name, diagram.peak
    if choice is None:
        raise failure
    _, cubes, support, name, peak = choice
    wires = {source: i for i, source in enumerate(support)}
    target = len(support)
    gates, flipped = [], set()
    # Keep a control inverted while consecutive products need the same polarity.
    for cube in sorted(cubes, key=lambda c: tuple(sorted(wires[s] for s, bit in c if not bit))):
        used = {wires[s]: bit for s, bit in cube}
        for wire in sorted(used):
            if (wire in flipped) == bool(used[wire]):
                gates.append((wire,))
                flipped ^= {wire}
        gates.append((*sorted(used), target))
    gates.extend((wire,) for wire in sorted(flipped))
    return Lowering("esop", support, 0, tuple(gates), peak, name)


class WidthExceeded(ValueError):
    def __init__(self, required, available):
        super().__init__(f"The simplified function needs {required} circuit wires; {available} are available")
        self.required = required


def _partition(expression, inputs, allocate):
    """Cut the DAG so that every piece depends on at most ``inputs`` wires."""
    nodes = expression.instructions
    leaves, produced = {}, {}  # leaves: wires feeding each unfinished node

    def piece(root):
        # Stop only at bits counted in this node's own leaves, which bounds the support.
        stop = {node: wire for node, wire in produced.items() if wire in leaves[root]}
        order, seen, pending = [], set(), [(root, False)]
        while pending:
            node, done = pending.pop()
            if done:
                order.append(node)
            elif node not in seen:
                seen.add(node)
                pending.append((node, True))
                op, *args = nodes[node]
                if node not in stop and op not in ("input", "constant"):
                    pending.extend((child, False) for child in args)
        position = {node: i for i, node in enumerate(order)}
        body = tuple(("input", stop[node]) if node in stop else
                     nodes[node] if nodes[node][0] in ("input", "constant") else
                     (nodes[node][0], *(position[a] for a in nodes[node][1:])) for node in order)
        return Expression(body, position[root], tuple(sorted({a[1] for a in body if a[0] == "input"})))

    pieces = []
    for i, (op, *args) in enumerate(nodes):
        if op in ("input", "constant"):
            leaves[i] = frozenset(args if op == "input" else ())
            continue
        while len(frozenset().union(*(leaves[a] for a in args))) > inputs:
            child = max(args, key=lambda a: len(leaves[a]))
            body = piece(child)
            wire = produced[child] = allocate()
            leaves[child] = frozenset((wire,))
            pieces.append((wire, body))
        leaves[i] = frozenset().union(*(leaves[a] for a in args))
    pieces.append((None, piece(expression.result)))
    return pieces


def stages(target, rule, fixed, width, first_wire):
    """Compile a rule exactly as one circuit, or as a dependency-ordered sequence."""
    expression = normalize(rule, fixed)
    try:
        return (Stage(target, 0, esop(expression, width)),)
    except (ValueError, RecursionError) as error:
        failure = error
    if width < 3:
        raise ValueError(f"Two-input stages need 3 circuit wires; {width} are available") from failure
    inputs = min(width-1, 12)
    while True:
        wire = first_wire

        def allocate():
            nonlocal wire
            wire += 1
            return wire-1

        try:
            level, result = {}, []
            for output, body in _partition(expression, inputs, allocate):
                lowering = esop(body, width)
                depth = max((level[s]+1 for s in lowering.inputs if s in level), default=0)
                output = target if output is None else output
                level[output] = depth
                result.append(Stage(output, depth, lowering))
            return _live(target, result)
        except ValueError:
            if inputs <= 2:
                raise
            inputs = max(2, inputs//2)


def _live(target, result):
    """Drop stages whose output bit simplification has made irrelevant."""
    by_output = {stage.output: stage for stage in result}
    needed, pending = set(), [target]
    while pending:
        node = pending.pop()
        if node in by_output and node not in needed:
            needed.add(node)
            pending.extend(s for s in by_output[node].lowering.inputs if s != target)
    return tuple(stage for stage in result if stage.output in needed)
