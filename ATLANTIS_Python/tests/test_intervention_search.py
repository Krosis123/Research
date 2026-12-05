from itertools import product

import numpy as np
import pytest
from qiskit.quantum_info import Statevector

from atlantis.bnet import load_bnet
from atlantis.quantum.intervention import compile_intervention, compile_two_tick_checkpoint, pulse_cone
from tools.benchmark_coherent_intervention import reference, structural_witness
from tools.benchmark_phenotype_amplitude import confidence_set, inverse_sine_bounds


@pytest.mark.parametrize("kind,strategy,wanted", [("two-tick", "native", 1), ("two-tick", "adaptive", 1),
                                                  ("two-tick", "checkpoint", 1),
                                                  ("or", "native", 0), ("or", "adaptive", 0)])
def test_phase_and_amplification_with_clean_scratch(tmp_path, kind, strategy, wanted):
    path = tmp_path/"model.bnet"
    path.write_text("targets,factors\nA,A\nB,B\nC,C\nD,D\nD1,(A & !B) | C\n"
                    "D2,(A & !B) ^ D\nY,D1 & D2\nZ,A | B | C | D\n", encoding="ascii")
    network = load_bnet(path)
    sites = [network.names.index(name) for name in "ABCD"]
    target = network.names.index("Y" if kind == "two-tick" else "Z")
    ticks = 2 if kind == "two-tick" else 1
    base = np.array([int(name in "ABCD") for name in network.names], dtype=np.uint8)
    cone = pulse_cone(network, target, sites, base, ticks)
    oracle = (compile_two_tick_checkpoint(network, target, sites, base, target_value=wanted)
              if strategy == "checkpoint" else compile_intervention(cone, len(sites), target_value=wanted,
                                                                      strategy=strategy))
    inputs = np.array(list(product((0, 1), repeat=4)), dtype=np.uint8)[:, ::-1]
    initial = np.repeat(base[None, :], len(inputs), axis=0)
    initial[:, sites] ^= inputs
    current = initial.copy()
    for _ in range(ticks):
        current = network.step(current)
    expected = current[:, target] == wanted
    np.testing.assert_array_equal(expected, reference(network, target, sites, base, ticks, wanted, np.arange(16)))
    witness = structural_witness(cone, 4, wanted)["witness"]
    assert expected[witness]
    physical = inputs @ (1 << np.asarray(oracle.search))
    uniform = Statevector.from_instruction(oracle.amplified(0))
    restored = uniform.evolve(oracle.compute).evolve(oracle.compute.inverse())
    np.testing.assert_allclose(restored.data, uniform.data, atol=1e-12)

    initial_phase = oracle.amplified(0)
    initial_phase.compose(oracle.phase(), inplace=True)
    state = Statevector.from_instruction(initial_phase).data
    np.testing.assert_allclose(state[physical], (1-2*expected.astype(int))/4, atol=1e-12)
    assert abs(np.sum(np.abs(state[physical])**2)-1) < 1e-12
    for rounds in (1, 3):
        state = Statevector.from_instruction(oracle.amplified(rounds)).data
        ideal = np.sin((2*rounds+1)*np.arcsin(np.sqrt(expected.mean())))**2
        assert np.sum(np.abs(state[physical[expected]])**2) == pytest.approx(ideal, abs=1e-12)
        assert abs(np.sum(np.abs(state[physical])**2)-1) < 1e-12


def test_confidence_accepts_every_inverse_branch_and_true_angle():
    pieces = inverse_sine_bounds(.45, .55, 5)
    assert len(pieces) == 5
    assert all(0 <= a <= b <= np.pi/2 for a, b in pieces)
    theta = .4
    rounds = [0, 1, 2, 4]
    hits = [round(100*np.sin((2*r+1)*theta)**2) for r in rounds]
    result = confidence_set(hits, 100, rounds, .05)
    assert any(lo <= np.sin(theta)**2 <= hi for lo, hi in result)
