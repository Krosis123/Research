import numpy as np
import pytest
from scipy.stats import binom

from atlantis.coverage import Stratum, audit, repeated_audit, upper_binomial, verify_proposals
from atlantis.expressions import from_expressions


def draw_bits(bits):
    def draw(_rng, n):
        return np.tile(bits, (n, 1))
    return draw


def test_exact_binomial_bound_and_edges():
    assert upper_binomial(0, 0, .05) == 1
    assert upper_binomial(5, 5, .05) == 1
    assert upper_binomial(0, 100, .05) == pytest.approx(1-.05**.01)
    assert binom.cdf(7, 31, upper_binomial(7, 31, .017)) == pytest.approx(.017)
    with pytest.raises(ValueError):
        upper_binomial(3, 2, .05)


@pytest.mark.parametrize('fail_rate', [.001, .013, .1, .35, .95])
def test_noncoverage_is_bounded_by_exact_binomial_mass(fail_rate):
    m = 80
    violations = [k for k in range(m+1) if upper_binomial(k, m, .05) < fail_rate]
    assert sum(binom.pmf(violations, m, fail_rate)) <= .05


def test_unknown_unresolved_and_unsampled_are_conservative():
    net = from_expressions({'a': '0', 'b': 'a', 'c': 'c'})
    reports = audit(net, [[[0, 0, 0]]], [
        Stratum('known', .3, 30, .25, draw_bits([0, 0, 0])),
        Stratum('unknown', .2, 4, .25, draw_bits([0, 0, 1])),
        Stratum('transient', .1, 5, .25, draw_bits([1, 1, 0])),
        Stratum('absent', .4, 0, .25, draw_bits([0, 0, 0])),
    ], np.random.default_rng(3), horizon=1)
    strata = reports['strata']
    assert [s['success'] for s in strata] == [30, 0, 0, 0]
    assert [s['unknown'] for s in strata] == [0, 4, 0, 0]
    assert [s['unresolved'] for s in strata] == [0, 0, 5, 0]
    assert reports['undiscovered_upper'] == pytest.approx(.7 + .3*upper_binomial(0, 30, .0125))


def test_repeat_freezes_discoveries_and_spends_before_fresh_round():
    net = from_expressions({'a': 'a', 'b': 'b'})
    calls = []
    candidates = []

    def draw(rng, n):
        calls.append(rng.random(n))
        # Mutating the source collection after the freeze cannot change D.
        candidates.append([[1, 1]])
        return np.ones((n, 2), dtype=np.uint8)

    def discovery(prev):
        assert len(prev) == min(len(calls), 1)
        return candidates

    stratum = Stratum('joint input 11 only', 1, 32, 1, draw)
    report = repeated_audit(net, discovery, [(2, [stratum])]*3,
                            np.random.default_rng(4), target=.85)
    assert report['accepted']
    assert len(calls) == 2 and not np.array_equal(*calls)
    assert report['rounds'][0]['strata'][0]['unknown'] == 32
    assert report['rounds'][1]['strata'][0]['success'] == 32
    assert report['confidence_spent'] == pytest.approx(.0375)


def test_reject_invalid_proposals_and_condition_mismatch():
    net = from_expressions({'a': '~a', 'b': 'b'})
    verified, rejected = verify_proposals(net, [[[0, 1]], [[0, 1], [1, 1]], [[1, 1], [0, 1]]])
    assert rejected == 1 and len(verified) == 1
    with pytest.raises(ValueError, match='invalid cycle'):
        audit(net, [[[0, 1]]], [Stratum('s', 1, 0, 1, draw_bits([0, 1]))],
              np.random.default_rng(1), horizon=1)
    net.clamped['a'] = 1
    with pytest.raises(ValueError, match='conditioning'):
        audit(net, [], [Stratum('s', 1, 1, 1, draw_bits([0, 1]))],
              np.random.default_rng(1), horizon=1)

def test_batch_transients_distinguish_entry_from_first_repeat():
    from atlantis.basin_trajectories import batch_cycle_details

    net = from_expressions({'a': '0', 'b': 'a', 'c': '~c'})
    starts = np.array([[1, 1, 0], [0, 0, 1]], dtype=np.uint8)
    cycles, updates, entry = batch_cycle_details(net, starts, 4)
    assert cycles[0] == cycles[1]
    assert entry == [2, 0] and updates == 6
    cycles, _, entry = batch_cycle_details(net, starts, 3)
    assert cycles[0] is None and entry == [None, 0]
