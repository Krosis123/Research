"""Independent weighted PA kernel, published TISON benchmark and API checks."""
import argparse
import csv
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
import json
from itertools import product
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep, perf_counter
from zipfile import ZipFile

import numpy as np

from atlantis.analysis import probabilistic_analysis
from atlantis.model import Network
from atlantis.tison import cell_fates
from atlantis.weighted_pa import weighted_cuda, weighted_network


def scalar_reference(network, states, noise, degradation, steps, precision):
    def probability(source, target):
        answer = 1.
        for i, bit in enumerate(target):
            total = math.fsum(source[j] * network.weights[j, i] for j in range(network.n)) + network.basal[i]
            if total == 0:
                on = 1 - degradation if source[i] else degradation
            else:
                on = (1 + math.tanh(noise * total)) / 2
            answer *= on if bit else 1-on
        return answer

    count = len(states)
    matrix = [[probability(x, y) for y in states] for x in states]
    vector = [1/count] * count
    for iteration in range(1, steps+1):
        following = [
            vector[i] + math.fsum(matrix[j][i]*vector[j] - matrix[i][j]*vector[i] for j in range(count))
            for i in range(count)
        ]
        if (iteration > 10 and all(x >= 0 for x in vector)
                and sum(abs(a-b) <= precision for a,b in zip(vector, following)) >= .98*count):
            return matrix, following, iteration, True
        vector = following
    return matrix, vector, iteration, False


def validate_small():
    network = Network(["C", "A", "B"], [[0, -1, 1], [2, 1, 0], [-1, 0, -1]], [0, .5, 0])
    full = np.array(list(product(range(2), repeat=3)), dtype=np.uint8)
    results = []
    for states, name, steps, prune in (
        (full, "Full state space", 300, False),
        (full[[4, 0, 3, 7]], "Explicit subset in supplied order", 72, False),
        (full, "One-step deterministic pruning", 45, True),
    ):
        config = dict(noise=1.7, degradation=.05, max_steps=steps, error=1e-10, prune=prune)
        cpu = probabilistic_analysis(network, states, **config)
        gpu = weighted_cuda(network, states, **config, return_transition=True)
        matrix, expected, iterations, converged = scalar_reference(network, cpu.states, 1.7, .05, steps, 1e-10)
        np.testing.assert_array_equal(gpu.states, cpu.states)
        np.testing.assert_allclose(gpu.transition, matrix, atol=1e-14, rtol=0)
        np.testing.assert_allclose(gpu.probabilities, expected, atol=2e-14, rtol=0)
        np.testing.assert_allclose(gpu.probabilities, cpu.probabilities, atol=2e-14, rtol=0)
        assert (gpu.iterations, gpu.converged) == (iterations, converged) == (cpu.iterations, cpu.converged)
        results.append(dict(name=name, status="verified", states=len(gpu.states), iterations=gpu.iterations,
                            converged=gpu.converged, max_transition_error=float(np.max(abs(gpu.transition-matrix))),
                            max_probability_error=float(np.max(abs(gpu.probabilities-expected))),
                            flux_residual=gpu.residual, seconds=gpu.runtime_seconds,
                            pool_reserved_bytes=gpu.pool_reserved_bytes, configuration=config))
    return results


def read_official(path):
    with ZipFile(path) as archive:
        def read(name):
            member, = [m for m in archive.namelist() if "/S1_Networks_Editor/CaseStudy3/" in m and m.endswith("/"+name)]
            return archive.read(member)
        return tuple(read(name) for name in ("03_NetworkFile.csv", "04_ParametersFile.csv",
                                            "05_CellFateClassificationFile.csv", "CaseStudy3_PA_WB_Detailed_Results.csv",
                                            "CaseStudy3_RA_Results.csv"))


