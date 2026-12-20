"""Render the separate review manuscript, supplement and supervisor slides."""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOCUMENTS = ("benchmarking", "supplement", "supervisor")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sys.executable, str(HERE / "generate.py"), str(output / "evidence")],
        check=True, timeout=120,
    )
    for name in [*(stem + ".tex" for stem in DOCUMENTS), "references.bib"]:
        shutil.copyfile(HERE / name, output / name)
    for stem in DOCUMENTS:
        subprocess.run(
            ["tectonic", "--keep-logs", stem + ".tex"], cwd=output, check=True, timeout=150,
        )


if __name__ == "__main__":
    main()
