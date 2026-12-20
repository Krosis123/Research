"""Compile the manuscript, supervisor slides and printable reading materials."""
import argparse
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]

def escape(text):
    chars = {"/":r"/\allowbreak{}","&":r"\&","%":r"\%","$":r"\$","#":r"\#","_":r"\_\allowbreak{}","{":r"\{","}":r"\}",
             "~":r"\textasciitilde{}","^":r"\textasciicircum{}","\\":r"\textbackslash{}",
             "≥":r"\(\ge\)","≤":r"\(\le\)","†":r"\(\dagger\)","±":r"\(\pm\)","α":r"\(\alpha\)"}
    return "".join(chars.get(c,c) for c in text)


def inline(line):
    line = re.sub(r'\[([^\]]+)\]\([^)]+\)',r'\1',line)
    pieces = re.split(r'(\*\*[^*]+\*\*|`[^`]+`)',line)
    result = []
    for piece in pieces:
        if piece.startswith("**"):
            result.append(r"\textbf{" + escape(piece[2:-2]) + "}")
        elif piece.startswith("`"):
            result.append(r"\texttt{" + escape(piece[1:-1]).replace(":", r":\allowbreak{}").replace(" ", r" \allowbreak{}") + "}")
        else:
            result.append(escape(piece))
    return "".join(result)


def printable(source, out):
    chunks = [r"\documentclass[11pt]{article}\usepackage[margin=24mm]{geometry}",
              r"\usepackage{hyperref,amsmath}\setlength{\parskip}{5pt}\setlength{\parindent}{0pt}",
              r"\setlength{\emergencystretch}{4em}\begin{document}"]
    for line in source.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            chunks += [r"{\LARGE\bfseries "+inline(line[2:])+r"\par}",r"\medskip"]
        elif line.startswith("## "):
            chunks.append(r"\section*{"+inline(line[3:])+"}")
        elif line.startswith("|"):
            cols = [c.strip() for c in line.strip("|").split("|")]
            if not all(re.fullmatch(r"[-: ]+",c) for c in cols):
                chunks.append(r"\textbf{"+inline(cols[0])+"}. "+inline(". ".join(cols[1:]))+r"\par")
        elif line.startswith("Diagram:"):
            chunks.append(r"\begin{quote}\small "+inline(line.removeprefix("Diagram: ")) + r"\end{quote}")
        else:
            chunks.append(inline(line)+r"\par" if line else "")
    chunks.append(r"\end{document}")
    path = out/(source.stem.lower()+".tex")
    path.write_text("\n".join(chunks),encoding="utf-8")
    return path


def compile_tex(source, out):
    subprocess.run(["tectonic","--keep-logs","--outdir",str(out),source.name],
                   cwd=source.parent,timeout=285,check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True,exist_ok=True)
    for folder, name in (("manuscript","atlantis.tex"),("presentations","supervisor.tex")):
        compile_tex(ROOT/folder/name,out)
    for rel in ("theory/STUDY_GUIDE.md","supplementary/SUPPLEMENT.md","reviewer_questions/ONE_PAGE.md"):
        compile_tex(printable(ROOT/rel,out),out)


if __name__=="__main__":
    main()
