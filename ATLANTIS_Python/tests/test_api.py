"""Targeted HTTP tests. Real GPU checks run when ATLANTIS_TEST_GPU=1."""
from dataclasses import replace
import json
import os
from time import monotonic, sleep

from fastapi.testclient import TestClient
import pytest

from atlantis.api.app import create_app
from atlantis.api.config import ServiceConfig, exclusive
from atlantis.api.jobs import JobStore
from atlantis.bnet import parse_bnet
from atlantis.quantum.bnet_engine import BnetSettings, run_bnet

KEY = "local-api-integration-secret"
HEADERS = {"X-API-Key": KEY}
# Small unknown-period fixture used in the BNET research tests.
CYCLE = b"A, !A & !B\nB, A & !B\n"
ROWS = [[0, 0], [1, 0], [0, 1], [1, 1]]
CONFIG = {"horizon": 4, "seed": 42, "circuit_budget": 100,
          "initial_domain": {"mode": "sampled", "states": ROWS}}
requires_gpu = pytest.mark.skipif(os.getenv("ATLANTIS_TEST_GPU") != "1", reason="strict NVIDIA GPU test")


@pytest.fixture
def service(tmp_path):
    return ServiceConfig(tmp_path, KEY)


@pytest.fixture
def admitted(service, monkeypatch):
    # Exercise worker rejection and scheduling paths without a fabricated analysis.
    monkeypatch.setattr("atlantis.api.app.check_gpu", lambda _: {"native_available": True})
    return replace(service, gpu_enabled=True)


def submit(client, config=None, *, data=CYCLE, kind="da", headers=HEADERS):
    return client.post(f"/analysis/{kind}", files={"bnet": ("model.bnet", data, "text/plain")},
                       data={} if config is None else {"config": json.dumps(config)}, headers=headers)


def wait_for(client, job_id, states=("succeeded", "failed", "cancelled")):
    deadline = monotonic() + 70
    while monotonic() < deadline:
        response = client.get(f"/jobs/{job_id}", headers=HEADERS)
        response.raise_for_status()
        job = response.json()
        if job["status"] in states:
            return job
        sleep(.05)
    pytest.fail(f"Job never reached {states}: {job}")


def result(client, job_id):
    response = client.get(f"/jobs/{job_id}/results", headers=HEADERS)
    response.raise_for_status()
    return response.json()["result"]


@requires_gpu
def test_upload_da_agreement_progress_and_restart(service, monkeypatch):
    service = replace(service, gpu_enabled=True)
    history = []
    update = JobStore.update

    def capture(self, job_id, **values):
        history.append(values)
        return update(self, job_id, **values)

    monkeypatch.setattr(JobStore, "update", capture)
    with TestClient(create_app(service)) as client:
        response = submit(client, CONFIG)
        assert response.status_code == 202, response.text
        job_id = response.json()["job_id"]
        job = wait_for(client, job_id)
        assert job["status"] == "succeeded", job
        assert job["progress"] == 1
        assert any("trajectories updated" in event["message"] for event in history)
        da = result(client, job_id)
        direct = run_bnet(parse_bnet(CYCLE), BnetSettings(mode="native", compiler="auto", starts=4,
                          horizon=4, seed=42, memory_mib=128, timeout=120, circuit_budget=100),
                          initial_states=ROWS, verify_transitions=True)
        assert [(a["states"], a["cycle_length"], a["sampled_starts"]) for a in da["attractors"]] == [
            (a["states"], a["period"], a["sampled_starts"]) for a in direct["attractors"]]
        assert da["initial_state_proposals"] == len(ROWS)
        assert da["unresolved_trajectories"] == direct["unresolved_trajectories"]
        assert da["coverage"]["classical_regulatory_rule_fallback"] == 0
        assert da["coverage"]["exhaustive"] is False
        assert da["gpu_memory"]["native_pool_reserved_bytes"] > 0
    with TestClient(create_app(service)) as client:
        assert result(client, job_id) == da


@requires_gpu
@pytest.mark.parametrize(("kind", "bit"), [("knockout", 0), ("constitutive_activation", 1)])
def test_pa_reruns_hybrid_with_biological_perturbation(service, kind, bit):
    config = dict(CONFIG, perturbations=[{"node": "A", "kind": kind}])
    with TestClient(create_app(replace(service, gpu_enabled=True))) as client:
        response = submit(client, config, kind="perturbation")
        assert response.status_code == 202, response.text
        job_id = response.json()["job_id"]
        job = wait_for(client, job_id)
        assert job["status"] == "succeeded", job
        pa = result(client, job_id)
        assert pa["baseline"]["attractors"][0]["cycle_length"] == 3
        assert pa["perturbed"]["fixed_inputs"] == {"A": bit}
        assert pa["perturbed"]["attractors"][0]["states"] == ([[0, 0]] if bit == 0 else [[1, 0], [1, 1]])
        assert pa["baseline"]["initial_state_proposals"] == pa["perturbed"]["initial_state_proposals"] == 4
        assert pa["baseline"]["sampling"]["cohort_sha256"] != pa["perturbed"]["sampling"]["cohort_sha256"]
        assert pa["perturbed"]["verification"]["verified_transition_rows"] > 0


