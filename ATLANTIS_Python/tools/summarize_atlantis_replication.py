"""Independent archive comparisons, spreadsheet audit, and reproducible figures."""
import argparse
from collections import defaultdict
import csv
from hashlib import file_digest, sha256
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from openpyxl import load_workbook
from scipy.io import loadmat
from scipy.stats import spearmanr

from atlantis.io import read_rows
from tools.replicate_atlantis_cases import DATA, MCF


COLORS = ("#2D6078","#B37839","#597652","#9B5751")
FATES = ("Normal Proliferation","Abnormal Proliferation","Metastasis","Cell Cycle Arrest","Apoptosis")
TARGETS = {"P53-MDM2":"MDM2-P53 interaction", "CAMK":"CAMK2", "WIP1":"PPMID",
           "p90RSK":"RSK", "PAK":"PAK1"}


def key(states):
    if isinstance(states,str):
        return (states,)
    return tuple(sorted(states))


def msbits(rows):
    return ["".join(map(str,row)) for row in np.atleast_2d(rows).astype(np.uint8)]


def archive_attractors(case, index):
    if case == 1:
        paths = list((DATA/"Case Study 1"/"Output").rglob("Attractor Table.csv"))
    else:
        treatment = MCF[index%4]
        paths = list((DATA/"Case Study 2"/"Output"/f"{int(index>=4)}_MCF-7"/treatment).rglob(
            f"{treatment} - Attractor Table.csv"))
    if len(paths) != 1:
        return {}
    width = 11 if case==1 else 16
    examples = defaultdict(list)
    basins = {}
    for row in read_rows(paths[0])[1:]:
        examples[row[0]].append("".join(row[4:4+width]))
        basins[row[0]] = float(row[3])
    return {key(bits):basins[name] for name,bits in examples.items()}


def compare_attractors(record, expected, denominator, *, hashed=False):
    actual = {orbit_id(row["states"]): row["count"]/denominator for row in record.get("attractors",[])}
    if not actual:
        actual = {row["orbit_sha256"]:row["count"]/denominator for row in record.get("orbit_summaries",[])}
    if not hashed:
        expected = {orbit_id(states): basin for states,basin in expected.items()}
    shared = actual.keys() & expected.keys()
    return dict(attractor_sets_agree=actual.keys()==expected.keys(),
                shared_attractors=len(shared), compared_attractors=len(expected),
                max_basin_difference=max((abs(actual[k]-expected[k]) for k in shared), default=None))


def orbit_id(states):
    return sha256("\n".join(key(states)).encode()).hexdigest()


def cycle_counts_id(attractors):
    counts = sorted((orbit_id(a["states"]),a["count"],a["period"]) for a in attractors)
    return sha256(json.dumps(counts,separators=(",",":")).encode()).hexdigest()


def compact(row, path):
    attractors = row.get("attractors",())
    if len(attractors) < 16 or "count" not in attractors[0] or path.stat().st_size < 100_000:
        return row
    states = row.pop("attractors")
    counts = sorted((orbit_id(a["states"]),a.get("count",a.get("basin")),a["period"]) for a in states)
    row["orbit_counts_sha256"] = cycle_counts_id(states)
    row["raw_record_sha256"] = sha256(path.read_bytes()).hexdigest()
    if len(counts) <= 128 and "count" in states[0]:
        row["orbit_summaries"] = [dict(orbit_sha256=digest,count=count,period=period) for digest,count,period in counts]
    return row


