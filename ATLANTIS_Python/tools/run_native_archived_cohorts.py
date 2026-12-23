"""Bounded sequential expansion to the original large archived cohorts."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bundle",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("--minutes",type=int,default=48)
    cli.add_argument("--seconds",type=int,default=95)
    args = cli.parse_args()
    if not 1 <= args.minutes <= 60 or not 10 <= args.seconds <= 235:
        cli.error("Use a bounded expansion budget")
    args.output.mkdir(parents=True,exist_ok=True)
    configs = json.loads((args.bundle/"CATALOG.json").read_text(encoding="utf-8"))
    admitted = set()
    for case, seed in ((3,"case3-04-r2"),(4,"case4-03-r2")):
        path = args.output/f"full-{seed}-10000.json"
        if path.exists():
            pilot = json.loads(path.read_text(encoding="utf-8"))["passes"][0]
            if pilot["status"]=="complete" and pilot.get("reference_agreement"):
                admitted.add(case)
    candidates = sorted((c for c in configs if c["case"] in admitted),key=lambda c:(c["replicate"]!=2,c["replicate"],c["case"],c["manifest"]))
    outcomes = []
    worker = Path(__file__).with_name("benchmark_native_cases.py")

    def execute(manifest, dest, starts, seconds, policy):
        try:
            done = subprocess.run([sys.executable,str(worker),str(manifest),str(dest),
                                   "--starts",str(starts),"--seconds",str(seconds),"--policy",policy],
                                  timeout=seconds+15,check=False)
            return "returned" if done.returncode==0 and dest.exists() else f"exit {done.returncode}"
        except subprocess.TimeoutExpired:
            return "worker process timeout"

    for case, seed in ((3,"case3-04-r2"),(4,"case4-03-r2")):
        if case not in admitted:
            continue
        for starts,policy in ((1024,"grouped"),(10000,"grouped"),(10000,"singleton")):
            target = args.output/f"ablation-{seed}-{starts}-{policy}-1.json"
            if not target.exists():
                status = execute(args.bundle/f"{seed}.json",target,starts,105,policy)
                if status!="returned":
                    outcomes.append(dict(manifest=seed+".json",starts=starts,policy=policy,status=status))

    deadline = perf_counter()+60*args.minutes
    for config in candidates:
        stem = Path(config["manifest"]).stem
        if stem in ("case3-04-r2","case4-03-r2"):
            continue
        dest = args.output/f"condition-{stem}-10000.json"
        if dest.exists():
            continue
        if deadline-perf_counter()<args.seconds+15:
            outcomes.append(dict(**config,status="unattempted", reason="aggregate expansion budget"))
            continue
        started = perf_counter()
        status = execute(args.bundle/config["manifest"],dest,10000,args.seconds,"adaptive")
        outcomes.append(dict(**config,status=status,wall_seconds=perf_counter()-started))
        (args.output/"expansion-progress.json").write_text(json.dumps(outcomes,indent=2)+"\n",encoding="utf-8")
    (args.output/"expansion-progress.json").write_text(json.dumps(outcomes,indent=2)+"\n",encoding="utf-8")
    print(f"Expansion studies admitted: {sorted(admitted)}; records: {len(outcomes)}",flush=True)


if __name__=="__main__":
    main()
