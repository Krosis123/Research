"""Check regenerated artifacts, evidence tolerances, and document references."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from math import sqrt
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
PUB = ROOT/"publication"
DOCS = ROOT/"ATLANTIS_Python/docs"

def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def wilson(success, size):
    p, z = success/size, 1.959963984540054
    middle = p + z*z/(2*size)
    delta = z*sqrt(p*(1-p)/size + z*z/(4*size*size))
    denom = 1+z*z/size
    return [max(0., (middle-delta)/denom), min(1., (middle+delta)/denom)]


def check_evidence():
    models = load(DOCS/"REVIEW_MODELS.json")["models"]
    assert len({r["file"] for r in models}) == 9
    assert all(re.fullmatch(r"[0-9a-f]{64}",r["sha256"]) for r in models)
    hashes = {r["file"]:r["sha256"] for r in models}
    phase9d = load(DOCS/"PHASE9D_EVIDENCE.json")["model_sha256_raw_bytes"]
    assert all(digest == hashes[name] for name,digest in phase9d.items() if name in hashes)
    encoding = load(DOCS/"EPIDERMIS2D_THRESHOLD_INPUTS.json")["encoding"]
    assert encoding["model_sha256"] == hashes["big_model.bnet"]
    for line in (DOCS/"PHASE9C_PANEL.jsonl").read_text(encoding="utf-8").splitlines():
        case = json.loads(line)
        if not case["artifact"].startswith("aer-"):
            continue
        for arm in case.get("results",{}).values():
            for metrics in arm.values():
                assert all(abs(x-y)<1e-10 for x,y in zip(
                    metrics["ci95"],wilson(metrics["hits"],metrics["trials"]),strict=True))
    for file in ("docs/PHASE10A_COLD.jsonl","docs/PHASE10A_COLD_SUMMARY.json"):
        assert (DOCS.parent/file).is_file()


def check_references():
    records = load(PUB/"literature/index.json")
    keys = Counter(r["key"] for r in records)
    assert all(n==1 for n in keys.values())
    assert all(r["title"] and r["date"] and r["doi_check"] and r["authors"] for r in records)
    assert all(re.match(r"^10\.\d{4,9}/",r["doi"]) for r in records)
    for file in (PUB/"manuscript").glob("*.tex"):
        src = file.read_text(encoding="utf-8")
        labels = Counter(re.findall(r"\\label\{([^}]+)\}",src))
        assert all(n==1 for n in labels.values())
        assert set(re.findall(r"\\(?:eqref|ref)\{([^}]+)\}",src)) <= labels.keys()
        cited = re.findall(r"\\cite\{([^}]+)\}",src)
        assert set(",".join(cited).split(",")) <= keys.keys()
        assert re.search(r"newcommand\{\\bits\}",src)
        assert all(text in src for text in (r"\BBMSearch",r"\BBMWires",r"\AffineSearch",r"\AffineWires"))


def verify_zip(path):
    with ZipFile(path) as z:
        assert z.testzip() is None
        names = z.namelist()
        assert len(names)==len(set(names))
        entries = z.read("SHA256SUMS").decode().splitlines()
        checked = set()
        for entry in entries:
            digest,name = entry.split("  ",1)
            assert sha256(z.read(name)).hexdigest()==digest,name
            checked.add(name)
        assert checked == set(names)-{"SHA256SUMS"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--logs", type=Path)
    args = parser.parse_args()
    for entry in ("literature/build_library.py","tables/generate.py"):
        cmd = [sys.executable,str(PUB/entry)]
        subprocess.run(cmd + (["--check"] if entry.startswith("tables") else []),check=True)
    check_references()
    check_evidence()
    if args.archive:
        verify_zip(args.archive)
    if args.logs:
        for log in args.logs.glob("*.log"):
            text = log.read_text(encoding="utf-8",errors="replace")
            assert not re.search(r"(?:Citation |Reference ).*undefined|undefined (?:references|citations)",text), log
    print("Publication checks passed")


if __name__ == "__main__":
    main()
