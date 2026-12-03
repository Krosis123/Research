"""Run the Phase 8 panel sequentially with a hard per-case deadline."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from benchmark_bnet_engine import synthetic_controls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cancer", type=Path)
    parser.add_argument("metabolism", type=Path)
    parser.add_argument("epidermis", type=Path)
    parser.add_argument("epidermis_2d", type=Path)
    parser.add_argument("heldout", nargs="*", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--methods", nargs="+", default=["scalar", "cpu_tables", "cpu_vector", "cuda_boolean", "direct", "tables"])
    parser.add_argument("--case", action="append", help="Only run the selected output basename without .json")
    parser.add_argument("--synthetic-seed", type=int, default=8203)
    parser.add_argument("--starts", type=int, default=1)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    runner = Path(__file__).with_name("benchmark_bnet_competitive.py")
    with TemporaryDirectory() as tmp:
        cases = [(name, getattr(args, name)) for name in ("cancer", "metabolism", "epidermis", "epidermis_2d")]
        specifications = [(name, path, "boolean") for name, path in cases]
        specifications += [(name, path, "threshold") for name, path in cases[1:]]
        specifications += [(f"heldout-{i}", path, "boolean") for i, path in enumerate(args.heldout, 1)]
        specifications += [(p.stem, p, "boolean") for p in synthetic_controls(Path(tmp), args.synthetic_seed)]
        for name, model, law in specifications:
            if args.case and f"{name}-{law}" not in args.case:
                continue
            path = args.output_dir/f"{name}-{law}.json"
            try:
                subprocess.run([sys.executable, str(runner), str(model), "--law", law, "--starts", str(args.starts),
                                "--limit", "160", "--output", str(path), "--methods", *args.methods],
                               check=True, timeout=290)
            except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
                path.write_text(json.dumps(dict(status="failed", reason=str(error), law=law,
                                                model=model.name))+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
