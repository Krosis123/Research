"""Export the original case-study rules and recheck the iMC1010 source edition."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from atlantis import imc1010
from tools.replicate_atlantis_cases import ROOT, load_case, write_bnet

PUBLISHER_WORKBOOK = "8f254873f2f40d566a1a786bb7c506cd5efee5295b1951393387d4f437ff0caa"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    args = parser.parse_args()
    out = args.folder
    for name,case,condition in (("yeast",1,0),("mcf7",2,7),("crc",3,0)):
        model = load_case(case,condition,2,0).model
        fixed = write_bnet(model,out/f"{name}.bnet")
        (out/f"{name}.json").write_text(json.dumps(dict(inputs=fixed))+"\n",encoding="utf-8")
        if name == "crc":
            write_bnet(model,out/"crc-anf.bnet",anf=True)
    workbook = out/"iMC1010v1.xls"
    if not workbook.exists():
        return
    # This isolated audit accepts the publisher's exact XLS edition. The
    # emitted BNET and inputs must still match the independently audited export.
    before = imc1010.WORKBOOK_SHA256
    try:
        imc1010.WORKBOOK_SHA256 = PUBLISHER_WORKBOOK
        original = imc1010.RegulatoryModel.compile(imc1010.read_workbook(workbook))
    finally:
        imc1010.WORKBOOK_SHA256 = before
    evidence = ROOT/"docs"/"distinct-gene-gpu"/"results"
    audit = json.loads((evidence/"source-audit.json").read_text(encoding="utf-8"))
    expected = json.loads((evidence/"glucose-aerobic-config.json").read_text(encoding="utf-8"))
    dest = out/"imc1010"
    dest.mkdir(exist_ok=True)
    bnet = dest/"imc1010v1.bnet"
    actual = dict(inputs=original.export(bnet,audit["environments"]["glucose-aerobic"]["conditions"]))
    if actual != expected or sha256(bnet.read_bytes()).hexdigest() != audit["imported_bnet_sha256"]:
        raise ValueError("Publisher workbook did not reproduce the existing audited BNET and clamps")
    print("Publisher workbook reproduced the audited iMC1010v1 BNET and input configuration.")


if __name__ == "__main__":
    main()
