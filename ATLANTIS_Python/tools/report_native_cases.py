"""Summarize the bounded native GPU and original MATLAB case experiments."""
import argparse
from collections import defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np
from scipy.io import loadmat
from scipy.stats import spearmanr

from atlantis.basin_trajectories import attractor_id


CASES = {3:"Colorectal control",4:"HCT-116 control"}
PALETTE = {"MATLAB":"#647485","Aer packed":"#9b5d67","adaptive":"#245aa6","grouped":"#328275","singleton":"#ba6a25","adaptive-graph":"#79476c"}


def key(states):
    if isinstance(states[0], str):
        states = [list(row) for row in states]
    return attractor_id(states)


def orbit_set(states):
    # Original RulesBased writes lexicographically sorted attractor rows.
    return tuple(sorted(row if isinstance(row,str) else "".join(map(str,row)) for row in states))


def fate_key(label):
    return tuple(sorted(v.strip().casefold() for v in (label or "unclassified").split("+")))


def matlab_records(root, reference, replay_costs, initial_hashes):
    fingerprints = {}
    for path in sorted(root.glob("matlab-case*.run.json")):
        case, size, repeat = map(int,re.fullmatch(r"matlab-case(\d+)-(\d+)-(\d+)\.run\.json",path.name).groups())
        watchdog = json.loads(path.read_text(encoding="utf-8-sig"))
        mat = path.with_name(path.name.replace(".run.json",".mat"))
        process = dict(process_seconds=watchdog["process_wall_s"], peak_matlab_rss_mib=watchdog.get("max_rss_mib"))
        if not mat.exists():
            yield dict(record=path.stem,method="MATLAB",case=case,starts=size,repeat=repeat,
                       temperature="cold",status=watchdog["status"],**process)
            continue
        result = loadmat(mat,squeeze_me=False)
        if (case,size) not in fingerprints:
            payload = root/f"input-matlab-case{case}-{size}.mat"
            states = loadmat(payload,variable_names=["states"])["states"]
            fingerprints[case,size] = sha256(states.astype(np.uint8).tobytes()).hexdigest()
        fingerprint = fingerprints[case,size]
        expected_fingerprint = initial_hashes.get((case,size))
        cold = float(result["end_to_end_cold_seconds"].item())
        times = result["analysis_seconds"].ravel()
        setup = result["setup_seconds"].ravel()
        resolved = result["resolved"].ravel()
        for i,seconds in enumerate(times):
            if not np.isfinite(seconds):
                yield dict(record=path.stem,method="MATLAB",case=case,starts=size,repeat=repeat,
                           temperature=("cold","warm")[i],status=watchdog["status"],**process)
                continue
            verifying = perf_counter()
            table = result["attractor_tables"][0,i]
            matlab = {orbit_set(np.atleast_2d(cell[0]).astype(np.uint8).tolist()):
                      (int(round(cell[2].item()*resolved[i])),fate_key(cell[3].item() if cell[3].size else None))
                      for cell in table}
            expected = reference.get((case,size))
            match = (matlab==expected and fingerprint==expected_fingerprint) if expected is not None else None
            compare = perf_counter()-verifying
            replay = replay_costs.get((case,size),[])
            cold_verified = cold+float(np.median(replay))+compare if i==0 and match and replay else None
            yield dict(record=path.stem,method="MATLAB",case=case,starts=size,repeat=repeat,
                       temperature=("cold","warm")[i],status="mismatch" if match is False else "complete",
                       analysis_seconds=float(seconds),
                       timing_protocol="analysis-v2",
                       end_to_end_cold_seconds=cold if i==0 else None,reference_agreement=match,
                       end_to_end_warm_seconds=float(seconds+setup[i]) if i==1 else None,
                       verified_cold_seconds=cold_verified, reference_comparison_seconds=compare,
                       initial_sha256=fingerprint,
                       matched_initial_fingerprint=fingerprint==expected_fingerprint if expected_fingerprint else None,
                       unresolved=size-int(resolved[i]), discovered=len(matlab),
                       unmatched_cycles=len(set(matlab)^set(expected)) if match is False else 0,
                       unmatched_counts=sum(matlab[k]!=expected[k] for k in matlab.keys() & expected.keys()) if match is False else 0,
                       **(process if i==0 else {}))


