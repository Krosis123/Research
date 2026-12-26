"""Same-start case-study replay using the published ATLANTIS data."""
import argparse
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

import numpy as np
from scipy.io import savemat

from atlantis.analysis import Attractor, map_trajectory, probabilistic_analysis
from atlantis.bnet import load_bnet
from atlantis.fates import load_fate_logic
from atlantis.io import load_fixed_nodes, load_mutations, load_rules, load_states, load_weighted, read_rows
from atlantis.model import binary_to_decimal, decimal_to_binary
from atlantis.states import all_states

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "supplementary" / "03_Supplementary Data"
FATE = "Cell Fate Determination Logic.csv"
MCF = ("Control", "Nutlin", "Wip1 KD", "Nutlin + Wip KD")
MODES = ("cpu", "cuda", "direct-packed", "prob-prune", "prob-full", "prob-archived",
         "prob-saved-subset", "matlab-input", "boolnet-input")


@dataclass
class Case:
    model: object
    states: np.ndarray
    fate_path: Path
    folder: Path
    condition: str
    network_csv: Path | None = None
    mutation_path: Path | None = None
    inputs_path: Path | None = None
    start_path: Path | None = None


def load_case(number, condition, replicate, starts):
    folder = DATA / f"Case Study {number}" / "Input Files"
    if number == 1:
        network_csv = folder / "NetworkFile.csv"
        network = load_weighted(network_csv)
        spec = Case(network, all_states(network.n), folder / FATE, folder, "Yeast",
                    network_csv=network_csv)
    elif number == 2:
        background, treatment = divmod(condition, 4)
        grouped = ("DNA Damge OFF/Control_MCF7 (0).csv", "DNA Damge ON/Etoposide.csv")
        network_csv = folder / "Network files" / grouped[background]
        mutation = folder / "Mutation Files" / f"{MCF[treatment]}.txt"
        network = load_weighted(network_csv).mutate(load_mutations(mutation))
        label = ("Etoposide + " if background else "") + MCF[treatment]
        spec = Case(network, all_states(network.n), folder / FATE, folder, label,
                    network_csv, mutation)
    else:
        details = folder / "Network Details"
        network = load_rules(details / "Node List.txt", details / "Boolean logic for nodes",
                             missing_policy="unspecified")
        inputs = next(folder.glob("**/Input Node States.csv"))
        fate = next(folder.glob(f"**/*{FATE}"))
        external = load_fixed_nodes(inputs)
        network.clamped = {network.names[network.index(n)]: v for n, v in external.items()}
        placeholders = set(network.metadata["unspecified_rules"]) - network.clamped.keys()
        orphan_idx = {network.index(name) for name in placeholders}
        assert len(external) == 13 and len(orphan_idx) == 4
        assert not orphan_idx.intersection(load_fate_logic(fate, network).nodes)
        assert not any(orphan_idx.intersection(rule.sources) for rule in network.rules if rule)
        network.clamped.update(dict.fromkeys(sorted(placeholders), 0))
        # Path objects sort case-insensitively on Windows. Archived condition indices
        # were assigned by filename on Linux and must select the same intervention.
        mutation = sorted((folder / "Mutation Files").glob("*.txt"), key=lambda path: path.name)[condition]
        network = network.mutate(load_mutations(mutation))
        archive = folder / "Network State Lists" / f"Simulation {replicate}.mat"
        states = load_states(archive, network.n)
        for name, value in network.clamped.items():
            states[:, network.index(name)] = value
        spec = Case(network, states, fate, folder, mutation.stem, mutation_path=mutation,
                    inputs_path=inputs, start_path=archive)
    spec.states = spec.states[:starts].copy() if starts else spec.states
    return spec


def signatures(model, begin, update, horizon, reference=None):
    """Track the first repeat of each start using synchronous batched updates."""
    positions = np.arange(len(begin))
    current = begin.copy()
    paths = []
    seen = [{} for _ in begin]
    cycles = {}
    transient = Counter()
    for tick in range(horizon + 1):
        encoded = np.packbits(current, axis=1)
        keep = []
        for row, index in enumerate(positions):
            key = encoded[row].tobytes()
            at = seen[index].get(key)
            if at is None:
                seen[index][key] = tick
                keep.append(row)
                continue
            track = [frame[index].tobytes() for frame in paths[at:]]
            point = track.index(min(track))
            canonical = tuple(track[point:] + track[:point])
            cycles.setdefault(canonical, []).append(int(index))
            transient[at] += 1
        if not keep or tick == horizon:
            break
        frame = np.empty_like(begin)
        frame[positions] = current
        paths.append(frame)
        positions = positions[keep]
        old = current[keep]
        current = update(old)
        if reference is not None:
            np.testing.assert_array_equal(current, reference(old))
    return cycles, transient


