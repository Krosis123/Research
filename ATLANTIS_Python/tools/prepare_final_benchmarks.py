"""Check original case sources and freeze shared cohorts from published BNET models."""
import argparse
from csv import reader
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np
from scipy.io import savemat

from atlantis.bnet import BnetRule, PRECEDENCE, TOKEN, load_bnet
from atlantis.bnet_archive import load_archive
from atlantis.bnet_cli import configuration
from atlantis.model import decimal_to_binary
from atlantis.quantum.bnet_engine import _encoding
from tools.replicate_atlantis_cases import DATA, load_case, table


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def entry(path):
    return dict(path=path.name, sha256=fingerprint(path))


def save(path, data):
    path.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")


def original_audit(bundle, output, sources):
    catalog = json.loads((bundle/"CATALOG.json").read_text(encoding="utf-8"))
    cases = {}
    cohorts = []
    for record in catalog:
        manifest = bundle/record["manifest"]
        data, converted, starts, _, reference = load_archive(manifest)
        case, condition, cohort = data["case"], data["condition_index"], data["replicate"]
        source = load_case(case, condition, cohort, 0)
        model = source.model
        assert source.condition == data["condition"], (source.condition, data["condition"])
        np.testing.assert_array_equal(starts, source.states)
        assert data["node_names"] == model.names
        assert sum(row["count"] for row in reference["attractors"])+reference["unresolved"] == len(starts)
        if (case,condition) not in cases:
            checked_rules = 0
            checked_rows = 0
            fixed = {model.index(name):value for name,value in model.clamped.items()}
            assert {converted.index(name):bit for name,bit in converted.clamped.items()} == fixed
            for index, rule in enumerate(converted.rules):
                if index in fixed:
                    assert rule is None
                    continue
                inputs, values = table(model, index)
                assert rule is not None
                free = sorted((set(inputs) | set(rule.sources))-fixed.keys())
                rows = np.zeros((1 << len(free), model.n), dtype=np.uint8)
                for col,bit in fixed.items():
                    rows[:,col] = bit
                if free:
                    rows[:,free] = decimal_to_binary(range(len(rows)), len(free))
                indices = rows[:,inputs] @ (1 << np.arange(len(inputs)-1, -1, -1))
                np.testing.assert_array_equal(np.broadcast_to(rule.evaluate(rows), len(rows)),
                                              np.asarray(values)[indices],
                                              err_msg=f"{record['manifest']} {model.names[index]}")
                checked_rules += 1
                checked_rows += len(rows)
            if case <= 2:
                for offset in range(0, len(starts), 4096):
                    rows = starts[offset:offset+4096]
                    np.testing.assert_array_equal(model.step(rows), converted.step(rows))
            cases[case,condition] = dict(case=case, condition=data["condition"], nodes=model.names,
                checked_rules=checked_rules, checked_local_rows=int(checked_rows),
                checked_full_assignments=len(starts) if case <= 2 else 0,
                converted=data["model"], fixed=data["fixed_inputs"],
                original_inputs={p.relative_to(DATA).as_posix():fingerprint(p)
                                 for p in (source.network_csv, source.mutation_path,
                                           source.inputs_path, source.fate_path) if p})
        cohorts.append(dict(manifest=entry(manifest), starts=data["starts"], initial_sha256=data["initial_sha256"],
             horizon=data["horizon"], state_payload=data["states"], reference=data["reference"],
             source_state_list=entry(source.start_path) if source.start_path else None))
    files = {p.relative_to(DATA).as_posix():fingerprint(p) for folder in DATA.glob("Case Study *")
             for p in (folder/"Input Files").rglob("*") if p.is_file()}
    documents = {name:fingerprint(sources/name) for name in ("paper.xml","ATLANTIS-supplement.pdf","supplement-full.zip")
                 if (sources/name).is_file()}
    save(output, dict(article="https://doi.org/10.1038/s41598-018-22031-3", documents=documents,
                      source_input_files=files, models=list(cases.values()), cohorts=cohorts))
    print(len(cases), "models and", len(cohorts), "cohorts verified", flush=True)


