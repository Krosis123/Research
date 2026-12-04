"""Run bounded review checks and report exactly which workloads ran."""
import argparse
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT/"ATLANTIS_Python"

def worker(command, out, name, cwd, limit=275):
    start = monotonic()
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", OPENBLAS_NUM_THREADS="1",
               OMP_NUM_THREADS="2", PYTHONPATH=str(APP), CUDA_VISIBLE_DEVICES="0")
    text = ""
    try:
        done = subprocess.run(command, cwd=cwd, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", timeout=limit)
        status = "passed" if done.returncode == 0 else "failed"
        text = done.stdout
    except subprocess.TimeoutExpired as error:
        status = "timeout"
        text = (error.stdout or b"").decode("utf-8", "replace")
    except OSError as error:
        status, text = "unavailable", str(error)
    (out/f"{name}.log").write_text(text,encoding="utf-8")
    return dict(status=status, seconds=monotonic()-start, log=f"{name}.log")


def model_report(path):
    manifest = json.loads((APP/"docs/REVIEW_MODELS.json").read_text(encoding="utf-8"))
    rows = {}
    for model in manifest["models"]:
        source = path/model["file"] if path else None
        digest = sha256(source.read_bytes()).hexdigest() if source and source.is_file() else None
        rows[model["file"]] = dict(status=("missing" if digest is None else
                                          "verified" if digest == model["sha256"] else "mismatch"),
                                  sha256=digest, expected=model["sha256"])
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--models", type=Path)
    parser.add_argument("--gpu-python", type=Path, help="Interpreter on this OS or WSL guest")
    parser.add_argument("--gpu-only", action="store_true", help="Use with the GPU interpreter inside WSL")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    model_status = model_report(args.models.resolve() if args.models else None)
    versions = {d.metadata["Name"]:d.version for d in importlib.metadata.distributions() if d.metadata.get("Name")}
    report = dict(platform=platform.platform(), machine=platform.machine(), processor=platform.processor(),
                  logical_cpus=os.cpu_count(), python=sys.version.split()[0], packages=versions,
                  graphviz=bool(shutil.which("dot")), models=model_status, checks={})
    checks = report["checks"]
    smi = shutil.which("nvidia-smi")
    if smi:
        checks["device"] = worker([smi,"--query-gpu=name,driver_version,memory.total,memory.free",
                                  "--format=csv,noheader,nounits"],out,"device",APP,15)
    else:
        checks["device"] = dict(status="skipped", reason="nvidia-smi unavailable")
    if args.gpu_only:
        checks["regression"] = dict(status="skipped",reason="GPU-only invocation")
    else:
        checks["dependencies"] = worker([sys.executable,"-m","pip","check"],out,"dependencies",APP,30)
        checks["regression"] = worker([sys.executable,"-m","pytest","-q"],out,"regression",APP)
    checks["audit"] = worker([sys.executable,"tools/audit_research_evidence.py","--output",str(out/"audit.json")],
                             out,"audit",APP,90)
    checks["tables"] = worker([sys.executable,str(ROOT/"publication/tables/generate.py"),"--check"],
                              out,"tables",APP,30)
    if args.gpu_python and checks["device"]["status"] == "passed":
        gpu_python = str(args.gpu_python.absolute())
        checks["gpu_parity"] = worker([gpu_python,"tools/validate_aer_gpu.py",str(out/"gpu-parity.json")],
                                       out,"gpu-parity",APP,95)
        command = [gpu_python,"tools/replicate_review_benchmarks.py",str(out/"cold.jsonl"),"--runs","1",
                   "--cases","affine20","sink7"]
        if model_status["cancer183.bnet"]["status"] == "verified":
            command += ["cancer183","--model",str((args.models/"cancer183.bnet").resolve())]
        checks["gpu_benchmarks"] = worker(command,out,"gpu-benchmarks",APP)
        if (out/"cold.jsonl").exists():
            rows = [json.loads(line) for line in (out/"cold.jsonl").read_text(encoding="utf-8").splitlines()]
            expected_arms = 7 if "cancer183" in command else 4
            if len(rows) != expected_arms or any(r["status"] not in {"executed","verified"} for r in rows):
                checks["gpu_benchmarks"]["status"] = "incomplete_or_failed"
            original = json.loads((APP/"docs/PHASE10A_COLD_SUMMARY.json").read_text(encoding="utf-8"))
            report["cold_comparisons"] = []
            for row in rows:
                ref = next(x for x in original if (x["case"],x["arm"]) == (row["case"],row["arm"]))
                timer = "cold_end_to_end_seconds" if row["case"]=="cancer183" else "protocol_seconds"
                report["cold_comparisons"].append(dict(case=row["case"],arm=row["arm"],
                    observed=row.get(timer), reference=ref["timings_s"][timer], status=row["status"]))
    else:
        reason = "GPU interpreter not requested" if not args.gpu_python else "NVIDIA device check unavailable"
        checks["gpu_parity"] = checks["gpu_benchmarks"] = dict(status="skipped", reason=reason)
    (out/"reproduction.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    lines = ["# ATLANTIS reproduction report","",f"Host OS {report['platform']}", ""]
    lines += [f"- {name} | {row['status']} {row.get('reason','')}" for name,row in checks.items()]
    lines += ["", "Original reference was one RTX 4060 WSL2 host. Local success alone is not an independent attestation."]
    for row in report.get("cold_comparisons", []):
        lines.append(f"- {row['case']} / {row['arm']} | observed {row['observed']} s, original median {row['reference']['median']:.4g} s")
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return int(any(r["status"] not in {"passed","skipped"} for r in checks.values())
               or any(r["status"]=="mismatch" for r in model_status.values()))


if __name__ == "__main__":
    raise SystemExit(main())
