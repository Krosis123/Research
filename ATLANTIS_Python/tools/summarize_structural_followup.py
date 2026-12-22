"""Verify competitor identities and summarize the bounded structural follow-up."""
from collections import Counter
import json
from pathlib import Path

from tools.attractor_benchmark_panel import DOCS
from tools.summarize_attractor_benchmarks import witnesses


def main():
    directory = DOCS/"structural-followup"
    raw = directory/"raw"
    reference = {}
    for file in (DOCS/"raw").glob("exact-*.jsonl"):
        for line in file.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            if record["status"] in ("complete","unsat","exhausted"):
                context = (record["model_sha256"],record["period"],tuple(sorted(record["fixed_inputs"].items())))
                reference[context] = witnesses(record)
    cases = []
    statuses = Counter()
    checked = set()
    for file in sorted(raw.glob("ext-*.json")):
        if not file.stat().st_size:
            statuses["interrupted_before_result"] += 1
            cases.append(dict(file=file.name,status="interrupted_before_result"))
            continue
        record = json.loads(file.read_text(encoding="utf-8"))
        statuses[f'{record["arm"]}:{record["status"]}'] += 1
        case = dict(file=file.name, **record)
        if "model_sha256" in record:
            context = (record["model_sha256"],record["period"],tuple(sorted(record["fixed_inputs"].items())))
            if context in reference:
                claimed = witnesses(record)
                truth = reference[context]
                assert claimed <= truth, f"Wrong external witness in {file.name}"
                if record["status"] == "complete":
                    assert claimed == truth, f"Different complete witness set in {file.name}"
                    checked.add((record["case"],record["period"],record["arm"]))
                assert record.get("complete_count") in (None,len(truth)), f"Wrong count in {file.name}"
                case["previous_exact_crosscheck"] = True
        cases.append(case)
    simulation = {}
    for file in sorted(raw.glob("*-gpu.json")):
        if file.name.startswith("rare-") or not file.stat().st_size:
            continue
        rec = json.loads(file.read_text(encoding="utf-8"))
        if rec["status"] == "verified_gpu":
            assert rec["amplitude_error"] < 1e-9 and rec["scratch_leakage"] == 0
            simulation[file.stem] = {key:rec[key] for key in (
                "wires","native_gates","complete_support_checked","amplitude_error","wall_seconds")}
            simulation[file.stem]["pool_bytes"] = rec["metadata"]["pool_reserved_bytes"]
            simulation[file.stem]["gate_execution_seconds"] = rec["metadata"]["gate_execution_seconds"]
    model_detail = []
    for file in sorted(raw.glob("rare-*.json")):
        if not file.stat().st_size:
            continue
        record = json.loads(file.read_text(encoding="utf-8"))
        data = record["record"]
        if record["mode"] == "gpu":
            model_detail.append(dict(file=file.name,width=record["variables"],rounds=record["rounds"],
                                     status=data.get("status"),shots=data.get("shots"),hits=data.get("hits"),
                                     first_gpu_s=data.get("first_gpu_s"),staging_budget_mib=record["memory_limit_mib"]))
    summary = dict(external_statuses=dict(statuses),complete_independent_contexts=len(checked),
                   external_records=cases,verified_simulation=simulation,gpu_rare_counts=model_detail)
    (directory/"summary.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"complete_independent_contexts":len(checked),"external":dict(statuses),
                      "gpu_rare_verified":sum(r["status"]=="verified_gpu" for r in model_detail),
                      "coherent_verified":len(simulation)}))


if __name__ == "__main__":
    main()