def collect(root):
    rows, reference, sample_cohorts = [], {}, {}
    replay_costs = defaultdict(list)
    initial_hashes = {}
    for path in sorted(root.glob("*.json")):
        if not path.name.startswith(("scale-","extended-","full-","ablation-","condition-","matched-","smoke-native","aer-")):
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        for run in record["passes"]:
            reference_seconds = record.get("independent_replay_seconds",record.get("verification_seconds"))
            summary = {k:v for k,v in run.items() if k!="cycles"}
            summary.update(record=path.stem,method=record["policy"],case=record["case"],
                           condition=record["condition"],starts=record["starts"],
                           replicate=record["replicate"],
                           condition_index=record.get("condition_index",int(re.search(r"case\d+-(\d+)-r",path.stem)[1])
                                                      if re.search(r"case\d+-(\d+)-r",path.stem) else None),
                           timing_protocol=record.get("timing_protocol","pilot"),
                           initial_sha256=record["initial_sha256"],
                           end_to_end_cold_seconds=record["end_to_end_cold_seconds"] if run["temperature"]=="cold" else None,
                           end_to_end_warm_seconds=run["analysis_seconds"] if run["temperature"]=="warm" else None,
                           independent_replay_seconds=reference_seconds,
                           verified_cold_seconds=record["end_to_end_cold_seconds"]+reference_seconds
                           if run["temperature"]=="cold" and run.get("reference_agreement") and reference_seconds is not None else None,
                           calibration_seconds=record["calibration_seconds"],gpu_rules=record["gpu_rules"],
                           groups=record["groups"],packed_groups=record["packed_groups"],
                           first_tick_instances=record["first_tick_instances"],
                           peak_width=record["peak_width"],gates=record["gates"],depth=record["depth"],
                           pool_reserved_bytes=record["pool_reserved_bytes"],discovered=len(run["cycles"]))
            rows.append(summary)
            if "control" not in record["condition"].lower() or record["replicate"]!=2 or not run.get("reference_agreement"):
                continue
            model = record["case"],record["starts"]
            if model in initial_hashes and initial_hashes[model]!=record["initial_sha256"]:
                raise RuntimeError(f"Matched protocols received different starting states: {path.stem}")
            initial_hashes[model] = record["initial_sha256"]
            if reference_seconds is not None and run["temperature"]=="cold":
                replay_costs[model].append(reference_seconds)
            cycles = {orbit_set(row["states"]):(row["sampled_starts"],fate_key(row.get("fate"))) for row in run["cycles"]}
            if model in reference and reference[model]!=cycles:
                raise RuntimeError(f"Quantum policy ablation changed basin counts: {path.stem}")
            reference[model] = cycles
            if record["starts"]<=16:
                if model[0] not in sample_cohorts or record["starts"]>sample_cohorts[model[0]][0]:
                    sample_cohorts[model[0]] = (record["starts"],run)
    return rows+list(matlab_records(root,reference,replay_costs,initial_hashes)),sample_cohorts


def bounds(values):
    return tuple(float(k) for k in np.percentile(values,[25,50,75]))


