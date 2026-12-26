"""Package the desktop case runner and reproducible quantum report outside Git."""
import argparse
from hashlib import file_digest, sha256
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]


def contents(root, prefix, pattern="*"):
    for path in sorted(root.rglob(pattern)):
        if path.is_file() and not any(part.startswith(".") or part == "__pycache__"
                                     for part in path.relative_to(root).parts):
            yield path, f"{prefix}/{path.relative_to(root).as_posix()}"


def create_zip(target, entries):
    checksums = []
    temp = target.with_suffix(".partial")
    with ZipFile(temp, "w", ZIP_DEFLATED, compresslevel=6) as archive:
        for path, name in entries:
            name = name.lstrip("/")
            archive.write(path, name)
            checksums.append(f"{sha256(path.read_bytes()).hexdigest()}  {name}")
        archive.writestr("SHA256SUMS.txt", "\n".join(checksums)+"\n")
    with ZipFile(temp) as archive:
        invalid = archive.testzip()
        if invalid:
            raise ValueError(f"Damaged archive member {invalid}")
    temp.replace(target)
    with target.open("rb") as stream:
        digest = file_digest(stream,"sha256").hexdigest()
    target.with_suffix(".zip.sha256").write_text(f"{digest}  {target.name}\n", encoding="utf-8")
    print(target, len(checksums), target.stat().st_size, digest)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bundle", type=Path)
    cli.add_argument("runs", type=Path)
    cli.add_argument("report", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("verification", type=Path)
    cli.add_argument("--only", choices=("desktop", "evidence"))
    cli.add_argument("--cohorts", action="append", default=[], type=Path,
                     help="Add a directory of sourced benchmark manifests to the desktop chooser")
    args = cli.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    catalog = json.loads((args.bundle/"CATALOG.json").read_text(encoding="utf-8"))
    if len(catalog) != 75:
        raise ValueError("The desktop bundle must contain all 75 original cohorts")
    docs = ROOT/"docs/quantum-case-replication"
    old = ROOT/"docs/atlantis-tison-replication"
    source = [*contents(ROOT/"atlantis", "atlantis"),
              *contents(ROOT/"examples", "examples"), *contents(ROOT/"tests", "tests")]
    source.extend((ROOT/name,name) for name in ("pyproject.toml", "LICENSE", "requirements-gpu-phase2a.txt",
                                                "requirements-gpu-tensornet.txt", "requirements-quantum.txt"))
    source.append((docs/"README.md", "docs/quantum-case-replication/README.md"))
    source.extend((docs/name, f"docs/quantum-case-replication/{name}") for name in
                  ("NATIVE_BATCHING.md", "NATIVE_GATE_AUDIT.md", "FINAL_VALIDATION.md", "V101_VALIDATION.md",
                   "original-source-audit.json", "v101-native-validation.json"))
    source.append((old/"SOURCES.md", "docs/atlantis-tison-replication/SOURCES.md"))
    source.extend((ROOT/"tools"/name, f"tools/{name}") for name in
                  ("run_quantum_cases.py", "plot_quantum_cases.py", "replicate_atlantis_cases.py",
                   "benchmark_native_cases.py", "time_final_desktop.py", "bnet_reference.py"))
    verified = (args.verification,"model-and-cohort-verification.json")
    figures = list(contents(args.report,"report"))
    if args.only != "evidence":
        with TemporaryDirectory() as directory:
            root_readme = Path(directory)/"README.md"
            instructions = (docs/"README.md").read_text(encoding="utf-8")
            for name in ("NATIVE_BATCHING.md", "FINAL_VALIDATION.md", "V101_VALIDATION.md"):
                instructions = instructions.replace(f"({name})", f"(docs/quantum-case-replication/{name})")
            instructions = instructions.replace("(../atlantis-tison-replication/SOURCES.md)",
                                                "(docs/atlantis-tison-replication/SOURCES.md)")
            root_readme.write_text(instructions,encoding="utf-8")
            combined = Path(directory)/"CATALOG.json"
            inputs = [(path,name) for path,name in contents(args.bundle,"case-studies") if path.name!="CATALOG.json"]
            for folder in args.cohorts:
                for path,name in contents(folder,f"case-studies/{folder.name}"):
                    inputs.append((path,name))
                    if path.suffix==".json" and not path.stem.endswith("-provenance"):
                        model = json.loads(path.read_text(encoding="utf-8"))
                        if model.get("schema")=="atlantis-source-cohort-v1":
                            catalog.append(dict(manifest=f"{folder.name}/{path.name}", source_benchmark=True,
                                                case=model["case"], condition=model["condition"], starts=model["starts"],
                                                replicate=model["replicate"]))
            combined.write_text(json.dumps(catalog,indent=2)+"\n",encoding="utf-8")
            create_zip(args.output/"ATLANTIS-Quantum-Case-Study-Desktop.zip",
                       [(root_readme,"README.md"), (combined,"case-studies/CATALOG.json"), *source, *inputs, verified])
    if args.only == "desktop":
        return
    official = [(old/"SOURCES.md", "archived-comparison/SOURCES.md")]
    official.extend((p, f"archived-comparison/raw/{p.name}") for p in sorted((old/"raw").glob("*.json"))
                    if p.name.startswith("coherent-") or p.name.endswith("-direct.json"))
    with TemporaryDirectory() as directory:
        table = Path(directory)/"benchmark-runs.csv"
        with (old/"benchmark-runs.csv").open(encoding="utf-8-sig", newline="") as source_table:
            source_reader = csv.DictReader(source_table)
            with table.open("w", encoding="utf-8", newline="") as target_table:
                filtered = csv.DictWriter(target_table, source_reader.fieldnames)
                filtered.writeheader()
                filtered.writerows(row for row in source_reader if "-matlab-" in row["record"])
        official.append((table,"archived-comparison/benchmark-runs.csv"))
        create_zip(args.output/"ATLANTIS-Quantum-Benchmark-Evidence.zip",
                   [*figures, *contents(args.runs,"raw"), *official, verified,
                    (ROOT/"tools/plot_quantum_cases.py","tools/plot_quantum_cases.py"),
                    (ROOT/"tools/run_quantum_cases.py","tools/run_quantum_cases.py"),
                    (ROOT/"atlantis/bnet_landscape.py","atlantis/bnet_landscape.py"),
                    (docs/"CHECKPOINT.md","CHECKPOINT.md"),
                    (docs/"README.md","REPRODUCE.md")])


if __name__ == "__main__":
    main()
