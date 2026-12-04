"""Install the reviewed CPU dependency set into a newly created virtual environment."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

APP=Path(__file__).resolve().parents[2]/"ATLANTIS_Python"

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("environment",type=Path)
    parser.add_argument("--install",action="store_true",help="Create the isolated environment and install packages")
    args=parser.parse_args()
    path=args.environment.absolute()
    lock="requirements-integrated.lock.txt" if os.name=="nt" else "requirements.txt"
    if sys.version_info[:2] != (3,12):
        parser.error("Use CPython 3.12 for the CPU review stack")
    if not args.install:
        print(f"CPU dependencies: {APP/lock}, z3-solver==5.4.1.0")
        print(f"Environment target: {path}")
        print(f"Graphviz dot found: {bool(shutil.which('dot'))}")
        return
    if path.exists():
        parser.error("Choose a new environment path")
    venv.EnvBuilder(with_pip=True).create(path)
    python=path/("Scripts/python.exe" if os.name=="nt" else "bin/python")
    subprocess.run([str(python),"-m","pip","install","-r",str(APP/lock),"z3-solver==5.4.1.0"],
                   cwd=APP,timeout=285,check=True)
    subprocess.run([str(python),"-m","pip","check"],timeout=30,check=True)

if __name__=="__main__":
    main()
