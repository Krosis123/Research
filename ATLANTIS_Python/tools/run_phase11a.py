"""Run predeclared Phase 11A cases sequentially with a fresh hard timeout."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel",type=Path)
    parser.add_argument("mode",choices=("classical","circuits","gpu"))
    parser.add_argument("output",type=Path)
    parser.add_argument("--only",action="append",default=[])
    args=parser.parse_args()
    panel=json.loads(args.panel.read_bytes())
    tool=Path(__file__).with_name("benchmark_phase11a.py")
    with args.output.open("w",encoding="utf-8") as stream:
        for item in panel["cases"]:
            case=item["id"]
            if args.only and case not in args.only:
                continue
            command=[sys.executable,str(tool),str(args.panel),args.mode,case]
            try:
                run=subprocess.run(command,capture_output=True,text=True,timeout=panel["work_limits"]["max_case_seconds"])
                if run.returncode:
                    row=dict(case=case,mode=args.mode,status="worker_failed",reason=run.stderr[-3000:])
                else:
                    row=json.loads(run.stdout.splitlines()[-1])
            except subprocess.TimeoutExpired:
                row=dict(case=case,mode=args.mode,status="hard_timeout")
            stream.write(json.dumps(row,separators=(",",":"))+"\n")
            stream.flush()
            print(case,row.get("status","recorded"),flush=True)


if __name__=="__main__":
    main()
