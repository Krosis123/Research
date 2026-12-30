"""Bounded reversible lowering of BNET expression DAGs and decision diagrams."""
from dataclasses import dataclass
from time import perf_counter


@dataclass(frozen=True)
class Lowering:
    strategy: str
    inputs: tuple
    scratch: int
    gates: tuple  # Each tuple is positive controls followed by a target wire.
    symbolic_size: int
    variant: str = ""

    @property
    def width(self):
        return len(self.inputs)+1+self.scratch

    @property
    def cost(self):
        # Native controlled-X passes weighted by their number of operands.
        return sum(len(gate) for gate in self.gates) * (1 << self.width)

    def append(self, circuit, wires):
        for gate in self.gates:
            controls = [wires[i] for i in gate[:-1]]
            target = wires[gate[-1]]
            if controls:
                circuit.mcx(controls, target)
            else:
                circuit.x(target)


def anf_lowering(sources, terms):
    inputs = tuple(source for i, source in enumerate(sources)
                   if any(term & (1 << i) for term in terms))
    wires = {source: i for i, source in enumerate(inputs)}
    gates = tuple(tuple(wires[src] for i, src in enumerate(sources) if term & (1 << i))
                  + (len(inputs),) for term in terms)
    return Lowering("anf", inputs, 0, gates, len(terms))


def _connected(root, nodes):
    seen, pending = set(), [root]
    while pending:
        node = pending.pop()
        if node not in seen:
            seen.add(node)
            pending.extend(nodes[node][1:] if nodes[node][0] in ("!", "&", "|", "^") else ())
    return seen


def factored(rule, fixed, width, *, recycle=False):
    nodes, unique, values = [], {}, []

    def intern(node):
        if node not in unique:
            unique[node] = len(nodes)
            nodes.append(node)
        return unique[node]

    for instruction in rule.instructions:
        op, a = instruction[:2]
        if op == "input":
            node = ("constant", fixed[a]) if a in fixed else (op, a)
        elif op == "constant":
            node = (op, a)
        elif op == "!":
            child = values[a]
            kind, key = nodes[child][:2]
            node = ("constant", 1 ^ key) if kind == "constant" else (
                nodes[key] if kind == "!" else (op, child))
        else:
            x, y = sorted((values[a], values[instruction[2]]))
            left, right = nodes[x], nodes[y]
            if right[0] == "constant":
                x, y, left, right = y, x, right, left
            if left[0] == right[0] == "constant":
                u,v = left[1],right[1]
                node = ("constant", (u & v) if op == "&" else (u | v) if op == "|" else (u ^ v))
            elif x == y:
                node = ("constant", 0) if op == "^" else left
            elif left[0] == "constant":
                bit = left[1]
                node = (right if bit else left) if op == "&" else (
                    left if bit else right) if op == "|" else (("!", y) if bit else right)
            else:
                node = (op, *sorted((x, y)))
        values.append(intern(node))
    root = values[rule.result]
    connected = _connected(root, nodes)
    inputs = tuple(sorted(nodes[i][1] for i in connected if nodes[i][0] == "input"))
    sources = {source: i for i, source in enumerate(inputs)}
    target = len(inputs)
    slots = len(inputs)+1
    if slots > width:
        raise ValueError("Factored support exceeds wire budget")
    max_scratch = width-slots
    gates = []
    internal = sorted(i for i in connected if nodes[i][0] not in ("input", "constant"))

    def emit(op, a, b, t):
        if op == "!":
            gates.extend(((t,), (a,t)))
        elif op == "^":
            gates.extend(((a,t), (b,t)))
        elif op == "|":
            gates.extend(((a,t), (b,t), (a,b,t)))
        else:
            gates.append((a,b,t))

    op, operand = nodes[root][:2]
    if op in ("input", "constant"):
        if op == "input" or operand:
            gates.append((sources[operand],target) if op == "input" else (target,))
        return Lowering("dag", inputs, 0, tuple(gates), len(connected))
    if not recycle:
        scratch = max(0,len(internal)-1)
        if scratch > max_scratch:
            raise ValueError("Factored DAG live workspace exceeds wire budget")
        wires = {i: sources[node[1]] for i,node in enumerate(nodes) if node[0] == "input"}
        for j,i in enumerate(k for k in internal if k != root):
            wires[i] = slots+j
            kind, a, *b = nodes[i]
            emit(kind,wires[a],wires[b[0]] if b else None,wires[i])
        compute = tuple(gates)
        kind, a, *b = nodes[root]
        emit(kind,wires[a],wires[b[0]] if b else None,target)
        gates.extend(reversed(compute))
        return Lowering("dag", inputs, scratch, tuple(gates), len(connected))

    peak = 0

    def evaluate(node, t, level):
        nonlocal peak
        if level > max_scratch or len(gates) > 4096:
            raise ValueError("Pebbling workspace or recomputation budget exceeded")
        peak = max(peak, level)
        kind, *args = nodes[node]
        operands = []
        start = len(gates)
        for child in args:
            child_kind, arg = nodes[child][:2]
            if child_kind == "input":
                operands.append(sources[arg])
            else:
                free = slots+level
                evaluate(child,free,level+1)
                operands.append(free)
                level += 1
        compute = gates[start:]
        emit(kind,operands[0],operands[1] if len(operands)==2 else None,t)
        gates.extend(reversed(compute))
        if len(gates)>4096:
            raise ValueError("Pebbling recomputation budget exceeded")

    evaluate(root,target,0)
    return Lowering("pebble", inputs, peak, tuple(gates), len(connected))


