"""Fetch the pinned external review inputs and reject any byte mismatch."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from urllib.request import urlopen


def fetch(record, target):
    path = target / record["file"]
    if path.is_file():
        payload = path.read_bytes()
    else:
        with urlopen(record["url"], timeout=45) as source:
            payload = source.read(5 * 1024**2 + 1)
    if len(payload) > 5 * 1024**2 or sha256(payload).hexdigest() != record["sha256"]:
        raise ValueError(f"Unexpected bytes for {path.name}; expected {record['sha256']}")
    if not path.exists():
        with path.open("xb") as output:
            output.write(payload)
    print(f"{record['sha256']}  {path.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    parser.add_argument("--manifest", type=Path, default=Path("docs/REVIEW_MODELS.json"))
    parser.add_argument("--only", nargs="+", help="Exact basenames to fetch")
    args = parser.parse_args()
    models = json.loads(args.manifest.read_text(encoding="utf-8"))["models"]
    if args.only and set(args.only) - {model["file"] for model in models}:
        parser.error("--only contains an unknown filename")
    args.target.mkdir(parents=True, exist_ok=True)
    for model in models:
        if not args.only or model["file"] in args.only:
            fetch(model, args.target)


if __name__ == "__main__":
    main()
