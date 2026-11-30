"""Bounded clean scratch scheduling for two-step terminal evolution."""

from qiskit import QuantumCircuit

from .circuits import append_rule, gene_qubit
from .dependency import analyze_cones
from .factored import _emit_terms, _layer_outputs


def schedule_evolution(net, horizon, *, capacity=None, greedy=True, hybrid=False):
    """Return the oracle and the dependency, allocation and cleanup trace."""
    if horizon != 2 or net.n > 32 or sum(len(r.anf_terms) for r in net.rules) > 4096:
        raise ValueError('Scratch scheduling supports bounded horizon-two networks')
    if capacity is not None and (type(capacity) is not int or not 0 <= capacity <= 32):
        raise ValueError('Scratch capacity must be between zero and 32')
    outputs = _layer_outputs(net)
    direct = {}
    if hybrid:
        direct = {g: r for g, r in enumerate(analyze_cones(net, horizon).rules)
                  if r is not None and all(term.bit_count() <= 1 for term in r.anf_terms)}
    dependencies = [{fn for term in terms for fn in term} if g not in direct else set()
                    for g, terms in enumerate(outputs)]
    key = lambda fn: tuple(sorted(tuple(sorted(term)) for term in fn))
    functions = sorted(set().union(*dependencies), key=key)
    ids = {fn: i for i, fn in enumerate(functions)}
    aliases = {ids[fn]: gene_qubit(net, 0, next(iter(next(iter(fn)))))
               for fn in functions if len(fn) == 1 and len(next(iter(fn))) == 1}
    needs = [{ids[fn] for fn in req} - aliases.keys() for req in dependencies]
    minimum = max(map(len, needs), default=0)
    if capacity is not None and capacity < minimum:
        raise ValueError(f'Schedule needs at least {minimum} simultaneous scratch wires')
    limit = len(functions)-len(aliases) if capacity is None else capacity
    remaining = set(range(net.n))
    order = []
    live = {}
    events = []
    peak = 0
    intervals = []
    starts = {}

    def release(node):
        slot = live.pop(node)
        events.append(('uncompute', node, slot))
        intervals.append((node, slot, starts.pop(node), len(events)-1))

    while remaining:
        gene = min(remaining, key=lambda g: (len(needs[g]-live.keys()), len(needs[g]), g) if greedy else (g,))
        needed = needs[gene]
        remaining.remove(gene)
        while len(live) + len(needed-live.keys()) > limit:
            def future_use(node):
                return sum(node in needs[g] for g in remaining)
            victim = min(live.keys()-needed, key=lambda node: (future_use(node), node))
            release(victim)
        for node in sorted(needed-live.keys()):
            slot = next(i for i in range(limit) if i not in live.values())
            live[node] = slot
            starts[node] = len(events)
            events.append(('compute', node, slot))
        peak = max(peak, len(live))
        events.append(('output', gene, -1))
        order.append(gene)
        future = set().union(*(needs[g] for g in remaining))
        for node in sorted(live.keys()-future):
            release(node)

    circuit = QuantumCircuit(2*net.n+peak, name='scheduled_terminal')
    inputs = {g: gene_qubit(net, 0, g) for g in range(net.n)}
    wires = aliases.copy()
    for action, item, slot in events:
        if action == 'compute':
            wires[item] = net.n+slot
            _emit_terms(circuit, functions[item], inputs, wires[item])
        elif action == 'uncompute':
            # An exact XOR oracle is self-inverse and only reads the live input.
            _emit_terms(circuit, functions[item], inputs, wires.pop(item))
        else:
            target = circuit.num_qubits-net.n+inputs[item]
            if item in direct:
                rule = direct[item]
                append_rule(circuit, rule, [inputs[g] for g in rule.inputs], target)
            else:
                terms = {frozenset(ids[fn] for fn in term) for term in outputs[item]}
                _emit_terms(circuit, terms, wires, target)
    trace = dict(functions=[key(fn) for fn in functions], dependencies=[sorted(req) for req in needs],
                 order=order, peak_scratch=peak, scratch_intervals=intervals, events=events,
                 direct_outputs=sorted(direct), computations=len(intervals),
                 recomputations=len(intervals)-len(set().union(*needs)))
    return circuit, trace


def measured_frontier(profiles, backend, *, memory_mib=4096):
    """Rank complete backend-specific profiles, with a dense memory admission check."""
    if backend not in ('statevector', 'contraction', 'mps') or not 1 <= memory_mib <= 4096:
        raise ValueError('Invalid simulation selection limits')
    keys = ('qubits', 'peak_scratch', 'cx', 'depth', 'compilation_s', 'runtime_s')
    if backend == 'contraction':
        keys += ('pool_bytes',)
    elif backend == 'mps':
        keys += ('pool_bytes', 'max_bond')
    eligible = [row for row in profiles if row.get('backend') == backend
                and all(key in row for key in keys)
                and (backend != 'statevector' or 48*2**row['qubits'] <= memory_mib*1024**2)
                and row.get('pool_bytes', 0) <= memory_mib*1024**2]
    return [a for a in eligible if not any(
        all(b[key] <= a[key] for key in keys) and any(b[key] < a[key] for key in keys)
        for b in eligible)]