def matlab_record(path):
    row = loadmat(path,simplify_cells=True)
    result = {k:float(row[k]) for k in ("wall_seconds","cpu_seconds","input_setup_seconds","starts","resolved","iterations")
              if np.isscalar(row[k]) and np.isfinite(row[k])}
    result.update(status=str(row["status"]),mode=str(row["mode"]),matlab_version=str(row["matlab_version"]))
    if result["status"] != "complete":
        result["reason"] = str(row["message"])
    if np.size(row["attractor_table"]):
        table = np.atleast_2d(row["attractor_table"])
        attractors = [
            dict(states=msbits(states),period=len(np.atleast_2d(states)),basin=float(basin),
                 fate=fate if isinstance(fate,str) else "unclassified")
            for states,_,basin,fate in table
        ]
        if len(attractors) > 16:
            result["orbit_summaries"] = [dict(orbit_sha256=orbit_id(a["states"]),basin=a["basin"],
                                              period=a["period"],fate=a["fate"]) for a in attractors]
            result["raw_record_sha256"] = sha256(path.read_bytes()).hexdigest()
        else:
            result["attractors"] = attractors
    if np.size(row["probabilities"]):
        result["probability_states"] = msbits(row["probability_states"])
        result["probabilities"] = np.ravel(row["probabilities"]).tolist()
    if np.size(row["trajectory"]):
        result["trajectory_states"] = msbits(row["trajectory"][:,1:])
        result["trajectory_probabilities"] = row["trajectory"][:,0].tolist()
    return result


def collect(source, output):
    data = {}
    raw = output/"raw"
    raw.mkdir(exist_ok=True)
    for path in sorted(source.glob("*.json")):
        row = compact(json.loads(path.read_text(encoding="utf-8-sig")),path)
        data[path.stem] = row
        if path.resolve() != (raw/path.name).resolve():
            dump(raw/path.name,row)
    for path in sorted(source.glob("*-matlab-*.mat")):
        row = matlab_record(path)
        label = path.stem
        data[label] = row
        dump(raw/(label+".json"),row)
    return data


def probability_comparison(path, probabilities):
    archive = read_rows(path)[1:]
    expected = {"".join(row[3:14]):float(row[2]) for row in archive}
    actual = {np.binary_repr(idx-1,width=11):b for idx,b in probabilities}
    return dict(state_sets_agree=expected.keys()==actual.keys(),max_error=max(
        abs(actual[k]-v) for k,v in expected.items()))


