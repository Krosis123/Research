"""Summarize the frozen Phase 11A results and draw two reproducible figures."""
from collections import Counter, defaultdict
import argparse
import json
from pathlib import Path
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def one_round_budget(arm):
    probability=float(np.sin(3*np.arcsin(np.sqrt(arm["marked_fraction"])))**2)
    if probability < 1e-14:
        return float("inf")
    restarts=1 if probability >= .9 else int(np.ceil(np.log(.1)/np.log1p(-probability)))
    return restarts*sum(arm[key]["gates"] for key in ("preparation","oracle","diffusion"))


def ranking(rows):
    paired=[]
    features=defaultdict(list)
    for row in rows:
        if row.get("family") not in {"canalyzing","modular","dense-elimination"}:
            continue
        if row["marked"]==0:
            continue
        arms=row["arms"]
        reduced=arms["reduced"]
        variants=[(arm["target_cost"]["gates"],name) for name,arm in arms.items()
                  if name!="reduced" and arm.get("target_cost")]
        if not reduced.get("target_cost") or not variants:
            continue
        best,name=min(variants)
        ratio=reduced["target_cost"]["gates"]/best
        data=dict(case=row["case"],family=row["family"],reference=name,reduced_gates=reduced["target_cost"]["gates"],
                  reference_gates=best,ratio=ratio,oracle_ratio=reduced["oracle"]["gates"]/
                  max(1,arms[name]["oracle"]["gates"]),eliminated=reduced.get("eliminated",0),
                  saved_vs_best=arms[name]["search_wires"]-reduced["search_wires"],
                  wire_delta=reduced["total_wires"]-arms[name]["total_wires"])
        one_round=one_round_budget(reduced)
        baseline=min(one_round_budget(arms[method]) for _,method in variants)
        data.update(zero_oracle_rounds=reduced["target_cost"]["rounds"]==0,
                    one_round_reduced_gates=one_round if np.isfinite(one_round) else None,
                    one_round_reference_gates=baseline if np.isfinite(baseline) else None,
                    one_round_win=bool(one_round<baseline))
        paired.append(data)
        signals=dict(row["structure"],eliminated=reduced.get("eliminated"),
                     substitution_products=reduced.get("substitution_products"),
                     largest_intermediate=reduced.get("largest_intermediate"))
        for key,value in signals.items():
            if value is not None:
                features[key].append((value,ratio))
    # Pairwise comparison with tied predictors omitted. No classifier trained.
    directions={}
    for key,values in features.items():
        pairs=[(a-c)*(b-d) for i,(a,b) in enumerate(values) for c,d in values[i+1:] if a!=c and b!=d]
        directions[key]=dict(n=len(values),untied_pairs=len(pairs),
                             concordance=sum(v>0 for v in pairs)/len(pairs) if pairs else None)
    return paired,directions