def validate_official(path):
    model, parameters, fates, detailed, ra = read_official(path)
    network = weighted_network(model, "03_NetworkFile.csv")
    settings = dict(line.split(":", 1) for line in parameters.decode().splitlines() if ":" in line)
    config = dict(noise=float(settings["Noise"]), degradation=float(settings["Degradation Constant"]),
                  max_steps=int(settings["Max Iterations"]), error=float(settings["Precision"]))
    gpu = weighted_cuda(network, **config)
    rows = list(csv.reader(StringIO(detailed.decode("utf-8-sig"))))
    header = next(row for row in rows if row and row[0] == "Attractor")
    columns = [[x.strip().casefold() for x in header].index(name.casefold()) for name in network.names]
    expected = {tuple(int(row[i]) for i in columns): (float(row[2]), row[1].strip())
                for row in rows if row and row[0].isdigit()}
    assert len(expected) == len(gpu.states) == 2048 and gpu.iterations == 500
    numeric, labels = zip(*(expected[tuple(row)] for row in gpu.states))
    difference = np.abs(gpu.probabilities-numeric)
    assert max(difference) < 1e-11
    logic = cell_fates(network, fates)
    decoded = [logic.classify([row]) for row in gpu.states]
    assert all((matches or ["Uncharacterized"]) == [label] for matches,label in zip(decoded,labels))
    rows = list(csv.reader(StringIO(ra.decode("utf-8-sig"))))
    expected_mass = dict(zip(rows[0], map(float,rows[1])))
    actual = dict.fromkeys(expected_mass, 0.)
    for mass, label in zip(gpu.probabilities, labels):
        actual[label] += float(mass)
    fate_error = max(abs(actual[k]-v) for k,v in expected_mass.items())
    assert fate_error < .00005
    return dict(name="TISON Networks Editor yeast Cell Cycle, Case Study 3", status="verified", states=len(expected),
                iterations=gpu.iterations, converged=gpu.converged, max_probability_error=float(max(difference)),
                total_absolute_error=float(sum(difference)), max_rounded_fate_error=fate_error,
                flux_residual=gpu.residual, seconds=gpu.runtime_seconds, pool_reserved_bytes=gpu.pool_reserved_bytes,
                configuration=config, doi="10.17632/y6jt3s97rj.3", model_sha256=sha256(model).hexdigest(),
                published_result_sha256=sha256(detailed).hexdigest())


def validate_http(path, official):
    from fastapi.testclient import TestClient
    from atlantis.api.app import create_app
    from atlantis.api.config import ServiceConfig

    model, _, fates, detailed, _ = read_official(path)
    key = "local-weighted-validation"
    headers = {"X-API-Key": key}
    settings = dict(official["configuration"])
    settings["precision"] = settings.pop("error")
    with TemporaryDirectory() as directory:
        app = create_app(ServiceConfig(Path(directory), key, gpu_enabled=True))
        with TestClient(app) as client:
            capability = client.get("/capabilities", headers=headers).json()
            assert capability["probabilistic_analysis"]["available"] is True
            assert "pa" in capability["analysis"]
            started = perf_counter()
            response = client.post("/analysis/pa", headers=headers, files={
                "network": ("yeast.csv", model), "cell_fates": ("classify.csv", fates),
            }, data={"config": json.dumps(settings)})
            assert response.status_code == 202, response.text
            job = response.json()
            assert job["analysis"] == "pa"
            url = f"/jobs/{job['job_id']}"
            deadline = monotonic() + 65
            while True:
                job = client.get(url, headers=headers).json()
                if job["status"] == "succeeded":
                    break
                if job["status"] in ("failed", "cancelled") or monotonic() > deadline:
                    raise AssertionError(job)
                sleep(.1)
            response = client.get(url+"/results", headers=headers)
            response.raise_for_status()
            result = response.json()["result"]
            elapsed = perf_counter() - started
        with TestClient(app) as client:
            response = client.get(url+"/results", headers=headers)
            response.raise_for_status()
            assert response.json()["analysis"] == "pa" and response.json()["result"] == result

    assert result["backend"] == "weighted_cuda" and result["iterations"] == 500 and result["state_space"] == "full"
    rows = list(csv.reader(StringIO(detailed.decode("utf-8-sig"))))
    header = next(row for row in rows if row and row[0] == "Attractor")
    columns = [[x.strip().casefold() for x in header].index(name.casefold()) for name in result["nodes"]]
    expected = {tuple(int(row[i]) for i in columns): (float(row[2]), row[1].strip())
                for row in rows if row and row[0].isdigit()}
    error = max(abs(p-expected[tuple(state)][0]) for state,p in zip(result["states"],result["probabilities"],strict=True))
    assert error < 1e-11
    for state, labels in zip(result["states"], result["cell_fates"], strict=True):
        assert (labels or ["Uncharacterized"]) == [expected[tuple(state)][1]]
    return dict(name="Authenticated asynchronous PA with official TISON input and restart", status="verified",
                states=len(result["states"]), iterations=result["iterations"], converged=result["converged"],
                max_probability_error=error, seconds=result["runtime_seconds"], http_end_to_end_seconds=elapsed,
                pool_reserved_bytes=result["gpu_pool_reserved_bytes"], configuration=settings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("official_zip", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--api", action="store_true", help="Repeat the official case via the real HTTP worker")
    args = parser.parse_args()
    import cupy as cp
    device = cp.cuda.runtime.getDeviceProperties(0)["name"].decode()
    results = validate_small() + [validate_official(args.official_zip)]
    if args.api:
        results.append(validate_http(args.official_zip, results[-1]))
    evidence = dict(revision=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                    timestamp_utc=datetime.now(timezone.utc).isoformat(), hardware=device,
                    cuda_runtime=cp.cuda.runtime.runtimeGetVersion(), cuda_driver=cp.cuda.runtime.driverGetVersion(),
                    results=results)
    args.output.write_text(json.dumps(evidence, indent=2)+"\n", encoding="utf-8")
    for row in results:
        print(row, flush=True)


if __name__ == "__main__":
    main()
