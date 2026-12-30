"""Budgeted randomized Grover proposals with independent candidate verification."""
from dataclasses import dataclass
from math import ceil, isqrt

from ...model import binary_to_decimal, decimal_to_binary


@dataclass(frozen=True)
class SearchResult:
    cycles: tuple
    events: tuple
    oracle_queries: int
    verification_steps: int
    exhausted: str


def verify_candidate(network, label, period):
    state = decimal_to_binary(label, network.n)
    first = network.step(state)
    successor = int(binary_to_decimal(first)[0])
    if period == 1:
        return ((label,) if label == successor else None), 1
    if label == successor:
        return None, 1
    second = int(binary_to_decimal(network.step(first))[0])
    return (tuple(sorted((label, successor))) if second == label else None), 2


def search(network, period, propose, rng, *, proposal_budget, oracle_budget, randomized=True, on_event=None,
           candidate_verifier=None):
    """Propose receives only a round count, observed exclusions and the measurement RNG."""
    if (type(period) is not int or period < 1 or (period > 2 and candidate_verifier is None)
            or proposal_budget < 0 or oracle_budget < 0):
        raise ValueError('Invalid search period or budget')
    width = 1 << network.n
    max_window = 1 + isqrt(width-1)
    window = 1.
    queries = steps = 0
    cycles = []
    events = []
    excluded = set()
    stop = 'proposal_budget'
    for _ in range(proposal_budget):
        remaining = oracle_budget-queries
        if randomized and not remaining:
            stop = 'oracle_budget'
            break
        bound = min(ceil(window), remaining+1)
        rounds = int(rng.integers(bound)) if randomized else 0
        label = int(propose(rounds, tuple(sorted(excluded)), rng))
        if not 0 <= label < width:
            raise ValueError('Candidate outside the search register')
        queries += rounds
        cycle, cost = None, 0
        if label not in excluded:
            cycle, cost = (verify_candidate(network, label, period) if candidate_verifier is None
                           else candidate_verifier(label))
        steps += cost
        events.append((rounds, label, cost, cycle))
        if on_event is not None:
            on_event(events[-1])
        if cycle is None:
            window = min(max_window, window*1.2)
        else:
            cycles.append(cycle)
            excluded.update(cycle)
            window = 1.
    return SearchResult(tuple(cycles), tuple(events), queries, steps, stop)
