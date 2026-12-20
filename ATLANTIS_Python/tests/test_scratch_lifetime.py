import numpy as np
import pytest
from qiskit.quantum_info import Statevector

from atlantis.quantum.ross.lifetime import measured_frontier, schedule_evolution
from atlantis.quantum.ross.model import Network


@pytest.mark.parametrize('hybrid', [False, True])
def test_recycled_scratch_preserves_complex_amplitudes(hybrid):
    net = Network.create('reuse', {'a': 'a & b', 'b': '~b', 'c': 'b & c'})
    if not hybrid:
        with pytest.raises(ValueError, match='simultaneous scratch'):
            schedule_evolution(net, 2, capacity=0)
    circuit, trace = schedule_evolution(net, 2, capacity=2, hybrid=hybrid)
    for first, second in zip(sorted(trace['scratch_intervals'], key=lambda r: (r[1], r[2])),
                             sorted(trace['scratch_intervals'], key=lambda r: (r[1], r[2]))[1:]):
        if first[1] == second[1]:
            assert first[-1] < second[2]
    rng = np.random.default_rng(38)
    initial = np.zeros(1 << circuit.num_qubits, complex)
    expected = initial.copy()
    shift = circuit.num_qubits-net.n
    amplitudes = rng.normal(size=64) + 1j*rng.normal(size=64)
    amplitudes /= np.linalg.norm(amplitudes)
    for x in range(8):
        for y in range(8):
            initial[x | (y << shift)] = amplitudes[x*8+y]
            expected[x | ((y ^ net.step(net.step(x))) << shift)] = amplitudes[x*8+y]
    result = Statevector(initial).evolve(circuit)
    np.testing.assert_allclose(result.data, expected, atol=1e-12, rtol=0)
    np.testing.assert_allclose(result.evolve(circuit.inverse()).data, initial, atol=1e-12, rtol=0)


def test_measured_frontier_uses_only_matching_backend():
    common = dict(qubits=28, peak_scratch=4, cx=100, depth=75, compilation_s=0.2, runtime_s=1)
    dense = dict(common, backend='statevector')
    tensor = dict(common, backend='contraction', pool_bytes=100000)
    mps = dict(common, backend='mps', pool_bytes=200000, max_bond=64)
    profiles = [dense, tensor, mps, dict(tensor, runtime_s=2)]
    assert measured_frontier(profiles, 'statevector') == []
    assert measured_frontier(profiles, 'contraction') == [tensor]
    assert measured_frontier(profiles, 'mps') == [mps]