def read_audit(data):
    timings_book = next((DATA/"Performance Comparisons").glob("1_*.xlsx"))
    runtime = load_workbook(timings_book,data_only=True,read_only=True).worksheets[0]
    published_times = [[runtime.cell(r,c).value for c in (2,3,4,8,12)] for r in range(4,11)]

    yeast = data["case1-wsl-cpu"]
    yeast_stoch = data["yeast-trajectory"]
    trajectory = read_rows(DATA/"Case Study 1"/"Output"/"Probabilistic Analysis Output"/"Mapped Trajectory.csv")[1:]
    published_ranked = ["".join(r[3:14]) for r in trajectory]
    archived = DATA/"Case Study 1"/"Output"/"Probabilistic Analysis Output"/"Steady State Probabilities.csv"
    yeast_verification = dict(compare_attractors(yeast,archive_attractors(1,0),2048),
        **probability_comparison(archived,yeast_stoch["state_probabilities"]),
        forward_ids=yeast_stoch["forward_trajectory_ids"], forward_agrees_with_table_s2=yeast_stoch["forward_matches_table_s2"],
        mapped_trajectory_agrees=["".join(map(str,row)) for row in yeast_stoch["mapped_trajectory"]]==published_ranked)

    mcf = next((DATA/"Case Study 2").glob("*Results.xlsx"))
    sheet = load_workbook(mcf,data_only=True,read_only=True).worksheets[0]
    order = [4,1,2,5,6,3,7]
    mcf_compare = []
    for index in range(8):
        row = data[f"case2-cpu-{index}"]
        marker = None if index == 0 else 4+order.index(index)
        context = dict(case=2,condition_index=index,condition=row["condition"],
            reproduced_apoptosis=row["fate_fractions_all"].get("Apoptosis",0.0),
            **compare_attractors(row,archive_attractors(2,index),65536))
        if marker is not None:
            for label,column in (("published_atlantis",3),("choi_predicted",4),("choi_experimental",5)):
                context[label] = float(sheet.cell(marker,column).value)
        mcf_compare.append(context)

    crc = next((DATA/"Case Study 3").glob("*Results.xlsx"))
    book = load_workbook(crc,data_only=True,read_only=True)
    sheet = book["Combined Results"]
    condition_order = ("Control","APC","APC+RAS","APC+RAS+PTEN","APC+RAS+PTEN+P53")
    original_indices = {v.get("condition"):v["condition_index"] for v in data.values()
                        if v.get("case")==3 and v.get("mode")=="cpu" and v.get("condition")}
    crc_compare = []
    for panel,condition in enumerate(condition_order):
        index = original_indices[condition]
        reference = [float(sheet.cell(5,col+panel).value) for col in (3,17,31)]
        runs = [data.get(f"case3-cpu-{index}-rep{i}",{}) for i in (1,2,3)]
        actual = [run.get("fate_fractions_resolved",{}).get("Normal Proliferation") for run in runs]
        metrics = {}
        for fate in ("Abnormal Proliferation","Metastasis","Tumor Progression"):
            measures = []
            for run in runs:
                labels = run.get("fate_fractions_resolved",{})
                if fate == "Tumor Progression":
                    measures.append(labels.get("Abnormal Proliferation + Metastasis",0.0))
                else:
                    measures.append(sum(v for name,v in labels.items() if fate in name.split(" + ")))
            metrics[fate] = measures
        crc_compare.append(dict(condition=["Control","APC","APC + KRAS","APC + KRAS + PTEN",
                                          "APC + KRAS + PTEN + TP53"][panel],
            published_text=[.79,.79,.39,.41,.013][panel],
            archived_per_replicate=reference, workbook_pooled_mean=float(book["Result Comparison"].cell(4,3+panel).value),
            independently_replayed=actual,
            replay_fate_metrics=metrics,
            replay_mean=float(np.mean(actual)) if None not in actual else None,
            unresolved=[run.get("unresolved") for run in runs]))

    hct = next((DATA/"Case Study 4").glob("*Results.xlsx"))
    book = load_workbook(hct,data_only=True,read_only=True)
    replications = [list(book[f"Simulation {i}"].iter_rows(min_row=4,max_row=20,min_col=13,max_col=17,
                                                        values_only=True)) for i in (1,2,3)]
    formulas = load_workbook(hct,data_only=False,read_only=True).worksheets[0]
    sheet = book.worksheets[0]
    hct_compare = []
    cases = {v.get("condition"):v["condition_index"] for v in data.values() if v.get("case")==4
             and v.get("mode")=="cpu" and v.get("condition")}
    control_index = cases["HCT-116 Control"]
    for i in range(4,20):
        drug,target,concentration = [sheet.cell(i,j).value for j in (2,3,4)]
        name = f"HCT-116 {TARGETS.get(target,target)} inhibition"
        match = next((value for label,value in cases.items() if label.casefold()==name.casefold()),None)
        reference_ratios = {}
        even_ratios = {}
        replay_ratios = {}
        replay = {}
        for j,fate in enumerate(FATES):
            values = np.asarray([sample[i-4][j] for sample in replications],dtype=float)
            controls = np.asarray([sample[16][j] for sample in replications],dtype=float)
            cached = float(sheet.cell(i,5+2*j).value)
            biased = values[[0,2,2]].mean()/controls[[0,2,2]].mean()
            np.testing.assert_allclose(cached,biased,atol=1e-10,rtol=1e-10)
            reference_ratios[fate] = cached
            even_ratios[fate] = float(values.mean()/controls.mean())
            sample = [data.get(f"case4-cpu-{match}-rep{r}",{}) for r in (1,2,3)]
            controls_replayed = [data.get(f"case4-cpu-{control_index}-rep{r}",{}) for r in (1,2,3)]
            measured = [sum(v for k,v in s.get("fate_fractions_all",{}).items()
                        if fate in k.split(" + ")) if s.get("status")=="complete" else None for s in sample]
            measured_controls = [sum(v for k,v in s.get("fate_fractions_all",{}).items()
                                 if fate in k.split(" + ")) if s.get("status")=="complete" else None
                                 for s in controls_replayed]
            replay[fate] = measured
            replay_ratios[fate] = float(np.mean(measured)/np.mean(measured_controls)) \
                if None not in measured+measured_controls and np.mean(measured_controls)>0 else None
        hct_compare.append(dict(drug=drug,target=target,condition_index=match,experimental_concentration=concentration,
            published_ratio=reference_ratios, equal_weight_workbook_ratio=even_ratios,
            formula=formulas.cell(i,13).value, independently_replayed_fates=replay,
            independently_replayed_ratios=replay_ratios))
    rho_archived = float(spearmanr([v["experimental_concentration"] for v in hct_compare],
                         [v["published_ratio"]["Apoptosis"] for v in hct_compare]).statistic)
    rho_even = float(spearmanr([v["experimental_concentration"] for v in hct_compare],
                     [v["equal_weight_workbook_ratio"]["Apoptosis"] for v in hct_compare]).statistic)
    return dict(yeast=yeast_verification,mcf7=mcf_compare,colorectal=crc_compare,hct116=hct_compare,
                hct_apoptosis_concentration_spearman=dict(archived=rho_archived,equal_weight=rho_even),
                published_timing=published_times,
                workbook_sha256={p.name:sha256(p.read_bytes()).hexdigest() for p in (timings_book,mcf,crc,hct)})


