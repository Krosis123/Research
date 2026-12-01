"""Opt-in exact fixed-point phase oracle on a verified feedback register."""
from collections import Counter
from math import pi

import numpy as np
from qiskit import QuantumCircuit

from ...feedback import residual_polynomials
from .circuits import phase_basis_state
from .factored import _emit_terms


def fixed_point_residuals(plan):
    """Use symbolic local substitution without enumerating satisfying assignments."""
    masks, products = residual_polynomials(plan, 1)
    terms = tuple(frozenset(frozenset(i for i in range(len(plan.feedback)) if mask & (1 << i))
                            for mask in poly) for poly in masks)
    return terms, products


def reconstruct_candidate(plan, label):
    """Rebuild a full state and verify all original update equations."""
    width = len(plan.feedback)
    if not 0 <= label < 1 << width:
        raise ValueError('Candidate outside the feedback register')
    trace = (label >> np.arange(width)) & 1
    state = plan.extend(trace.reshape(1, 1, width))[0, 0]
    updated = plan.network.step(state)[0]
    return state if np.array_equal(updated, state) else None


def feedback_phase(residuals, excluded=(), *, block_size=4, share=False):
    """Compute mismatch flags, apply a phase, and clean every temporary wire.

    Polynomial variable i is input qubit i. Verified exclusions are labels
    in the same little-endian integer encoding.
    """
    n = len(residuals)
    excluded = tuple(excluded)
    if not 1 <= n <= 20 or not 1 <= block_size <= 4:
        raise ValueError('Expected 1-20 feedback bits and a block size of 1-4')
    if len(excluded) != len(set(excluded)) or any(not 0 <= x < 1 << n for x in excluded):
        raise ValueError('Invalid exclusions')
    if any(not 0 <= i < n for poly in residuals for term in poly for i in term):
        raise ValueError('Residual uses a variable outside the feedback register')

    blocks = [residuals[i:i+block_size] for i in range(0, n, block_size)]
    shared = []
    for block in blocks:
        counts = Counter(term for poly in block for term in poly if len(term) > 1)
        shared.append(sorted((t for t, count in counts.items() if count >= 3),
                             key=lambda term: tuple(sorted(term))) if share else [])
    scratch_count = min(block_size, n)
    scratch = n+scratch_count if any(shared) else None
    flags_start = n+scratch_count+(scratch is not None)
    flags = list(range(flags_start, flags_start+len(blocks)))
    circuit = QuantumCircuit(flags_start+len(flags), name='feedback_fixed_point')
    wires = dict(enumerate(range(n)))
    compute = circuit.copy_empty_like()
    for block, reused, flag in zip(blocks, shared, flags, strict=True):
        work = list(range(n, n+len(block)))
        mismatch = circuit.copy_empty_like()
        remaining = [set(p) for p in block]
        for term in reused:
            _emit_terms(mismatch, [term], wires, scratch)
            for target, poly in zip(work, remaining, strict=True):
                if term in poly:
                    mismatch.cx(scratch, target)
                    poly.remove(term)
            _emit_terms(mismatch, [term], wires, scratch)
        for target, poly in zip(work, remaining, strict=True):
            _emit_terms(mismatch, poly, wires, target)
        compute.compose(mismatch, inplace=True)
        compute.x(work)
        compute.mcx(work, flag)
        compute.x(work)
        compute.compose(mismatch.inverse(), inplace=True)

    circuit.compose(compute, inplace=True)
    phase_basis_state(circuit, flags, '1'*len(flags), pi)
    for label in excluded:
        inputs = list(reversed(range(n)))
        phase_basis_state(circuit, inputs+flags, format(label, f'0{n}b')+'1'*len(flags), pi)
    circuit.compose(compute.inverse(), inplace=True)
    return circuit
