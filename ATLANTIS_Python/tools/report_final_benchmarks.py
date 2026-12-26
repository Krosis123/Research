"""Summarize original ATLANTIS and exactly matched desktop cuStateVec experiments."""
import argparse
from collections import defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
from textwrap import fill

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np
from scipy.io import loadmat


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def orbit(rows):
    return tuple(sorted(row if isinstance(row,str) else "".join(map(str,row)) for row in rows))


def fate(label):
    return tuple(sorted(piece.strip().casefold() for piece in (label or "unclassified").split("+")))


def gpu_signatures(row):
    return {orbit(a["states"]):(a["sampled_starts"],a["period"],fate(a.get("fate")))
            for a in row["attractors"]}


def cold_gpu(records, key, scale=False):
    if scale:
        paths = [records/f"large-{key}.json"]
    else:
        paths = sorted(records.glob(f"repeat-{key}-*.json"))
        if not paths:
            paths = [records/f"gpu-{key}.json",records/f"gui-{key}-1.json"]
    for path in paths:
        if not path.exists():
            continue
        raw = read(path)
        for row in raw.get("passes", [raw]):
            row["record"] = path.name
            yield row


def matlab_iterations(records, key, initial_hash, expected, original):
    for watchdog in sorted(records.glob(f"matlab-{key}-*.run.json")):
        check = read(watchdog)
        mat_path = watchdog.with_name(watchdog.name.replace(".run.json", ".mat"))
        evidence = dict(record=watchdog.name, watchdog=check["status"],
                        process_seconds=check["process_wall_s"], cpu_peak_mib=check["max_rss_mib"])
        if not mat_path.exists():
            yield {**evidence, "status": {"worker_timeout":"timed out", "out_of_memory":"out of memory"}
                   .get(check["status"], "software compatibility failure"), "temperature":"cold"}
            continue
        data = loadmat(mat_path)
        payload = loadmat(records/f"input-{key}.mat", variable_names=["states"])["states"]
        digest = sha256(payload.astype(np.uint8).tobytes()).hexdigest()
        for index, seconds in enumerate(data["analysis_seconds"].ravel()):
            row = dict(evidence, temperature=("cold","warm")[index])
            if not np.isfinite(seconds):
                row["status"] = ("timed out" if check["status"]=="worker_timeout" else
                                 "out of memory" if check["status"]=="out_of_memory" else "software compatibility failure")
                diagnostic = data.get("message", np.empty(0)).ravel()
                row["diagnostic"] = str(diagnostic[0]) if diagnostic.size else ""
                yield row
                continue
            table = data["attractor_tables"][0,index]
            resolved = int(data["resolved"].ravel()[index])
            observed = {}
            for item in table:
                states = np.atleast_2d(item[0]).astype(np.uint8).tolist()
                count = int(round(item[2].item()*resolved))
                name = item[3].item() if original and len(item)>3 and item[3].size else ""
                observed[orbit(states)] = (count,len(states),fate(name))
            unresolved = len(payload)-resolved
            matches = None if expected is None else (observed,unresolved)==expected
            row.update(status="incorrect result" if matches is False or digest!=initial_hash else "completed",
                       independent_agreement=matches, input_sha256=digest, analysis_seconds=float(seconds),
                       cold_seconds=float(data["end_to_end_cold_seconds"].item()) if not index else None,
                       preparation_seconds=float(data["setup_seconds"].ravel()[index]),
                       verified_orbits=len(observed), unresolved=unresolved)
            yield row


