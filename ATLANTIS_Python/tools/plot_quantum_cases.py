"""Build the quantum-only case-study report from audited and newly measured JSON."""
from collections import Counter
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.ticker import PercentFormatter
import numpy as np

from atlantis.bnet_landscape import basin_figure
from atlantis.basin_trajectories import attractor_id

INK, BLUE, GREEN, GRAY, AMBER = "#15283b", "#245aa6", "#328275", "#596777", "#ba6a25"
CASES = {1: "Yeast", 2: "MCF-7", 3: "Colorectal", 4: "HCT-116"}
MATLAB = {
    "case1-retry-matlab-deterministic": (1, 0, "Yeast"),
    "case2-0-matlab-deterministic": (2, 0, "MCF-7 control"),
    "case2-7-matlab-deterministic": (2, 7, "MCF-7 triple"),
}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.labelcolor": INK, "text.color": INK,
                     "axes.titleweight": "bold", "figure.facecolor": "white"})


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def page(title, subtitle):
    fig = plt.figure(figsize=(11.7, 8.3))
    fig.text(.065, .952, "ATLANTIS   /   CASE STUDY REPLICATION", color=BLUE, weight="bold", size=10)
    fig.text(.065, .89, title, size=25, weight="bold")
    fig.text(.065, .849, subtitle, size=10, color=GRAY)
    return fig


def caption(fig, message):
    fig.text(.065, .061, message, size=10, color=GRAY, linespacing=1.5)


def save(pdf, out, name, fig):
    pdf.savefig(fig)
    fig.savefig(out/f"{name}.png", dpi=160, facecolor="white")
    plt.close(fig)


