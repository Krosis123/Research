"""Create a checksummed research bundle without placing raw archives in Git."""
import argparse
from hashlib import file_digest
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def package(raw, figures, destination):
    root = Path(__file__).resolve().parents[1]
    paths = [(p,f"raw/{p.name}") for p in sorted(raw.iterdir())
             if p.is_file() and (p.suffix==".json"
                                 or p.name.startswith(("matlab-","input-matlab-")) and p.suffix in (".mat",".log")
                                 or p.name.startswith(("graph-","native-resume")) and p.suffix in (".log",".tsv"))]
    paths += [(p,f"report/{p.relative_to(figures).as_posix()}") for p in sorted(figures.rglob("*"))
              if p.is_file() and p.suffix in (".pdf",".png",".csv",".md",".json") and p.stem!="quantum-benchmark"]
    sources = (
        "docs/quantum-case-replication/NATIVE_BATCHING.md", "docs/quantum-case-replication/NATIVE_CHECKPOINT.md",
        "docs/quantum-case-replication/NATIVE_GATE_AUDIT.md", "docs/quantum-case-replication/README.md",
        "docs/quantum-case-replication/NATIVE_PROFESSOR_COMPARISON.md",
        "docs/quantum-case-replication/NATIVE_MATCHED_COMPARISON.md",
        "docs/quantum-case-replication/native-measurements.csv", "docs/quantum-case-replication/native-cohort-audit.json",
        "docs/atlantis-tison-replication/SOURCES.md", "requirements-gpu-tensornet.txt", "requirements-gpu-phase2a.txt",
        "docs/quantum-case-replication/fixed-point-structure.json", "tools/benchmark_native_cases.py",
        "tools/run_native_archived_cohorts.py", "tools/run_matched_matlab_cases.ps1", "tools/benchmark_matlab_cases.m",
        "tools/run_atlantis_matlab_replication.ps1", "tools/replicate_atlantis_cases.py",
        "tools/profile_fixed_point_elimination.py", "tools/profile_native_gate_submission.py",
        "tools/report_native_cases.py", "tools/audit_native_case_results.py", "tools/run_native_resume.sh",
        "tools/package_native_followup.py",
        "tools/benchmark_previous_aer_cases.py", "atlantis/quantum/native_batches.py", "atlantis/quantum/native_schedule.py",
        "tests/test_native_case_partition.py",
    )
    paths += [(root/name,name) for name in sources]
    draft = destination.with_suffix(".partial")
    with ZipFile(draft,"w",ZIP_DEFLATED,compresslevel=5) as archive:
        for path,name in paths:
            archive.write(path,name)
        archive.writestr("SHA256SUMS.txt","\n".join(f"{digest(p)}  {name}" for p,name in paths)+"\n")
    with ZipFile(draft) as archive:
        invalid = archive.testzip()
        if invalid:
            raise RuntimeError(f"Bad archive member {invalid}")
    draft.replace(destination)
    summary = digest(destination)
    destination.with_suffix(".zip.sha256").write_text(f"{summary}  {destination.name}\n",encoding="utf-8")
    print(destination,len(paths),destination.stat().st_size,summary)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("raw",type=Path)
    cli.add_argument("figures",type=Path)
    cli.add_argument("destination",type=Path)
    args = cli.parse_args()
    package(args.raw,args.figures,args.destination)
