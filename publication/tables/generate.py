"""Generate paper tables and traceable numerical assertions from saved runs."""
import argparse
import json
from pathlib import Path
from statistics import median, quantiles

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT/"ATLANTIS_Python/docs"
OUT = ROOT/"publication/tables"


def load(name):
    return [json.loads(line) for line in (DOCS/name).read_text(encoding="utf-8").splitlines() if line]


def row(*fields):
    return " & ".join(map(str,fields)) + r" \\"


def generate():
    raw = load("PHASE10A_COLD.jsonl")
    expected = [("affine20","reduced_enumeration","Exact enumeration"),
                ("affine20","gpu_oracle","GPU iterate and verification"),
                ("sink7","vector_cpu","Vector CPU proposals"), ("sink7","terminal","GPU terminal proposals"),
                ("cancer183","vector_cpu","Vector CPU trajectories"),
                ("cancer183","cpu_tables","CPU-generated tables"),
                ("cancer183","tables","GPU quantum-generated tables")]
    blocks = []
    names = {"affine20":"Affine period 20", "sink7":"Synthetic sink", "cancer183":"Epithelial cancer"}
    for case, arm, label in expected:
        run = [r for r in raw if (r["case"],r["arm"]) == (case,arm)]
        assert sorted(r["repetition"] for r in run) == list(range(1,11))
        assert all(r["status"] in {"verified","executed"} for r in run)
        field = "cold_end_to_end_seconds" if case=="cancer183" else "protocol_seconds"
        values = [r[field] for r in run]
        q1,_,q3 = quantiles(values,n=4,method="inclusive")
        success = ("--" if case!="sink7" else
                   str(sum(r["first_verified_novel"] is not None for r in run))+"/10")
        blocks.append(row(names[case],label,f"{median(values):.4g}",f"{q1:.4g}--{q3:.4g}",success))
    matrix = load("PHASE9B_MATRIX.jsonl")
    affine = next(r for r in matrix if r["case"]=="affine_4x5")["rows"]["reduced"]
    assert affine["status"] == "executed" and affine["device"]=="GPU" and affine["custatevec"]
    bbm = next(r for r in load("GPU_FEEDBACK_ORACLE_RESULTS.jsonl") if r["fixture"]=="bbm242")
    audit = next(r for r in load("GPU_FINAL_BIOLOGY_RESULTS.jsonl") if r["fixture"]=="bbm242")
    yeast = next(r for r in load("GPU_PERIODIC_FEEDBACK_RESULTS.jsonl")
                 if r["fixture"]=="budding-yeast-taoma15" and r["mode"]=="cached")
    for res in yeast["circuits"]:
        assert yeast["native_execution"]
    old = next(r for r in load("PHASE9C_PANEL.jsonl") if r.get("artifact")=="aer-delay-short")
    marks = old["exact_oracle_checks"]["terminal"]
    tensor = load("PHASE9B_TENSOR.jsonl")[0]
    measures=dict(AffineTrace=affine["original_trace_bits"],AffineSearch=affine["search_wires"],
                  AffineWires=affine["total_wires"], AffineMarked=affine["marked_count"],
                  AffineCycles=len(affine["verified_cycles"]), BBMVariables=bbm["variables"],
                  BBMSearch=bbm["feedback_bits"],BBMWires=bbm["direct"]["wires"],
                  BBMHeld=len(audit["audits"][0]["fixed"]),DelayMarked=marks["marked"],
                  DelayKnown=marks["marked_outcomes"]["known"],
                  TensorExact=f'{100*tensor["exact"]:.3f}',TensorCap=f'{100*tensor["approximate"]:.3f}')
    assert measures["AffineSearch"] < measures["AffineWires"]
    assert measures["BBMSearch"] < measures["BBMWires"]
    rows = {
        "cold.tex":"\n".join(blocks)+"\n",
        "evidence.tex":"".join("\\newcommand{\\"+name+"}{"+str(value)+"}\n" for name,value in measures.items()),
        "coverage.tex":"\n".join(row(a["name"],sum(s["samples"] for s in a["strata"]),
                                      f'{100*a["coverage_lower"]:.4f}\\%') for a in audit["audits"])+"\n",
    }
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name,content in generate().items():
        path = OUT/name
        if args.check:
            assert path.read_text(encoding="utf-8") == content, name
        else:
            path.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()