@requires_gpu
def test_native_batch_budget_reports_resource_limit(service):
    with TestClient(create_app(replace(service, gpu_enabled=True))) as client:
        job_id = submit(client, {**CONFIG, "circuit_budget": 1}).json()["job_id"]
        job = wait_for(client, job_id)
        assert job["status"] == "failed", job
        assert job["error"]["code"] == "resource_limit"


def test_invalid_bnet_and_engine_limits(admitted):
    with TestClient(create_app(admitted)) as client:
        invalid = submit(client, CONFIG, data=b"A, A & & !A\n").json()["job_id"]
        assert wait_for(client, invalid)["error"]["code"] == "invalid_bnet"
        assert client.get(f"/jobs/{invalid}/results", headers=HEADERS).status_code == 409
        too_large = submit(client, {**CONFIG, "memory_mib": 1}).json()["job_id"]
        assert wait_for(client, too_large)["error"]["code"] == "resource_limit"


def test_http_resource_limits_gpu_and_auth(service):
    with TestClient(create_app(replace(service, max_upload_bytes=32, max_config_bytes=128))) as client:
        assert client.get("/health").json() == {"status": "ok", "gpu_enabled": False}
        assert client.get("/capabilities", headers=HEADERS).json()["backends"]["native"]["available"] is False
        assert submit(client, headers={}).status_code == 401
        assert submit(client).json()["error"]["code"] == "gpu_unavailable"
        assert submit(client, {"memory_mib": 4096}).json()["error"]["code"] == "resource_limit"
        assert submit(client, data=b"A"*33).status_code == 413
        assert submit(client, data=b"A"*70000).status_code == 413
        assert submit(client, {"unexpected": True}).status_code == 422
        assert submit(client, {"initial_domain": {"mode": "full"}}).status_code == 422
        assert client.get("/openapi.json").json()["components"]["securitySchemes"]["APIKeyHeader"]["name"] == "X-API-Key"


def test_probabilistic_analysis_never_dispatches_perturbation(service):
    with TestClient(create_app(service)) as client:
        capabilities = client.get("/capabilities", headers=HEADERS).json()
        assert capabilities["analysis"] == ["da", "perturbation"]
        assert capabilities["probabilistic_analysis"]["available"] is False
        response = submit(client, {"perturbations": [{"node": "A", "kind": "knockout"}]}, kind="pa")
        assert response.status_code == 422
        weighted = client.post("/analysis/pa", headers=HEADERS, files={"network": ("weights.csv", b",A\nA,1\nbasal,0\n")})
        assert weighted.status_code == 503
        assert weighted.json()["error"]["code"] == "gpu_unavailable"


def test_tison_paste_and_fixed_state_validation(admitted):
    with TestClient(create_app(admitted)) as client:
        response = client.post("/analysis/da", headers=HEADERS, data={"rules": "A = !B\nB = A"},
                               files={"fixed_nodes": ("fixed.csv", b"B\n0.5\n")})
        assert response.status_code == 202, response.text
        job = wait_for(client, response.json()["job_id"])
        assert job["error"]["code"] == "invalid_configuration"
        assert "binary" in job["error"]["message"]


def test_queue_capacity_cancellation_and_recovery(admitted):
    with TestClient(create_app(replace(admitted, max_active=2))) as client:
        lease = exclusive(admitted.data_dir / "execution.lock.sqlite3")
        try:
            running = submit(client, CONFIG).json()["job_id"]
            wait_for(client, running, ("running",))
            queued = submit(client, CONFIG).json()["job_id"]
            assert submit(client, CONFIG).status_code == 429
            assert client.post(f"/jobs/{queued}/cancel", headers=HEADERS).json()["status"] == "cancelled"
            assert client.post(f"/jobs/{running}/cancel", headers=HEADERS).json()["status"] == "cancelling"
            assert wait_for(client, running)["status"] == "cancelled"
        finally:
            lease.close()
        following = submit(client, {**CONFIG, "memory_mib": 1}).json()["job_id"]
        assert wait_for(client, following)["error"]["code"] == "resource_limit"