def cross_check(data):
    matched = {}
    for matlab_key,cpu_key in (("case1-retry-matlab-deterministic","case1-wsl-cpu"),
        ("case2-0-matlab-deterministic","case2-cpu-0"),("case2-7-matlab-deterministic","case2-cpu-7"),
        ("case3-128-matlab-deterministic","case3-cpu-0-pilot"),("case4-128-matlab-deterministic","case4-cpu-0-pilot")):
        matlab,cpu = data.get(matlab_key,{}),data.get(cpu_key,{})
        if matlab.get("status")!="complete" or cpu.get("status")!="complete":
            continue
        hashed = "orbit_summaries" in matlab
        if hashed:
            wanted = {row["orbit_sha256"]:row["basin"] for row in matlab["orbit_summaries"]}
        else:
            wanted = {key(row["states"]):row["basin"] for row in matlab["attractors"]}
        compared = compare_attractors(cpu,wanted,cpu["starts"]-cpu["unresolved"],hashed=hashed)
        matched[matlab_key] = compared
    for reference, replay in (("boolnet-yeast", "case1-wsl-cpu"), ("boolnet-mcf7", "case2-cpu-7")):
        if reference in data and data[reference]["status"]=="complete":
            row = data[reference]
            expected = {key(v["states"]):v["count"]/row["starts"] for v in row["attractors"]}
            matched[reference] = compare_attractors(data[replay],expected,row["starts"])
    groups = defaultdict(dict)
    for label,row in data.items():
        if label.startswith("scale-") and row.get("status")=="complete":
            groups[label.rsplit("-",1)[0].replace("scale-crc-anf","scale-crc")][row["mode"]] = row["trace_hash"]
    for label,methods in groups.items():
        if len(set(methods.values()))>1:
            raise AssertionError(f"Matched trajectories differ for {label}")
    return matched


def check_paired_trajectories(data):
    pairs = defaultdict(list)
    for name,row in data.items():
        if row.get("status")!="complete" or row.get("mode") not in ("cpu","cuda","direct-packed"):
            continue
        if not row.get("initial_sha256") or "attractor_count" not in row:
            continue
        key_parts = (row["case"],row["condition"],row["initial_sha256"],row["horizon"])
        signature = row.get("orbit_counts_sha256") or cycle_counts_id(row["attractors"])
        pairs[key_parts].append((name,signature,row["unresolved"]))
    for settings,items in pairs.items():
        if len({(digest,unresolved) for _,digest,unresolved in items})>1:
            raise AssertionError(f"Methods disagree on cycle identities or basin counts for {settings}")
    return [dict(case=k[0],condition=k[1],start_hash=k[2],horizon=k[3],runs=[r[0] for r in group])
            for k,group in pairs.items() if len(group)>1]


