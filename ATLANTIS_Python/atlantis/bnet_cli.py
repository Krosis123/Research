"""Command-line planning and strict GPU discovery for BNET files."""
import argparse
from dataclasses import fields
import json
from pathlib import Path
import sys

from .bnet import load_bnet
from .quantum.bnet_engine import (
    COMPILERS, INTERACTIVE_PROFILE, BnetSettings, MODES, plan_bnet, rejection_message, run_bnet,
)


def configuration(path):
    if path is None:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.keys()-{"inputs", "threshold_groups", "encoding"}:
        raise ValueError("Model configuration accepts inputs, threshold_groups, or a verified encoding manifest")
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("network", type=Path)
    parser.add_argument("--config", help="JSON with explicit inputs and optional threshold_groups")
    parser.add_argument("--mode", choices=MODES, default="auto")
    parser.add_argument("--distribution", choices=("uniform", "zero", "boolean", "threshold"), default="uniform")
    parser.add_argument("--compiler", choices=COMPILERS, default=INTERACTIVE_PROFILE["compiler"])
    parser.add_argument("--confidence", type=float, default=.95)
    for field in fields(BnetSettings):
        flag = "--" + field.name.replace("_", "-")
        if type(field.default) is bool:
            parser.add_argument(flag, action="store_true", default=field.default)
        elif type(field.default) is int:
            parser.add_argument(flag, type=int, default=INTERACTIVE_PROFILE.get(field.name, field.default))
    parser.add_argument("--plan", action="store_true", help="Show estimates without launching GPU circuits")
    parser.add_argument("--output", type=Path, help="Write the complete JSON result to this file")
    args = parser.parse_args(argv)
    try:
        network = load_bnet(args.network, **configuration(args.config))
        settings = BnetSettings(**{field.name: getattr(args, field.name) for field in fields(BnetSettings)})
        if args.plan:
            result = plan_bnet(network, settings)
        else:
            result = run_bnet(network, settings)
    except (ValueError, OSError, RuntimeError, ImportError) as error:
        parser.error(str(error))
    if args.plan and result.get("rejection_reasons"):
        print(rejection_message(result), file=sys.stderr)
    data = json.dumps(result, indent=2, default=str)+"\n"
    if args.output:
        args.output.write_text(data, encoding="utf-8")
        print(args.output.resolve())
    else:
        print(data, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
