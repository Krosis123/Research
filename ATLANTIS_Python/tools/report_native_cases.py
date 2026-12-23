"""Summarize the bounded native GPU and original MATLAB case experiments."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np
from scipy.io import loadmat

from atlantis.basin_trajectories import attractor_id


CASES = {3:"Colorectal control",4:"HCT-116 control"}
PALETTE = {"MATLAB":"#647485","adaptive":"#245aa6","grouped":"#328275","singleton":"#ba6a25"}


def key(states):
    if isinstance(states[0], str):
        states = [list(row) for row in states]
    return attractor_id(states)


def matlab_records(root, reference):
    for path in sorted(root.glob("matlab-case*.run.json")):
        case, size, repeat = map(int,re.fullmatch(r"matlab-case(\d+)-(\d+)-(\d+)\.run\.json",path.name).groups())
        watchdog = json.loads(path.read_text(encoding="utf-8-sig"))
        mat = path.with_name(path.name.replace(".run.json",".mat"))
        if not mat.exists():
            yield dict(record=path.stem,method="MATLAB",case=case,starts=size,repeat=repeat,
                       temperature="cold",status=watchdog["status"],process_seconds=watchdog["process_wall_s"])
            continue
        result = loadmat(mat,squeeze_me=False)
        cold = float(result["end_to_end_cold_seconds"].item())
        times = result["analysis_seconds"].ravel()
        setup = result["setup_seconds"].ravel()
        resolved = result["resolved"].ravel()
        for i,seconds in enumerate(times):
            if not np.isfinite(seconds):
                yield dict(record=path.stem,method="MATLAB",case=case,starts=size,repeat=repeat,
                           temperature=("cold","warm")[i],status=watchdog["status"],process_seconds=watchdog["process_wall_s"])
                continue
            table = result["attractor_tables"][0,i]
            matlab = {key(np.atleast_2d(cell[0]).astype(np.uint8).tolist()): int(round(cell[2].item()*resolved[i]))
                      for cell in table}
            expected = reference.get((case,size))
            match = (matlab==expected) if expected is not None else None
            yield dict(record=path.stem,method="MATLAB",case=case,starts=size,repeat=repeat,
                       temperature=("cold","warm")[i],status="mismatch" if match is False else "complete",
                       analysis_seconds=float(seconds),
                       timing_protocol="analysis-v2",
                       end_to_end_cold_seconds=cold if i==0 else None,reference_agreement=match,
                       end_to_end_warm_seconds=float(seconds+setup[i]) if i==1 else None,
                       unresolved=size-int(resolved[i]), discovered=len(matlab),
                       unmatched_cycles=len(set(matlab)^set(expected)) if match is False else 0,
                       unmatched_counts=sum(matlab[k]!=expected[k] for k in matlab.keys() & expected.keys()) if match is False else 0,
                       process_seconds=watchdog["process_wall_s"] if i==0 else None)


def collect(root):
    rows, reference, sample_cohorts = [], {}, {}
    for path in sorted(root.glob("*.json")):
        if not path.name.startswith(("scale-","extended-","full-","ablation-","condition-","matched-","smoke-native")):
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        for run in record["passes"]:
            summary = {k:v for k,v in run.items() if k!="cycles"}
            summary.update(record=path.stem,method=record["policy"],case=record["case"],
                           condition=record["condition"],starts=record["starts"],
                           replicate=record["replicate"],
                           condition_index=record.get("condition_index",int(re.search(r"case\d+-(\d+)-r",path.stem)[1])
                                                      if re.search(r"case\d+-(\d+)-r",path.stem) else None),
                           timing_protocol=record.get("timing_protocol","pilot"),
                           end_to_end_cold_seconds=record["end_to_end_cold_seconds"] if run["temperature"]=="cold" else None,
                           end_to_end_warm_seconds=run["analysis_seconds"] if run["temperature"]=="warm" else None,
                           calibration_seconds=record["calibration_seconds"],gpu_rules=record["gpu_rules"],
                           groups=record["groups"],packed_groups=record["packed_groups"],
                           peak_width=record["peak_width"],gates=record["gates"],depth=record["depth"],
                           pool_reserved_bytes=record["pool_reserved_bytes"],discovered=len(run["cycles"]))
            rows.append(summary)
            if "control" not in record["condition"].lower() or record["replicate"]!=2 or not run.get("reference_agreement"):
                continue
            model = record["case"],record["starts"]
            cycles = {key(row["states"]):row["sampled_starts"] for row in run["cycles"]}
            if model in reference and reference[model]!=cycles:
                raise RuntimeError(f"Quantum policy ablation changed basin counts: {path.stem}")
            reference[model] = cycles
            if record["starts"]<=16:
                if model[0] not in sample_cohorts or record["starts"]>sample_cohorts[model[0]][0]:
                    sample_cohorts[model[0]] = (record["starts"],run)
    return rows+list(matlab_records(root,reference)),sample_cohorts


def bounds(values):
    return tuple(float(k) for k in np.percentile(values,[25,50,75]))


def group(rows, stage):
    measures = defaultdict(list)
    rows = [r for r in rows if r["method"]=="MATLAB" or
            (r.get("replicate")==2 and "control" in r.get("condition","").lower())]
    current = {(r["case"],r["starts"],r["method"],r["temperature"]) for r in rows if
               r["status"]=="complete" and r.get("timing_protocol")=="analysis-v2" and r.get(stage) is not None}
    for r in rows:
        k = r["case"],r["starts"],r["method"],r["temperature"]
        if r["status"]=="complete" and r.get(stage) is not None and (k not in current or r.get("timing_protocol")=="analysis-v2"):
            measures[k].append(r[stage])
    return measures


def write_output(root, out):
    rows, samples = collect(root)
    out.mkdir(parents=True,exist_ok=True)
    headers = tuple(sorted({k for row in rows for k in row}))
    with (out/"measurements.csv").open("w",newline="",encoding="utf-8") as handle:
        writer = csv.DictWriter(handle,headers)
        writer.writeheader()
        writer.writerows(rows)
    summaries = []
    for boundary in ("analysis_seconds","end_to_end_cold_seconds","end_to_end_warm_seconds"):
        for dimensions, values in sorted(group(rows,boundary).items()):
            q1, median, q3 = bounds(values)
            case,n,method,temperature = dimensions
            summaries.append(dict(case=case,starts=n,method=method,temperature=temperature,boundary=boundary,
                                   median=median,q1=q1,q3=q3,minimum=min(values),maximum=max(values),trials=len(values)))
    (out/"summary.json").write_text(json.dumps(summaries,indent=2)+"\n",encoding="utf-8")
    lines = ["# Original ATLANTIS and native GPU quantum simulation", "",
             "Original MATLAB and native GPU analysis clocks cover synchronous attractor discovery and fate classification. "
             "Cold end-to-end time adds preparation through availability of in-memory results, including GPU calibration and compilation. "
             "Application startup measured by the MATLAB process wrapper is recorded separately. Independent verification follows the timed analysis. "
             "TISON still has no equivalent timed run in the audited distribution.", "",
             "| Case | Starts | Method | Run | Boundary | Trials | Median seconds | IQR seconds |",
             "|---|---:|---|---|---|---:|---:|---:|"]
    for row in summaries:
        lines.append(f"| {CASES[row['case']]} | {row['starts']:,} | {row['method']} | {row['temperature']} | "
                     f"{row['boundary'].removesuffix('_seconds').replace('_',' ')} | {row['trials']} | "
                     f"{row['median']:.3f} | {row['q1']:.3f}–{row['q3']:.3f} |")
    lines.extend(("", "A single observation has no measured run-to-run variability. Censored attempts remain in `measurements.csv` and are omitted from completion medians.",""))
    archive = [row for row in rows if row["method"]=="adaptive" and row["starts"]==10000
               and row.get("replicate") and row["temperature"]=="cold"]
    lines.extend(("## Original 10,000-start cohorts", ""))
    for case,expected in ((3,15),(4,51)):
        panel = [r for r in archive if r["case"]==case]
        complete = [r for r in panel if r["status"]=="complete" and r.get("reference_agreement")]
        lines.append(f"- {CASES[case].removesuffix(' control')} – {len(complete)} of {expected} original cohorts completed with "
                     f"independent agreement. {len(panel)} cohorts have a returned trajectory record.")
    lines.append("")
    (out/"COMPARISON.md").write_text("\n".join(lines),encoding="utf-8")
    with PdfPages(out/"ATLANTIS-Native-GPU-Followup.pdf") as pdf:
        for boundary,title in (("analysis_seconds","Matched analysis time"),("end_to_end_cold_seconds","Cold end-to-end time")):
            fig, axes = plt.subplots(1,2,figsize=(11,5),layout="constrained")
            selected = group(rows,boundary)
            for case, ax in zip(CASES,axes,strict=True):
                for method in ("MATLAB","adaptive","grouped","singleton"):
                    for temperature in (("cold","warm") if boundary=="analysis_seconds" else ("cold",)):
                        pairs = [(n,bounds(v)) for (c,n,m,t),v in sorted(selected.items())
                                 if c==case and m==method and t==temperature]
                        if not pairs:
                            continue
                        x = [v[0] for v in pairs]
                        lows, mids, highs = np.asarray([v[1] for v in pairs]).T
                        ax.errorbar(x,mids,[mids-lows,highs-mids],fmt="o-" if temperature=="cold" else "s--",
                                    label=f"{method} {temperature}",color=PALETTE[method],capsize=3,alpha=.82)
                if boundary=="analysis_seconds":
                    for row in rows:
                        if row["case"]==case and row["method"]=="adaptive" and row["status"]=="censored":
                            ax.plot(row["starts"],row["analysis_seconds"],marker="^",mfc="none",color=PALETTE["adaptive"])
                ax.set(title=CASES[case],xscale="log",yscale="log",xlabel="Archived starts",ylabel="Seconds")
                ax.grid(alpha=.23)
                ax.legend(fontsize=8)
            fig.suptitle(title+" · medians and interquartile ranges",weight="bold")
            pdf.savefig(fig)
            fig.savefig(out/f"{boundary}.png",dpi=165)
            plt.close(fig)
        for case,(starts, sample) in samples.items():
            best = sorted(sample["cycles"],key=lambda r:(-r["sampled_starts"],key(r["states"])))
            fig, ax = plt.subplots(figsize=(10,6),layout="constrained")
            ax.barh(range(len(best)),[row["sampled_starts"] for row in best],color=PALETTE["adaptive"])
            ax.set_yticks(range(len(best)),[f"{key(row['states'])}  {row['fate']}  · p={row['period']}" for row in best],fontsize=8)
            ax.invert_yaxis()
            ax.set(title=f"{CASES[case]} · {starts} archived starts",xlabel="Starts observed in each basin")
            pdf.savefig(fig)
            fig.savefig(out/f"case-{case}-stable-attractor-ids.png",dpi=165)
            plt.close(fig)
        for case in CASES:
            panel = [r for r in archive if r["case"]==case]
            if not panel:
                continue
            names = {r["condition_index"]:r["condition"] for r in panel}
            order = sorted(names,reverse=case==3)
            lookup = {(r["condition_index"],r["replicate"]):r for r in panel}
            data, colors = [], []
            for i in order:
                entries, shades = [], []
                for j in (1,2,3):
                    row = lookup.get((i,j))
                    if row is None:
                        entries.append("No returned result")
                        shades.append("#f0f2f5")
                    elif row["status"]=="complete":
                        entries.append(f"{row['analysis_seconds']:.1f} s  /  {row['discovered']:,}  /  {row['unresolved']}")
                        shades.append("#dbefe9")
                    else:
                        entries.append(f"{row['analysis_seconds']:.1f} s  /  censored")
                        shades.append("#f9e8d7")
                data.append(entries)
                colors.append(shades)
            fig = plt.figure(figsize=(11.7,8.3))
            fig.text(.065,.92,f"{CASES[case].removesuffix(' control')} · full archived cohorts",weight="bold",fontsize=22)
            fig.text(.065,.87,"Each completed cell shows analysis seconds / distinct verified attractors / unresolved starts",fontsize=10)
            ax = fig.add_axes([.39,.17,.54,.61])
            ax.set_axis_off()
            table = ax.table(cellText=data,cellColours=colors,colLabels=["Cohort 1","Cohort 2","Cohort 3"],
                             rowLabels=[names[i] for i in order],cellLoc="center",rowLoc="right",loc="center")
            table.auto_set_font_size(False)
            table.set_fontsize(8)
            table.scale(1,1.25 if case==4 else 1.85)
            for cell in table.get_celld().values():
                cell.set_edgecolor("white")
            fig.text(.065,.08,"Each cohort used 10,000 starts. Completion applies to the 200-update task and preserves any unresolved trajectories.",fontsize=9)
            pdf.savefig(fig)
            fig.savefig(out/f"case-{case}-full-cohorts.png",dpi=165)
            plt.close(fig)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("records",type=Path)
    cli.add_argument("output",type=Path)
    args = cli.parse_args()
    write_output(args.records,args.output)