def check_cycles(model, cycles, fate, population):
    rows = []
    combined = Counter()
    for key, members in sorted(cycles.items()):
        sequence = np.array([list(state) for state in key], dtype=np.uint8)
        np.testing.assert_array_equal(model.step(sequence), np.roll(sequence, -1, axis=0))
        assert len(set(key)) == len(key)
        name = fate.associate(Attractor(sequence, 0).stratified) or "unclassified"
        count = len(members)
        combined[name] += count
        rows.append(dict(states=["".join(map(str, row)) for row in sequence],
                         period=len(sequence), count=count, fate=name))
    resolved = sum(combined.values())
    return dict(attractors=rows, attractor_count=len(rows), unresolved=population - resolved,
                fate_counts=dict(combined), fate_fractions_all={k: v/population for k, v in combined.items()},
                fate_fractions_resolved={k: v/resolved for k, v in combined.items()})


def table(model, index):
    """Return the exact local truth-table view used to export a BNET."""
    if model.weights is None:
        rule = model.rules[index]
        return rule.sources, rule.outputs
    sources = sorted({index, *map(int, np.flatnonzero(model.weights[:, index]))})
    rows = decimal_to_binary(range(2**len(sources)), len(sources))
    total = rows @ model.weights[sources, index] + model.basal[index]
    values = np.where(total > 0, 1, np.where(total < 0, 0, rows[:, sources.index(index)]))
    return sources, values


def write_bnet(model, path, anf=False):
    names = [f"v{i}" for i in range(model.n)]
    fixed = {names[model.index(k)]: v for k, v in model.clamped.items()}
    compiled = None
    if anf:
        from atlantis.quantum.adapter import QuantumNetwork
        compiled = QuantumNetwork(model).rules
    lines = ["targets,factors"]
    for i, name in enumerate(names):
        if name in fixed:
            lines.append(f"{name}, {fixed[name]}")
            continue
        if compiled:
            rule = compiled[i]
            monomials = []
            for mask in rule.anf_terms:
                factors = [names[g] for j,g in enumerate(rule.inputs) if mask & (1<<j)]
                monomials.append("(" + " & ".join(factors) + ")" if factors else "1")
            lines.append(f"{name}, " + (" ^ ".join(monomials) if monomials else "0"))
            continue
        sources, values = table(model, i)
        if np.all(values == values[0]):
            lines.append(f"{name}, {int(values[0])}")
            continue
        terms = []
        for value in np.flatnonzero(values):
            bits = decimal_to_binary([value], len(sources))[0]
            terms.append("(" + " & ".join(("" if bit else "!") + names[g] for g, bit in zip(sources,bits)) + ")")
        lines.append(f"{name}, " + " | ".join(terms))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return fixed


def accelerated(spec, output, arm, horizon, repeat, anf):
    import resource
    from benchmark_attractor_trajectories import build
    from benchmark_bnet_competitive import Monitor

    stats = dict(circuits=0, budget=40000, gpu_seconds=0.0, max_output_probability_error=0.0)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "network.bnet"
        clock = perf_counter()
        fixed = write_bnet(spec.model, path, anf)
        bnet = load_bnet(path)
        # Preserve even unreferenced archival coordinates in the comparison.
        # The executor treats these known constant targets as clamps.
        bnet.clamped.update(fixed)
        input_translation = perf_counter() - clock
    names = tuple(f"v{i}" for i in range(spec.model.n))
    to_bnet = [names.index(x) for x in bnet.names]
    from_bnet = np.argsort(to_bnet)
    verified = []
    with Monitor(True) as monitor:
        clock = perf_counter()
        step, pool = build(bnet, arm, len(spec.states), horizon, stats, 16)
        preparation = perf_counter() - clock + input_translation
        def update(rows):
            return step(rows[:, to_bnet])[:, from_bnet]
        for _ in range(repeat):
            before = stats["circuits"]
            clock = perf_counter()
            cycles, transient = signatures(spec.model, spec.states, update, horizon)
            output["passes"].append(dict(seconds=perf_counter() - clock, circuits=stats["circuits"] - before))
            verified.append((cycles, transient))
    reference, truth_transient = signatures(spec.model, spec.states, spec.model.step, horizon)
    if any(got != reference or observed != truth_transient for got, observed in verified):
        raise AssertionError("Accelerated and original transition paths disagree on basin membership")
    if arm == "direct-packed":
        expected_rules = spec.model.n - len(spec.model.clamped)
        if len(stats["gpu_rules"]) != expected_rules or not stats["circuits"]:
            raise AssertionError("Strict GPU accounting omits regulatory rules")
        stats["classical_fallback_rules"] = 0
    output.update(stats, **monitor.report(), preparation_s=preparation, translation_s=input_translation,
                  peak_process_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                  gpu_pool_reserved_bytes=pool.total_bytes() if pool else None)
    return reference, truth_transient


