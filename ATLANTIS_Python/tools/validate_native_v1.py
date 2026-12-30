"""Bounded native GPU verification. The independent oracle never enters discovery."""
import argparse
import ast
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import platform
import operator
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

from atlantis import tison
from atlantis.api.gpu import probe
from atlantis.hybrid_desktop import execute as desktop_execute
from atlantis.quantum.bnet_engine import BnetSettings, ExecutionUnavailable, run_bnet


def canonical(states):
    cycle = tuple(tuple(map(int, row)) for row in states)
    return min(cycle[offset:] + cycle[:offset] for offset in range(len(cycle)))


def reference_cycle(step, initial, horizon):
    state = tuple(map(int, initial))
    seen, history = {}, []
    for tick in range(horizon + 1):
        if state in seen:
            return canonical(history[seen[state]:])
        seen[state] = tick
        history.append(state)
        state = tuple(step(state))
    return None


def signature(result):
    return ({canonical(item["states"]): item["sampled_starts"] for item in result["attractors"]},
            result["unresolved_trajectories"])


def validate(network, rows, settings, independent):
    started = perf_counter()
    original = network.step
    oracle_rows = 0

    def replay(batch):
        nonlocal oracle_rows
        expected = np.asarray([independent(tuple(map(int, row))) for row in batch], dtype=np.uint8)
        np.testing.assert_array_equal(original(batch), expected)
        oracle_rows += len(batch)
        return expected

    # The native executor consumes circuits. It invokes this hook only in the verifier.
    with patch.object(network, "step", replay):
        result = run_bnet(network, settings, initial_states=rows, verify_transitions=True)
    clock = perf_counter() - started
    expected = Counter(reference_cycle(independent, row, settings.horizon) for row in rows)
    unresolved = expected.pop(None, 0)
    assert signature(result) == (dict(expected), unresolved), "Attractor or basin disagrees with independent oracle"
    assert result["state_order"] == network.names
    assert len(result["attractors"]) == len(expected)
    assert all(item["period"] == len(item["states"]) for item in result["attractors"])
    assert result["metadata"]["device"] == "GPU"
    assert result["metadata"]["cuStateVec_enable"] is True
    assert result["native_profile"]["applied_gates"] > 0
    assert result["classical_regulatory_rule_fallback"] == 0
    assert result["quantum_regulatory_coverage"]["gpu_rules"] == network.n - len(network.clamped)
    assert result["verified_transition_rows"] == result["updates"]
    assert oracle_rows >= result["verified_transition_rows"]
    return result, {
        "nodes": network.n, "cohort_rows": len(rows), "settings": result["settings"],
        "cohort_sha256": sha256(np.array(rows, dtype=np.uint8).tobytes()).hexdigest(),
        "source_sha256": network.metadata["source"]["sha256"],
        "attractors": len(result["attractors"]), "periods": sorted(a["period"] for a in result["attractors"]),
        "basin_counts": sorted(a["sampled_starts"] for a in result["attractors"]),
        "unresolved": unresolved, "transition_rows_replayed": result["verified_transition_rows"],
        "independent_oracle_rows": oracle_rows,
        "native_circuits": result["circuits"], "native_batches": result["gpu_jobs"],
        "classical_fallback_rules": result["classical_regulatory_rule_fallback"],
        "observed_gpu_peak_mib": result["sampled_gpu_peak_mib"],
        "native_pool_mib": result["native_pool_reserved_bytes"] / 1024**2,
        "engine_seconds": result["total_seconds"], "end_to_end_seconds": clock,
    }


