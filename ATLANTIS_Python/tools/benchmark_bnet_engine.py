"""Apply a frozen BNET GPU policy to supplied files and seeded synthetic controls."""
import argparse
import json
from pathlib import Path
import re
import tempfile

import numpy as np

from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import BnetSettings, ExecutionUnavailable, run_bnet

# Keep the settings fixed across every model in this benchmark.
POLICY = BnetSettings(mode="auto", starts=8, seed=42, horizon=256,
                      allow_classical_rules=True, memory_mib=4096, timeout=240)


def explicit_fixture(path, held, ordered_suffix):
    raw = load_bnet(path)
    inputs = {} if held is None else dict.fromkeys(raw.metadata["external_inputs"], held)
    groups = {}
    if ordered_suffix:
        for name in raw.names:
            if match := re.fullmatch(r"(.+)_b([1-9][0-9]*)", name):
                groups.setdefault(match[1], {})[int(match[2])] = name
    encoding = [[levels[i] for i in sorted(levels)] for levels in groups.values()
                if len(levels) > 1]
    return load_bnet(path, inputs=inputs, threshold_groups=encoding)


def synthetic_controls(directory, seed=741):
    rng = np.random.default_rng(seed)
    for n, fanin, disjoint in ((8, 2, True), (12, 3, False), (16, 6, False)):
        names = [f"node-{i}" for i in range(n)]
        rules = {}
        for i, name in enumerate(names):
            population = range((i//4)*4, (i//4+1)*4) if disjoint else range(n)
            sources = rng.choice(list(population), size=fanin, replace=False)
            a, b, *rest = [names[j] for j in sources]
            extra = " & " + " & ".join(rest) if rest else ""
            rules[name] = f"(!{a} & {b}{extra}) | ({a} & !{b})"
        path = directory / f"synthetic-{n}.bnet"
        path.write_text("targets,factors\n"+"".join(f"{k},{v}\n" for k, v in rules.items()), encoding="utf-8")
        yield path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="*", type=Path)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--hold-missing", type=int, choices=(0, 1))
    parser.add_argument("--threshold-suffix", action="store_true",
                        help="Explicitly interpret numbered b-suffixes as ordered thresholds")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not (args.synthetic or args.models):
        parser.error("Supply models and/or --synthetic")
    with tempfile.TemporaryDirectory() as tmp, args.output.open("w", encoding="utf-8") as output:
        files = [*args.models, *(synthetic_controls(Path(tmp)) if args.synthetic else ())]
        for path in files:
            try:
                network = explicit_fixture(path, args.hold_missing, args.threshold_suffix)
                result = run_bnet(network, POLICY)
                result["status"] = "verified_gpu"
            except (ValueError, RuntimeError, ImportError, OSError) as error:
                result = {"status": "failed", "reason": str(error)}
            result["file"] = path.name
            output.write(json.dumps(result, default=str)+"\n")
            output.flush()
            print(path.name, result["status"], result.get("reason", ""), flush=True)


if __name__ == "__main__":
    main()