def archived_probabilities(case, saved_subset=False):
    result_root = case.folder.parent / "Output"
    if case.condition == "Yeast":
        paths = list(result_root.rglob("Steady State Probabilities.csv"))
    else:
        treated = case.condition.startswith("Etoposide + ")
        background = "1_MCF-7" if treated else "0_MCF-7"
        treatment = case.condition.removeprefix("Etoposide + ")
        paths = list((result_root / background / treatment).rglob(f"{treatment} - Steady State Probabilities.csv"))
        if saved_subset:
            paths = list((ROOT / "reference" / "Toolbox" / "Results").rglob(
                f"{treatment} - Steady State Probabilities.csv"))
    if len(paths) != 1:
        raise ValueError("No unique archived probability vector exists for this condition")
    expected = read_rows(paths[0])[1:]
    return np.asarray([r[3:3+case.model.n] for r in expected], dtype=np.uint8), np.array([float(r[2]) for r in expected])


def stochastic(spec, mode, output):
    result_input = spec.states
    expected = None
    if mode in ("prob-archived","prob-saved-subset"):
        result_input, expected = archived_probabilities(spec,mode=="prob-saved-subset")
    clock = perf_counter()
    result = probabilistic_analysis(spec.model, result_input, noise=5, degradation=.001,
                                    max_steps=1000, error=1e-7, prune=mode=="prob-prune",
                                    fate_logic=load_fate_logic(spec.fate_path, spec.model))
    output["passes"].append(dict(seconds=perf_counter() - clock))
    p = result.probabilities
    output.update(analyzed_states=len(result.states), iterations=result.iterations,
                  historical_stop=bool(result.converged), flux_residual_inf=float(result.flux_residual_inf),
                  probability_mass=float(p.sum()), transition_bytes=result.transition.nbytes)
    fates = Counter()
    for label, value in zip(result.fates, p):
        fates[label or "unclassified"] += float(value)
    output["mass_by_fate"] = dict(fates)
    output["top_states"] = [dict(bits="".join(map(str, result.states[i])), probability=float(p[i]),
                                 fate=result.fates[i]) for i in np.argsort(p)[-16:][::-1]]
    if expected is not None:
        output["max_archived_error"] = float(np.max(np.abs(p-expected)))
    if spec.condition == "Yeast":
        bounds = np.asarray(read_rows(spec.folder / "TrajectoryBounds.csv"), dtype=np.uint8)
        output["state_probabilities"] = sorted(zip(
            (1+binary_to_decimal(result.states)).tolist(), p.tolist()))
        state = bounds[0:1]
        path = []
        for _ in range(200):
            path.append(int(1+binary_to_decimal(state)[0]))
            if np.array_equal(state[0],bounds[1]):
                break
            state = spec.model.step(state)
        output["forward_trajectory_ids"] = path
        output["forward_matches_table_s2"] = path == [1093,837,965,897,905,908,156,52,56,54,117,101,69]
        if not all(np.any(np.all(result.states == row, axis=1)) for row in bounds):
            output["trajectory_status"] = "one_or_both_bounds_absent_in_analyzed_space"
        else:
            trajectory = map_trajectory(result, bounds)
            selected = result.states[trajectory]
            output["trajectory_status"] = "mapped"
            output["mapped_trajectory"] = selected.tolist()
            output["trajectory_probabilities"] = p[trajectory].tolist()
            output["deterministic_successor_agreement"] = int(np.sum(
                np.all(spec.model.step(selected[:-1]) == selected[1:], axis=1)))
    if spec.condition == "Etoposide + Nutlin + Wip KD":
        points = spec.states[np.all(spec.model.step(spec.states) == spec.states,axis=1)]
        probabilities = {row.tobytes(): float(value) for row,value in zip(result.states, p)}
        fate = load_fate_logic(spec.fate_path,spec.model)
        output["point_fates"] = [dict(bits="".join(map(str,row)), fate=fate.associate(row),
                                     probability=probabilities.get(row.tobytes())) for row in points]