def dnf_oracle(data, names, fixed):
    """Independent conjunction/disjunction interpreter for the official flat DNF export."""
    indices = {name: i for i, name in enumerate(names)}
    logic = {}
    for line in data.decode("utf-8-sig").splitlines():
        if line == ",,":
            break
        name, _, expr = (part.strip() for part in line.partition("="))
        if not expr or expr == "undefined":
            continue
        terms = []
        for branch in expr.split("||"):
            term = []
            for literal in branch.replace("(", "").replace(")", "").split("&&"):
                match = re.fullmatch(r"\s*(!?)\s*([A-Za-z_]\w*)\s*", literal)
                if not match:
                    raise ValueError("The independent official-data oracle requires flat DNF")
                term.append((indices[match[2]], int(not match[1])))
            terms.append(term)
        logic[name] = terms

    def step(state):
        old = list(state)
        for name, value in fixed.items():
            old[indices[name]] = value
        return [fixed[name] if name in fixed else
                int(any(all(old[i] == bit for i, bit in term) for term in logic[name]))
                for name in names]
    return step


def expression_oracle(data, names):
    """Independent AST traversal for the existing BNET biological fixture."""
    indices = {name: index for index, name in enumerate(names)}
    trees = {}
    for line in data.decode("utf-8-sig").splitlines():
        name, _, expr = (part.strip() for part in line.partition(","))
        if name and expr and (name.lower(), expr.lower()) != ("targets", "factors"):
            trees[name] = ast.parse(expr.replace("!", "~").strip(), mode="eval").body
    def value(node, state):
        if isinstance(node, ast.Name):
            return state[indices[node.id]]
        if isinstance(node, ast.Constant) and node.value in (0, 1):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert):
            return 1 ^ value(node.operand, state)
        if isinstance(node, ast.BinOp):
            operation = {ast.BitAnd: operator.and_, ast.BitOr: operator.or_, ast.BitXor: operator.xor}[type(node.op)]
            return operation(value(node.left, state), value(node.right, state))
        raise ValueError("Unsupported reference expression")
    return lambda state: [value(trees[name], state) if name in trees else state[indices[name]] for name in names]


def official_cases(archive):
    cases = (
        ("TISON Networks Editor Case Study 1", "/S1_Networks_Editor/CaseStudy1/", "03_NetworkFile.csv", "05_FixedNodesStatesFile.csv", "06_CellFateClassificationFile.csv"),
        ("TISON Therapeutics Editor Case Study 1", "/S2_Therapeutics_Editor/CaseStudy1/", "03_Network_File.csv", "06_Fixed_Nodes_States_File.csv", "07_Cell_Fate_Classification_File.csv"),
    )
    with ZipFile(archive) as bundle:
        for label, directory, model, conditions, fates in cases:
            def read(name):
                match, = (member for member in bundle.namelist() if member.endswith(directory + name))
                return bundle.read(match)
            data = read(model)
            network = tison.with_fixed_nodes(tison.load_network(data, format="tison", name=model), read(conditions))
            yield label, data, network, tison.cell_fates(network, read(fates))


