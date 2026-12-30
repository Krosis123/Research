"""Command-line planning and strict GPU discovery for BNET files."""
import argparse
from dataclasses import fields, replace
import json
from pathlib import Path

from . import tison
from .bnet_archive import run_archive
from .quantum.bnet_engine import BnetSettings, COMPILERS, MODES, plan_bnet, run_bnet


def configuration(path):
    if path is None:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.keys()-{"inputs", "threshold_groups", "encoding"}:
        raise ValueError("Model configuration accepts inputs, threshold_groups, or a verified encoding manifest")
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("network", type=Path, nargs="?")
    parser.add_argument("--archive", type=Path, help="Select a fingerprinted ATLANTIS benchmark cohort")
    parser.add_argument("--archive-prefix", type=int, default=0, help="Preview first N archived starts")
    parser.add_argument("--config", help="JSON with explicit inputs and optional threshold_groups")
    parser.add_argument("--initial-states", type=Path, help="TISON named-column binary cohort CSV")
    parser.add_argument("--fixed-nodes", type=Path, help="One binary fixed-node condition CSV")
    parser.add_argument("--cell-fates", type=Path, help="TISON cell fate criteria CSV")
    parser.add_argument("--fate-allocation", choices=("mutual", "non_mutual"), default="mutual")
    parser.add_argument("--verify-transitions", action="store_true")
    parser.add_argument("--mode", choices=MODES, default="auto")
    parser.add_argument("--distribution", choices=("uniform", "zero", "boolean", "threshold"), default="uniform")
    parser.add_argument("--compiler", choices=COMPILERS)
    parser.add_argument("--confidence", type=float, default=.95)
    profile = {"circuit_budget": 50000, "direct_batch_size": 128, "timeout": 290, "direct_pack_width": None}
    for field in fields(BnetSettings):
        flag = "--" + field.name.replace("_", "-")
        if type(field.default) is bool:
            parser.add_argument(flag, action="store_true", default=field.default)
        elif type(field.default) is int:
            parser.add_argument(flag, type=int, default=None if field.name == "starts" else profile.get(field.name, field.default))
    parser.add_argument("--plan", action="store_true", help="Show estimates without launching GPU circuits")
    parser.add_argument("--compact", action="store_true", help="Write compact result JSON")
    parser.add_argument("--output", type=Path, help="Write the complete JSON result to this file")
    args = parser.parse_args(argv)
    if args.compiler is None:
        args.compiler = "anf" if args.archive else "auto"
    if args.direct_pack_width is None:
        args.direct_pack_width = 12 if args.mode in ("auto", "direct") else 0
    try:
        settings = BnetSettings(**{field.name: getattr(args, field.name) for field in fields(BnetSettings)
                                   if field.name != "starts" or args.starts is not None})
        if args.archive:
            if any((args.network, args.config, args.initial_states, args.fixed_nodes, args.cell_fates)):
                raise ValueError("Archived manifests already specify the model and configuration")
            result = run_archive(args.archive, settings, planning=args.plan, prefix=args.archive_prefix)
        else:
            if not args.network or args.archive_prefix:
                raise ValueError("Select a BNET model or an archived cohort")
            network = tison.load_network(tison.read_input(args.network), format=tison.network_format(args.network.name),
                                         name=args.network.name, **configuration(args.config))
            if args.fixed_nodes:
                network = tison.with_fixed_nodes(network, tison.read_input(args.fixed_nodes))
            rows = tison.initial_states(network, tison.read_input(args.initial_states)) if args.initial_states else None
            if rows is not None:
                if args.starts is not None and args.starts != len(rows):
                    raise ValueError("--starts must match the number of custom state rows")
                settings = replace(settings, starts=len(rows))
            fates = tison.cell_fates(network, tison.read_input(args.cell_fates)) if args.cell_fates else None
            if args.plan:
                result = plan_bnet(network, settings)
            else:
                result = run_bnet(network, settings, initial_states=rows, verify_transitions=args.verify_transitions)
                if fates is not None:
                    result["cell_fate_summary"] = fates.annotate(result["attractors"], args.fate_allocation)
    except (ValueError, OSError, RuntimeError, ImportError) as error:
        parser.error(str(error))
    formatting = {"separators": (",", ":")} if args.compact else {"indent": 2}
    data = json.dumps(result, default=str, **formatting)+"\n"
    if args.output:
        args.output.write_text(data, encoding="utf-8")
        print(args.output.resolve())
    else:
        print(data, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
