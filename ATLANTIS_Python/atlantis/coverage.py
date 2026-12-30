"""Independent confidence bounds on undiscovered synchronous basin mass."""
from dataclasses import dataclass
from math import expm1, fsum, isclose, isfinite, ldexp, log, nextafter
from time import perf_counter
from typing import Callable

import numpy as np
from scipy.stats import beta

from .basin_trajectories import batch_cycles, canonical


def upper_binomial(failures, samples, delta):
    """One-sided Clopper-Pearson bound. Delta is the error probability."""
    if (type(failures) is not int or type(samples) is not int
            or not 0 <= failures <= samples or not 0 < delta < 1):
        raise ValueError('Invalid binomial counts or confidence budget')
    if failures == samples:
        return 1.
    upper = (-expm1(log(delta)/samples) if failures == 0
             else float(beta.isf(delta, failures+1, samples-failures)))
    if not isfinite(upper):
        raise ArithmeticError('Clopper-Pearson quantile failed')
    return min(1., nextafter(upper, 1.))


def _conditioning(network, fixed):
    values = dict(fixed or {})
    for name, bit in network.clamped.items():
        if name in values and values[name] != bit:
            raise ValueError('Audit conditioning conflicts with model clamps')
        values[name] = bit
    if any(name not in network.names or bit not in (0, 1) for name, bit in values.items()):
        raise ValueError('Invalid model conditioning')
    indices = {network.names.index(name): int(bit) for name, bit in values.items()}
    for gene in indices:
        if network.names[gene] in network.clamped:
            continue
        if network.weights is not None or network.rules[gene] is not None:
            raise ValueError('Only model clamps or identity inputs may be held fixed')
    return indices


def _binary_rows(values, width):
    rows = np.asarray(values)
    if rows.ndim != 2 or rows.shape[1] != width or np.any((rows != 0) & (rows != 1)):
        raise ValueError('Expected binary rows of the original network width')
    return rows.astype(np.uint8, copy=False)


def _check_condition(rows, indices):
    if any(np.any(rows[:, i] != bit) for i, bit in indices.items()):
        raise ValueError('Rows violate the stated fixed-input conditioning')


def verify_proposals(network, candidates, *, fixed=None):
    """Independently verify full cycles proposed by any discovery mechanism."""
    indices = _conditioning(network, fixed)
    verified = set()
    rejected = 0
    for candidate in candidates:
        try:
            rows = _binary_rows(candidate, network.n)
            _check_condition(rows, indices)
            if not len(rows) or len(np.unique(rows, axis=0)) != len(rows):
                raise ValueError('Cycle repeats a state or is empty')
            if not np.array_equal(network.step(rows), np.roll(rows, -1, axis=0)):
                raise ValueError('Proposed cycle violates original equations')
        except ValueError:
            rejected += 1
        else:
            verified.add(canonical(rows))
    return tuple(sorted(verified)), rejected


@dataclass(frozen=True)
class Stratum:
    name: str
    weight: float
    samples: int
    delta: float  # fraction of round-level confidence budget
    draw: Callable  # (audit RNG, batch size) -> independent conditional starts


def audit(network, candidates, strata, rng, *, horizon, delta=.05, fixed=None):
    """Freeze verified discoveries, then draw fixed-size, fresh classical samples."""
    started = perf_counter()
    if type(horizon) is not int or horizon < 1 or not 0 < delta < 1:
        raise ValueError('Invalid horizon or confidence budget')
    network.require_resolved_rules()
    indices = _conditioning(network, fixed)
    strata = tuple(strata)
    if (not strata or len({s.name for s in strata}) != len(strata)
            or any(not 0 <= s.weight <= 1 or not 0 < s.delta <= 1
                   or type(s.samples) is not int or s.samples < 0 for s in strata)
            or not isclose(fsum(s.weight for s in strata), 1., rel_tol=0, abs_tol=1e-12)
            or fsum(s.delta for s in strata) > 1.):
        raise ValueError('Invalid stratum weights, sample counts or confidence allocation')
    budget = [delta*s.delta for s in strata]
    if any(d <= 0 for d in budget):
        raise ValueError('Stratum confidence budget underflow')
    verified, rejected = verify_proposals(network, candidates, fixed=fixed)
    if rejected:
        raise ValueError('Audit discovery set contains an invalid cycle')
    frozen = frozenset(verified)
    verify_s = perf_counter()-started
    reports = []
    for s, local_delta in zip(strata, budget, strict=True):
        success = unknown = unresolved = updates = 0
        trajectory_s = drawing_s = classification_s = 0.
        for offset in range(0, s.samples, 128):
            n = min(128, s.samples-offset)
            tick = perf_counter()
            starts = _binary_rows(s.draw(rng, n), network.n)
            if len(starts) != n:
                raise ValueError('Conditional sampler returned the wrong number of rows')
            _check_condition(starts, indices)
            drawing_s += perf_counter()-tick
            tick = perf_counter()
            cycles, work = batch_cycles(network, starts, horizon)
            trajectory_s += perf_counter()-tick
            updates += work
            tick = perf_counter()
            unresolved += sum(c is None for c in cycles)
            success += sum(c in frozen for c in cycles)
            unknown += sum(c is not None and c not in frozen for c in cycles)
            classification_s += perf_counter()-tick
        upper = upper_binomial(unknown+unresolved, s.samples, local_delta)
        reports.append(dict(name=s.name, weight=s.weight, samples=s.samples, delta=local_delta,
                            success=success, unknown=unknown, unresolved=unresolved, upper=upper,
                            updates=updates, trajectory_s=trajectory_s, drawing_s=drawing_s,
                            classification_s=classification_s))
    weight_total = fsum(s.weight for s in strata)
    upper = min(1., nextafter(fsum(r['weight']*r['upper'] for r in reports)/weight_total, 1.))
    return dict(delta=delta, horizon=horizon, discovered_cycles=verified, fixed=dict(fixed or {}),
                strata=reports, undiscovered_upper=upper, coverage_lower=max(0., 1.-upper),
                verification_s=verify_s, wall_s=perf_counter()-started)


def repeated_audit(network, discovery, plans, rng, *, target, delta=.05, fixed=None):
    """Audit once per plan with delta/2^r, stopping only after a complete round."""
    if not 0 <= target <= 1 or not 0 < delta < 1:
        raise ValueError('Invalid coverage target or confidence budget')
    history = []
    for round_index, (horizon, strata) in enumerate(plans, 1):
        local_delta = ldexp(delta, -round_index)
        if local_delta == 0:
            raise ValueError('Round confidence budget underflow')
        candidates = discovery(tuple(history))
        row = audit(network, candidates, strata, rng, horizon=horizon, delta=local_delta, fixed=fixed)
        row['round'] = round_index
        history.append(row)
        if row['coverage_lower'] >= target:
            break
    return dict(target=target, delta=delta, confidence_spent=fsum(r['delta'] for r in history),
                accepted=bool(history and history[-1]['coverage_lower'] >= target), rounds=history)