def draw(rows, pairs, directory):
    palette=dict(history="#142a46",checkpoint="#177b85",adaptive="#75a58a",trace="#d3893e",reduced="#73478d")
    fig, axes=plt.subplots(1,2,figsize=(10.4,4.0),layout="constrained")
    for method,color in palette.items():
        points=[r["arms"][method] for r in rows if r.get("arms") and r["arms"][method].get("oracle")]
        if not points:
            continue
        axes[0].scatter([a["total_wires"] for a in points],[max(1,a["oracle"]["cx"]) for a in points],
                        s=25,alpha=.72,label=method,color=color)
    axes[0].set(xlabel="Total logical wires",ylabel="Decomposed oracle CX (minimum display 1)",yscale="log",
                title="Comparator compilation resources")
    axes[0].legend(frameon=False,ncols=2,fontsize=8)
    for offset,name,color in zip((-.07,0,.07),("canalyzing","modular","dense-elimination"),("#177b85","#d3893e","#73478d")):
        local=[item for item in pairs if item["family"]==name]
        if local:
            axes[1].scatter([item["saved_vs_best"]+offset for item in local],[item["ratio"] for item in local],
                            label=f"{name} (n={len(local)})",color=color,s=35,alpha=.76)
    axes[1].axhline(1,color="#52616f",lw=1,ls="--")
    axes[1].axhline(.75,color="#52616f",lw=.75,ls=":")
    axes[1].set(xlabel="Search wires saved vs. cheapest comparator",ylabel="Reduced / comparator gate budget",
                yscale="log",title="One verified orbit, ideal 90% target")
    axes[1].set_xticks(sorted({item["saved_vs_best"] for item in pairs}))
    axes[1].legend(frameon=False,fontsize=8)
    for ax in axes:
        ax.grid(axis="y",alpha=.18)
        ax.spines[["top","right"]].set_visible(False)
    fig.savefig(directory/"PHASE11A_CIRCUIT_COST.pdf",metadata={"CreationDate":None,"ModDate":None})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    args=parser.parse_args()
    path=args.directory
    classical=read(path/"PHASE11A_CLASSICAL.jsonl")
    rows=read(path/"PHASE11A_CIRCUITS.jsonl")
    assert len(classical)==len(rows)==46
    assert [r["case"] for r in classical]==[r["case"] for r in rows]
    valid=[r for r in rows if r.get("arms")]
    assert len({r["panel_sha256"] for r in classical+valid})==1
    pairs,directions=ranking(valid)
    codes={method:dict(Counter(r["arms"][method]["status"] for r in valid)) for method in
           ("history","checkpoint","adaptive","trace","reduced")}
    gpu=[(row["case"],method,arm) for row in valid for method,arm in row["arms"].items()
         if arm["status"]=="gpu_verified"]
    synth=[r for r in valid if r["family"] in {"canalyzing","modular","dense-elimination"}]
    trace_pairs=[(row["case"],row["arms"]["reduced"]["target_cost"]["gates"],
                  row["arms"]["trace"]["target_cost"]["gates"])
                 for row in synth if row["arms"]["trace"].get("target_cost") and row["arms"]["reduced"].get("target_cost")]
    sat_replay=sum(len(r["sat"]["full"]["cycles"]) for r in classical)
    out=dict(total_cases=len(rows),workers_without_results=len(rows)-len(valid),statuses=codes,
             holdout=dict(cases=len(synth),non_affine=sum(r["structure"]["max_rule_degree"]>1 for r in synth),
                          positive=sum(r["marked"]>0 for r in synth),paired=len(pairs),
                          reduced_wins=sum(r["ratio"]<1 for r in pairs),
                          wins_at_least_25_percent=sum(r["ratio"]<=.75 for r in pairs),
                          zero_query_wins=sum(r["ratio"]<1 and r["zero_oracle_rounds"] for r in pairs),
                          forced_one_round_wins=sum(r["one_round_win"] for r in pairs),
                          median_ratio=median(r["ratio"] for r in pairs) if pairs else None,
                          trace_only_pairs=len(trace_pairs),trace_only_reduced_wins=sum(x<y for _,x,y in trace_pairs),
                          pair_records=pairs,untuned_directions=directions),
             classical=dict(lift_checks=sum(r["lift"]["status"]=="checked" for r in classical),
                            lift_labels=sum(r["lift"].get("labels",0) for r in classical),
                            affine_cases=sum(r["affine"]["status"]=="exact_affine" for r in classical),
                            verified_cycle_witnesses=sat_replay,
                            certificates=Counter(r["sat"]["full"].get("certificate",{}).get("status","none")
                                                 for r in classical)),
             gpu=dict(arms=len(gpu),unique_cases=len({a for a,_,_ in gpu}),
                      max_total_wires=max((r["total_wires"] for _,_,r in gpu),default=None),
                      records=[dict(case=a,method=b,cx=r["oracle"]["cx"],wires=r["total_wires"],
                               gpu_s=r["one_iterate"]["gpu_s"],peak_mib=r["one_iterate"]["gpu_used_peak_mib"],
                               phase_error=r["phase"]["max_phase_amplitude_error"],
                               probability_error=r["one_iterate"]["max_probability_error"]) for a,b,r in gpu]))
    (path/"PHASE11A_SUMMARY.json").write_text(json.dumps(out,indent=2)+"\n",encoding="utf-8")
    draw(valid,pairs,path)


if __name__=="__main__":
    main()
