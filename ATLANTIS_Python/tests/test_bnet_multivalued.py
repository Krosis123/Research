from hashlib import sha256
from types import SimpleNamespace

import numpy as np
import pytest

from atlantis.bnet import load_bnet
from atlantis.basin_trajectories import batch_cycle_details
from atlantis.coverage import Stratum, audit
from atlantis.quantum.bnet_engine import BnetSettings, _encoding, _validate


def model(tmp_path, text, held=None):
    p = tmp_path/"levels.bnet"
    p.write_text(text, encoding="utf-8")
    manifest = dict(model_sha256=sha256(p.read_bytes()).hexdigest(), scheme="van-ham",
                    source="test fixture", threshold_groups=[["L","H"]])
    return load_bnet(p, inputs=held, encoding=manifest), p, manifest


def test_fingerprinted_threshold_metadata_and_laws(tmp_path):
    network, p, metadata = model(tmp_path, "L,L\nH,H\n")
    assert network.metadata["encoding_provenance"]["source"] == "test fixture"
    validate, draw = _encoding(network, "threshold")
    rows = draw(np.random.default_rng(100), 3000)
    assert np.all(rows[:,0]>=rows[:,1])
    counts = np.bincount(rows.sum(axis=1).astype(int))
    assert np.max(np.abs(counts-1000)) < 100
    with pytest.raises(ValueError, match="threshold encoding"):
        validate(np.array([[0,1]],dtype=np.uint8))
    allow, bits = _encoding(network, "boolean")
    assert [0,1] in allow(bits(np.random.default_rng(100), 100)).tolist()
    p.write_text("L,H\nH,H\n",encoding="utf-8")
    with pytest.raises(ValueError, match="fingerprint"):
        load_bnet(p,encoding=metadata)


def test_explicit_fixed_threshold_conditions(tmp_path):
    network, _, _ = model(tmp_path, "L,L\nH,\n", {"H":1})
    _, draw = _encoding(network, "threshold")
    np.testing.assert_array_equal(draw(np.random.default_rng(1), 20),np.ones((20,2)))
    with pytest.raises(ValueError, match="Confidence"):
        _validate(network,BnetSettings(confidence=1.0))


def test_invalid_transition_and_attractor_are_detected(tmp_path):
    network, _, _ = model(tmp_path,"L,0\nH,1\n")
    validate, draw = _encoding(network,"threshold")
    proxy=SimpleNamespace(**vars(network),n=network.n,step=lambda s: validate(network.step(s)),
                          require_resolved_rules=network.require_resolved_rules)
    with pytest.raises(ValueError,match="threshold encoding"):
        batch_cycle_details(proxy,np.array([[0,0]],dtype=np.uint8),4)
    with pytest.raises(ValueError,match="invalid cycle"):
        audit(proxy, [[[0,1]]], [Stratum("threshold",1.,8,1.,draw)], np.random.default_rng(1),
              horizon=4)