def matlab_input(spec, path):
    model = spec.model
    if model.weights is None:
        clamps = {model.index(k): value for k, value in model.clamped.items()}
        entries = [((), [clamps[i]]) if i in clamps else table(model,i) for i in range(model.n)]
        sources = np.empty((model.n, 1), dtype=object)
        rules = sources.copy()
        for i,(inputs,values) in enumerate(entries):
            sources[i,0] = (np.asarray(inputs, dtype=float) + 1).reshape(1,-1)
            rules[i,0] = np.asarray(values, dtype=float).reshape(-1,1)
        settings = dict(sources=sources, rules=rules)
    else:
        settings = dict(weights=model.weights, basal=model.basal.reshape(1,-1))
    archived = np.empty((0,model.n))
    if model.weights is not None:
        try:
            archived, _ = archived_probabilities(spec)
        except ValueError:
            pass
    bounds = Path(spec.folder) / "TrajectoryBounds.csv"
    savemat(path, dict(settings, states=spec.states, names=np.asarray(model.names,dtype=object),
        fate_path=str(spec.fate_path), bounds=str(bounds) if bounds.is_file() else "",
        archived=archived, condition=spec.condition), do_compression=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=int, choices=(1,2,3,4))
    parser.add_argument("condition", type=int)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("output", type=Path)
    parser.add_argument("--replicate", type=int, choices=(1,2,3), default=2)
    parser.add_argument("--starts", type=int, default=0)
    parser.add_argument("--repeat", type=int, choices=(1,2), default=1)
    parser.add_argument("--horizon", type=int, default=200)
    parser.add_argument("--anf-export",action="store_true",help="Reuse the truth-table ANF adapter")
    args = parser.parse_args()
    record = dict(case=args.case, mode=args.mode, condition_index=args.condition, replicate=args.replicate,
                  horizon=args.horizon, passes=[])
    before = perf_counter()
    cpu = process_time()
    try:
        spec = load_case(args.case, args.condition, args.replicate, args.starts)
        if args.mode == "matlab-input":
            matlab_input(spec,args.output)
            return
        if args.mode == "boolnet-input":
            write_bnet(spec.model,args.output,args.anf_export)
            return
        record.update(condition=spec.condition, starts=len(spec.states), variables=spec.model.n,
                      bnet_export="ANF" if args.anf_export else "DNF",
                      initial_sha256=sha256(spec.states.tobytes()).hexdigest(),
                      fixed_inputs=spec.model.clamped, input_loading_s=perf_counter()-before)
        if args.mode.startswith("prob-"):
            stochastic(spec,args.mode,record)
        else:
            if args.mode == "cpu":
                for _ in range(args.repeat):
                    clock = perf_counter()
                    cycles, transients = signatures(spec.model,spec.states,spec.model.step,args.horizon)
                    record["passes"].append(dict(seconds=perf_counter()-clock))
            else:
                cycles, transients = accelerated(spec,record,args.mode,args.horizon,args.repeat,args.anf_export)
            record.update(check_cycles(spec.model,cycles,load_fate_logic(spec.fate_path,spec.model),len(spec.states)),
                          transients=dict(transients))
        record["status"] = "complete"
    except (ValueError, RuntimeError, MemoryError, TimeoutError, AssertionError, ImportError) as error:
        record.update(status="failed_or_censored", reason=f"{type(error).__name__}: {error}")
        if args.mode in ("matlab-input", "boolnet-input"):
            raise
    try:
        import resource
    except ImportError:
        pass
    else:
        record.setdefault("peak_process_rss_mib",resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
    record.update(process_wall_s=perf_counter()-before,cpu_s=process_time()-cpu)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(record,out,indent=2)
        out.write("\n")
    print(record["status"],args.output.name,flush=True)


if __name__ == "__main__":
    main()
