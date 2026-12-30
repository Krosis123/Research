# ATLANTIS Version 1 API for TISON v2

TISON can route its ATLANTIS option to this service for dynamical analysis (DA) and perturbation analysis (PA). The service release is atlantis-service-v1.0.0 and the HTTP schema version is 0.1.0. Retrieve /openapi.json or try calls at /docs on the service URL supplied by the deployment operator. Keep the API key on the TISON server and enforce TISON user ownership before exposing job IDs, status, or results.

| Method and path | Result |
| --- | --- |
| GET /health | Scheduler availability and GPU provisioning status. No key required. |
| GET /capabilities | Backends currently available, execution domains, perturbations and service limits. |
| POST /analysis/da | Upload a BNET and optional DA configuration. Returns 202 with a job record. |
| POST /analysis/pa | Upload a BNET and required PA configuration. Returns 202 with a job record. |
| GET /jobs/{job_id} | Job state, progress, timestamps and any structured failure. |
| GET /jobs/{job_id}/results | Published result. Returns 409 until a result is available or on job failure. |
| POST /jobs/{job_id}/cancel | Cancellation request. A queued job cancels immediately. A running job releases its worker before reaching cancelled. |

Analysis, capability and job calls require the X-API-Key header. Upload multipart/form-data with file part bnet and text part config containing a JSON object. The service validates model rules in the worker after submission.

## DA and PA examples

```bash
export ATLANTIS_URL=http://127.0.0.1:8000  # Use the approved service URL for remote calls.
test -n "${ATLANTIS_API_KEY:-}"             # Inject through the backend secret store.
printf 'targets,factors\nA,!A\nB,A\n' > toggle.bnet

DA=$(curl -fsS "$ATLANTIS_URL/analysis/da" \
  -H "X-API-Key: $ATLANTIS_API_KEY" \
  -F "bnet=@toggle.bnet;type=text/plain" \
  -F 'config={"backend":"native","horizon":4,"seed":42,"initial_domain":{"mode":"sampled","proposal_count":4}}')

PA=$(curl -fsS "$ATLANTIS_URL/analysis/pa" \
  -H "X-API-Key: $ATLANTIS_API_KEY" \
  -F "bnet=@toggle.bnet;type=text/plain" \
  -F 'config={"backend":"native","horizon":4,"perturbations":[{"node":"A","kind":"knockout"}]}')

JOB_ID=$(printf '%s' "$DA" | python -c 'import json,sys; print(json.load(sys.stdin)["job_id"])')
curl -fsS -H "X-API-Key: $ATLANTIS_API_KEY" "$ATLANTIS_URL/jobs/$JOB_ID"
# Call once status is succeeded.
curl -fsS -H "X-API-Key: $ATLANTIS_API_KEY" "$ATLANTIS_URL/jobs/$JOB_ID/results"
# To cancel a queued or running job:
# curl -fsS -X POST -H "X-API-Key: $ATLANTIS_API_KEY" "$ATLANTIS_URL/jobs/$JOB_ID/cancel"
```

The standalone Python example uses the same environment and toggle.bnet file. Install httpx with `python -m pip install httpx==0.28.1`.

```python
import json
import os
import time
from pathlib import Path

import httpx


def analyze(client, kind, bnet, config):
    response = client.post(
        f"/analysis/{kind}",
        files={"bnet": (bnet.name, bnet.read_bytes(), "text/plain")},
        data={"config": json.dumps(config)},
    )
    response.raise_for_status()
    job_id = response.json()["job_id"]
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        response = client.get(f"/jobs/{job_id}")
        response.raise_for_status()
        job = response.json()
        if job["status"] == "succeeded":
            response = client.get(f"/jobs/{job_id}/results")
            response.raise_for_status()
            return response.json()["result"]
        if job["status"] in ("failed", "cancelled"):
            raise RuntimeError(job)
        time.sleep(1)
    raise TimeoutError(f"Polling timed out for job {job_id}")


with httpx.Client(
    base_url=os.environ["ATLANTIS_URL"],
    headers={"X-API-Key": os.environ["ATLANTIS_API_KEY"]},
    timeout=30,
) as client:
    model = Path("toggle.bnet")
    print(analyze(client, "da", model, {"horizon": 4}))
    print(analyze(client, "pa", model, {
        "horizon": 4,
        "perturbations": [{"node": "A", "kind": "constitutive_activation"}],
    }))
```

Submission and polling return the same job shape.

```json
{
  "job_id": "072e3b5b-4ca7-4c8d-a468-e7af513eeff4",
  "analysis": "da",
  "status": "queued",
  "progress": 0.0,
  "message": "Waiting for execution",
  "created_at": "2026-12-30T10:00:00.000+00:00",
  "updated_at": "2026-12-30T10:00:00.000+00:00",
  "error": null
}
```