def publish(records_dir, previous, out, profile_path=None):
    out.mkdir(parents=True, exist_ok=True)
    records = [dict(load(path), record=path.stem) for path in sorted(records_dir.glob("*.json"))]
    for row in records:
        if row["status"] == "censored" and isinstance(row.get("reference_agreement"), bool):
            row["reference_partial_agreement"] = row["reference_agreement"] if row.get("attractors") else None
            row["reference_agreement"] = None
    profiles = load(profile_path) if profile_path else []
    full = [r for r in records if r["record"].startswith("full-")]
    extra = [r for r in records if r["record"].startswith("extra-")]
    retries = [r for r in records if r["record"].startswith("retry-")]
    pilots = [r for r in records if r.get("pilot_prefix") and r.get("status") == "complete"]
    direct = [r for r in records if r.get("arm", "").startswith("pack") and r.get("circuits")]
    coherent = [r for r in records if r.get("arm") in ("dense", "tensor", "mps")]
    scale = [load(p) for p in sorted((previous/"raw").glob("scale-*-direct.json"))]
    scale = [r for r in scale if r.get("status") == "complete"
             and r.get("classical_regulatory_rule_fallback") == 0 and not r.get("transition_tables_used")]
    with (previous/"benchmark-runs.csv").open(encoding="utf-8-sig", newline="") as handle:
        original = {row["record"]: row for row in csv.DictReader(handle)}
    historical_coherent = [load(previous/"raw"/f) for f in
                           ("coherent-yeast.json", "coherent-mcf7-h10.json", "coherent-mcf7.json")]

    def record_for(case, condition, packed):
        return next((r for r in (full if packed else extra)
                     if r["case"] == case and r["condition_index"] == condition and not r["pilot_prefix"]
                     and r.get("arm") == ("pack12-batch128" if packed else "pack0-batch128")), None)

    def timing(row):
        if row is None:
            return "—"
        if row["status"] != "complete":
            return f'censored @ {row.get("wall_seconds", row["configured_seconds"]):.1f} s'
        return f'{row["wall_seconds"]:.2f} s'

    lines = ["# Original ATLANTIS case studies and GPU quantum simulation", "",
             "The GPU columns time the archived-cohort worker from input loading through independent "
             "verification. Original MATLAB times are recorded cold analysis-stage times on the same laptop. "
             "TISON has no equivalent timed local result in the distribution audited. A dash means unmeasured.", "",
             "| Condition | Original starts | MATLAB analysis | TISON | Strict direct GPU | Packed GPU | Agreement |",
             "|---|---:|---:|---|---:|---:|---|"]
    for key, (case, index, label) in MATLAB.items():
        packed, unpacked = record_for(case,index,True), record_for(case,index,False)
        base = original[key]
        verdict = ("Cycle identities, basin counts and fates" if packed and packed.get("reference_agreement")
                   and packed["status"] == "complete" else "Full comparison unavailable")
        lines.append(f"| {label} | {int(float(base['starts'])):,} | {float(base['cold_s']):.2f} s | Unavailable | "
                     f"{timing(unpacked)} | {timing(packed)} | {verdict} |")
    for case, matlab in ((3, "125 s timeout on archived cohort"), (4, "125 s timeout on AKT cohort")):
        group = [r for r in full if r["case"] == case]
        finished = sum(r["status"] == "complete" for r in group)
        advanced = sum(bool(r.get("completed_cohort_updates")) for r in group)
        agreement = "Completed transitions independently checked" if advanced else "No complete transition in initial sweep"
        lines.append(f"| {CASES[case]} | 10,000 per cohort | {matlab} | Unavailable | Representative bounded arm | "
                     f"{finished}/{len(group)} finished; {advanced} advanced a full update | "
                     f"{agreement} |")
    counts = Counter(r["status"] for r in full)
    lines += ["", f"Full packed runs recorded {counts.get('complete',0)} completed, "
              f"{counts.get('censored',0)} censored and "
              f"{len(full)-counts.get('complete',0)-counts.get('censored',0)} other outcomes across {len(full)} cohorts.",
              "", "The deterministic 201-variable pilots are sampled case replays. Their censored full-cohort rows "
              "do not establish final basin sizes. Coherent fixed-point search and coherent terminal evolution are "
              "separate workloads and have their own results. The original stochastic analyses are outside the "
              "strict circuit trajectory implementation.", ""]
    for case in (1,2):
        packed, unpacked = record_for(case,0,True), record_for(case,0,False)
        if packed and unpacked and packed["status"]==unpacked["status"]=="complete":
            lines.append(f"- {CASES[case]} control workload – packing changed {unpacked['circuits']:,} to "
                         f"{packed['circuits']:,} circuit executions and {unpacked['wall_seconds']:.2f} s to "
                         f"{packed['wall_seconds']:.2f} s in one cold comparison.")
    lines.append("")
    lines += ["Original published deterministic timings used their own hosts. Yeast was reported at 2 s, MCF-7 "
              "with host-specific ceilings of 4–12 s, colorectal at 1,410–3,515 s, and HCT-116 at 1,095–2,662 s. "
              "These measurements have no same-host speedup ratio. See the original replication source audit.", ""]
    if retries:
        lines.append("## Full MCF-7 retry outcomes")
        lines.append("")
        for row in retries:
            agreement = " and matched the reference" if row.get("reference_agreement") and row["status"] == "complete" else ""
            lines.append(f"- {row['condition']} – {row['status']} at {row.get('wall_seconds',0):.2f} s{agreement}.")
        lines.append("")
    split_runs = [row for row in records if row.get("split")]
    if split_runs:
        lines += ["## Cohort-aware group splitting", ""]
        for row in split_runs:
            lines.append(f"- {row['condition']} ({row['starts']:,} starts) – {row['status']}; "
                         f"{row.get('completed_cohort_updates',0)} whole updates and {row.get('circuits',0):,} circuits.")
        lines.append("")
    (out/"PROFESSOR_COMPARISON.md").write_text("\n".join(lines), encoding="utf-8")

    fields = ("record", "case", "condition", "replicate", "starts", "pilot_prefix", "horizon", "arm", "status",
              "configured_seconds", "wall_seconds", "total_seconds", "compilation_seconds", "gpu_seconds",
              "direct_prepare_seconds", "direct_decode_seconds", "transition_verification_seconds", "peak_rss_mib",
              "completed_cohort_updates", "verified_transition_rows", "unresolved_trajectories", "circuits", "gpu_jobs",
              "local_group_instances", "max_wires", "max_submitted_wires", "compiled_gates", "compiled_max_depth",
              "submitted_max_depth", "sampled_gpu_baseline_mib", "sampled_gpu_peak_mib", "sampled_gpu_utilization",
              "reference_agreement", "reference_partial_agreement", "oracle_queries", "stop_reason")
    with (out/"quantum-benchmark.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)
    with (out/"quantum-benchmark.json").open("w", encoding="utf-8") as handle:
        json.dump(dict(attempts=records, same_host_matlab=[original[k] for k in MATLAB],
                       archived_gpu_scaling=scale, archived_coherent_evolution=historical_coherent,
                       first_update_profiles=profiles), handle)

    with PdfPages(out/"ATLANTIS-Quantum-Case-Study-Benchmarks.pdf") as pdf:
        fig = page("Quantum execution against original ATLANTIS",
                   "Same laptop · deterministic trajectories · one cold measurement per arm")
        ax = fig.add_axes([.22,.20,.69,.58])
        ypos = 0
        ticks, names = [], []
        for key, (case, index, label) in MATLAB.items():
            for i, (kind, values, color) in enumerate((
                    ("MATLAB", float(original[key]["cold_s"]), GRAY),
                    ("Unpacked", record_for(case,index,False), GREEN),
                    ("Packed", record_for(case,index,True), BLUE))):
                y = ypos + i*.70
                if isinstance(values, dict) and values.get("status") != "complete":
                    t = values.get("wall_seconds",values.get("configured_seconds",0))
                    ax.scatter(t,y,marker=">",color=AMBER,zorder=3)
                    ax.text(t+1,y,f"  limit {t:.0f}s",va="center",size=8)
                elif values:
                    t = values if isinstance(values,float) else values["wall_seconds"]
                    ax.barh(y,t,.58,color=color)
                    ax.text(t+1,y,f"{t:.2f}s",va="center",size=9)
                else:
                    ax.text(1,y,"unmeasured",va="center",size=8,color=GRAY)
                ticks.append(y)
                names.append(f"{label} · {kind}")
            ypos += 2.55
        ax.set_yticks(ticks,names,fontsize=9)
        ax.invert_yaxis()
        ax.set_xlabel("Elapsed seconds")
        ax.grid(axis="x",alpha=.2)
        ax.set_axisbelow(True)
        ax.set_xlim(right=max(18, ax.get_xlim()[1]*1.13))
        caption(fig, "Original MATLAB uses its cold analysis-stage clock. GPU elapsed time includes data load and independent verification.\n"
                "Equivalent TISON time unavailable. Published runtimes used different hardware and are listed separately.")
        save(pdf,out,"01-original-matlab-comparison",fig)

        fig = page("What the archived cohort runs completed",
                   "Frozen original starts · 200-update horizon · 10-second first pass for each large-model cohort")
        ax = fig.add_axes([.11,.20,.79,.56])
        for i, case in enumerate(CASES):
            group = [r for r in full if r["case"] == case]
            complete = sum(r['status']=="complete" for r in group)
            partial = sum(r['status']!="complete" and bool(r.get("completed_cohort_updates")) for r in group)
            rest = len(group)-complete-partial
            for value, left, color, label in ((complete,0,GREEN,"Finished horizon or all starts resolved"),
                                              (partial,complete,BLUE,"Censored after whole-cohort updates"),
                                              (rest,complete+partial,AMBER,"No whole-cohort update verified")):
                ax.barh(i, value, left=left, color=color, height=.58,label=label if i==0 else None)
                if value:
                    ax.text(left+value+.35 if value<2 else left+value/2,i,str(value),va="center",
                            ha="left" if value<2 else "center",color=INK if value < 2 else "white",weight="bold")
        ax.set(yticks=range(4),yticklabels=CASES.values(),xlabel="Distinct original cohorts")
        ax.invert_yaxis()
        ax.legend(loc="upper right",fontsize=8)
        caption(fig,"Circuit submissions within an unfinished update are real GPU work. They do not certify that update.\n"
                "Unresolved trajectories remain in the denominator. Their terminal fates and basin counts are unknown.")
        save(pdf,out,"02-cohort-completion",fig)

        for case in (2, 3, 4):
            fig = page(f"{CASES[case]} condition matrix",
                       "Each entry reports elapsed seconds, executed cuStateVec circuits and complete cohort updates")
            ax = fig.add_axes([.38,.15,.55,.62])
            ax.set_axis_off()
            sample = [r for r in full if r["case"]==case]
            conds = sorted({r["condition_index"] for r in sample}, reverse=case==3)
            reps = (2,) if case==2 else (1,2,3)
            lookup = {(r["condition_index"],r["replicate"]):r for r in sample}
            data, names, colors = [], [], []
            for cond in conds:
                names.append(next(r["condition"] for r in sample if r["condition_index"]==cond))
                entries, background = [], []
                for rep in reps:
                    r = lookup.get((cond,rep))
                    if not r:
                        entries.append("Pending")
                        background.append("#eff1f3")
                    else:
                        elapsed = r.get("wall_seconds",r.get("configured_seconds",0))
                        circuits = r.get("circuits",0)
                        ticks = r.get("completed_cohort_updates",0)
                        entries.append(f"{elapsed:.1f} s  /  {circuits:,}  /  {ticks}")
                        background.append("#dcefe9" if r["status"]=="complete" else
                                          "#f9e8d7" if r["status"]=="censored" else "#f3d9d4")
                data.append(entries)
                colors.append(background)
            if data:
                table = ax.table(cellText=data,rowLabels=names,cellColours=colors,
                                 colLabels=["Exhaustive 65,536"] if case==2 else [f"Cohort {r}" for r in reps],
                                 cellLoc="center",loc="center",rowLoc="right")
                table.auto_set_font_size(False)
                table.set_fontsize(8 if case==4 else 9)
                table.scale(1,1.35 if case==4 else 1.95)
                for cell in table.get_celld().values():
                    cell.set_edgecolor("white")
            retry_text = ""
            if case == 2 and retries:
                retry_text = "\nPacked-key retry: " + "; ".join(f"{r['condition']} {r['status']} at {r.get('wall_seconds',0):.1f} s"
                                                                for r in retries)
            if case == 4:
                rac = [r for r in split_runs if r["case"]==4 and r["condition_index"]==12]
                if rac:
                    counts = ", ".join(f"{r.get('circuits',0):,}" for r in rac)
                    retry_text = f"\nRAC follow-ups confirmed {counts} GPU circuits across cohorts 1–3, before any complete update."
            caption(fig,"Green marks an experiment that completed the requested horizon or resolved every start earlier. Amber marks a\n"
                    "censored run. Circuits from the final incomplete update count as GPU work but do not validate any state transition."
                    + retry_text)
            save(pdf,out,f"condition-matrix-case-{case}",fig)

        fig = page("Verified quantum basin counts",
                   "Whole-cohort results for small networks · archived prefixes for 201-variable pilots")
        for i, case in enumerate(CASES):
            ax = fig.add_subplot(2,2,i+1)
            if case < 3:
                row = record_for(case,7 if case==2 else 0,True)
                if not row or not row.get("attractors"):
                    row = record_for(case,0,True)
            else:
                row = next((r for r in pilots if r["case"]==case and r["record"].startswith("pilots-")),None)
            ax.set_title(CASES[case] + (f" · {row['starts']:,} starts" if row else ""),loc="left",fontsize=11)
            if not row or not row.get("attractors"):
                ax.text(.5,.5,"No verified cycles available",transform=ax.transAxes,ha="center")
                ax.set_axis_off()
                continue
            items = sorted(row["attractors"],key=lambda a:-a["sampled_starts"])[:12]
            vals = [a["sampled_starts"]/row["starts"] for a in items]
            ax.barh(range(len(items)),vals,color=BLUE)
            ax.set_yticks(range(len(items)),[f"{attractor_id(a['states'])}  {a['fate']} (p={a['period']})"
                                             for a in items],fontsize=7)
            ax.invert_yaxis()
            ax.xaxis.set_major_formatter(PercentFormatter(1))
            ax.set_xlim(0,1)
        fig.subplots_adjust(left=.27,right=.94,top=.78,bottom=.18,hspace=.47,wspace=.78)
        caption(fig,"Bar lengths divide observed basin counts by all starts in the displayed run. Cycle labels agree across views.\n"
                "Biological fate labels use the original archived rules. A 201-variable prefix cannot establish full-cohort fate agreement.")
        save(pdf,out,"03-verified-basin-counts",fig)

        fig = page("MCF-7 biological predictions",
                   "Apoptosis and senescence under the eight original deterministic treatment conditions")
        ax = fig.add_axes([.26,.22,.66,.52])
        conditions = [r for r in full if r["case"]==2]
        ax.set_yticks(range(len(conditions)),[r["condition"] for r in conditions],fontsize=9)
        for j,row in enumerate(conditions):
            paired = next((r for r in retries if r["condition_index"]==row["condition_index"]
                           and r["status"]=="complete"),row)
            for i,(fate,color) in enumerate((("apoptosis",BLUE),("senescence",GREEN))):
                y=j+(.15 if i else -.15)
                expected = sum(count for name,count in row.get("reference_fate_counts",{}).items()
                               if fate in name.lower())/row["starts"]
                ax.scatter(expected,y,s=82,facecolors="none",edgecolors=color,linewidth=1.5,
                           label=f"{fate.title()} reference" if j==0 else None)
                if paired["status"]=="complete":
                    actual = sum(attractor["sampled_starts"] for attractor in paired["attractors"]
                                 if fate in attractor["fate"].lower())/row["starts"]
                    ax.scatter(actual,y,s=27,color=color,label=f"{fate.title()} quantum" if j==0 else None)
            if paired["status"]!="complete":
                ax.text(.97,j,"quantum censored",ha="right",va="center",fontsize=7,color=AMBER)
        ax.set_xlim(-.035,1.035)
        ax.xaxis.set_major_formatter(PercentFormatter(1))
        ax.set_xlabel("Fraction of all 65,536 initial states")
        ax.invert_yaxis()
        ax.grid(axis="x",alpha=.2)
        if conditions:
            ax.legend(loc="upper center",bbox_to_anchor=(.5,-.15),ncol=4,fontsize=8)
        caption(fig,"A filled mark overlapping a reference ring indicates agreement. Labels come from the original fate criteria.\n"
                "These are deterministic model predictions, separate from stochastic analysis and drug-sensitivity experiments.")
        save(pdf,out,"03b-mcf7-fate-agreement",fig)

        fig = page("Runtime, starts and network size",
                   "Direct quantum circuits on RTX 4060 · complete trials and censored attempts kept separate")
        a = fig.add_axes([.10,.24,.36,.50])
        b = fig.add_axes([.57,.24,.35,.50])
        for i, (case,label) in enumerate(CASES.items()):
            q = [r for r in full+pilots if r["case"]==case and r.get("wall_seconds") and r.get("arm")=="pack12-batch128"]
            for status in ("complete", "censored"):
                part = [r for r in q if r["status"]==status]
                if part:
                    a.scatter([r["starts"] for r in part],[r["wall_seconds"] for r in part],
                              marker="o" if status=="complete" else ">", color=[BLUE,GREEN,AMBER,GRAY][i],
                              label=label if status=="complete" else None,alpha=.76)
        a.set(xscale="log",yscale="log",xlabel="Archived starting states",ylabel="Worker wall seconds")
        a.legend(fontsize=8,loc="upper left")
        for r in scale:
            b.scatter(r["n"],r["wall_s"],color=BLUE,s=20+2*r["max_submitted_wires"])
        b.set(xscale="log",yscale="log",xlabel="Boolean variables",ylabel="Worker wall seconds")
        for ax in (a,b):
            ax.grid(alpha=.22)
        a.set_title("Exact case-study conditions",loc="left")
        b.set_title("Archived 8-start × 8-update panel",loc="left")
        caption(fig,"A triangle marks elapsed time at censorship. The right panel is a separate bounded workload. It includes the\n"
                "924-distinct-gene E. coli model at 1,087 Boolean variables. Neither axis represents coherent qubit width.")
        save(pdf,out,"04-runtime-and-scaling",fig)

        fig = page("Circuit cost and sampled GPU memory",
                   "Template gates are compiled once per group; submitted width includes product packing")
        labels = ["Yeast exhaustive","MCF-7 control","MCF-7 triple","Colorectal pilot","HCT-116 pilot"]
        panel = [record_for(1,0,True),record_for(2,0,True),record_for(2,7,True)]
        panel += [next((r for r in pilots if r["case"]==c and r["record"].startswith("pilots-")),None) for c in (3,4)]
        cols = [("max_submitted_wires","Submitted\nwires"),
                ("compiled_gates","Template\ngates"),("compiled_max_depth","Template\ndepth"),
                ("circuits","Circuit\nexecutions"),
                ("sampled_gpu_peak_mib","GPU device peak\nMiB")]
        data = [[str(row.get(key,"—")) if row else "—" for key,_ in cols] for row in panel]
        ax = fig.add_axes([.22,.25,.72,.46])
        ax.set_axis_off()
        table = ax.table(cellText=data,rowLabels=labels,colLabels=[v for _,v in cols],
                         loc="center",cellLoc="center")
        table.scale(1,2.65)
        table.auto_set_font_size(False)
        table.set_fontsize(10)
        for (i,j),cell in table.get_celld().items():
            cell.set_edgecolor("white")
            cell.set_facecolor("#e5eef8" if i==0 else ("#f0f4f8" if i%2 else "white"))
        caption(fig,"Device memory is an NVML sample including the desktop and other allocations. The 4,096 MiB admission cap\n"
                "is independent of the device baseline. Aer must report GPU and cuStateVec on every completed batch.")
        save(pdf,out,"05-circuit-resources",fig)

        fig = page("Packing, batching and fusion",
                   "Matched 128-start prefix ablations · one cold trial per configuration")
        ax = fig.add_axes([.12,.25,.41,.49])
        bx = fig.add_axes([.64,.25,.29,.49])
        marks = ("pack0-batch16","pack0-batch128","pack12-batch16","pack12-batch128")
        for case,color in ((1,BLUE),(2,GREEN)):
            q = [r for r in pilots if r["case"]==case and r.get("condition_index")==0
                 and r.get("pilot_prefix")==128 and r.get("fusion_threshold",0)==0]
            by = {r["arm"]:r for r in q}
            x = [i for i,m in enumerate(marks) if m in by]
            ax.plot(x,[by[marks[i]]["wall_seconds"] for i in x],"o-",label=CASES[case],color=color)
            bx.plot(x,[by[marks[i]]["circuits"] for i in x],"o-",color=color)
        for axes,l in ((ax,"Worker wall seconds"),(bx,"Quantum circuit count")):
            axes.set_xticks(range(4),("0 / 16","0 / 128","12 / 16","12 / 128"))
            axes.set(xlabel="Pack width / batch size",ylabel=l)
            axes.grid(alpha=.22)
        handles, legend = ax.get_legend_handles_labels()
        if handles:
            ax.legend()
        fusion = [r for r in direct if r.get("fusion_threshold")]
        key_ablation = next((r for r in direct if r.get("packed_keys")),None)
        key_text = (f" Packed-key full control: {key_ablation['wall_seconds']:.2f} s."
                    if key_ablation and key_ablation.get("status")=="complete" else "")
        statement = ("Forced fusion: " + ", ".join(f"{CASES[r['case']]} {r.get('gpu_fused_experiments',0):,} fused circuits"
                                                   for r in fusion) + "." if fusion else
                     "Forced fusion result unavailable in this record set.")
        caption(fig, "Packing independent registers preserves each output marginal. Both statevector cost and workspace grow with\n"
                f"the combined width. Fewer circuit launches can help; packing can also make single circuits costlier.\n{statement}{key_text}")
        save(pdf,out,"06-quantum-ablations",fig)

        fig = page("Where the quantum worker spends time",
                   "Matched small cases and verified 201-variable pilots · one cold measurement per arm")
        ax = fig.add_axes([.24,.22,.67,.51])
        labels = ("Yeast · unpacked", "Yeast · packed", "MCF-7 control · unpacked",
                  "MCF-7 control · packed", "Colorectal · four starts", "HCT-116 · four starts")
        stages = (record_for(1,0,False), record_for(1,0,True), record_for(2,0,False), record_for(2,0,True),
                  *[next((r for r in pilots if r["case"]==case and r["record"].startswith("pilots-")),None)
                    for case in (3,4)])
        parts = (("compilation_seconds", GRAY, "Circuit compilation"),
                 ("direct_prepare_seconds", AMBER, "Basis preparation and packing"),
                 ("gpu_seconds", BLUE, "GPU submit and wait"),
                 ("direct_decode_seconds", GREEN, "Readout and state assembly"),
                 ("transition_verification_seconds", "#893e78", "Independent verification"))
        left = np.zeros(len(stages))
        for key,color,label in parts:
            values = np.array([r.get(key,0) if r else 0 for r in stages])
            ax.barh(range(len(stages)),values,left=left,color=color,height=.62,label=label)
            left += values
        other = np.maximum(0,np.array([r.get("wall_seconds",0) if r else 0 for r in stages])-left)
        ax.barh(range(len(stages)),other,left=left,color="#c9d2db",height=.62,label="Loading, planning and tracking")
        ax.set(yticks=range(len(stages)),yticklabels=labels,xlabel="Elapsed seconds")
        ax.invert_yaxis()
        ax.grid(axis="x",alpha=.18)
        ax.legend(loc="upper center",bbox_to_anchor=(.5,-.16),ncol=3,fontsize=8)
        caption(fig,"GPU time includes submission, kernel execution and the wait for results. It cannot be read as isolated kernel time.\n"
                "The 201-variable rows are separate four-start workloads and are never used as full-cohort comparisons.")
        save(pdf,out,"06b-quantum-worker-stages",fig)

        if profiles:
            fig = page("Why large cohorts stress local circuits",
                       "Preflight counts exact distinct input assignments · no Boolean outputs are evaluated")
            ax = fig.add_axes([.10,.26,.82,.47])
            for case, offset in ((3,0),(4,15)):
                subset = [row for row in profiles if row['case']==case]
                indices = np.arange(offset,offset+len(subset))
                ax.scatter(indices,[row['first_update_packed_circuits'] for row in subset],s=14,color=BLUE,
                           label="Original grouping · packed circuits" if case==3 else None)
                if subset and 'projected_instances_after' in subset[0]:
                    ax.scatter(indices,[row['projected_instances_after'] for row in subset],s=14,color=GREEN,
                               label="Selective splitting · unpacked upper bound" if case==3 else None)
            ax.axhline(50_000,color=AMBER,linestyle="--",label="50,000 circuits per run")
            ax.set(xlabel="Original cohort index", ylabel="First-update circuit count")
            ax.set_xticks((7,40),("Colorectal · 15 cohorts","HCT-116 · 51 cohorts"))
            ax.legend(fontsize=9)
            ax.grid(axis="y",alpha=.22)
            followups = [r for r in split_runs if r.get("configured_seconds")==240]
            observed = (" Both 240-second follow-ups were censored before the first complete update."
                        if followups and all(not r.get("completed_cohort_updates") for r in followups) else "")
            caption(fig,"A wide group can need many basis preparations because its support is a union of several target supports.\n"
                    "Splitting leaves the synchronous map intact and can substantially reduce the number of prepared inputs.\n"
                    "First-update counts do not predict completion."+observed)
            save(pdf,out,"08-large-cohort-preflight",fig)

        fig = page("Coherent search and evolution",
                   "Feedback-reduced phase-oracle proposals and archived exact joint-state checks")
        y=.77
        for r in coherent:
            if r["status"]=="complete":
                recovered = r.get("fixed_point_reference_recovered",len(r.get("attractors",[])))
                denom = r.get("fixed_point_reference_total")
                discoveries = f"{recovered}/{denom}" if denom is not None else str(recovered)
                message = (f"{r.get('oracle_queries',0)} oracle queries · {r.get('circuits',0)} proposals · "
                           f"{discoveries} verified attractors · "
                           f"{r.get('max_wires','—')} executed wires · {r.get('wall_seconds',0):.2f} s")
            else:
                message = ("Process exited without a result or verified GPU telemetry" if r["status"]=="no result record"
                           else str(r.get("stop_reason","")))
            if y < .355:
                break
            suffix = " · smoke test" if r.get("starts")==1 else ""
            case = ("MCF-7 triple" if r["condition_index"]==7 else "MCF-7 control") if r["case"]==2 else CASES[r["case"]]
            fig.text(.07,y,f"{case} · {r['arm']} · p={r.get('oracle_period',1)}{suffix}",
                     weight="bold",size=9)
            fig.text(.37,y,message,size=8)
            y-=.035
        fig.text(.07,.31,"Archived phase-verified terminal evolution",weight="bold",size=12)
        for i,r in enumerate(historical_coherent):
            message = (f"{r['wires']} logical wires · {r['horizon']} updates · {r['amplitudes_checked']:,} "
                       f"amplitudes · max error {r['max_amplitude_error']:.2e} · "
                       f"{r['execution']['pool_reserved_bytes']/1048576:.2f} MiB reserved" if r.get("amplitudes_checked")
                       else f"{r['horizon']} updates · work-budget rejection")
            fig.text(.07,.265-i*.042,f"{CASES[r['case']]}    {message}",size=10)
        caption(fig,"Coherent proposal counts cannot be interpreted as sampled basin sizes or exhaustive search. Sparse coherent\n"
                "evolution verifies a joint state. MCF-7 trajectory cycles of period 6 or 7 were outside the coherent period cap.")
        save(pdf,out,"07-coherent",fig)

        for case,index in ((1,0),(2,7),(3,4),(4,3)):
            row = (record_for(case,index,True) if case<3
                   else next((r for r in pilots if r["case"]==case and r["record"].startswith("pilots-")),None))
            if row and row.get("attractors"):
                fig = basin_figure(row)
                save(pdf,out,f"landscape-case-{case}",fig)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("records", type=Path)
    cli.add_argument("previous", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--preflight", type=Path)
    args = cli.parse_args()
    publish(args.records, args.previous, args.output, args.preflight)


if __name__=="__main__":
    main()

