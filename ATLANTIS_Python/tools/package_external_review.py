"""Build a checksum-verified review ZIP from a named Git commit and selected raw results."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

AUDITED = "1d883da"
RELEASE = "atlantis-research-v1.0.0-rc1"
EXCLUDED_SUFFIXES = {".zip", ".rar", ".7z", ".msi", ".exe", ".dll", ".fig", ".pyc", ".pyd"}
CREDENTIALS = re.compile(rb"(?im)(?:github_pat_[0-9a-zA-Z_]{35,}|gh[pousr]_[0-9a-zA-Z]{30,}|"
                         rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----)")


def retain(path):
    if path == "README.md":
        return True
    found = PurePosixPath(path)
    if not path.startswith("ATLANTIS_Python/") or found.suffix.lower() in EXCLUDED_SUFFIXES:
        return False
    if any(part.startswith(".env") or part in {"__pycache__", ".pytest_cache", ".venv", ".git"}
           for part in found.parts):
        return False
    if path.startswith(("ATLANTIS_Python/paper_figures/", "ATLANTIS_Python/results/ibm/")):
        return False
    if path.startswith("ATLANTIS_Python/reference/Toolbox/Results/"):
        return found.name.endswith(("Mapping Results.mat", "Control - Attractor Table.csv",
                                    "Nutlin - Attractor Table.csv"))
    return True


def put(archive, name, data):
    if CREDENTIALS.search(data):
        raise ValueError(f"Potential credential in {name}")
    info = ZipInfo(name, (2026, 12, 4, 0, 0, 0))
    info.compress_type = ZIP_DEFLATED
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data)


def sources(repository, revision):
    check = lambda *cmd: subprocess.check_output(["git", "-C", str(repository), *cmd])
    commit = check("rev-parse", f"{revision}^{{commit}}").decode().strip()
    base = check("rev-parse", f"{AUDITED}^{{commit}}").decode().strip()
    subprocess.run(["git", "-C", str(repository), "merge-base", "--is-ancestor", base, commit],
                   check=True)
    data = check("archive", "--format=zip", commit, "README.md", "ATLANTIS_Python")
    return base, commit, data


def supplement(args):
    for source in sorted(args.figures.glob("*")):
        if source.suffix in {".pdf", ".svg"}:
            yield f"figures/{source.name}", source.read_bytes()
    for source in sorted(args.phase9c_raw.glob("*.json")):
        if re.fullmatch(r"(aer|cuda|classical)-[a-z0-9-]+\.json", source.name):
            data = source.read_bytes()
            json.loads(data)
            yield f"raw/phase9c/{source.name}", data


def build(args):
    base, commit, data = sources(args.repository, args.revision)
    extra = dict(supplement(args))
    if sum(name.startswith("figures/") for name in extra) != 18:
        raise ValueError("Expected all nine figures in PDF and SVG")
    if sum(name.startswith("raw/phase9c/") for name in extra) != 31:
        raise ValueError("Expected 31 Phase 9C raw artifacts, including resource rejections")
    files = {}
    with ZipFile(BytesIO(data)) as original, ZipFile(args.output, "x") as archive:
        def add(name, payload):
            if name in files:
                raise ValueError(f"Repeated archive entry {name}")
            put(archive, name, payload)
            files[name] = dict(sha256=sha256(payload).hexdigest(), bytes=len(payload))

        for name in sorted(original.namelist()):
            if retain(name) and not name.endswith("/"):
                add(name, original.read(name))
        for name, payload in sorted(extra.items()):
            add(name, payload)
        add("START_HERE.md", (
            f"# {RELEASE}\n\n"
            f"Audited baseline: {base}\n\nPackaged commit: {commit}\n\n"
            "Start with the [external review guide](ATLANTIS_Python/docs/EXTERNAL_REVIEW.md). "
            "The project tree includes source, tests, model checksums and original reports. "
            "Raw Phase 9C histories and the figure files are under raw/ and figures/. "
            "See MANIFEST.json and SHA256SUMS for retained paths and their checksums.\n"
        ).encode())

        manifest = dict(release=RELEASE, audited_commit=base, packaged_commit=commit,
                        files=files, omitted="See ATLANTIS_Python/docs/EXTERNAL_REVIEW.md")
        put(archive, "MANIFEST.json", (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode())
        summed = sorted([*files, "MANIFEST.json"])
        index = "\n".join(f"{sha256(archive.read(name)).hexdigest()}  {name}" for name in summed)
        put(archive, "SHA256SUMS", (index + "\n").encode())

    with ZipFile(args.output) as archive:
        assert archive.testzip() is None
        for entry in archive.read("SHA256SUMS").decode().splitlines():
            expected, name = entry.split("  ", 1)
            assert sha256(archive.read(name)).hexdigest() == expected, name
        print(f"{len(archive.namelist())} entries verified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repository", type=Path, default=Path(".."))
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--figures", type=Path, required=True)
    parser.add_argument("--phase9c-raw", type=Path, required=True)
    build(parser.parse_args())


if __name__ == "__main__":
    main()