def timing_csv(data,out):
    headings = ["record","status","mode","case","condition","starts","analyzed_states","horizon",
                "variables","prep_s","cold_s","warm_s","wall_s","cpu_s","peak_rss_mib",
                "peak_gpu_mib","quantum_circuits","template_wires","submitted_wires",
                "compiled_gates","compiled_depth","unresolved","reason"]
    with out.open("w",newline="",encoding="utf-8") as f:
        writer = csv.DictWriter(f,fieldnames=headings)
        writer.writeheader()
        for name,row in sorted(data.items()):
            setup = row.get("preparation_s",row.get("input_setup_seconds",0))
            passes = row.get("passes",[])
            cold = setup+passes[0]["seconds"] if passes else row.get("wall_seconds")
            writer.writerow(dict(record=name,status=row.get("status"),mode=row.get("mode"),case=row.get("case"),
                condition=row.get("condition"),starts=row.get("starts"),analyzed_states=row.get("analyzed_states"),
                horizon=row.get("horizon"),variables=row.get("variables",row.get("n")),prep_s=setup,cold_s=cold,
                warm_s=passes[1]["seconds"] if len(passes)>1 else None,
                wall_s=row.get("process_wall_s", row.get("wall_s", row.get("wall_seconds"))),
                cpu_s=row.get("cpu_s",row.get("cpu_seconds")),
                peak_rss_mib=row.get("peak_process_rss_mib",row.get("max_rss_mib") if "wrapper_rss_mib" in row else None),
                peak_gpu_mib=row.get("gpu_used_peak_mib"),quantum_circuits=row.get("circuits"),template_wires=row.get("max_wires"),
                submitted_wires=row.get("max_submitted_wires"),compiled_gates=row.get("compiled_gates"),
                compiled_depth=row.get("compiled_max_depth"),unresolved=row.get("unresolved"),reason=row.get("reason")))


