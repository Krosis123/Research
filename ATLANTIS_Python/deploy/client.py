"""Minimal client for the provisional ATLANTIS HTTP contract."""
import argparse
import json
import os
from pathlib import Path
import time

import httpx


def checked(response):
    if response.is_error:
        raise SystemExit(f"HTTP {response.status_code}: {response.text}")
    return response.json()


def analyze(base_url, api_key, kind, path, config, wait_seconds):
    with httpx.Client(base_url=base_url, headers={"X-API-Key": api_key}, timeout=30) as client:
        with path.open("rb") as handle:
            job = checked(client.post(f"/analysis/{kind}", files={"network": (path.name, handle, "text/plain")},
                                      data={"config": json.dumps(config)}))
        job_id = job["job_id"]
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            job = checked(client.get(f"/jobs/{job_id}"))
            if job["status"] == "succeeded":
                return checked(client.get(f"/jobs/{job_id}/results"))
            if job["status"] in ("failed", "cancelled"):
                raise SystemExit(json.dumps(job, indent=2))
            time.sleep(1)
        raise SystemExit(f"Client polling deadline reached. Check GET /jobs/{job_id} for the current state.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("da", "perturbation"))
    parser.add_argument("bnet", type=Path)
    parser.add_argument("--config", type=json.loads, default={})
    parser.add_argument("--wait-seconds", type=float, default=360)
    parser.add_argument("--url", default=os.getenv("ATLANTIS_URL", "http://127.0.0.1:8000"))
    args = parser.parse_args()
    key = os.environ.get("ATLANTIS_API_KEY")
    if not key:
        parser.error("Set ATLANTIS_API_KEY before running the client")
    result = analyze(args.url, key, args.kind, args.bnet, args.config, args.wait_seconds)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
