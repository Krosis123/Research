"""Run a fixed prefix of sixteen independent direct-GPU trajectory seeds."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter


SEEDS = tuple(range(11808, 11824))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--starts", type=int, choices=(4, 8, 16), required=True)
    parser.add_argument("--pack-width", type=int, choices=(0, 4, 6, 8, 10, 12), default=8)
    parser.add_argument("--batch", type=int, default=128)
    parser.add_argument("--chunk", type=int, default=48)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    runner = Path(__file__).with_name("resume_direct_gpu.py")
    for seed in SEEDS[:args.starts]:
        checkpoint = args.out / f"ra-{seed}.json"
        for _ in range(1 + (256+args.chunk-1)//args.chunk):
            row = json.loads(checkpoint.read_text(encoding="utf-8")) if checkpoint.exists() else None
            if row and (row["attractor"] or len(row["history"]) > 256):
                break
            command = [sys.executable, str(runner), str(args.model), str(checkpoint), "--case-safe-symbols",
                       "--seed", str(seed), "--target", "256", "--chunk", str(args.chunk), "--batch",
                       str(args.batch), "--pack-width", str(args.pack_width)]
            start = perf_counter()
            try:
                attempt = subprocess.run(command, capture_output=True, text=True, timeout=280)
                result = dict(returncode=attempt.returncode, stdout=attempt.stdout, stderr=attempt.stderr)
            except subprocess.TimeoutExpired:
                result = dict(returncode=124, reason="280-second outer deadline")
            with (args.out/"panel-attempts.jsonl").open("a", encoding="utf-8") as log:
                log.write(json.dumps(dict(seed=seed, wall_seconds=perf_counter()-start, **result))+"\n")
            print(f"Seed {seed}: {result.get('stdout', result.get('reason', ''))}".strip(), flush=True)
            if result["returncode"] != 0:
                raise SystemExit(result["returncode"])
        else:
            raise RuntimeError(f"Seed {seed} exceeded its bounded chunk count")


if __name__ == "__main__":
    main()
