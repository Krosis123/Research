"""Command-line planning and strict GPU discovery for BNET files."""
import argparse
from dataclasses import fields
import json
import sys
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


def recurrence_main(argv):
    parser = argparse.ArgumentParser(
        prog="atlantis-bnet recurrence",
        description="Find distinct verified attractors reached within a coherent cutoff.",
    )
    try:
        from .quantum.bnet_recurrence import RecurrenceSettings, run_recurrence
        from .quantum.recurrence_backend import BACKENDS
    except ImportError as error:
        parser.error(str(error))
    parser.add_argument("network", type=Path, nargs="?")
    cohort = parser.add_mutually_exclusive_group()
    cohort.add_argument("--sample-size", type=int, help="Draw this many uniform legal starts with replacement")
    cohort.add_argument("--cohort", type=Path, help="Explicit binary NPY cohort in model order")
    cohort.add_argument("--archive-cohort", type=Path, help="Original ATLANTIS cohort manifest")
    parser.add_argument("--cohort-seed", type=int, help="Seed for generating legal cohort rows")
    parser.add_argument("--cohort-generator", choices=("table", "affine", "affine-mixed"), default="table",
                        help="Generate an IID table or a reversible affine Boolean-product cohort")
    parser.add_argument("--config", help="Explicit fixed inputs or threshold encoding metadata")
    parser.add_argument("--horizon", type=int, required=True)
    parser.add_argument("--period", type=int, help="Require this exact period. Omit to discover any period.")
    parser.add_argument("--distribution", choices=("uniform", "zero", "boolean", "threshold"), default="uniform")
    parser.add_argument("--backend", choices=BACKENDS, default="auto")
    parser.add_argument("--memory-mib", type=int, default=128)
    parser.add_argument("--targets", type=int, default=1, help="Stop after this many distinct witnesses")
    parser.add_argument("--attempts", type=int, default=8, help="Total attempt budget across all witnesses")
    parser.add_argument("--oracle-budget", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--plan", action="store_true", help="Compile and estimate without simulating")
    args = parser.parse_args(argv)
    values = vars(args).copy()
    path, config, planning, cohort_path, archive = (
        values.pop(key) for key in ("network", "config", "plan", "cohort", "archive_cohort"))
    try:
        rows = None
        if archive:
            if path or config:
                raise ValueError("Archived cohorts declare their own exact model and fixed inputs")
            from .bnet_archive import load_archive

            _, model, rows, _, _ = load_archive(archive, include_reference=False)
        else:
            if path is None:
                raise ValueError("Select a BNET file or an archived cohort")
            model = load_bnet(path, **configuration(config))
            if cohort_path:
                import numpy as np

                if cohort_path.suffix.lower() != ".npy":
                    raise ValueError("Use a binary NPY cohort or an ATLANTIS cohort manifest")
                rows = np.load(cohort_path, allow_pickle=False, mmap_mode="r")
        result = run_recurrence(model, RecurrenceSettings(**values), planning=planning, cohort=rows)
    except (ValueError, OSError, RuntimeError, ImportError, MemoryError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["recurrence"]:
        return recurrence_main(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("network", type=Path, nargs="?")
    parser.add_argument("--archive", type=Path, help="Select a fingerprinted ATLANTIS benchmark cohort")
    parser.add_argument("--archive-prefix", type=int, default=0, help="Preview first N archived starts")
    parser.add_argument("--config", help="JSON with explicit inputs and optional threshold_groups")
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
            parser.add_argument(flag, type=int, default=profile.get(field.name, field.default))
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
