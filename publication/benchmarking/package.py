"""Assemble or verify the comparative review archive from pinned inputs."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = "b04767521d99056beb9daf7a04f988975af9b067"
HISTORICAL_SHA = "293f2bc3d3df0c9a22600b6d6a36538989f7c683f4c48fe00526cac36aba7509"
ARTIFACT = "publication/benchmarking/"
DOCUMENTS = ("benchmarking", "supplement", "supervisor")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def digest(data):
    return sha256(data).hexdigest()


def safe_name(name):
    path = PurePosixPath(name)
    return (
        not path.is_absolute() and ".." not in path.parts and "\\" not in name
        and all(":" not in part for part in path.parts)
    )


def include(name):
    path = PurePosixPath(name)
    return (
        safe_name(name) and not name.endswith("/") and ".env" not in path.parts
        and "__pycache__" not in path.parts and "external-models" not in path.parts
        and path.suffix.lower() not in {".zip", ".rar", ".7z", ".exe", ".msi", ".dll", ".sqlite3", ".pyc", ".pem", ".key"}
    )


def git_contents(commit, *selected):
    payload = git("archive", "--format=zip", commit, *selected)
    with ZipFile(BytesIO(payload)) as archive:
        return {name: archive.read(name) for name in archive.namelist() if include(name)}


def collect(commit, historical, build):
    check = subprocess.run(
        ["git", "merge-base", "--is-ancestor", EVIDENCE, commit], cwd=ROOT, check=False
    )
    if check.returncode:
        raise ValueError(f"{commit} does not descend from the evidence commit")
    baseline = historical.read_bytes()
    if digest(baseline) != HISTORICAL_SHA:
        raise ValueError("Historical archive failed SHA-256")
    retained = dict()
    with ZipFile(BytesIO(baseline)) as source:
        for name in source.namelist():
            if not include(name):
                continue
            relative = PurePosixPath(name)
            eligible = (
                name.startswith("raw/phase9c/") and relative.suffix == ".json"
                or name.startswith("ATLANTIS_Python/reference/") and (
                    relative.name in {"LICENSE.txt", "LICENSE"}
                    or relative.name.endswith(("Mapping Results.mat", "Attractor Table.csv"))
                )
                or name in {"ATLANTIS_Python/validation/baseline-python.xml",
                            "ATLANTIS_Python/validation/baseline-ross.xml"}
            )
            if eligible:
                retained[name] = source.read(name)
    if sum(name.startswith("raw/phase9c/") for name in retained) != 31:
        raise ValueError("Historical raw event file count differs from audit")
    retained.update(git_contents(EVIDENCE,
                                "ATLANTIS_Python/atlantis", "ATLANTIS_Python/tools", "ATLANTIS_Python/tests",
                                "ATLANTIS_Python/examples", "ATLANTIS_Python/docs", "ATLANTIS_Python/LICENSE",
                                "ATLANTIS_Python/validation/matlab_*.mat",
                                "ATLANTIS_Python/THIRD_PARTY_NOTICES.md", "ATLANTIS_Python/README.md",
                                "ATLANTIS_Python/pyproject.toml", "ATLANTIS_Python/requirements.txt",
                                "ATLANTIS_Python/requirements-quantum.txt", "ATLANTIS_Python/requirements-integrated.lock.txt",
                                "ATLANTIS_Python/requirements-gpu-phase2a.txt", "ATLANTIS_Python/requirements-gpu-tensornet.txt",
                                "CITATION.cff", "publication/manuscript", "publication/supplementary",
                                "publication/bibliography", "publication/tables", "publication/DECISIONS.md"))
    retained.update(git_contents(commit, ARTIFACT.rstrip("/")))
    for name in DOCUMENTS:
        retained[f"pdf/{name}.pdf"] = (build / f"{name}.pdf").read_bytes()
    for file in sorted((build / "evidence").iterdir()):
        if file.is_file() and file.suffix in {".pdf", ".tex", ".csv", ".json"}:
            retained[f"{ARTIFACT}evidence/{file.name}"] = file.read_bytes()
    retained["START_HERE.md"] = f"""# ATLANTIS comparative benchmarking review

Publication commit {commit}
Evidence commit {EVIDENCE}

- [Manuscript](pdf/benchmarking.pdf) and [supplement](pdf/supplement.pdf)
- [Supervisor presentation](pdf/supervisor.pdf)
- [Human review and document sources](publication/benchmarking/README.md)
- [Second-machine procedure and acceptance checks](publication/benchmarking/SECOND_MACHINE.md)

The package includes the audited regression fixtures, current tested code, original Phase 9C event files and generated evidence. External model exports are available through the pinned retrieval manifest. The original methods-led manuscript is preserved as a separate source. Keep this package under human research review.
""".encode("utf-8")
    return retained


def create(output, commit, historical, build):
    retained = collect(commit, historical, build)
    manifest = dict(publication_commit=commit, evidence_commit=EVIDENCE, historical_release_sha256=HISTORICAL_SHA,
                    entries={name:dict(sha256=digest(data), bytes=len(data)) for name,data in sorted(retained.items())})
    retained["MANIFEST.json"] = (json.dumps(manifest, indent=2)+"\n").encode()
    retained["SHA256SUMS"] = "".join(f"{digest(data)}  {name}\n" for name,data in sorted(retained.items())).encode()
    with ZipFile(output, "x", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for name,data in sorted(retained.items()):
            info=ZipInfo(name,(2026,12,5,0,0,0))
            info.external_attr=0o100644 << 16
            archive.writestr(info,data,compress_type=ZIP_DEFLATED,compresslevel=6)
    output.with_suffix(output.suffix+".sha256").write_text(
        f"{digest(output.read_bytes())}  {output.name}\n",encoding="ascii"
    )
    verify(output)


def verify(path):
    with ZipFile(path) as archive:
        names=archive.namelist()
        if len(set(names))!=len(names) or any(not safe_name(n) for n in names):
            raise ValueError("Unsafe or duplicate ZIP entry")
        checksums={name:sha for sha,name in (
            row.split("  ",1) for row in archive.read("SHA256SUMS").decode("utf-8").splitlines()
        )}
        manifest=json.loads(archive.read("MANIFEST.json"))
        if set(checksums)!=set(names)-{"SHA256SUMS"} or set(manifest["entries"])!=set(names)-{"SHA256SUMS","MANIFEST.json"}:
            raise ValueError("Unlisted archive entries")
        for name,expected in checksums.items():
            data=archive.read(name)
            if digest(data)!=expected:
                raise ValueError(f"Invalid checksum for {name}")
            if name!="MANIFEST.json" and manifest["entries"][name] != dict(sha256=expected,bytes=len(data)):
                raise ValueError(f"Invalid manifest metadata for {name}")
    print(f"{len(names)} entries verified, SHA-256 {digest(path.read_bytes())}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="mode",required=True)
    make=sub.add_parser("create")
    make.add_argument("archive",type=Path)
    make.add_argument("--historical",type=Path,required=True)
    make.add_argument("--build",type=Path,required=True)
    make.add_argument("--commit",default=None)
    check=sub.add_parser("verify")
    check.add_argument("archive",type=Path)
    args=parser.parse_args()
    if args.mode=="verify":
        verify(args.archive)
    else:
        commit=git("rev-parse",args.commit or "HEAD").decode().strip()
        create(args.archive,commit,args.historical,args.build)


if __name__=="__main__":
    main()