def decision(rule, fixed, width, *, ordering="forward"):
    """Compose a reduced ordered BDD, then XOR disjoint root-to-terminal cubes."""
    nodes = [None, None]
    ordered = (rule.sources if ordering == "forward" else
               list(reversed(rule.sources)) if ordering == "reverse" else
               list(dict.fromkeys(a for op,a,*_ in rule.instructions if op == "input")))
    rank = {var: i for i, var in enumerate(ordered)}
    unique, cache = {}, {}

    def mk(var, low, high):
        if low == high:
            return low
        key = (var, low, high)
        if key not in unique:
            if len(nodes) >= 12000:
                raise ValueError("Decision diagram node budget exceeded")
            unique[key] = len(nodes)
            nodes.append(key)
        return unique[key]

    def apply(op, a, b):
        if a == b:
            return 0 if op == "^" else a
        a,b = sorted((a,b))
        if a == 0:
            return 0 if op == "&" else b
        if a == 1:
            if op == "&":
                return b
            if op == "|":
                return 1
        key = (op,a,b)
        if key not in cache:
            if len(cache) >= 60000:
                raise ValueError("Decision operations budget exceeded")
            v = min((nodes[i][0] for i in (a,b) if i > 1), key=rank.__getitem__)
            al,ah = nodes[a][1:] if a > 1 and nodes[a][0] == v else (a,a)
            bl,bh = nodes[b][1:] if b > 1 and nodes[b][0] == v else (b,b)
            cache[key] = mk(v,apply(op,al,bl),apply(op,ah,bh))
        return cache[key]

    if len(rule.sources) > 128:
        raise ValueError("Decision ordering support budget exceeded")
    values = []
    for instruction in rule.instructions:
        op,a = instruction[:2]
        if op == "input":
            value = fixed[a] if a in fixed else mk(a,0,1)
        elif op == "constant":
            value = a
        elif op == "!":
            value = apply("^",1,values[a])
        else:
            value = apply(op,values[a],values[instruction[2]])
        values.append(value)
    root = values[rule.result]
    support, seen, pending = set(), set(), [root]
    while pending:
        i = pending.pop()
        if i > 1 and i not in seen:
            seen.add(i)
            var, low, high = nodes[i]
            support.add(var)
            pending.extend((low,high))
    inputs = tuple(sorted(support))
    if len(inputs)+1 > width:
        raise ValueError("Decision support exceeds wire budget")
    wires = {src:i for i,src in enumerate(inputs)}
    target = len(inputs)
    # The smaller terminal cover can be implemented by an additional NOT on output.
    from functools import lru_cache

    @lru_cache(maxsize=None)
    def paths(i):
        if i < 2:
            return (1,0) if i == 0 else (0,1)
        _, low, high = nodes[i]
        return tuple(min(2049,a+b) for a,b in zip(paths(low),paths(high),strict=True))

    zeros, ones = paths(root)
    terminal = int(ones <= zeros)
    if min(zeros,ones)>2048:
        raise ValueError("Decision path budget exceeded")
    gates = [] if terminal else [(target,)]

    def emit(i, controls):
        if i < 2:
            if i == terminal:
                gates.append((*controls,target))
            return
        var, low, high = nodes[i]
        wire = wires[var]
        if paths(low)[terminal]:
            gates.append((wire,))
            emit(low,(*controls,wire))
            gates.append((wire,))
        if paths(high)[terminal]:
            emit(high,(*controls,wire))

    emit(root, ())
    return Lowering("decision",inputs,0,tuple(gates),len(seen),ordering)


def select(rule, fixed, width, baseline=None):
    """Prefer the smallest guarded width-weighted native simulation estimate."""
    started = perf_counter()
    options = [] if baseline is None else [baseline]
    failures = {}
    for name, compiler in (("dag",factored), ("pebble",lambda r,f,w: factored(r,f,w,recycle=True)),
                           ("decision",decision)):
        try:
            options.append(compiler(rule,fixed,width))
        except (ValueError, RecursionError) as error:
            failures[name] = str(error)
    choice = min(options, key=lambda item: (item.cost, item.width,len(item.gates))) if options else None
    if baseline is None and (choice is None or choice.cost > (1 << 30)):
        for ordering in ("reverse", "expression"):
            try:
                alternative = decision(rule,fixed,width,ordering=ordering)
                if choice is None or alternative.cost < choice.cost:
                    options = [item for item in options if item.strategy != "decision"]
                    options.append(alternative)
                    choice = alternative
            except (ValueError, RecursionError) as error:
                failures[f"decision_{ordering}"] = str(error)
    return choice, dict(seconds=perf_counter()-started, rejected=failures,
                        candidates={c.strategy: dict(wires=c.width, scratch=c.scratch, gates=len(c.gates),
                            controlled=sum(len(g)>2 for g in c.gates), symbolic=c.symbolic_size,
                            estimated_work=c.cost, variant=c.variant) for c in options})
