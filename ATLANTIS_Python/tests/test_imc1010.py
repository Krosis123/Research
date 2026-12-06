import numpy as np
import pytest

from atlantis.bnet import load_bnet
from atlantis.imc1010 import RegulatoryModel, SourceTable, parse
from atlantis.quantum.bnet_engine import _local_plan
from tools.prepare_imc1010 import exhaustive_check
from tools.run_imc1010 import check_source_history
from tools.resume_direct_gpu import packed


def test_source_threshold_grammar_and_comment():
    assert parse('(NOT((PPM2>0) OR (PPM2<0))) /* note */') == ("!", ("|", "ppm2>0", "ppm2<0"))
    assert parse('NOT (pi(e)<0.004E-6 M) AND (ON OR OFF)') == (
        "&", ("!", "pi(e)<0.000000004m"), ("|", "on", "off"))
    with pytest.raises(ValueError, match="parenthesis"):
        parse("(NOT (ON OR OFF)")


def test_exhaustive_import_and_independent_trajectory_verify(tmp_path):
    table = SourceTable({"b0001": "GeneA", "b0002": "GeneB", "b0003": "GeneC"},
                        {"b0001": "ON", "b0002": '(GeneA AND "Sugar mode")',
                         "b0003": "NOT GeneB AND (SYN<0 OR Growth>0)"},
                        {"sugar mode": "(NOT (o2(e)>0))"})
    model = RegulatoryModel.compile(table)
    fixed_atoms = {"o2(e)>0": 0, "syn<0": 0, "growth>0": 1}
    path = tmp_path/"source.bnet"
    with pytest.raises(ValueError, match="explicit Boolean"):
        model.export(path, {})
    inputs = model.export(path, fixed_atoms)
    network = load_bnet(path, inputs=inputs)
    assert exhaustive_check(model, network) == {"exhaustive_assignments": 13, "maximum_local_inputs": 3, "rules": 3}
    default = _local_plan(network)
    kept = _local_plan(network, retain_fixed_controls=True)
    assert default[3]["fixed_input_controls"] == 0
    assert kept[3]["fixed_input_controls"] > 0
    assert not kept[2]
    original = np.array([[network.clamped.get(name, 0) for name in network.names]], dtype=np.uint8)
    next_row = network.step(original)[0]
    assert check_source_history(model, network, [packed(original[0]), packed(next_row)], fixed_atoms) == 3
    next_row[network.names.index("b0002")] ^= 1
    with pytest.raises(RuntimeError, match="original workbook"):
        check_source_history(model, network, [packed(original[0]), packed(next_row)], fixed_atoms)
