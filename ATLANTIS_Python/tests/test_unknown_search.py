import numpy as np

from atlantis.expressions import from_expressions
from atlantis.quantum.ross.unknown_search import search


def test_suppression_uses_verified_cycles_and_reset():
    network = from_expressions({'a': '~a', 'b': 'b'})
    proposals = iter([0, 0, 1])
    exclusions = []

    def propose(rounds, excluded, rng):
        exclusions.append(excluded)
        return next(proposals)

    result = search(network, 2, propose, np.random.default_rng(12), proposal_budget=3, oracle_budget=10)
    assert exclusions == [(), (0, 2), (0, 2)]
    assert result.cycles == ((0, 2), (1, 3))
    assert result.events[1][0] == 0
    assert result.verification_steps == 4
    assert result.exhausted == 'proposal_budget'


def test_empty_predicate_stops_without_completeness():
    network = from_expressions({'a': '~a', 'b': 'b', 'c': 'c'})
    result = search(network, 1, lambda *_: 0, np.random.default_rng(1),
                    proposal_budget=80, oracle_budget=3)
    assert result.cycles == ()
    assert result.oracle_queries == 3
    assert result.exhausted == 'oracle_budget'
    assert len(result.events) < 80


def test_classical_proposals_need_no_oracle_budget():
    network = from_expressions({'a': 'a'})
    result = search(network, 1, lambda *_: 1, np.random.default_rng(1),
                    proposal_budget=2, oracle_budget=0, randomized=False)
    assert result.cycles == ((1,),)
    assert result.verification_steps == 1
    assert result.oracle_queries == 0
