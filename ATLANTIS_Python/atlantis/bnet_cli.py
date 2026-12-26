"""Command-line planning and strict GPU discovery for BNET files."""
import argparse
from dataclasses import fields
import json
from pathlib import Path

from .bnet import load_bnet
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
    parser.add_argument("--mode", choices=MODES, default="auto")
    parser.add_argument("--distribution", choices=("uniform", "zero", "boolean", "threshold"), default="uniform")
    parser.add_argument("--compiler", choices=COMPILERS)
    parser.add_argument("--confidence", type=float, default=.95)
    for field in fields(BnetSettings):
        if type(field.default) is bool:
            parser.add_argument("--"+field.name.replace("_", "-"), action="store_true")
    for field in fields(BnetSettings):
        if type(field.default) is int:
            profile = {"circuit_budget": 50000, "direct_batch_size": 128, "timeout": 290, "direct_pack_width": None}
            parser.add_argument("--"+field.name.replace("_", "-"), type=int,
                                default=profile.get(field.name, field.default))
    parser.add_argument("--plan", action="store_true", help="Show estimates without launching GPU circuits")
    parser.add_argument("--compact", action="store_true", help="Write compact result JSON")
    parser.add_argument("--output", type=Path, help="Write the complete JSON result to this file")
    args = parser.parse_args(argv)
    if args.compiler is None:
        args.compiler = "anf" if args.archive else "auto"
    if args.direct_pack_width is None:
        args.direct_pack_width = 12 if args.mode in ("auto", "direct") else 0
    try:
        settings = BnetSettings(**{field.name: getattr(args, field.name) for field in fields(BnetSettings)})
        if args.archive:
            if args.network or args.config:
                raise ValueError("Archived manifests already specify the model and configuration")
            result = run_archive(args.archive, settings, planning=args.plan, prefix=args.archive_prefix)
        else:
            if not args.network or args.archive_prefix:
                raise ValueError("Select a BNET model or an archived cohort")
            network = load_bnet(args.network, **configuration(args.config))
            result = plan_bnet(network, settings) if args.plan else run_bnet(network, settings)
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