def bma_thresholds(names, original):
    variables = json.loads(original.read_text(encoding="utf-8-sig"))["Model"]["Variables"]
    groups, matched = [], set()
    for variable in variables:
        component = variable["Id"]
        upper = int(variable["RangeTo"])
        assert int(variable["RangeFrom"]) == 0
        prefix = re.compile(rf"^v_v{component}(?:_|$)")
        labels = [name for name in names if prefix.match(name)]
        assert len(labels) == upper, (component, upper, labels)
        if upper > 1:
            levels = {int(re.search(r"_b(\d+)$", name)[1]):name for name in labels}
            assert set(levels) == set(range(1,upper+1)), (component, levels)
            groups.append([levels[level] for level in range(1,upper+1)])
        matched.update(labels)
    assert matched == set(names)
    return groups


def source_cohorts(source, bundle, key, label, model_id, config, source_url, gene_count, metadata, bma,
                   *, sizes=(8,128,1024,10000), horizon=200, seed=18817, discovery_stream=False):
    bundle.mkdir(parents=True, exist_ok=True)
    text = source.read_text(encoding="utf-8-sig")
    options = configuration(config)
    inputs = options.get("inputs", {})
    encoding = options.get("encoding", {})
    if encoding and encoding["model_sha256"] != fingerprint(source):
        raise ValueError("Source disagrees with the published encoding manifest")
    # Relabel tokens bijectively while retaining the original ordered names.
    pairs = [tuple(part.strip() for part in (next(reader([line], strict=True)) if '"' in line else line.split(",",1)))
             for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if [v.casefold() for v in pairs[0]] == ["targets", "factors"]:
        pairs = pairs[1:]
    equations = dict(pairs)
    if len(equations) != len(pairs):
        raise ValueError("Duplicate targets in original source")
    names = dict.fromkeys(equations)
    operators = set(PRECEDENCE) | {"(", ")", "0", "1"}
    for rule in equations.values():
        for token in TOKEN.findall(rule):
            if token not in operators:
                names.setdefault(token.strip("`"), None)
    aliases = {name: f"v{i}" for i,name in enumerate(names)}
    fixed = {aliases[name]:inputs.get(name, 0) for name in names if not equations.get(name)}
    if set(inputs) - (set(names) - {name for name,rule in equations.items() if rule}):
        raise ValueError("Source input configuration cannot be matched to missing rules")
    original_groups = bma_thresholds(names, bma) if bma else encoding.get("threshold_groups", [])
    groups = [[aliases[name] for name in group] for group in original_groups]
    lines = ["targets, factors"]
    for name, alias in aliases.items():
        expr = " ".join(token if token in operators else aliases[token.strip("`")]
                        for token in TOKEN.findall(equations.get(name, "")))
        lines.append(f"{alias}, {expr}")
    model_path = bundle/f"{key}.bnet"
    model_path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    model = load_bnet(model_path, inputs=fixed, threshold_groups=groups)
    for name, converted in zip(names, model.rules, strict=True):
        if equations.get(name):
            original = BnetRule(equations[name], list(names))
            assert (original.instructions, original.result) == (converted.instructions, converted.result)
        else:
            assert converted is None
    verify, sample = _encoding(model)
    seed_input = np.random.SeedSequence(seed).spawn(2)[0] if discovery_stream else seed
    starts = verify(sample(np.random.default_rng(seed_input), max(sizes)))
    raw = bundle/f"{key}-source.bnet"
    raw.write_bytes(source.read_bytes())
    provenance = dict(label=label, distinct_genes=gene_count, source=source_url,
                      original=entry(raw), converted=entry(model_path),
                      config_sha256=fingerprint(config) if config else None,
                      metadata_sha256=fingerprint(metadata) if metadata else None,
                      original_bma_sha256=fingerprint(bma) if bma else None,
                      explicit_inputs=inputs, other_external_inputs="fixed to zero for this experiment",
                      initial_distribution="uniform valid threshold" if groups else "uniform Boolean",
                      seed=seed, discovery_stream=discovery_stream,
                      rule_check="exact equality of the parsed Boolean instruction sequences after relabelling")
    save(bundle/f"{key}-provenance.json", provenance)
    for size in sizes:
        state_path = bundle/f"{key}-{size}.npz"
        rows = starts[:size]
        np.savez_compressed(state_path, states=np.packbits(rows, axis=1))
        save(bundle/f"{key}-{size}.json", dict(schema="atlantis-source-cohort-v1", case=model_id,
             condition=label, condition_index=0, replicate=1, starts=size, horizon=horizon,
             node_names=list(names), initial_sha256=sha256(rows.tobytes()).hexdigest(),
             model=entry(model_path), states=entry(state_path), threshold_groups=groups, fixed_inputs=fixed,
             provenance=provenance))
    print(label, model.n, "Boolean variables", flush=True)


def v101_cohorts(case_root, bundle):
    branch = "https://github.com/Krosis123/Research/tree/e1d4e89/ATLANTIS_Python/case%20study%20networks"
    cases = (
        ("CaseStudy1", "Network-corrected.bnet", 8, "v101-1"),
        ("CaseStudy2a", "Network.bnet", 256, "v101-2a"),
        ("CaseStudy2b", "Network-13gene.bnet", 256, "v101-2b"),
        ("CaseStudy3", "Network.bnet", 256, "v101-3"),
        ("CaseStudy4", "Network.bnet", 128, "v101-4"),
        ("CaseStudy4", "Network-basal0.bnet", 128, "v101-4-basal0"),
        ("CaseStudy5_TCGA_CV_7103", "Network.bnet", 64, "v101-5"),
        ("CaseStudy6_TCGA_CV_7438", "Network.bnet", 64, "v101-6"),
    )
    for number,(folder, filename, size, key) in enumerate(cases, 12):
        location = case_root/folder
        configs = sorted((location/"input-conditions").glob("inputs_*.json"), key=lambda path: path.name)
        if not configs:
            default = location/"Network-inputs.json"
            configs = [default if default.is_file() else None]
        for config in configs:
            suffix = f"-{config.stem.removeprefix('inputs_')}" if len(configs)>1 else ""
            source_cohorts(location/filename, bundle, key+suffix, key+suffix, number, config, branch,
                           None, None, None, sizes=(size,), horizon=256, seed=42, discovery_stream=True)


def matlab_input(manifest, output):
    data, network, starts, _, _ = load_archive(manifest, include_reference=False)
    fixed = {network.index(name):bit for name,bit in network.clamped.items()}
    sources = np.empty((network.n,1), dtype=object)
    rules = sources.copy()
    remaining = 32_000_000  # 256 MB of MATLAB doubles, plus bounded evaluation batches.
    for i, rule in enumerate(network.rules):
        if i in fixed:
            support, values = (), [fixed[i]]
        else:
            support = tuple(j for j in rule.sources if j not in fixed)
            count = 1 << len(support)
            if count > min(remaining, 1 << 24):
                raise ValueError(f"Truth-table adapter budget at {data['node_names'][i]} ({len(support)} free inputs)")
            remaining -= count
            values = np.empty(count,dtype=np.uint8)
            shifts = np.arange(len(support)-1,-1,-1,dtype=np.uint32)
            for start in range(0,count,8192):
                stop = min(start+8192,count)
                rows = np.zeros((stop-start,network.n), dtype=np.uint8)
                for col, value in fixed.items():
                    rows[:,col] = value
                if support:
                    labels = np.arange(start,stop,dtype=np.uint32)
                    rows[:,support] = (labels[:,None] >> shifts) & 1
                values[start:stop] = rule.evaluate(rows)
        sources[i,0] = (np.asarray(support,dtype=float)+1).reshape(1,-1)
        rules[i,0] = np.asarray(values,dtype=float).reshape(-1,1)
    savemat(output, dict(sources=sources, rules=rules, states=starts,
                         names=np.asarray(data["node_names"],dtype=object), fate_path=""), do_compression=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("audit")
    for name in ("bundle","output","sources"):
        audit.add_argument(name, type=Path)
    source = commands.add_parser("source")
    source.add_argument("source", type=Path)
    source.add_argument("bundle", type=Path)
    source.add_argument("key")
    source.add_argument("label")
    source.add_argument("model_id", type=int)
    source.add_argument("source_url")
    source.add_argument("--config", type=Path)
    source.add_argument("--gene-count", type=int)
    source.add_argument("--metadata", type=Path)
    source.add_argument("--bma", type=Path)
    matlab = commands.add_parser("matlab")
    matlab.add_argument("manifest",type=Path)
    matlab.add_argument("output",type=Path)
    v101 = commands.add_parser("v101")
    v101.add_argument("case_root", type=Path)
    v101.add_argument("bundle", type=Path)
    args = parser.parse_args()
    if args.command=="audit":
        original_audit(args.bundle,args.output,args.sources)
    elif args.command=="source":
        source_cohorts(args.source,args.bundle,args.key,args.label,args.model_id,args.config,
                       args.source_url,args.gene_count,args.metadata,args.bma)
    elif args.command=="matlab":
        matlab_input(args.manifest,args.output)
    else:
        v101_cohorts(args.case_root,args.bundle)


if __name__ == "__main__":
    main()
