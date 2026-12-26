"""Package full desktop and MATLAB benchmark ledgers with verifiable checksums."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def evidence(records, output, destination):
    files = [(path,"report/"+path.name) for path in sorted(output.iterdir())
             if path.is_file() and path.suffix in (".pdf", ".json", ".csv", ".md")]
    for folder in (records, records/"isolated"):
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if path.is_file() and (path.suffix in (".json", ".log", ".tsv")
                                   or path.suffix==".mat" and path.name.startswith("matlab-")):
                files.append((path,"raw/"+path.relative_to(records).as_posix()))
    root = Path(__file__).resolve().parents[1]
    docs = root/"docs/quantum-case-replication"
    for name in ("V101_VALIDATION.md", "FINAL_VALIDATION.md", "original-source-audit.json",
                 "v101-native-validation.json", "desktop-zip-smoke.json"):
        files.append((docs/name, "reproduction/"+name))
    source_inputs = root/"supplementary"/"03_Supplementary Data"
    audited = json.loads((docs/"original-source-audit.json").read_text(encoding="utf-8"))["source_input_files"]
    for relative, expected in audited.items():
        path = source_inputs/relative
        if digest(path)!=expected:
            raise RuntimeError(f"Original source fingerprint changed: {relative}")
        files.append((path,"original-inputs/"+relative))
    draft = destination.with_suffix(".pending")
    manifest = []
    with ZipFile(draft,"w",compression=ZIP_DEFLATED,compresslevel=1) as archive:
        for path,name in files:
            archive.write(path,name)
            manifest.append(f"{digest(path)}  {name}")
        archive.writestr("SHA256SUMS.txt", "\n".join(manifest)+"\n")
    with ZipFile(draft) as archive:
        if archive.testzip() is not None or len(archive.namelist())!=len(files)+1:
            raise RuntimeError("Evidence archive verification failed")
    draft.replace(destination)
    checksum=digest(destination)
    destination.with_suffix(".zip.sha256").write_text(f"{checksum}  {destination.name}\n",encoding="utf-8")
    print(destination,len(files),checksum)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for field in ("records","output","destination"):
        parser.add_argument(field,type=Path)
    args=parser.parse_args()
    evidence(args.records,args.output,args.destination)