Poll about once per second until succeeded, failed or cancelled. Progress uses completed synchronous ticks relative to the configured horizon. A cohort can resolve before the horizon. Keep job IDs across polling retries. Submitting again creates another job.

## Configuration

| Field | Meaning |
| --- | --- |
| backend | Native FP64 cuStateVec (native) is the default and production profile. An installation with GPU-enabled Aer can also expose the existing direct backend. Check available and domains in /capabilities before displaying options. Version 1 supports the sampled domain only. |
| model.inputs | Exact fixed values for every missing BNET update rule. For example, {"Ligand":1}. |
| model.threshold_groups or model.encoding | Use ordered Van Ham threshold groups or the importer's fingerprinted Van Ham manifest. Supply one of these declarations. |
| initial_domain | Mode sampled. Set proposal_count to 1–256, or provide states as 1–256 binary rows in BNET node order followed by referenced external inputs in their importer order. Explicit rows must respect fixed inputs and declared threshold encoding. Omitting both generates eight starts. |
| initial_domain.distribution | Defaults to uniform, which respects declared thresholds. Zero selects the lowest configured state. Threshold requires declared groups. Boolean explicitly requests independent bits in the existing engine. |
| compiler | Auto by default with exact ANF and staged synthesis. ANF is also available. The service forbids classical regulatory rule fallback. |
| horizon | Maximum synchronous updates per trajectory. Defaults to 256, with an engine range of 1–4096. |
| circuit_budget | Defaults to 12,000. Counts native GPU batches or Aer circuit submissions according to the backend. Capabilities gives the service cap. |
| memory_mib, timeout_seconds, seed | Defaults are 128 MiB, 120 seconds and seed 42. The seed is unsigned 32-bit. GPU memory is a simulator working budget. A PA job shares one wall-clock deadline across both arms. |
| verify_transitions | Defaults to true for independent replay of each computed transition. Reported cycles always undergo classical rule replay. |
| perturbations | PA requires one or more distinct nodes with kind knockout or constitutive_activation. The changes apply jointly from the initial state and remain at every update. A treatment arm must retain a dynamic GPU-executed rule. |

Version 1 PA compares independent bounded runs on the original and intervened model. For explicit cohorts, treatment rows preserve all unforced bits and are projected to the requested intervention. Each generated arm uses the configured law and seed on its own legal domain. A node may be specified by its case-insensitive name, and the results use the exact BNET spelling. Version 1 PA supports sustained node forcing. Transient and stochastic interventions, link deletion, dose-response and ODE are outside this API.

## Result interpretation

Results use {"job_id":"…","analysis":"da","result":{…}}. Each entry in result.attractors contains a canonical ordered cycle. The nodes array defines the state-vector order.

```json
{"states":[[0,1],[1,0]],"cycle_length":2,"sampled_starts":4,"sampled_frequency":1.0,"verified":true}
```

DA reports starts, resolved and unresolved trajectory totals, the measured runtime, device memory telemetry, circuit counters, sampling settings and verification evidence. Frequencies divide by all initial proposals, including unresolved trajectories. The device-wide peak is sampled. Native results also report the CuPy allocator reservation. Neither metric captures a per-job absolute maximum across CUDA context and driver allocations.

PA puts baseline and perturbed DA-shaped results inside result. Its comparison lists observed_in_both, baseline_only and perturbed_only cycles. These are set differences between observations. A cycle missing from a run may have gone undetected. Use sampling, verification and coverage separately in the UI.

Version 1 uses host-generated or supplied starting-state records. The GPU executes exact reversible local regulatory circuits on basis-state inputs and reads local output bits. The host performs import, synthesis, batching, synchronous successor assembly, cycle detection, basin counting and replay verification. Staged circuits may read an intermediate result on the host before a later local GPU stage. The service reports finite-cohort coverage and a bounded trajectory horizon. Full-domain coherent initialization, coherent recurrence/search over the biological state and a proof of exhaustive attractor discovery belong to the separate research track.

HTTP errors use a stable envelope.

```json
{"error":{"code":"gpu_unavailable","message":"The selected GPU backend is unavailable on this service instance"}}
```

Handle 401 for authentication, 413 for upload size, 422 for invalid configuration or requested limits, 429 for service capacity and 503 for an unavailable backend or scheduler. A background failure records job.error, for example invalid_bnet, invalid_configuration, resource_limit, timeout or interrupted. Results return 409 with the same failure code for a failed job. Unknown and expired job IDs return 404.

For integration mapping, share the current TISON contract or OpenAPI schema, the GUI's BNET and perturbation encodings, and the result and status fields it expects. Exchange the service address and credentials through BIRL's approved channels.