def workload(records, manifest, original):
    data = read(manifest)
    key = manifest.stem
    isolated = (records/"isolated"/f"repeat-{key}-3.json").is_file()
    if isolated:
        records = records/"isolated"
    expected = None
    if original:
        reference = read(manifest.parent/data["reference"]["path"])
        expected = ({orbit(a["states"]):(a["count"],a["period"],fate(a["fate"]))
                     for a in reference["attractors"]},reference["unresolved"])
    gpu = []
    latest = None
    for row in cold_gpu(records,key,not original):
        statuses = {"complete":"completed", "censored":"timed out"}
        status = row.get("comparison_status", statuses.get(row.get("status"), "software compatibility failure"))
        if "batch budget" in (row.get("stop_reason") or ""):
            status = "batch limit"
        completed = status=="completed"
        if "attractors" in row:
            actual = gpu_signatures(row),row["unresolved_trajectories"]
            if completed:
                assert row["initial_sha256"]==data["initial_sha256"]
                assert row.get("model_sha256",data["model"]["sha256"])==data["model"]["sha256"]
                assert row["backend"]=="Native cuStateVec FP64" and row["metadata"]["cuStateVec_enable"]
                assert row["classical_regulatory_rule_fallback"]==0 and not row["transition_tables_used"]
                assert row["updates"]==row["verified_transition_rows"]
                assert len(row["gpu_rules"])==len(data["node_names"])-len(data["fixed_inputs"])
                if (expected if original else latest) is not None:
                    assert actual == (expected if original else latest), key
                latest = actual
        gpu.append(dict(record=row["record"], status=status, temperature=row.get("temperature","cold"),
                        analysis_seconds=row.get("analysis_seconds",0)+row.get("archive_fate_seconds",0)
                        if completed and "archive_fate_seconds" in row else None,
                        cold_seconds=row.get("archive_end_to_end_seconds"),
                        warm_seconds=row.get("wall_seconds") if row.get("temperature")=="warm" else None,
                        preparation_seconds=sum(row.get(k,0.) for k in ("archive_load_seconds","calibration_seconds","compilation_seconds")),
                        verification_seconds=sum(row.get(k,0.) for k in ("transition_verification_seconds","attractor_verification_seconds","archive_agreement_seconds")),
                        gpu_peak_mib=row.get("sampled_gpu_peak_mib"), cpu_peak_mib=row.get("peak_process_rss_mib"),
                        width=row.get("max_wires"), circuits=row.get("circuits"),
                        gates=row.get("compiled_gates"), cx=row.get("compiled_cx"),
                        compiled_max_depth=row.get("compiled_max_depth"),
                        verified_transitions=row.get("verified_transition_rows"),
                        cpu_fallback=row.get("classical_regulatory_rule_fallback"),
                        unresolved=row.get("unresolved_trajectories"),
                        verified_orbits=len(row.get("attractors",[])), diagnostic=row.get("diagnostic",row.get("stop_reason"))))
    matlab = list(matlab_iterations(records,key,data["initial_sha256"],expected if original else latest,original))
    if not matlab and (records/f"input-{key}.log").is_file():
        matlab.append(dict(status="unsupported model", temperature="cold",
                           diagnostic=(records/f"input-{key}.log").read_text(encoding="utf-8-sig").splitlines()[-1]))
    return dict(key=key, condition=data["condition"], case=data["case"], variables=len(data["node_names"]), isolated=isolated,
                starts=data["starts"], source=data.get("provenance"), matlab=matlab, gpu=gpu)


def measured(records, field="analysis_seconds"):
    return [row[field] for row in records if row["status"]=="completed" and row["temperature"]=="cold"
            and row.get(field) is not None]


def timing(records, field="analysis_seconds"):
    values = measured(records,field)
    if not values:
        return records[0]["status"] if records else "Not run"
    q1, q3 = np.percentile(values,[25,75])
    return f"{np.median(values):.2f} s (n={len(values)})" + (f"\nIQR {q1:.2f}-{q3:.2f}" if len(values)>1 else "")


def principal_timing(records, isolated):
    full = measured(records,"cold_seconds") if isolated else []
    return timing(records)+(f"\nFull {np.median(full):.2f} s" if full else "")


def memory_cell(matlab, native):
    def display(value):
        return str(round(value)) if isinstance(value,(int,float)) else "-"

    return (f"RAM {display(matlab.get('cpu_peak_mib'))}/{display(native.get('cpu_peak_mib'))} MiB\n"
            f"VRAM {display(native.get('gpu_peak_mib'))} MiB")


