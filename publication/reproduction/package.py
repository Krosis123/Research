"""Package the frozen research artifact and publication working files with checksums."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[2]
BASE_SHA="293f2bc3d3df0c9a22600b6d6a36538989f7c683f4c48fe00526cac36aba7509"

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--research-archive",type=Path,required=True)
    parser.add_argument("--build",type=Path,required=True)
    args = parser.parse_args()
    research = args.research_archive.read_bytes()
    if sha256(research).hexdigest()!=BASE_SHA:
        raise ValueError("Phase 10A original archive differs from the audited artifact")
    commit = subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    tracked = subprocess.check_output(
        ["git","archive","--format=zip",commit,"publication","CITATION.cff",".github","README.md"],cwd=ROOT)
    contents = {}
    with ZipFile(BytesIO(tracked)) as git_archive:
        for name in git_archive.namelist():
            if not name.endswith("/"):
                contents[name] = git_archive.read(name)
    contents["research/"+args.research_archive.name] = research
    for name in ("atlantis","supervisor","study_guide","supplement","one_page"):
        contents[f"pdf/{name}.pdf"]=(args.build/"pdf"/f"{name}.pdf").read_bytes()
    figures = list((args.build/"figures").glob("*.pdf")) + list((args.build/"figures").glob("*.svg"))
    if len(figures)!=18:
        raise ValueError("Need the nine SVG/PDF figure pairs")
    for path in figures:
        contents[f"publication/figures/{path.name}"] = path.read_bytes()
    for environment in ("reproduction-local","reproduction-gpu-verified"):
        for name in ("reproduction.json","REPORT.md"):
            contents[f"validation/{environment}/{name}"]=(args.build/environment/name).read_bytes()
    contents["START_HERE.md"]=(
        "# ATLANTIS publication review draft\n\n"
        f"Publication commit {commit}\n\n"
        "Open pdf/atlantis.pdf for the manuscript, pdf/supervisor.pdf for the slides, "
        "and publication/README.md for source documents and the review checklist.\n\n"
        "Extract research/ATLANTIS-Research-1.0.0-rc1.zip separately for audited source, "
        "model manifests and raw records. Extract its ATLANTIS_Python directory beside publication/ "
        "to run the new reproduction and table checks. Keep the embedded archive for provenance.\n"
    ).encode()
    manifest = dict(publication_commit=commit, research_baseline="c4ae7d0", research_sha256=BASE_SHA,
                    entries={name:dict(sha256=sha256(data).hexdigest(),bytes=len(data))
                             for name,data in sorted(contents.items())})
    contents["MANIFEST.json"]=(json.dumps(manifest,indent=2)+"\n").encode()
    index="".join(f"{sha256(data).hexdigest()}  {name}\n" for name,data in sorted(contents.items()))
    contents["SHA256SUMS"]=index.encode()
    with ZipFile(args.output,"x",compression=ZIP_DEFLATED,compresslevel=6) as archive:
        for name,data in sorted(contents.items()):
            archive.writestr(name,data)
    sidecar=args.output.with_suffix(args.output.suffix+".sha256")
    sidecar.write_text(f"{sha256(args.output.read_bytes()).hexdigest()}  {args.output.name}\n",encoding="ascii")
    print(sidecar.read_text(encoding="ascii").strip())


if __name__=="__main__":
    main()