def group(rows, stage, *, matched_only=False):
    measures = defaultdict(list)
    rows = [r for r in rows if r["method"]=="MATLAB" or
            (r.get("replicate")==2 and "control" in r.get("condition","").lower())]
    current = {(r["case"],r["starts"],r["method"],r["temperature"]) for r in rows if
               r["status"]=="complete" and r.get("timing_protocol")=="analysis-v2" and r.get(stage) is not None}
    for r in rows:
        if matched_only and (r.get("timing_protocol")!="analysis-v2" or not r.get("reference_agreement")):
            continue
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
    matched_summaries = {}
    for boundary in ("analysis_seconds","end_to_end_cold_seconds","end_to_end_warm_seconds","verified_cold_seconds"):
        for matched_only in (False, True):
            for dimensions, values in sorted(group(rows,boundary,matched_only=matched_only).items()):
                q1, median, q3 = bounds(values)
                case,n,method,temperature = dimensions
                summary = dict(case=case,starts=n,method=method,temperature=temperature,boundary=boundary,
                               median=median,q1=q1,q3=q3,minimum=min(values),maximum=max(values),trials=len(values))
                if matched_only:
                    matched_summaries[(*dimensions,boundary)] = summary
                else:
                    summaries.append(summary)
    (out/"summary.json").write_text(json.dumps(summaries,indent=2)+"\n",encoding="utf-8")
    lines = ["# Original ATLANTIS and native GPU quantum simulation", "",
             "Original MATLAB and native GPU analysis clocks cover synchronous attractor discovery and fate classification. "
             "Cold end-to-end time adds preparation through availability of in-memory results, including GPU calibration and compilation. "
             "Application startup measured by the MATLAB process wrapper is recorded separately. Independent verification follows the timed analysis. "
             "The verified cold column adds measured replay costs. The MATLAB rows use the median common replay cost plus their separately measured table comparison. "
             "MATLAB exports sorted orbit states, so its basin comparison uses state sets. Native cycle IDs retain the verified transition order. "
             "TISON still has no equivalent timed run in the audited distribution.", "",
             "| Case | Starts | Method | Run | Boundary | Trials | Median seconds | IQR seconds |",
             "|---|---:|---|---|---|---:|---:|---:|"]
    for row in summaries:
        lines.append(f"| {CASES[row['case']]} | {row['starts']:,} | {row['method']} | {row['temperature']} | "
                     f"{row['boundary'].removesuffix('_seconds').replace('_',' ')} | {row['trials']} | "
                     f"{row['median']:.3f} | {row['q1']:.3f}–{row['q3']:.3f} |")
    lines.extend(("", "A single observation has no measured run-to-run variability. Censored attempts remain in `measurements.csv` and are omitted from completion medians.",""))
    indexed = {(r["case"],r["starts"],r["method"],r["temperature"],r["boundary"]):r for r in summaries}
    matches = []
    for (case,n,method,temp,boundary), old in matched_summaries.items():
        if method!="MATLAB" or boundary not in ("analysis_seconds","end_to_end_cold_seconds"):
            continue
        new = matched_summaries.get((case,n,"adaptive",temp,boundary))
        if new is not None:
            matches.append((case,n,temp,boundary,old,new))
    if matches:
        lines.extend(("## Same-boundary timing ratios", "",
                      "Ratios use the matched analysis protocol and independent agreement. Values divide the original MATLAB median by the native adaptive median. Values below one favor MATLAB.", "",
                      "| Case | Starts | Boundary | Run | MATLAB trials | GPU trials | MATLAB / GPU |",
                      "|---|---:|---|---|---:|---:|---:|"))
        for case,n,temp,boundary,old,new in sorted(matches,key=lambda item:item[:4]):
            lines.append(f"| {CASES[case]} | {n:,} | {boundary.removesuffix('_seconds').replace('_',' ')} | {temp} | "
                         f"{old['trials']} | {new['trials']} | {old['median']/new['median']:.2f}× |")
        lines.append("")
        for case in CASES:
            for temp in ("cold","warm"):
                analysis = [(n,old,new) for c,n,t,b,old,new in matches if (c,t,b)==(case,temp,"analysis_seconds")]
                winners = sorted(n for n,old,new in analysis if new["median"]<old["median"])
                if not winners:
                    continue
                first = winners[0]
                reversals = sorted(n for n,old,new in analysis if n>first and new["median"]>=old["median"])
                line = f"- {CASES[case]} {temp} analysis first favored native GPU at {first:,} starts."
                if reversals:
                    line += " MATLAB was faster again at " + ", ".join(f"{n:,}" for n in reversals) + " starts."
                lines.append(line)
        lines.extend(("", "These are crossovers on a tested grid of cohort prefixes. The measurements do not imply a monotonic or general break-even size.", ""))
    professor = ["# ATLANTIS same-host comparison", "",
                 "Median analysis seconds are shown as cold / warm. Dashes indicate missing measurements. "
                 "Separate end-to-end timings and trial counts appear in the detailed comparison. All methods used the same ordered cohort and 200-update cutoff.", "",
                 "| Case | Starts | Original MATLAB | Previous Aer GPU | Native cuStateVec | MATLAB / native cold | TISON |",
                 "|---|---:|---:|---:|---:|---:|---|"]

    def timing(case,n,method):
        attempts = [r for r in rows if r["case"]==case and r["starts"]==n and r["method"]==method]
        summaries_for_table = indexed if n==10000 else matched_summaries
        temperatures = ("cold","warm")
        pair = [summaries_for_table.get((case,n,method,temp,"analysis_seconds")) for temp in temperatures]
        if any(pair):
            timed_out = {r["temperature"] for r in attempts if r["status"] in ("censored","worker_timeout")
                         and r.get("timing_protocol")=="analysis-v2"}
            return " / ".join(f"{a['median']:.2f}" if a else "Timed out" if temp in timed_out else "—"
                              for a,temp in zip(pair,temperatures,strict=True))
        if attempts:
            statuses = {r["status"] for r in attempts}
            if "worker_timeout" in statuses or "censored" in statuses:
                return "Timed out"
            if "mismatch" in statuses:
                return "Agreement failed"
            return "Process failed"
        if method=="Aer packed" and n==10000:
            return "Earlier 240 s follow-up censored¹"
        return "—"

    cold_ratios = {(case,n):old["median"]/new["median"] for case,n,temp,stage,old,new in matches
                   if temp=="cold" and stage=="analysis_seconds"}
    for case in CASES:
        for n in (4,16,64,128,256,512,1024,10000):
            cold_ratio = f"{cold_ratios[case,n]:.2f}×" if (case,n) in cold_ratios else "—"
            professor.append(f"| {CASES[case]} | {n:,} | {timing(case,n,'MATLAB')} | "
                             f"{timing(case,n,'Aer packed')} | {timing(case,n,'adaptive')} | {cold_ratio} | Unavailable |")
    professor.extend(("", "¹ The previous support-split Aer work reached its run cap before a complete update. "
                      "That older timeout used a different timing protocol and is excluded from numerical speed ratios.",""))
    censored_native = defaultdict(int)
    for row in rows:
        if (row["method"]=="adaptive" and row["status"]=="censored"
                and row.get("timing_protocol")=="analysis-v2" and row.get("replicate")==2
                and "control" in row.get("condition", "").lower()):
            censored_native[row["case"],row["starts"],row["temperature"]] += 1
    for (case,starts,temperature),attempts in sorted(censored_native.items()):
        professor.append(f"- {CASES[case]}, {starts:,} starts had {attempts} censored native {temperature} "
                         f"{'trial' if attempts==1 else 'trials'}. The medians use completed trials.")
    if censored_native:
        professor.append("")
    (out/"PROFESSOR_COMPARISON.md").write_text("\n".join(professor),encoding="utf-8")
    archive = [row for row in rows if row["method"]=="adaptive" and row["starts"]==10000
               and row.get("replicate") and row["temperature"]=="cold"]
    lines.extend(("## Original 10,000-start cohorts", ""))
    structure = []
    for case,expected in ((3,15),(4,51)):
        panel = [r for r in archive if r["case"]==case]
        complete = [r for r in panel if r["status"]=="complete" and r.get("reference_agreement")]
        lines.append(f"- {CASES[case].removesuffix(' control')} – {len(complete)} of {expected} original cohorts completed with "
                     f"independent agreement. {len(panel)} cohorts have a returned trajectory record.")
        for factor in ("first_tick_instances","peak_width","gates","transition_rows","gate_calls"):
            values = [r[factor] for r in complete]
            score = float(spearmanr(values,[r["analysis_seconds"] for r in complete]).statistic) if len(set(values))>1 else None
            structure.append(dict(case=case,completed=len(complete),factor=factor,spearman=score))
    lines.append("")
    if any(row["spearman"] is not None for row in structure):
        lines.extend(("## Runtime and structure within the 201-variable studies", "",
                      "Rank correlations describe completed cohorts at a fixed node count and cohort size. Shared models and repeated conditions limit generalization.", "",
                      "| Case | Completed cohorts | Factor | Spearman correlation with analysis time |",
                      "|---|---:|---|---:|"))
        lines.extend(f"| {CASES[r['case']].removesuffix(' control')} | {r['completed']} | {r['factor'].replace('_',' ')} | "
                     f"{r['spearman']:.3f} |" for r in structure if r["spearman"] is not None)
        lines.append("")
    (out/"structure-and-runtime.json").write_text(json.dumps(structure,indent=2)+"\n",encoding="utf-8")
    controls = [r for r in rows if r["method"] in ("adaptive","grouped","singleton") and r["starts"]==10000
                and r.get("replicate")==2 and "control" in r.get("condition", "").lower()
                and r["temperature"]=="cold"]
    if controls:
        lines.extend(("## Full-control circuit ablation", "",
                      "| Control | Policy | First-update instances | Peak wires | Template gates | Analysis seconds |",
                      "|---|---|---:|---:|---:|---:|"))
        for r in sorted(controls,key=lambda row:(row["case"],row["method"])):
            lines.append(f"| {CASES[r['case']]} | {r['method']} | {r['first_tick_instances']:,} | {r['peak_width']} | "
                         f"{r['gates']:,} | {r['analysis_seconds']:.2f} ({r['status']}) |")
        lines.append("")
    component = [r for r in summaries if r["case"]==3 and r["starts"]==16 and r["boundary"]=="analysis_seconds"
                 and r["method"] in ("grouped","grouped-serial","grouped-packed","grouped-fresh-buffer","grouped-gate-sync")]
    if component:
        lines.extend(("## Controlled native component ablations", "",
                      "The grouped plan and 16-start colorectal cohort were held fixed. Each variant changes one executor setting.", "",
                      "| Variant | Run | Trials | Median seconds | IQR seconds |",
                      "|---|---|---:|---:|---:|"))
        lines.extend(f"| {r['method']} | {r['temperature']} | {r['trials']} | {r['median']:.3f} | "
                     f"{r['q1']:.3f}–{r['q3']:.3f} |" for r in component)
        lines.append("")
    (out/"COMPARISON.md").write_text("\n".join(lines),encoding="utf-8")
    with PdfPages(out/"ATLANTIS-Native-GPU-Followup.pdf") as pdf:
        fig = plt.figure(figsize=(11.7,8.3))
        fig.text(.07,.90,"Native GPU quantum case-study benchmarks",weight="bold",fontsize=24)
        fig.text(.07,.85,"Original MATLAB ATLANTIS and FP64 cuStateVec on the same laptop",fontsize=13)
        complete = [r for r in archive if r["status"]=="complete" and r.get("reference_agreement")]
        fig.text(.07,.76,"Original colorectal and HCT-116 cohorts",weight="bold",fontsize=15)
        fig.text(.07,.70,f"{len(complete)} of 66 cohorts retained independent agreement over "
                 f"{sum(r['starts'] for r in complete):,} archived starts.",fontsize=12)
        fig.text(.07,.66,f"{sum(r['unresolved'] for r in complete):,} starts remained unresolved within the original 200-update cutoff.",fontsize=12)
        fig.text(.07,.62,"Verified local quantum gate execution with classical synchronous state assembly.",fontsize=12)
        if complete:
            pool = max(r["pool_reserved_bytes"] for r in complete)/1024**2
            fig.text(.07,.58,f"Peak circuit width {max(r['peak_width'] for r in complete)} wires. "
                     f"Peak CuPy pool reservation {pool:.1f} MiB. Zero CPU regulatory fallback.",fontsize=12)
        fig.text(.07,.53,"Same-host comparison at 128 starts",weight="bold",fontsize=15)
        for offset, case in enumerate(CASES):
            comparison = next(((old,new) for c,n,t,b,old,new in matches if
                               (c,n,t,b)==(case,128,"cold","analysis_seconds")),None)
            if comparison:
                old,new = comparison
                label = (f"{CASES[case]}: {old['median']:.2f} s MATLAB (n={old['trials']}), "
                         f"{new['median']:.2f} s native (n={new['trials']}); ratio {old['median']/new['median']:.2f}.")
                fig.text(.07,.47-offset*.04,label,fontsize=12)
        fig.text(.07,.32,"Timing and simulation scope",weight="bold",fontsize=15)
        fig.text(.07,.26,"Analysis time includes trajectory discovery and fate classification. Independent replay is timed separately.\n"
                 "Cold end-to-end time adds model preparation and compilation through the in-memory result.\n"
                 "Censored MATLAB runs have no completed analysis clock. Equivalent TISON timings were unavailable.\n"
                 "The local trajectory circuits and the archived coherent quantum experiments are separate workloads.",
                 fontsize=11,linespacing=1.65,va="top")
        pdf.savefig(fig)
        plt.close(fig)
        for boundary,title in (("analysis_seconds","Matched analysis time"),("end_to_end_cold_seconds","Cold end-to-end time")):
            fig, axes = plt.subplots(1,2,figsize=(11,5),layout="constrained")
            selected = group(rows,boundary,matched_only=True)
            selected.update({key:values for key,values in group(rows,boundary).items() if key[1]==10000})
            for case, ax in zip(CASES,axes,strict=True):
                for method in PALETTE:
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
        if controls:
            fig, axes = plt.subplots(1,2,figsize=(12,5),layout="constrained",gridspec_kw={"width_ratios":[1.7,1]})
            ax, probe_ax = axes
            parts = (("basis_seconds","Basis and workspace","#b28143"),
                     ("gate_enqueue_seconds","Gate submission","#245aa6"),
                     ("readout_api_seconds","Marginal submission","#328275"),
                     ("synchronization_seconds","Synchronization and copy","#8293a6"))
            controls.sort(key=lambda row:(row["case"],row["method"]))
            labels = [f"{CASES[r['case']]} · {r['method']}" for r in controls]
            left = np.zeros(len(controls))
            for field,label,color in parts:
                values = np.asarray([r.get(field,0) for r in controls])
                ax.barh(labels,values,left=left,label=label,color=color)
                left += values
            ax.barh(labels,[max(0,r["analysis_seconds"]-t) for r,t in zip(controls,left,strict=True)],
                    left=left,label="Assembly and trajectory tracking",color="#cfd8e2")
            ax.invert_yaxis()
            ax.set(xlabel="Analysis seconds",title="10,000-start control workloads")
            ax.legend(fontsize=7,loc="lower right")
            path = root/"gate-probe.json"
            if path.exists():
                micro = json.loads(path.read_text(encoding="utf-8"))["results"]
                settings = [(name,bounds([s["wall_seconds"]*1000 for s in trial["samples"]]))
                            for name,trial in micro.items() if "samples" in trial]
                if settings:
                    low, mid, high = np.asarray([v for _,v in settings]).T
                    probe_ax.bar([name for name,_ in settings],mid,yerr=[mid-low,high-mid],capsize=4,color=PALETTE["adaptive"])
                probe_ax.set(title="Complex-state gate probe",ylabel="Median wall time (ms)")
            else:
                probe_ax.set_axis_off()
            fig.suptitle("Native quantum execution costs",weight="bold")
            pdf.savefig(fig)
            fig.savefig(out/"native-gpu-profile.png",dpi=165)
            plt.close(fig)
        component = [r for r in component if r["temperature"]=="warm"]
        if len(component)>1:
            fig, ax = plt.subplots(figsize=(9,4.8),layout="constrained")
            labels = {"grouped":"Fixed grouping baseline","grouped-serial":"One vector per batch",
                      "grouped-packed":"Forced product packing","grouped-fresh-buffer":"Fresh device buffer",
                      "grouped-gate-sync":"Synchronization after each gate"}
            t = [r["median"] for r in component]
            ax.barh([labels[r["method"]] for r in component],t,
                    xerr=[[r["median"]-r["q1"] for r in component],[r["q3"]-r["median"] for r in component]],
                    capsize=4,color=PALETTE["adaptive"])
            ax.invert_yaxis()
            ax.set(title="One-setting-at-a-time cuStateVec ablations",xlabel="Warm analysis seconds · 16 colorectal starts")
            pdf.savefig(fig)
            fig.savefig(out/"native-component-ablations.png",dpi=165)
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
        if archive:
            fig, axes = plt.subplots(1,2,figsize=(11,5),layout="constrained")
            for ax, factor, label in zip(axes,("first_tick_instances","transition_rows"),
                                         ("Distinct local preparations at the first update","Synchronous state transitions"),strict=True):
                for case,color in ((3,"#245aa6"),(4,"#328275")):
                    q = [r for r in archive if r["case"]==case and r["status"]=="complete"]
                    ax.scatter([r[factor] for r in q],[r["analysis_seconds"] for r in q],
                               label=CASES[case].removesuffix(" control"),color=color,alpha=.7)
                ax.set(xlabel=label,ylabel="Analysis seconds")
                ax.grid(alpha=.22)
                ax.legend()
            fig.suptitle("Runtime variation at fixed network size and cohort size",weight="bold")
            pdf.savefig(fig)
            fig.savefig(out/"structure-and-runtime.png",dpi=165)
            plt.close(fig)


def append_archived_figures(output, historical):
    """Add source-provenanced yeast, MCF-7 and coherent figures to the native report."""
    import pymupdf

    combined = output/"ATLANTIS-Quantum-Case-Study-Benchmarks.pdf"
    with pymupdf.open(output/"ATLANTIS-Native-GPU-Followup.pdf") as doc, pymupdf.open(historical) as archive:
        toc = [[1,"Native cuStateVec follow-up",1]]
        for first,last,label in ((2,2,"Historical Aer MCF-7 condition matrix"),
                                 (12,14,"Historical coherent results and yeast/MCF-7 landscapes")):
            toc.append([1,label,len(doc)+1])
            doc.insert_pdf(archive,from_page=first,to_page=last)
        doc.set_toc(toc)
        doc.save(combined,garbage=4,deflate=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("records",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("--historical-figures",type=Path,help="Append selected pages from the prior corrected case-study PDF")
    args = cli.parse_args()
    write_output(args.records,args.output)
    if args.historical_figures:
        append_archived_figures(args.output,args.historical_figures)