def table_pages(pdf, title, headers, rows, widths, note, max_rows):
    for offset in range(0, len(rows), max_rows):
        fig = plt.figure(figsize=(14,8.6))
        fig.text(.04,.94,title,fontsize=20,weight="bold",color="#18334e")
        fig.text(.04,.895,fill(note,160),fontsize=9,color="#3b4d5f",va="top")
        part = rows[offset:offset+max_rows]
        ax = fig.add_axes([.04,.10,.92,.72])
        ax.set_axis_off()
        spacing = .095 if len(widths)==4 else .054
        weights = [1.] + [1.25 if len(widths)!=4 and any(str(value).count("\n")>1 for value in row) else 1.
                          for row in part]
        height = min(1, spacing*sum(weights))
        table = ax.table(cellText=part, colLabels=headers, colWidths=widths, cellLoc="left",
                         bbox=[0, 1-height, 1, height])
        table.auto_set_font_size(False)
        table.set_fontsize(8)
        for (row,_), cell in table.get_celld().items():
            cell.set_height(weights[row])
            cell.set_edgecolor("white")
            cell.set_facecolor("#19415e" if row==0 else ("#eef3f7" if row%2 else "#f9fbfc"))
            if row==0:
                cell.set_text_props(color="white",weight="bold",ha="left")
        fig.text(.04,.035,"ATLANTIS  |  Deterministic synchronous attractor discovery",fontsize=9,color="#53677c")
        pdf.savefig(fig)
        plt.close(fig)