def figures(data,audit,out):
    plt.rcParams.update({"font.size":10,"axes.spines.top":False,"axes.spines.right":False,"svg.hashsalt":"atlantis"})
    def save(fig,name):
        path = out/(name+".svg")
        fig.savefig(path,metadata={"Date":None})
        lines = path.read_text(encoding="utf-8").splitlines()
        path.write_text("\n".join(line.rstrip() for line in lines)+"\n",encoding="utf-8")
        plt.close(fig)

    yeast = audit["yeast"]
    raw = data["yeast-trajectory"]
    p = dict(raw["state_probabilities"])
    fig,axes = plt.subplots(1,3,figsize=(12.4,3.6),layout="constrained")
    # Original landscape quantities with a deterministic state-index projection.
    # The projection preserves the full sampling grid and avoids implying that
    # horizontal distance is a biological or Hamming distance.
    grid = np.asarray([p[k] for k in range(1,2049)]).reshape(32,64)
    for ax,values,title in zip(axes[:2],(grid,-np.log(np.maximum(grid,1e-300))),
                               ("Probability landscape","Potential energy landscape")):
        img = ax.imshow(values,cmap="viridis",origin="lower",aspect="auto")
        xy = np.asarray([divmod(i-1,64)[::-1] for i in yeast["forward_ids"]])
        ax.plot(xy[:,0],xy[:,1],"o-",color="white",linewidth=1,markersize=2.5)
        ax.set(xlabel="State index column",ylabel="State index row",title=title)
        fig.colorbar(img,ax=ax,shrink=.77)
    ids = yeast["forward_ids"]
    axes[2].plot(range(1,14),[p[k] for k in ids],"o-",color=COLORS[0])
    axes[2].set(xlabel="Step in the published trajectory",ylabel="Stationary probability",yscale="log",
                title="Start signal to stationary G1")
    save(fig,"case1-yeast-landscapes")

    fig=plt.figure(figsize=(7.3,4.8),layout="constrained")
    ax=fig.add_subplot(projection="3d")
    basin_grid=np.zeros((32,64))
    for row in data["case1-wsl-cpu"]["attractors"]:
        cell=int(row["states"][0],2)
        basin_grid[cell//64,cell%64]=row["count"]/2048
    Y,X=np.indices(basin_grid.shape)
    ax.plot_surface(X,Y,basin_grid,color=COLORS[0],rstride=1,cstride=1,linewidth=0,shade=True)
    ax.text(4,1,basin_grid[1,4]+.035,"Stationary G1",fontsize=9)
    ax.set(title="Yeast deterministic attractor landscape",xlabel="State index column",
           ylabel="State index row",zlabel="Basin fraction",zlim=(0,1))
    ax.view_init(elev=29,azim=-125)
    save(fig,"case1-basin-landscape")

    mcf = [r for r in audit["mcf7"] if "published_atlantis" in r]
    fig,ax = plt.subplots(figsize=(8,3.9),layout="constrained")
    x = np.arange(len(mcf))
    for j,(name,label) in enumerate((("reproduced_apoptosis","Replicated ATLANTIS"),
                          ("choi_predicted","Choi model"),("choi_experimental","Choi experiments"))):
        ax.bar(x+(j-1)*.25,[r[name]*100 for r in mcf],width=.24,label=label,color=COLORS[j])
    ax.set(xticks=x,xticklabels=[r["condition"].replace("Etoposide","E").replace("Nutlin","N").replace("Wip1 KD","W") for r in mcf],
           ylabel="Apoptosis (%)",title="MCF-7 treatment comparison")
    ax.legend(frameon=False)
    save(fig,"case2-mcf7-fate")
    points=data.get("case2-stochastic-five-points",{}).get("point_fates",[])
    if points:
        points=sorted(points,key=lambda row:(row["fate"],-row["probability"]))
        fig,ax=plt.subplots(figsize=(8.4,3.8),layout="constrained")
        positions=np.arange(len(points))
        ax.bar(positions,[row["probability"] for row in points],
               color=[COLORS[0] if row["fate"]=="Apoptosis" else COLORS[1] for row in points])
        ax.set(xticks=positions,xticklabels=[row["bits"]+"\n"+row["fate"] for row in points],
               ylabel="Probability in pruned state space",title="MCF-7 triple-treatment point attractors")
        ax.tick_params(axis="x",labelsize=8)
        save(fig,"case2-five-attractors")

    crc = audit["colorectal"]
    fig,ax = plt.subplots(figsize=(8,3.6),layout="constrained")
    x = np.arange(len(crc))
    for j in range(3):
        ax.plot(x,[r["independently_replayed"][j] for r in crc],"o-",alpha=.6,color=COLORS[j],label=f"Replay {j+1}")
    ax.plot(x,[r["published_text"] for r in crc],"ks:",label="Published text")
    ax.plot(x,[r["workbook_pooled_mean"] for r in crc],"k--",label="Published workbook mean")
    ax.set(xticks=x,xticklabels=["Control","APC","+ KRAS","+ PTEN","+ TP53"],ylabel="Standalone normal proliferation",
           xlabel="Successive additions",ylim=(0,.9))
    ax.legend(frameon=False,ncol=2,fontsize=8)
    save(fig,"case3-colorectal-fate")
    fig,axes=plt.subplots(1,3,figsize=(10,3.2),layout="constrained")
    for fate,ax in zip(("Abnormal Proliferation","Metastasis","Tumor Progression"),axes):
        for j in range(3):
            ax.plot(x,[r["replay_fate_metrics"][fate][j] for r in crc],"o-",ms=3,
                    color=COLORS[j],label=f"Replay {j+1}")
        ax.set(title=fate,xticks=x,xticklabels=["Ctrl","APC","+KRAS","+PTEN","+TP53"],ylim=(0,1.05))
        ax.tick_params(axis="x",labelsize=8)
    axes[0].set_ylabel("Resolved-conditional fraction")
    axes[0].legend(frameon=False,fontsize=7)
    save(fig,"case3-other-fates")

    hct = audit["hct116"]
    fig,axs = plt.subplots(2,3,figsize=(13,6.3),layout="constrained")
    x = np.arange(len(hct))
    for f,ax in zip(FATES,axs.ravel()):
        ax.bar(x,[r["published_ratio"][f] for r in hct],color=COLORS[0],label="Workbook")
        ax.plot(x,[r["equal_weight_workbook_ratio"][f] for r in hct],"o",color=COLORS[1],ms=3,
                label="Equal-weight runs")
        ax.plot(x,[r["independently_replayed_ratios"][f] for r in hct],"x",color=COLORS[2],ms=4,label="Python replay")
        ax.axhline(1,color="#777777",linewidth=.7)
        ax.set(title=f,ylabel="Relative to control")
    axs[0,0].legend(frameon=False,fontsize=8)
    ax = axs[1,2]
    ax.plot(x,[r["experimental_concentration"] for r in hct],"o",color=COLORS[2])
    ax.set(title="Experimental sensitivity",ylabel="50% inhibition, workbook values",yscale="log")
    for ax in axs.ravel():
        ax.set_xticks(x,[r["target"] for r in hct],rotation=75,fontsize=7)
    save(fig,"case4-hct116-sensitivity")

    fig,ax=plt.subplots(figsize=(9,4.0),layout="constrained")
    groups = [
        ("Yeast exhaustive",["case1-retry-matlab-deterministic","case1-wsl-cpu","case1-cuda","case1-direct"]),
        ("MCF-7 triple exhaustive",["case2-7-matlab-deterministic","case2-cpu-7","case2-cuda-7","case2-direct-7"]),
        ("HCT-116 128 starts",["case4-128-matlab-deterministic","case4-cpu-0-pilot","retry-4-0-128-cuda","retry-4-0-128-direct-packed"])]
    for i,(_,names) in enumerate(groups):
        for j,n in enumerate(names):
            row=data.get(n,{})
            if row.get("status")!="complete":
                continue
            value = row["wall_seconds"] if "wall_seconds" in row else row.get("preparation_s",0)+row["passes"][0]["seconds"]
            ax.bar(i+(j-1.5)*.19,value,.18,color=COLORS[j],
                   label=["MATLAB ATLANTIS","Python CPU","Native CUDA","Direct GPU quantum"][j] if i==0 else None)
    ax.set(yscale="log",xticks=range(len(groups)),xticklabels=[g[0] for g in groups],ylabel="Matched workload time (s)")
    ax.legend(frameon=False)
    save(fig,"matched-runtime")

    fig,ax=plt.subplots(figsize=(8,3.8),layout="constrained")
    for mode,label,color in zip(("vector","cuda","direct"),("Vector CPU","Native CUDA","Direct GPU quantum"),COLORS):
        rows = sorted((r for n,r in data.items() if n.startswith("scale-") and r.get("mode")==mode
                       and r.get("status")=="complete"),key=lambda r:r["n"])
        if rows:
            ax.plot([r["n"] for r in rows],[r["preparation_s"]+r["passes"][0]["seconds"] for r in rows],
                    "o-",color=color,label=label)
    ax.set(xscale="log",yscale="log",xlabel="Boolean variables",ylabel="Cold time (s)",
           title="Eight starts and eight synchronous updates")
    if ax.lines:
        ax.legend(frameon=False)
    save(fig,"network-scalability")


def dump(path,value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")


def archive(path,source,reports):
    # The full 201-variable witnesses are substantially larger than the
    # summaries. Preserve them in an external archive with an entry manifest.
    files = [(f,"original-runs/"+f.name) for f in sorted(source.iterdir())
             if f.is_file() and (f.suffix in (".json",".log") or "-matlab-" in f.name and f.suffix==".mat")]
    files += [(f,"reports/"+f.name) for f in sorted(reports.iterdir())
              if f.is_file() and f.suffix in (".md",".svg",".json",".csv") and f!=path]
    hashes = {}
    with ZipFile(path,"x",compression=ZIP_DEFLATED,compresslevel=5) as out:
        for source_path,name in files:
            with source_path.open("rb") as stream:
                hashes[name] = file_digest(stream,"sha256").hexdigest()
            out.write(source_path,name)
        out.writestr("SHA256SUMS", "\n".join(f"{value}  {name}" for name,value in hashes.items())+"\n")
    with ZipFile(path) as container:
        bad=container.testzip()
        if bad is not None:
            raise ValueError(f"Archive CRC check failed for {bad}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--archive",type=Path,help="Optional external ZIP containing complete original records")
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    data = collect(args.raw,args.output)
    audit = read_audit(data)
    audit["same_host_matlab"] = cross_check(data)
    audit["paired_trajectories"] = check_paired_trajectories(data)
    dump(args.output/"independent-verification.json",audit)
    timing_csv(data,args.output/"benchmark-runs.csv")
    figures(data,audit,args.output)
    if args.archive:
        archive(args.archive,args.raw,args.output)
    print("Validated source comparisons and generated the replication figures.")


if __name__ == "__main__":
    main()
