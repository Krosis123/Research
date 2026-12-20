"""Build the Phase 11B LaTeX tables, CSV evidence and vector figures from saved runs."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from math import asin, ceil, isfinite, log, log1p, sin, sqrt
from pathlib import Path
import re
from statistics import median, quantiles

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "ATLANTIS_Python" / "docs"
HERE = Path(__file__).resolve().parent
METHODS = dict(history="Full history", checkpoint="Checkpoint ANF", adaptive="Adaptive checkpoint",
               trace="Feedback trace", reduced="Reduced trace")
COLORS = dict(history="#27476a", checkpoint="#4290a3", adaptive="#267566", trace="#b96523", reduced="#743f86")
FAMILIES = {"canalyzing", "modular", "dense-elimination"}
COLD = {
    ("affine20", "reduced_enumeration"): "Reduced enumeration",
    ("affine20", "gpu_oracle"): "GPU iterate and validation",
    ("sink7", "vector_cpu"): "Vector CPU proposals",
    ("sink7", "terminal"): "GPU terminal proposals",
    ("cancer183", "vector_cpu"): "Vector CPU trajectory",
    ("cancer183", "cpu_tables"): "Classical local tables",
    ("cancer183", "tables"): "GPU-generated local tables",
}
CASE_LABEL = dict(affine20="Affine period 20", sink7="7-bit sink", cancer183="Epithelial cancer")
RARE_CASES = {
    "sink3": "3-bit sink", "sink7": "7-bit sink", "sink10": "10-bit sink", "sink13": "13-bit sink",
    "delay-short": "Delay, short horizon", "delay-long": "Delay, long horizon", "toggle": "Period-two toggle",
    "modules": "Independent modules", "rossini4": "Rossini4", "giacomantonio5": "Giacomantonio",
    "budding-yeast-taoma15": "Budding yeast", "084": "BBM 084", "133": "BBM 133",
}
SAMPLED = {"adaptive", "permutation", "stratified", "uniform", "vector_cpu"}


def rows(name):
    return [json.loads(line) for line in (DOCS / name).read_text(encoding="utf-8").splitlines() if line]


def obj(name):
    return json.loads((DOCS / name).read_text(encoding="utf-8"))


def texrows(out, name, entries):
    def escape(x):
        return str(x).replace("_", r"\_").replace("%", r"\%").replace("&", r"\&")
    (out / (name + ".tex")).write_text(
        "".join(" & ".join(map(escape, row)) + r" \\" + "\n" for row in entries) + "\\bottomrule\n",
        encoding="utf-8", newline="\n")


def one_round(arm):
    hit = sin(3 * asin(sqrt(arm["marked_fraction"]))) ** 2
    if hit < 1e-14:
        return float("inf")
    repeats = 1 if hit + 1e-14 >= .9 else ceil(log(.1) / log1p(-hit))
    return repeats * sum(arm[k]["gates"] for k in ("preparation", "oracle", "diffusion"))


def pairs(circuits):
    result = []
    for row in circuits:
        if row.get("family") not in FAMILIES or row["marked"] == 0:
            continue
        available = {name: arm for name, arm in row["arms"].items() if arm.get("target_cost") is not None}
        if "reduced" not in available or len(available) < 2:
            continue
        reduced = available.pop("reduced")
        best_name, best = min(available.items(), key=lambda item: (item[1]["target_cost"]["gates"], item[0]))
        one_name, one_best = min(available.items(), key=lambda item: (one_round(item[1]), item[0]))
        trace = available.get("trace")
        result.append(dict(case=row["case"], family=row["family"], best=best_name,
                           reduced=reduced["target_cost"]["gates"], reference=best["target_cost"]["gates"],
                           reduced_rounds=reduced["target_cost"]["rounds"], reference_rounds=best["target_cost"]["rounds"],
                           reduced_calls=reduced["target_cost"]["queries"], reference_calls=best["target_cost"]["queries"],
                           one_best=one_name, one_reduced=one_round(reduced), one_reference=one_round(one_best),
                           trace=None if trace is None else trace["target_cost"]["gates"]))
    return result


def rare_counts(raw):
    result = {}
    for case, label in RARE_CASES.items():
        data = raw["aer-" + case]
        trials = data.get("trials", {})
        budget = data.get("budgets", {})
        if trials:
            assert max(t["proposals"] for t in trials["uniform"]) == 24
        def hit(method, mode, bound):
            found = trials.get(method, [])
            if not found:
                return None
            return (sum(bool(t["first_rare"] and t["first_rare"][mode] <= bound) for t in found), len(found))
        view = {}
        for mode, bound in (("proposal", 24), ("work", 128)):
            cpu = [(hit(a, mode, bound), a) for a in sorted(SAMPLED & trials.keys())]
            best = max(cpu, default=(None, None), key=lambda x: (x[0][0] / x[0][1], x[1]))
            view[mode] = dict(terminal=hit("terminal", mode, bound),
                              return_witness=hit("return_witness", mode, bound),
                              sampled=best[0], sampled_method=best[1])
        result[case] = dict(label=label, budgets=budget, metadata=data, views=view)
    return result


def timing(cold):
    groups = defaultdict(list)
    for row in cold:
        groups[row["case"], row["arm"]].append(row)
    result = []
    assert set(groups) == set(COLD)
    for key, label in COLD.items():
        records = groups[key]
        complete = [r for r in records if r["status"] in {"executed", "verified"}]
        assert sorted(r["repetition"] for r in records) == list(range(1, 11))
        fields = {}
        for field in ["protocol_seconds", "cold_end_to_end_seconds", "process_seconds"]:
            observed = [r[field] for r in complete if field in r]
            if observed:
                assert len(observed) == len(complete)
                q1, mid, q3 = quantiles(observed, n=4, method="inclusive")
                fields[field] = dict(values=observed, median=mid, q1=q1, q3=q3)
        result.append(dict(case=key[0], arm=key[1], label=label, complete=len(complete), total=len(records),
                           novel=sum(r.get("first_verified_novel") is not None for r in complete), fields=fields))
    return result


def count_label(count):
    return f"{count[0]}/{count[1]}" if count is not None else "--"


def evidence(out):
    panel = obj("PHASE11A_PANEL.json")
    circuit = rows("PHASE11A_CIRCUITS.jsonl")
    classical = rows("PHASE11A_CLASSICAL.jsonl")
    assert [x["id"] for x in panel["cases"]] == [x["case"] for x in circuit] == [x["case"] for x in classical]
    arms = [(c, method, arm) for c in circuit for method, arm in c["arms"].items()]
    statuses = {m: Counter(a["status"] for _, name, a in arms if name == m) for m in METHODS}
    paired = pairs(circuit)
    wins = [p for p in paired if p["reduced"] <= .75 * p["reference"]]
    gpu = [(c, m, a) for c, m, a in arms if a["status"] == "gpu_verified"]
    assert all(a["one_iterate"]["device"] == "GPU" and a["one_iterate"]["custatevec"] for _, _, a in gpu)
    approximate, tensor = rows("PHASE9B_TENSOR.jsonl")
    affine_case = next(x for x in rows("PHASE9B_MATRIX.jsonl") if x["case"] == "affine_4x5")
    affine = affine_case["rows"]["reduced"]
    rheumatoid = next(x for x in rows("GPU_FEEDBACK_ORACLE_RESULTS.jsonl") if x["fixture"] == "bbm242")
    audits = next(x for x in rows("GPU_FINAL_BIOLOGY_RESULTS.jsonl") if x["fixture"] == "bbm242")
    threshold = obj("PHASE8D_VALIDATION.json")
    epidermis = threshold["gpu_discovery"]
    fresh = threshold["fresh_audit"]
    audit_stratum = fresh["strata"][0]
    rare_raw = {x["artifact"]: x for x in rows("PHASE9C_PANEL.jsonl")}
    rare = rare_counts(rare_raw)
    delay = rare_raw["aer-delay-short"]["exact_oracle_checks"]["terminal"]
    qiga = rows("PHASE11A_QIGA.jsonl")
    timings = timing(rows("PHASE10A_COLD.jsonl"))
    contrast = next(c["arms"] for c in circuit if c["case"] == "dense-elimination-4-p3")
    yeast = next(c["arms"] for c in circuit if c["case"] == "budding-yeast-taoma15-p2")
    glm = [r for r in classical if r["affine"]["status"] == "exact_affine"]
    test_log = (HERE / "regression.txt").read_text(encoding="utf-8")
    regression = int(re.search(r"(\d+) passed", test_log)[1])

    measures = dict(
        Tested=regression, Cases=len(circuit), Heldout=sum(c["family"] in FAMILIES for c in circuit),
        Networks=len({(c["family"], c["seed"]) for c in panel["cases"] if c["family"] in FAMILIES}),
        Positive=len(paired), Improved=len(wins), Tied=sum(p["reduced"] == p["reference"] for p in paired),
        ZeroWins=sum(p["reference_rounds"] == p["reduced_rounds"] == 0 for p in wins),
        OneWins=sum(p["one_reduced"] < p["one_reference"] for p in paired),
        TracePairs=sum(p["trace"] is not None for p in paired),
        TraceWins=sum(p["trace"] is not None and p["reduced"] < p["trace"] for p in paired),
        MedianRatio=f'{median(p["reduced"]/p["reference"] for p in paired):.2f}',
        Compiled=sum("oracle" in a for _, _, a in arms), ArmCount=len(arms),
        GpuArms=len(gpu), GpuCases=len({c["case"] for c, _, _ in gpu}),
        MaxGpu=max(a["total_wires"] for _, _, a in gpu),
        MaxReduced=max(a["total_wires"] for _, m, a in gpu if m == "reduced"),
        GpuMinMs=f'{1000*min(a["one_iterate"]["gpu_s"] for _, _, a in gpu):.2f}',
        GpuMaxMs=f'{1000*max(a["one_iterate"]["gpu_s"] for _, _, a in gpu):.2f}',
        PeakGpuMiB=max(a["one_iterate"]["gpu_used_peak_mib"] for _, _, a in gpu),
        GpuError=f'{1e16*max(a["one_iterate"]["max_probability_error"] for _, _, a in gpu):.2f}',
        PhaseError=f'{1e16*max(a["phase"]["max_phase_amplitude_error"] for _, _, a in gpu):.2f}',
        Witnesses=sum(len(c["sat"]["full"]["cycles"]) for c in classical),
        Proofs=sum(c["sat"]["full"]["certificate"]["status"] == "rup_verified" for c in classical),
        Unsat=sum(c["sat"]["full"]["status"] == "unsat" for c in classical),
        LiftCases=sum(c["lift"]["status"] == "checked" for c in classical),
        LiftAssignments=sum(c["lift"].get("labels", 0) for c in classical), AffineControls=len(glm),
        AffineN=affine_case["variables"], AffinePeriod=affine_case["period"],
        AffineTrace=affine["original_trace_bits"], AffineSearch=affine["search_wires"],
        AffineWires=affine["total_wires"], AffineMarked=affine["marked_count"], AffineOrbits=len(affine["verified_cycles"]),
        DenseBefore=contrast["adaptive"]["total_wires"], DenseAfter=contrast["reduced"]["total_wires"],
        DenseSearch=contrast["reduced"]["search_wires"],
        DenseBeforeCX=contrast["adaptive"]["oracle"]["cx"], DenseAfterCX=contrast["reduced"]["oracle"]["cx"],
        YeastWidth=yeast["reduced"]["total_wires"], YeastTraceCX=yeast["trace"]["oracle"]["cx"],
        YeastReducedCX=yeast["reduced"]["oracle"]["cx"],
        DelayMarked=delay["marked"], DelayKnown=delay["marked_outcomes"]["known"],
        DelayStarts=1 << rare_raw["aer-delay-short"]["search_wires"],
        TensorExact=f'{100*approximate["exact"]:.3f}', TensorCap=f'{100*approximate["approximate"]:.3f}',
        QigaCases=len(qiga), QigaHits=sum(x["produced_label"] is not None for x in qiga),
        BBMVariables=rheumatoid["variables"], BBMHeld=len(audits["held_inputs"]),
        BBMWires=rheumatoid["direct"]["wires"], BBMSearch=rheumatoid["feedback_bits"],
        SkinBits=len(threshold["bit_order"]), SkinComponents=threshold["encoding"]["reference_ranges"]["variable_count"],
        SkinHeld=len(threshold["held_inputs"]), SkinRules=len(epidermis["gpu_rules"]),
        SkinFallback=len(epidermis["cpu_rules"]), SkinCircuits=epidermis["circuits"], SkinWires=epidermis["max_wires"],
        SkinStarts=len(epidermis["transient_lengths"]), SkinNovel=threshold["prior_audit_unknown"],
        SkinSeen=len(epidermis["attractors"]), SkinFrozen=len(threshold["frozen_cycles"]),
        SkinAudit=audit_stratum["samples"], SkinSuccess=audit_stratum["success"],
        SkinHorizon=fresh["horizon"], SkinBound=f'{100*fresh["coverage_lower"]:.6f}',
        SkinRuntime=f'{epidermis["total_seconds"]:.3f}',
        EnumMin=f'{1000*min(c["original_rule_enumeration_s"] for c in classical):.2f}',
        EnumMax=f'{1000*max(c["original_rule_enumeration_s"] for c in classical):.2f}',
        ColdProcesses=sum(x["total"] for x in timings),
        ColdSinkGpu=next(count_label([t["novel"],t["total"]]) for t in timings if t["arm"]=="terminal"),
        ColdSinkCpu=next(count_label([t["novel"],t["total"]]) for t in timings if t["case"]=="sink7" and t["arm"]=="vector_cpu"),
    )
    assert all(arm["status"] == "exhaustive_reference_agreement" for arm in qiga)
    assert all(t["total"] == 10 for t in timings)
    (out / "numbers.tex").write_text("".join(fr"\newcommand{{\{key}}}{{{value}}}" + "\n"
                                               for key, value in measures.items()), encoding="utf-8", newline="\n")
    texrows(out, "status", ((label, sum(s.get(x,0) for x in ("compiled","gpu_verified","cpu_phase_verified")),
                             s["gpu_verified"], s["cpu_phase_verified"], s["guarded"], s["classically_resolved"])
                            for m, label in METHODS.items() for s in (statuses[m],)))
    texrows(out, "pairs", ((p["case"], p["best"], p["reference"], p["reduced"], p["reduced_rounds"],
                            p["reference_rounds"], as_gate(p["one_reference"]), as_gate(p["one_reduced"]))
                           for p in paired))
    texrows(out, "cold", ((CASE_LABEL[t["case"]], t["label"], f'{t["complete"]}/{t["total"]}',
                            interval(t["fields"]["cold_end_to_end_seconds" if t["case"]=="cancer183" else "protocol_seconds"]),
                            interval(t["fields"]["process_seconds"]),
                            f'{t["novel"]}/{t["total"]}' if t["case"]=="sink7" else "--") for t in timings))
    texrows(out, "additional_clock", ((t["label"], interval(t["fields"]["protocol_seconds"]),
                                      interval(t["fields"]["cold_end_to_end_seconds"]))
                                     for t in timings if t["case"]=="cancer183"))
    texrows(out, "rare", ((v["label"], *(count_label(v["views"][mode][m]) for mode in ("proposal", "work")
                                         for m in ("terminal","return_witness","sampled"))) for v in rare.values()))
    cold_prefix = []
    for case in ("sink7","rossini4"):
        t = rare_raw["aer-"+case]["trials"]
        for raw_arm,label in (("terminal_cold","GPU terminal"),("vector_cpu","Vector CPU, matching seeds")):
            vals=t[raw_arm][:len(t["terminal_cold"])]
            cold_prefix.append((RARE_CASES[case],label,count_label((
                sum(bool(x["first_rare"] and x["first_rare"]["wall_s"]<=.05) for x in vals),len(vals)))))
    texrows(out, "rare_cold", cold_prefix)
    texrows(out, "tensor", [("Historical selected event", "Rank cap 4", f'{100*approximate["exact"]:.4f}',
                             f'{100*approximate["approximate"]:.4f}', "Rejected"),
                            *(("Reduced affine event", a["method"], f'{100*a["exact"]:.4f}',
                               f'{100*a["event"]:.4f}', "Accepted" if a["screen"]["accepted"] else "Rejected")
                              for a in tensor["rows"])])
    coverage = []
    for a in (*audits["audits"], dict(fresh, name="Skin2D threshold-valid")):
        s = a["strata"]
        coverage.append((a["name"],sum(v["success"] for v in s),sum(v["samples"] for v in s),
                         sum(v["unknown"] for v in s),sum(v["unresolved"] for v in s),a["coverage_lower"]))
    texrows(out, "coverage", ((k, f"{hit}/{n}", unk, unres, f"{100*lower:.6f}%")
                               for k,hit,n,unk,unres,lower in coverage))
    texrows(out, "affine", ((c["case"],c["structure"]["period"],c["affine"]["exact_points"],c["affine"]["cycles"])
                             for c in glm))
    texrows(out, "historical_timeouts", ((a["case"],a["period"],a["sat"]["checks"],a["sat"]["status"])
                                            for a in rows("PHASE9B_CLASSICAL.jsonl") if a["sat"]["status"]=="timeout"))
    failures = collect_failures(arms, rare_raw)
    texrows(out, "phase_guards", ((c["case"], METHODS[m], a["status"], a.get("total_wires") or "--",
                                   a.get("reason","")) for c,m,a in arms if a["status"]=="guarded"))
    write_csv(out / "failures.csv", failures)
    write_csv(out / "circuit_resources.csv", [dict(case=c["case"], family=c["family"], method=m, status=a["status"],
              search_bits=a.get("search_wires"), wires=a.get("total_wires"),
              cx=a.get("oracle",{}).get("cx"), depth=a.get("oracle",{}).get("depth"),
              raw=a.get("oracle",{}).get("raw_gates"), gpu_s=a.get("one_iterate",{}).get("gpu_s"),
              reason=a.get("reason")) for c,m,a in arms])
    (out / "review_numbers.json").write_text(json.dumps(measures, indent=2)+"\n", encoding="utf-8", newline="\n")
    return arms, paired, timings, rare, approximate, tensor, coverage, contrast


def as_gate(n):
    return n if isfinite(n) else "--"


def interval(x):
    return f'{x["median"]:.4g} [{x["q1"]:.4g}, {x["q3"]:.4g}]'


def collect_failures(arms, rare):
    output = []
    def add(source, case, arm, status, reason):
        output.append(dict(source=source, case=case, arm=arm, status=status, reason=reason))
    for c,m,a in arms:
        if a["status"] in {"guarded","rejected_or_failed","classically_resolved"}:
            add("Phase 11A circuit",c["case"],m,a["status"],a.get("reason","Symbolically resolved"))
    for a in rows("PHASE11A_CLASSICAL_INITIAL_FAILURES.jsonl"):
        add("Phase 11A initial certificate",a["case"],"proof",a["status"],next((line.strip() for line in reversed(a["reason"].splitlines()) if line.strip()),""))
    for source, name in (("Phase 9A circuit","PHASE9A_MATRIX.jsonl"),("Phase 9B circuit","PHASE9B_MATRIX.jsonl")):
        for rec in rows(name):
            methods = rec["rows"]
            if isinstance(methods, list):
                methods = {a["architecture"]:a for a in methods}
            for arm,a in methods.items():
                if a["status"] != "executed":
                    add(source,rec["case"],arm,a["status"],a.get("reason",""))
    for name,a in rare.items():
        if a.get("status") == "rejected":
            add("Phase 9C",name,"scope","rejected",a["reason"])
        for key,value in a.get("profiles",{}).items():
            if isinstance(value,dict) and (value.get("status") in {"rejected","timeout","failed","rejected_or_failed"} or value.get("error")):
                add("Phase 9C",name,key,value.get("status","failed"),value.get("reason",value.get("error","")))
        for key,value in a.get("sat",{}).items() if isinstance(a.get("sat"),dict) else ():
            if isinstance(value,dict) and value.get("status") in {"timeout","unknown","witness_cap"}:
                add("Phase 9C",name,key,value["status"],value.get("reason") or "")
    for a in rows("PHASE9B_CLASSICAL.jsonl"):
        sat=a["sat"]
        if sat["status"] in {"timeout","unknown","witness_cap"}:
            add("Phase 9B SAT",a["case"],"SAT",sat["status"],
                sat.get("reason") or "Recorded bounded worker limit")
    return output


def write_csv(path, records):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream,fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def save(fig, out, name):
    fig.savefig(out / (name + ".pdf"), metadata={"CreationDate":None, "ModDate":None})
    plt.close(fig)


def plots(out, arms, paired, timings, rare, approx, tensor, coverage, contrast):
    fig, ax = plt.subplots(1,2,figsize=(9.4,3.65),layout="constrained")
    for m,label in METHODS.items():
        a = [a for _,name,a in arms if name==m and "oracle" in a]
        ax[0].scatter([u["total_wires"] for u in a],[max(1,u["oracle"]["cx"]) for u in a],
                      label=label,color=COLORS[m],s=16,alpha=.7)
    ax[0].set(xlabel="Total logical wires",ylabel="Decomposed oracle CX (zeros at 1)",yscale="log")
    ax[0].legend(fontsize=7,frameon=False,ncol=2)
    for m,label in [("adaptive","Trajectory arms"),("reduced","Reduced trace")]:
        u=contrast[m]
        ax[1].scatter(u["total_wires"],u["oracle"]["cx"],color=COLORS[m],s=52)
        ax[1].annotate(f'{label}\n{u["total_wires"]} wires, {u["oracle"]["cx"]:,} CX',
                       (u["total_wires"],u["oracle"]["cx"]),xytext=((-14,7) if m=="adaptive" else (10,-5)),
                       textcoords="offset points",ha=("right" if m=="adaptive" else "left"),fontsize=8)
    ax[1].set(xlabel="Total logical wires",ylabel="Decomposed oracle CX",yscale="log",xlim=(16,37),
              ylim=(4000,270000),title="Dense nonlinear case at period 3")
    save(fig,out,"resource")
    fig, ax=plt.subplots(1,2,figsize=(9.2,3.55),layout="constrained",sharey=True)
    for axis,mode,title in zip(ax,("primary","one"),("Selected fixed-round schedule","Exactly one round per attempt")):
        for i,p in enumerate(paired):
            v=p["reduced"]/p["reference"] if mode=="primary" else p["one_reduced"]/p["one_reference"]
            rounds = p["reduced_rounds"] if mode=="primary" else 1
            axis.scatter(i+1,v,color="#b96523" if rounds==0 else "#27476a",s=28)
        axis.axhline(1,c="#6e757b",ls="--",lw=1)
        axis.axhline(.75,c="#6e757b",ls=":",lw=1)
        axis.set(xlabel="Positive paired configurations", title=title,yscale="log")
    ax[0].set_ylabel("Reduced / cheapest comparator gate budget")
    save(fig,out,"search-cost")
    fig, axes=plt.subplots(1,3,figsize=(10,3.5),layout="constrained")
    for axis,(case,title) in zip(axes,CASE_LABEL.items()):
        local=[t for t in timings if t["case"]==case]
        for i,t in enumerate(local):
            a=t["fields"]["cold_end_to_end_seconds" if case=="cancer183" else "protocol_seconds"]
            axis.scatter(a["values"],[i]*len(a["values"]),color="#4290a3",alpha=.5,s=17)
            mid=a["median"]
            axis.errorbar(mid,i,xerr=[[mid-a["q1"]],[a["q3"]-mid]],fmt="o",color="#193454",capsize=3)
        axis.set_yticks(range(len(local)),[t["label"] for t in local],fontsize=8)
        axis.set(xlabel="Seconds (log scale)", title=title, xscale="log")
        axis.invert_yaxis()
    save(fig,out,"cold")
    chosen=("sink7","sink10","sink13","delay-short","modules","rossini4")
    fig, axes=plt.subplots(1,2,figsize=(9.4,3.95),layout="constrained",sharey=True)
    for ax,(mode,title) in zip(axes,(("proposal","24 proposals"),("work","128 logical updates"))):
        for offset,method,label,color in ((-.19,"terminal","Terminal","#27476a"),
                                          (0,"return_witness","Return witness","#743f86"),
                                          (.19,"sampled","Best sampled CPU","#b96523")):
            for i,case in enumerate(chosen):
                k,n=rare[case]["views"][mode][method]
                rate,lo,hi=wilson(k,n)
                ax.errorbar(100*rate,i+offset,xerr=[[100*(rate-lo)],[100*(hi-rate)]],
                            fmt="o",capsize=2,color=color,label=label if i==0 else None)
        ax.set(xlabel="Trials with a verified rare basin (%)",title=title,xlim=(-3,103))
        ax.set_yticks(range(len(chosen)),[rare[c]["label"] for c in chosen])
    axes[0].invert_yaxis()
    handles,labels=axes[1].get_legend_handles_labels()
    fig.legend(handles,labels,loc="outside lower center",ncol=3,fontsize=8,frameon=False)
    save(fig,out,"rare")
    fig,ax=plt.subplots(1,2,figsize=(9.2,3.85),layout="constrained")
    vals=[100*approx["exact"],100*approx["approximate"],100*tensor["rows"][0]["exact"],100*tensor["rows"][-1]["event"]]
    ax[0].bar(range(4),vals,color=["#27476a","#b96523"]*2)
    ax[0].set_xticks(range(4),["Historical\nreference","Historical\ncap 4","Affine\nreference","Affine\ncap 4"])
    ax[0].set(ylabel="Selected event probability (%)",yscale="log",ylim=(.045,42),title="Tensor approximation deviations")
    for i,v in enumerate(vals):
        ax[0].text(i,v*1.08,f"{v:.3f}",ha="center",fontsize=8)
    ax[1].barh(range(len(coverage)),[100*r[-1] for r in coverage],color=["#27476a"]*5+["#267566"])
    ax[1].set_yticks(range(len(coverage)),[r[0] for r in coverage],fontsize=8)
    ax[1].invert_yaxis()
    ax[1].set(xlabel="Lower bound on captured basin mass (%)",xlim=(0,105),title="Conditioned biological audits")
    save(fig,out,"tensor-coverage")


def wilson(k,n):
    rate=k/n
    z=1.95996398454
    a=1+z*z/n
    middle=(rate+z*z/(2*n))/a
    d=z*sqrt(rate*(1-rate)/n+z*z/(4*n*n))/a
    return rate,max(0,min(rate,middle-d)),min(1,max(rate,middle+d))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    plots(args.output,*evidence(args.output))


if __name__=="__main__":
    main()