def write_reports(original, panel, output):
    output.mkdir(parents=True,exist_ok=True)
    (output/"desktop-benchmark-raw-summary.json").write_text(json.dumps(original+panel,indent=2)+"\n", encoding="utf-8")
    by_condition = defaultdict(list)
    for row in original:
        by_condition[row["case"], row["condition"]].append(row)
    original_rows = []
    for (case,label),rows in by_condition.items():
        matlab = [r for row in rows for r in row["matlab"]]
        gpu = [r for row in rows for r in row["gpu"]]
        completions = [next((r for r in row["gpu"] if r["status"]=="completed"),None) for row in rows]
        count = sum(r is not None for r in completions)
        matlab_count = sum(any(r["status"]=="completed" for r in row["matlab"]) for row in rows)
        scores = measured(matlab),measured(gpu)
        ratio = (f"{np.median(scores[0])/np.median(scores[1]):.2f}x"
                 if all(row["isolated"] for row in rows) and len(scores[0])>=3 and len(scores[1])>=3 and all(r.get("independent_agreement") is True
                    for r in matlab if r["status"]=="completed") else "-")
        agreement = "Archived exact" if count==len(rows) else "Partial evidence"
        isolated = all(row["isolated"] for row in rows)
        original_rows.append([f"Case {case}",fill(label,27),rows[0]["variables"],
            f"{rows[0]['starts']:,}"+(f" x {len(rows)}" if len(rows)>1 else ""),
            principal_timing(matlab,isolated),principal_timing(gpu,isolated),ratio,
            agreement,sum(r["unresolved"] for r in completions if r),
            f"GPU {count}/{len(rows)}\nMATLAB {matlab_count}/{len(rows)}"])
    scale_rows = []
    source_labels = {5:"BBM 211",6:"BBM 247",7:"BBM 263",8:"Covert et al.",9:"BBM 252",
                     10:"BBM 243",11:"Maranas group"}
    for row in sorted(panel,key=lambda entry:(entry["case"],entry["starts"])):
        native = row["gpu"][0] if row["gpu"] else {}
        matlab = row["matlab"][0] if row["matlab"] else {}
        memory = memory_cell(matlab,native)
        label = fill(row["condition"],22)+"\n"+source_labels[row["case"]]
        scale_rows.append([label,row["source"]["distinct_genes"] or "Unverified",row["variables"],
            f"{row['starts']:,}",timing(row["matlab"]),timing(row["gpu"]),native.get("width","-"),memory,
            native.get("verified_orbits","-")])
    integrity = [
        ["Source and update semantics","Original weighted sums, ties, truth tables, mutations and fixed inputs",
         "Portable BNET rules, ordered name mapping and hashed inputs","Exact per-rule checks and exhaustive full-state checks for both small models."],
        ["Starting states and cutoff","All original cohorts; 200 synchronous updates", "Same archived state bytes after declared input clamps",
         "Matched model/state hashes. Four unused 201-variable coordinates are fixed at the reporting convention."],
        ["Attractors, fates and basins","MATLAB sorted orbit states and original fate rules", "Rotation-canonical cycles; independent transition replay",
         "Resolved starts and unresolved counts are checked separately. Completed archive outputs match the reference."],
        ["Actual execution","MATLAB deterministic engine", "FP64 cuStateVec X-family gates; CPU assembly and independent checking",
         "Strict GPU coverage, zero CPU regulatory fallback, no cached transition tables or amplitude truncation."],
        ["v1.01 regression panel", "38 source configurations including the 197-variable case",
         "Exact ESOP and staged compilation on native cuStateVec",
         "All 38 completed. Independent replay verified 25,662 synchronous transitions."],
        ["Timing boundary","Preparation and analysis clocks in original worker", "Archive load, compile, analysis, verification and in-memory output clocks",
         "Analysis includes fates and excludes independent replay. Full timing excludes startup and UI. Logs retain failures."],
        ["Published limits","MCF-7 exhaustive stochastic run needed the 128 GB server. BoolNet failed on the larger deterministic workload.",
         "Deterministic circuits and finite-horizon cohorts", "The published stochastic memory constraint concerns a different task."],
        ["TISON","Hosted software from the official distribution", "Same-host GPU measurements on the RTX 4060 laptop",
         "Equivalent executable or published workload timings were unavailable."],
    ]
    tables = (
        ("1. Original ATLANTIS case studies",["Model","Configuration","Boolean\nvariables","Starting states","MATLAB median","GPU median","Speedup","Agreement","Unresolved","Completion"],original_rows,
         [.065,.176,.077,.083,.115,.115,.06,.098,.085,.126],"Cold analysis on full original cohorts. Completion counts cohorts with a result. Ratios use repeated isolated runs with matching outcomes. Full means cold in-memory turnaround, including native verification.",16),
        ("2. Larger biological network scalability",["Model and source","Distinct genes","Boolean\nvariables","Starts","MATLAB time/status","GPU time/status","Width","Peak memory","Verified cycles"], scale_rows,
         [.134,.085,.08,.067,.166,.157,.056,.175,.08],"Common 200-update cutoff. RAM columns give MATLAB/desktop process peaks. VRAM is device-wide. Source hashes and exact settings appear in the model registry and run ledger.",16),
        ("3. Quantum execution integrity",["Criterion","Original ATLANTIS","Desktop Native cuStateVec","Agreement or discrepancy"],integrity,
         [.157,.276,.268,.299],"Original publication and Supplementary Tables S5-S7. DOI 10.1038/s41598-018-22031-3. TISON source review DOI 10.1016/j.jmb.2026.170025.",14),
    )
    with PdfPages(output/"ATLANTIS-Final-Benchmark.pdf") as pdf:
        for title,headers,rows,widths,note,size in tables:
            if title.startswith("3"):
                rows = [[fill(str(value), width) for value,width in zip(row,(24,51,50,56),strict=True)] for row in rows]
            table_pages(pdf,title,headers,rows,widths,note,size)
    with (output/"benchmark-runs.csv").open("w", newline="", encoding="utf-8") as stream:
        flat=[dict(workload=row["key"], variables=row["variables"],starts=row["starts"],method=method,**record)
              for row in original+panel for method in ("matlab","gpu") for record in row[method]]
        writer=csv.DictWriter(stream,sorted({key for row in flat for key in row}))
        writer.writeheader()
        writer.writerows(flat)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("records","original","models","output"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    original = [workload(args.records,p,True) for p in sorted(args.original.glob("case?-??-r?.json"))]
    panel = [workload(args.records,p,False) for p in sorted(args.models.glob("*.json")) if not p.stem.endswith("-provenance")]
    write_reports(original,panel,args.output)


if __name__=="__main__":
    main()
