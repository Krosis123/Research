"""Exact blockwise mismatch predicates for coherent fixed-point and period-two search."""
from math import pi

from qiskit import QuantumCircuit

from .circuits import phase_basis_state
from .dependency import analyze_cones
from .factored import _emit_terms, _monomials


def compact_oracle(net, period, excluded=(), *, block_size=4):
    """Use one flag per mismatch block and recycle the temporary output wires."""
    if period not in (1, 2) or not 1 <= block_size <= net.n:
        raise ValueError('Invalid period or block size')
    if len(set(excluded)) != len(excluded) or any(not 0 <= x < net.size for x in excluded):
        raise ValueError('Invalid excluded state labels')

    n = net.n
    rules = [net.rules]
    if period == 2:
        second = analyze_cones(net, 2).rules
        if None in second:
            raise ValueError('Exact period-two dependency synthesis exceeded its limits')
        rules.append(second)
    blocks = tuple(range(i, min(i+block_size, n)) for i in range(0, n, block_size))
    flag_start = n+block_size
    oracle = QuantumCircuit(flag_start+period*len(blocks), name=f'compact_period_{period}')
    compute = oracle.copy_empty_like()
    inputs = list(reversed(range(n)))
    wires = dict(enumerate(inputs))
    for tick, layer in enumerate(rules):
        for i, group in enumerate(blocks):
            work = list(range(n, n+len(group)))
            mismatch = oracle.copy_empty_like()
            for gene, target in zip(group, work, strict=True):
                terms = _monomials(layer[gene]) ^ {frozenset((gene,))}
                _emit_terms(mismatch, terms, wires, target)
            compute.compose(mismatch, inplace=True)
            compute.x(work)
            flag = flag_start + tick*len(blocks)+i
            compute.mcx(work, flag)
            compute.x(work)
            compute.compose(mismatch.inverse(), inplace=True)
    oracle.compose(compute, inplace=True)
    flags = list(range(flag_start, oracle.num_qubits))
    whole = flags[-len(blocks):]
    phase_basis_state(oracle, whole, '1'*len(whole), pi)
    # The product of the two phase flips removes fixed points from period dividing two.
    if period == 2:
        phase_basis_state(oracle, flags, '1'*len(flags), pi)
    for label in excluded:
        bits = net.as_bits(label)
        phase_basis_state(oracle, inputs+whole, bits+'1'*len(whole), pi)
        if period == 2:
            phase_basis_state(oracle, inputs+flags, bits+'1'*len(flags), pi)
    oracle.compose(compute.inverse(), inplace=True)
    return oracle
