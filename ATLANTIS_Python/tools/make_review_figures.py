"""Generate the nine review figures as editable SVG and vector PDF."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

from audit_research_evidence import plot as plot_rare_basin

BLUE = "#22528D"
TEAL = "#167666"
ORANGE = "#AD501F"
GREY = "#526276"


def rows(directory, name):
    return [json.loads(line) for line in (directory / name).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def save(fig, out, name):
    for suffix in ("svg", "pdf"):
        fig.savefig(out / f"{name}.{suffix}", bbox_inches="tight", pad_inches=.16)
    plt.close(fig)


def diagram(out, name, boxes, arrows, note):
    fig, ax = plt.subplots(figsize=(9, 3.5), layout="constrained")
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.axis("off")
    for text, x, y, color in boxes:
        ax.text(x, y, text, ha="center", va="center", fontsize=10, color=color,
                bbox=dict(boxstyle="round,pad=.55", ec=color, fc="white", lw=1.4))
    for x0, y0, x1, y1 in arrows:
        ax.annotate("", (x1, y1), (x0, y0), arrowprops=dict(arrowstyle="-|>", lw=1.4, color=GREY))
    ax.text(.5, .07, note, ha="center", va="center", fontsize=9, color=GREY)
    save(fig, out, name)


def runtime(docs, out):
    measured = rows(docs, "PHASE10A_COLD.jsonl")
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.6), layout="constrained")
    panels = [
        ("affine20", "Affine period 20", ("reduced_enumeration", "gpu_oracle"), "protocol_seconds"),
        ("sink7", "Synthetic 7-bit sink", ("vector_cpu", "terminal"), "protocol_seconds"),
        ("cancer183", "Cancer model (183 bits)", ("vector_cpu", "cpu_tables", "tables"), "cold_end_to_end_seconds"),
    ]
    labels = {"reduced_enumeration":"Exact enumeration","gpu_oracle":"GPU iterate",
              "vector_cpu":"Vector CPU","terminal":"GPU proposals","cpu_tables":"CPU tables","tables":"GPU tables"}
    for ax, (case, title, arms, key) in zip(axes, panels, strict=True):
        for i, arm in enumerate(arms):
            values = np.array([r[key] for r in measured if r["case"] == case and r["arm"] == arm and key in r])
            q1, median, q3 = np.percentile(values, [25, 50, 75])
            ax.scatter(values, i + np.linspace(-.1, .1, len(values)), s=12, color=GREY, alpha=.38)
            ax.errorbar(median, i, xerr=[[median-q1], [q3-median]], fmt="o", capsize=4,
                        color=TEAL if "CPU" in labels[arm] or arm == "reduced_enumeration" else BLUE)
        ax.set(yticks=range(len(arms)), yticklabels=[labels[a] for a in arms], title=title,
               xscale="log", xlabel="Cold workload time (s)")
        ax.grid(axis="x", alpha=.25)
    save(fig, out, "06-cold-runtime")


def make(docs, out):
    plt.rcParams.update({"svg.fonttype":"none", "pdf.fonttype":42, "font.size":10,
                         "axes.spines.top":False, "axes.spines.right":False})
    diagram(out, "01-architecture", [
        ("Rules, clamps and\nsynchronous semantics", .16, .5, GREY),
        ("CPU trajectories\nor SAT / enumeration", .50, .77, TEAL),
        ("Named local circuits\nplus CPU composition", .50, .50, BLUE),
        ("Reduced global oracle\nand coherent amplification", .50, .23, BLUE),
        ("Original-rule replay\nand fresh CPU audit", .84, .5, TEAL),
    ], [(.30,.53,.37,.74),(.30,.5,.37,.5),(.30,.47,.35,.27),
        (.63,.74,.72,.53),(.63,.5,.72,.5),(.65,.25,.72,.47)],
        "Local transition circuits and global coherent search have different execution contracts.")
    diagram(out, "02-feedback-oracle", [
        ("Condition inputs\nand choose an FVS", .13, .68, GREY),
        ("Unroll feedback\ntrace modulo p", .37, .68, GREY),
        ("Reconstruct DAG and\neliminate exact constraints", .63, .68, TEAL),
        ("Mark exact period\nand uncompute", .88, .68, BLUE),
        ("Expand measured labels and replay full original cycles", .50, .28, TEAL),
    ], [(.24,.68,.27,.68),(.48,.68,.51,.68),(.75,.68,.78,.68),(.88,.54,.64,.32)],
        "Search coordinates count feedback trace variables after reduction. Ancillas are additional.")

    fig, axes = plt.subplots(1, 2, figsize=(8, 3.5), layout="constrained")
    # Values from the audited common-observable yeast table in GPU_PHASE5D_CHECKPOINT.md.
    compilers = ["Full history", "Shared", "Factored"]
    for ax, data, xlabel in zip(axes, [[45,44,38],[1408,2170,7034]], ["Total wires","Compiled CX gates"]):
        ax.barh(compilers, data, color=[GREY, BLUE, TEAL])
        ax.set_xlabel(xlabel)
        ax.invert_yaxis()
        ax.bar_label(ax.containers[0], padding=3)
        ax.set_xlim(0, max(data)*1.22)
    save(fig, out, "03-compiler-resources")

    fig, ax = plt.subplots(figsize=(7, 4), layout="constrained")
    points = rows(docs, "PHASE9A_MATRIX.jsonl")
    colors = {"trace":BLUE, "checkpoint":TEAL, "history":ORANGE}
    markers = {"executed":"o","compiled_only":"s","resource_rejected":"x"}
    for item in points:
        if item["case"] != "shift_ring":
            continue
        for arm in item["rows"]:
            method, status = arm["architecture"], arm["status"]
            if method in colors and arm.get("total_wires") is not None:
                ax.scatter(item["period"], arm["total_wires"], marker=markers[status],
                           color=colors[method], s=54)
    ax.set(xlabel="Target period (rotation controls)", ylabel="Total circuit wires", yscale="log")
    ax.axhline(22, lw=1, ls=":", color=GREY)
    coding = [Line2D([0],[0],color=c,label=k) for k,c in colors.items()]
    statuses = [Line2D([0],[0],color=GREY,marker=m,ls="",label=s.replace("_"," "))
                for s,m in markers.items()]
    ax.legend(handles=coding+statuses, fontsize=8, loc="upper left", ncol=2)
    save(fig, out, "04-coherent-period-scaling")

    fig, ax = plt.subplots(figsize=(7, 3.6), layout="constrained")
    selected = {("affine_4x5",20):"Affine p=20", ("counter6",6):"Counter p=6",
                ("budding-yeast-taoma15",2):"Yeast p=2", ("ring10",10):"Ring p=10"}
    labels = []
    for y, item in enumerate(r for r in rows(docs,"PHASE9B_MATRIX.jsonl")
                              if (r["case"],r["period"]) in selected):
        a = item["rows"]["reduced"]
        lo, hi = a["search_wires"], a["original_trace_bits"]
        ax.hlines(y,lo,hi,color=GREY)
        ax.scatter(hi,y,s=90,facecolors="white",edgecolors=GREY)
        ax.scatter(lo,y,color=BLUE,s=30,zorder=3)
        labels.append(selected[item["case"], item["period"]])
    ax.set(xlabel="Search bits (log₂ of candidate count)", xlim=(0,64), yticks=range(len(labels)), yticklabels=labels)
    ax.legend(handles=[Line2D([0],[0], marker="o",color=GREY,mfc="white",ls="",label="Original trace"),
                       Line2D([0],[0],marker="o",color=BLUE,ls="",label="After elimination")],loc="upper center", bbox_to_anchor=(.5, 1.13), ncol=2)
    save(fig,out,"05-structural-reduction")
    runtime(docs,out)
    for suffix in ("svg","pdf"):
        plot_rare_basin(rows(docs,"PHASE9C_PANEL.jsonl"),out/f"07-rare-basin.{suffix}")

    fig, ax = plt.subplots(figsize=(6.7, 3.3), layout="constrained")
    data = rows(docs, "PHASE9B_TENSOR.jsonl")[0]
    methods = ["Exact reference", "MPS, bond cap 4"]
    values = [100*data["exact"],100*data["approximate"]]
    ax.barh(methods, values, color=[TEAL,ORANGE])
    ax.bar_label(ax.containers[0], labels=[f"{p:.3f}%" for p in values],padding=4)
    ax.set(xlabel="Probability of the selected event (%)", xlim=(0,28))
    ax.invert_yaxis()
    save(fig,out,"08-mps-event-error")

    fig, ax = plt.subplots(figsize=(7.3, 3.7), layout="constrained")
    audits = next(r["audits"] for r in rows(docs,"GPU_FINAL_BIOLOGY_RESULTS.jsonl") if r["fixture"]=="bbm242")
    labels = ["Quantum fixed point","Quantum periods 1–2","SAT periods 1–4","CPU trajectories","Combined"]
    bounds = [100*a["coverage_lower"] for a in audits]
    ax.barh(labels,bounds,color=[BLUE,BLUE,GREY,TEAL,TEAL])
    ax.bar_label(ax.containers[0],labels=[f"{v:.2f}%" for v in bounds],padding=4)
    ax.set(xlabel="Lower limit on captured basin mass (%)",xlim=(0,112))
    ax.invert_yaxis()
    save(fig,out,"09-basin-coverage")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--docs",type=Path,default=Path("docs"))
    args=parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    make(args.docs,args.output)


if __name__ == "__main__":
    main()