def parity(output, settings):
    """Compare the actual CLI, desktop worker, and HTTP worker with one explicit cohort."""
    from fastapi.testclient import TestClient
    from atlantis.api.app import create_app
    from atlantis.api.config import ServiceConfig

    rules = b"A = !A && !B\nB = A && !B\n"
    csv = b"B,A\n0,0\n0,1\n1,0\n1,1\n"
    fate_csv = b",A,B\nOscillating,2,2\n"
    network = tison.load_network(rules, format="tison")
    rows = tison.initial_states(network, csv)
    fates = tison.cell_fates(network, fate_csv)
    desktop = desktop_execute(network, rows, settings, fates, "mutual", lambda *_: None, lambda: False)
    with TemporaryDirectory() as directory:
        home = Path(directory)
        (home/"model.txt").write_bytes(rules)
        (home/"states.csv").write_bytes(csv)
        (home/"fates.csv").write_bytes(fate_csv)
        cli = json.loads(subprocess.check_output([
            sys.executable, "-m", "atlantis.bnet_cli", str(home/"model.txt"),
            "--initial-states", str(home/"states.csv"), "--cell-fates", str(home/"fates.csv"),
            "--mode", "native", "--compiler", "auto", "--horizon", str(settings.horizon),
            "--seed", str(settings.seed), "--memory-mib", str(settings.memory_mib),
            "--timeout", str(settings.timeout), "--circuit-budget", str(settings.circuit_budget), "--verify-transitions",
        ], text=True, timeout=75))
        token = "local-validation-token"
        header = {"X-API-Key": token}
        config = dict(backend="native", horizon=settings.horizon, seed=settings.seed, memory_mib=settings.memory_mib,
                      timeout_seconds=settings.timeout, circuit_budget=settings.circuit_budget)
        with TestClient(create_app(ServiceConfig(home/"jobs", token, gpu_enabled=True))) as client:
            response = client.post("/analysis/da", headers=header, data={"config": json.dumps(config)}, files={
                "network": ("model.txt", rules), "initial_states": ("states.csv", csv), "cell_fates": ("fates.csv", fate_csv)
            })
            response.raise_for_status()
            job = response.json()["job_id"]
            import time
            deadline = time.monotonic() + 70
            while True:
                status = client.get(f"/jobs/{job}", headers=header).json()
                if status["status"] == "succeeded":
                    break
                if status["status"] in ("failed", "cancelled") or time.monotonic() > deadline:
                    raise RuntimeError(status)
                time.sleep(.1)
            response = client.get(f"/jobs/{job}/results", headers=header)
            response.raise_for_status()
            api = response.json()["result"]
    assert signature(desktop) == signature(cli) == signature(api)
    assert desktop["cell_fate_summary"] == cli["cell_fate_summary"] == api["cell_fate_summary"]
    assert desktop["state_order"] == cli["state_order"] == api["nodes"]
    assert desktop["verified_transition_rows"] == cli["verified_transition_rows"] == api["verification"]["verified_transition_rows"]
    output.update({"nodes": 2, "cohort_rows": 4, "settings": desktop["settings"],
                   "end_to_end_seconds": desktop["total_seconds"],
                   "native_pool_mib": desktop["native_pool_reserved_bytes"] / 1024**2,
                   "scope": "desktop worker (Qt dialog tested separately), CLI subprocess and FastAPI worker"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--official-zip", type=Path)
    parser.add_argument("--additional-bnet", type=Path, help="Additional public biological BNET using flat DNF")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    hardware = probe()
    evidence = {
        "revision": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hardware": hardware, "python": platform.python_version(), "os": platform.system(),
        "results": [],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)

    def check(name, scope, function):
        record = {"name": name, "scope": scope}
        try:
            function(record)
            record["status"] = "verified"
        except Exception as error:
            record.update(status="failed", error=f"{type(error).__name__}: {error}")
        evidence["results"].append(record)
        args.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        print(name, record["status"], record.get("error", ""), flush=True)

    cases = (
        ("Fixed points, constants and self-regulation", "A,A\nB,0\nC,1\n",
         lambda s: (s[0], 0, 1), 4),
        ("Period three and multiple attractors", "A,!A & !B\nB,A & !B\nC,C\n",
         lambda s: (int(not s[0] and not s[1]), int(s[0] and not s[1]), s[2]), 6),
        ("Shift register and long transient", "A,0\nB,A\nC,B\nD,C\nE,D\nF,E\n",
         lambda s: (0, *s[:-1]), 7),
        ("Shift register with unresolved trajectories", "A,0\nB,A\nC,B\nD,C\nE,D\nF,E\n",
         lambda s: (0, *s[:-1]), 2),
        ("Compound logic, precedence and nonalphabetic node order",
         "Z,(A & !B) | (!A & (B ^ Z))\nB,Z | A & B\nA,!B ^ Z\n",
         lambda s: ((s[2] and not s[1]) or (not s[2] and (s[1] ^ s[0])),
                    s[0] or (s[2] and s[1]), (not s[1]) ^ s[0]), 10),
    )
    for name, text, oracle, horizon in cases:
        def synthetic(record):
            network = tison.load_network(text.encode())
            rows = np.array(list(product((0, 1), repeat=network.n)), dtype=np.uint8)
            settings = BnetSettings(mode="native", compiler="auto", starts=len(rows), horizon=horizon,
                                    memory_mib=128, timeout=75, circuit_budget=4096)
            _, metrics = validate(network, rows, settings, oracle)
            record.update(metrics)
        check(name, "every start of this synthetic network within the stated horizon", synthetic)

    def seed_check(record):
        net = tison.load_network(b"A,!A & !B\nB,A & !B\n")
        settings = BnetSettings(mode="native", compiler="auto", starts=7, horizon=5, seed=1729,
                                memory_mib=128, timeout=75, circuit_budget=4096)
        first, second = [run_bnet(net, settings, verify_transitions=True) for _ in range(2)]
        assert first["discovery_samples"] == second["discovery_samples"]
        assert signature(first) == signature(second)
        record.update(nodes=2, cohort_rows=7, settings=first["settings"],
                      end_to_end_seconds=first["total_seconds"] + second["total_seconds"])
    check("Reproducible seeded cohort", "two generated cohorts under identical settings", seed_check)

    def batch_budget(record):
        network = tison.load_network(b"A,!A\n")
        try:
            run_bnet(network, BnetSettings(mode="native", starts=2, horizon=4, circuit_budget=1, timeout=60))
        except ExecutionUnavailable as error:
            assert "budget" in str(error).lower()
            record["expected_error"] = str(error)
        else:
            raise AssertionError("Native GPU exceeded its limit without rejecting the job")
    check("Native GPU batch budget", "controlled limit rejection", batch_budget)

    check("Desktop / CLI / HTTP parity", "identical explicit cohort and TISON fate definition",
          lambda record: parity(record, BnetSettings(mode="native", compiler="auto", starts=4, horizon=4,
                                                    memory_mib=128, timeout=60, circuit_budget=100)))

    if args.official_zip:
        seen_sources = {}
        for name, data, net, fates in official_cases(args.official_zip):
            def biological(record):
                # Identical public exports share one GPU run, with each condition and fate table checked separately.
                source = (sha256(data).hexdigest(), tuple(sorted(net.clamped.items())))
                if source in seen_sources:
                    prior, result, metrics = seen_sources[source]
                    record.update(metrics, reused_identical_gpu_run=prior)
                else:
                    rows = np.random.default_rng(42).integers(0, 2, (4, net.n), dtype=np.uint8)
                    for node, bit in net.clamped.items():
                        rows[:, net.names.index(node)] = bit
                    settings = BnetSettings(mode="native", compiler="auto", starts=len(rows), horizon=140,
                                            memory_mib=256, timeout=155, circuit_budget=50000, seed=42)
                    result, metrics = validate(net, rows, settings, dnf_oracle(data, net.names, net.clamped))
                    seen_sources[source] = (name, result, metrics)
                    record.update(metrics)
                record["fate_labels"] = sorted({label for label, _ in fates.conditions})
                record["fate_propensities"] = fates.annotate(
                    [dict(attractor) for attractor in result["attractors"]], "mutual")["propensities"]
            check(name, "four matched starts; official DOI 10.17632/y6jt3s97rj.3", biological)
    if args.additional_bnet:
        def additional(record):
            data = args.additional_bnet.read_bytes()
            model = tison.load_network(data, name=args.additional_bnet.name)
            rows = np.random.default_rng(42).integers(0, 2, (4, model.n), dtype=np.uint8)
            settings = BnetSettings(mode="native", compiler="auto", starts=len(rows), horizon=140,
                                    memory_mib=128, timeout=120, circuit_budget=50000)
            _, metrics = validate(model, rows, settings, expression_oracle(data, model.names))
            record.update(metrics)
        check("Archived v1.01 Case Study 4 BNET", "four matched starts", additional)
    if any(row["status"] == "failed" for row in evidence["results"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
