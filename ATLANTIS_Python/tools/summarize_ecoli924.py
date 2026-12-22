"""Cross-check same-cohort runs and regenerate the E. coli benchmark tables."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]/"docs"/"competitive-attractors"/"ecoli924"


def read(path):
    if not path.exists() or not path.stat().st_size:
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def median(values):
    return float(np.median(values))


def trajectory_groups(records, structure):
    timelines = {}
    strata = defaultdict(list)
    for name,row in records:
        if row.get("status")!="passed" or row.get("kind")!="trajectory":
            continue
        context = (row["starts"],row["ticks"])
        trace = (row["cohort_sha256"], row["trajectory_sha256"])
        if timelines.setdefault(context,trace) != trace:
            raise AssertionError(f"Matched cohort disagreement in {name}")
        if row["ticks"]!=5:
            continue
        result = row["result"]
        if result["unresolved"] or len(result["cycles"])!=1 or result["cycles"][0]["period"]!=1:
            raise AssertionError(f"Trajectory result contradicts the certificate in {name}")
        if result["cycles"][0]["starts"] != row["starts"]:
            raise AssertionError(f"Attractor counts miss starts from {name}")
        if row["arm"]=="direct" and structure:
            ceiling = sum(stage["maximum_local_circuit_instances"] for stage in structure["five_tick_pattern_bounds"])
            assert row["local_group_instances"] <= len(row["passes"])*ceiling
        mode = row["arm"]+("-packed" if row["arm"]=="direct" and row["pack"] else "")
        strata[(*context,mode)].append(row)

    table = []
    for (n,ticks,mode),rows in sorted(strata.items()):
        cold = [r["preparation_s"]+r["passes"][0]["seconds"] for r in rows]
        warm = [r["passes"][1]["seconds"] for r in rows if len(r["passes"])>1]
        child_and_parent = [max(r["peak_process_rss_mib"], r.get("child_peak_rss_mib",0.)) for r in rows]
        table.append(dict(method=mode,starts=n,ticks=ticks,repetitions=len(rows),
                          cold_s=median(cold), cold_q25_s=float(np.quantile(cold,.25)),
                          cold_q75_s=float(np.quantile(cold,.75)), warm_s=median(warm) if warm else None,
                          warm_q25_s=float(np.quantile(warm,.25)) if warm else None,
                          warm_q75_s=float(np.quantile(warm,.75)) if warm else None,
                          cold_updates_per_s=n*ticks/median(cold),
                          warm_updates_per_s=n*ticks/median(warm) if warm else None,
                          median_peak_single_process_rss_mib=median(child_and_parent),
                          max_device_used_mib=max((r["gpu_used_peak_mib"] for r in rows
                                                   if r.get("gpu_used_peak_mib") is not None),default=None),
                          max_template_wires=max((r.get("max_wires",0) for r in rows)),
                          max_submitted_wires=max((r.get("max_submitted_wires",0) for r in rows)),
                          submissions_first_pass=median([r["passes"][0]["circuits"] for r in rows]),
                          submissions_second_pass=median([r["passes"][1]["circuits"] for r in rows if len(r["passes"])>1])
                          if warm else None,
                          sampled_resolved=n, sampled_attractors=1))
    return table, len(timelines)


def figures(rows, ablations, destination):
    fig,axes=plt.subplots(1,2,figsize=(10,3.8),layout="constrained")
    for method in sorted({r["method"] for r in rows}):
        subset = sorted((r for r in rows if r["method"]==method), key=lambda r:r["starts"])
        axes[0].plot([r["starts"] for r in subset],[r["cold_s"] for r in subset],"o-",
                     label=method,markersize=4)
        warm = [r for r in subset if r["warm_s"] is not None]
        axes[1].plot([r["starts"] for r in warm],[r["warm_updates_per_s"] for r in warm],"o-",markersize=4)
    axes[0].set(ylabel="Cold method time (s)",yscale="log")
    axes[1].set(ylabel="Warm synchronous updates / s",yscale="log")
    for ax in axes:
        ax.set(xlabel="Matched starting states",xscale="log",xticks=[4,16,64,256,1024,4096],
               xticklabels=["4","16","64","256","1,024","4,096"])
        ax.grid(alpha=.18,which="both")
    axes[0].legend(fontsize=7)
    fig.savefig(destination/"trajectory-scaling.pdf")
    plt.close(fig)
    if ablations:
        fig,ax=plt.subplots(figsize=(10,5),layout="constrained")
        labels = [a["case"].replace("ablation-","").replace("layers-","layered · ") for a in ablations]
        y = np.arange(len(labels))
        ax.scatter([a["template_wires"] for a in ablations],y,label="Unpacked template",color="#31617d")
        ax.scatter([a["submitted_wires"] for a in ablations],y,label="Submitted circuit",color="#a34b32",marker="x")
        ax.set(yticks=y,yticklabels=labels,xlabel="Maximum circuit width (qubits)")
        ax.grid(alpha=.18,axis="x")
        ax.legend()
        fig.savefig(destination/"width-ablation.pdf")
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw",type=Path,default=ROOT/"raw")
    parser.add_argument("--output",type=Path,default=ROOT)
    args = parser.parse_args()
    raw, destination = args.raw, args.output
    destination.mkdir(parents=True,exist_ok=True)
    records = [(p.stem,r) for p in sorted(raw.glob("*.json")) if (r:=read(p))]
    structure = dict(records).get("structure")
    table,checked = trajectory_groups(records,structure)
    ablations = []
    for name,row in records:
        if row.get("status")!="passed":
            continue
        if row.get("kind")=="layers":
            ablations.append(dict(case=name, template_wires=row["max_unpacked"],
                                 submitted_wires=row["max_submitted"], GPU_submissions=row["circuits"]))
        elif row.get("ticks")==1:
            ablations.append(dict(case=name, template_wires=row["max_wires"],
                                 submitted_wires=row["max_submitted_wires"],GPU_submissions=row["circuits"]))
    exact = {name:row for name,row in records if row.get("kind")=="exact"}
    report = dict(statuses=dict(Counter(row.get("status","static_record") for _,row in records)),
                  checked_cohort_horizon_pairs=checked, exact=exact, width_ablations=ablations,
                  trajectory_summary=table,
                  structure_file="raw/structure.json",
                  coherent={name:row for name,row in records if name.startswith(("coherent-","joint-"))},
                  failed={name:row for name,row in records if row.get("status") in (
                      "failed_or_censored","worker_exit_or_timeout")})
    (destination/"summary.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    if table:
        with (destination/"trajectory-summary.csv").open("w",encoding="utf-8",newline="") as out:
            writer=csv.DictWriter(out,fieldnames=list(table[0]))
            writer.writeheader()
            writer.writerows(table)
        figures(table,ablations,destination)
    print(json.dumps({"matched_cohort_horizon_pairs":checked,"statuses":report["statuses"]}))


if __name__=="__main__":
    main()
