"""Opt-in exact phase oracles on verified feedback registers."""
from collections import Counter
from math import pi

import numpy as np
from qiskit import QuantumCircuit

from ...feedback import canonical_cycle, residual_polynomials
from .circuits import phase_basis_state
from .factored import _emit_terms


def fixed_point_residuals(plan):
    """Use symbolic local substitution without enumerating satisfying assignments."""
    return feedback_trace_residuals(plan, 1)


def feedback_trace_residuals(plan, period):
    if not 1 <= period <= 4:
        raise ValueError('Feedback trace period must be one through four')
    masks, products = residual_polynomials(plan, period)
    terms = tuple(frozenset(frozenset(i for i in range(period*len(plan.feedback)) if mask & (1 << i))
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


def feedback_phase(residuals, excluded=(), *, block_size=4, share=False, period=1, exact=True):
    """Compute mismatch flags, apply a phase, and clean every temporary wire.

    Polynomial variable i is input qubit i. Verified exclusions are labels
    in the same little-endian integer encoding.
    """
    n = len(residuals)
    excluded = tuple(excluded)
    limit = 24 if period == 4 else 20
    if not 1 <= n <= limit or not 1 <= block_size <= 4:
        raise ValueError(f'Expected 1-{limit} trace bits and a block size of 1-4')
    if len(excluded) != len(set(excluded)) or any(not 0 <= x < 1 << n for x in excluded):
        raise ValueError('Invalid exclusions')
    if any(not 0 <= i < n for poly in residuals for term in poly for i in term):
        raise ValueError('Residual uses a variable outside the feedback register')

    if not 1 <= period <= 4 or n % period:
        raise ValueError('Invalid trace period for residual count')
    # For periods 2, 3 and 4 the largest proper divisor is unique.
    shift_blocks = []
    if exact and period > 1:
        stride = n//period
        divisor_bits = stride*(2 if period == 4 else 1)
        differences = tuple(frozenset((frozenset((i,)), frozenset((i % divisor_bits,))))
                            for i in range(divisor_bits, n))
        shift_blocks = [differences[i:i+block_size] for i in range(0, len(differences), block_size)]
    blocks = [residuals[i:i+block_size] for i in range(0, n, block_size)]
    residual_count = len(blocks)
    blocks.extend(shift_blocks)
    shared = []
    for block in blocks:
        counts = Counter(term for poly in block for term in poly if len(term) > 1)
        shared.append(sorted((t for t, count in counts.items() if count >= 3),
                             key=lambda term: tuple(sorted(term))) if share else [])
    scratch_count = min(block_size, n)
    scratch = n+scratch_count if any(shared) else None
    flags_start = n+scratch_count+(scratch is not None)
    flags = list(range(flags_start, flags_start+len(blocks)))
    circuit = QuantumCircuit(flags_start+len(flags), name='feedback_trace' if period > 1 else 'feedback_fixed_point')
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
    residual_flags = flags[:residual_count]
    banks = [residual_flags, flags] if shift_blocks else [residual_flags]
    inputs = list(reversed(range(n)))
    for bank in banks:
        phase_basis_state(circuit, bank, '1'*len(bank), pi)
        for label in excluded:
            phase_basis_state(circuit, inputs+bank, format(label, f'0{n}b')+'1'*len(bank), pi)
    circuit.compose(compute.inverse(), inplace=True)
    return circuit


def reconstruct_trace_candidate(plan, label, period, *, exact=True):
    """Verify full original equations and return a canonical cycle and its rotation labels."""
    if not 1 <= period <= 4:
        raise ValueError('Feedback trace period must be one through four')
    width = period*len(plan.feedback)
    if not 0 <= label < 1 << width:
        raise ValueError('Candidate outside the feedback trace register')
    trace = ((label >> np.arange(width)) & 1).reshape(period, len(plan.feedback))
    states = plan.extend(trace[None, ...])[0]
    if not np.array_equal(plan.network.step(states), np.roll(states, -1, axis=0)):
        return None
    length = next((i for i in range(1, period) if np.array_equal(states[0], states[i])), period)
    if exact and length != period:
        return None
    weights = 1 << np.arange(width)
    rotations = tuple(sorted({int(np.roll(trace, shift, axis=0).ravel() @ weights)
                              for shift in range(length)}))
    return canonical_cycle(states[:length]), rotations
