# BIRL deployment handoff for ATLANTIS Version 1

Deploy the Git tag **atlantis-service-v1.0.0**. The production backend is native FP64 cuStateVec. Local verification covered seven API integration tests on Linux/WSL with an RTX 4060, native API-to-engine parity, and live DA and PA requests. BIRL hardware, Docker build and passthrough, and the optional Aer direct backend have yet to pass acceptance. The release preserves the demonstrated engine from 5ed934c. The strict native compiler, batch executor, trajectory tracker, and verifier match that baseline. Differences are the shared byte-upload parser, desktop-only BNET link editing and symbolic support, and a progress callback after each hybrid update.

## Before installation

- Get a single reserved NVIDIA GPU or allocation, its UUID and free VRAM, the Linux OS and CPU architecture, and the BIRL service account and ingress details. Use a local writable volume for SQLite and agree on quotas, retention, and backups.
- Install the distribution's NVIDIA driver and verify nvidia-smi access under the deployment account. For the container path, install Docker Engine and the NVIDIA Container Toolkit. Use BIRL's approved repository and provisioning procedure. For the host path, install Python 3.12 with venv and pip and ensure CUDA 12 binary wheels are available for the CPU architecture. The pinned GPU profile supplies CUDA user-space libraries. A host CUDA toolkit is optional.
- Use Bash, Git or a release archive, curl, OpenSSL and Python 3 for the commands below. Permit access to the approved wheel and base-image registries during installation.
- For the read-only inventory, transfer [collect-birl-specs.sh](../deploy/collect-birl-specs.sh) to the server and run `sh collect-birl-specs.sh > birl-atlantis-specs.txt`. An optional argument selects the proposed data directory for the disk-space check. [NVIDIA Container Toolkit installation](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) · [NVIDIA CUDA compatibility](https://docs.nvidia.com/deploy/cuda-compatibility/latest/minor-version-compatibility.html)

## Release source and authentication

Use a clean checkout of the tag or transfer a source archive of it. Set up the service environment file on BIRL outside the checkout. TISON sends the key in X-API-Key from its backend. Store the key in the BIRL and TISON secret stores and put HTTPS on the approved ingress.

```bash
# Optional offline source archive, from the repository root
git archive --format=tar.gz --output=atlantis-service-v1.0.0.tar.gz \
  atlantis-service-v1.0.0 ATLANTIS_Python/atlantis ATLANTIS_Python/deploy \
  ATLANTIS_Python/docs/DEPLOY_ATLANTIS_API.md ATLANTIS_Python/docs/TISON_API.md
```

For an archive deployment, extract it into an empty directory and start at the cd line in the next block.

```bash
# From a clean repository checkout with the release tag available
git switch --detach atlantis-service-v1.0.0
cd ATLANTIS_Python

umask 077
ATLANTIS_ENV="$HOME/.config/atlantis/api.env"
mkdir -p "$(dirname "$ATLANTIS_ENV")"
if [ ! -e "$ATLANTIS_ENV" ]; then
  cp deploy/api.env.example "$ATLANTIS_ENV"
  printf 'ATLANTIS_API_KEY=%s\n' "$(openssl rand -hex 32)" >> "$ATLANTIS_ENV"
fi
chmod 600 "$ATLANTIS_ENV"
```

## Container startup

Run one service instance on the assigned GPU. If BIRL approves changing a rootful Docker daemon, run `sudo nvidia-ctk runtime configure --runtime=docker` and `sudo systemctl restart docker` during an approved maintenance window. Use the existing runtime configuration on a managed host.

```bash
IMAGE=atlantis-api:1.0.0
CONTAINER=atlantis-api
VOLUME=atlantis-api-jobs
nvidia-smi -L
read -r -p 'BIRL-assigned NVIDIA GPU UUID: ' GPU_UUID
test -n "$GPU_UUID"

docker build -f deploy/Dockerfile -t "$IMAGE" .
docker run --rm --gpus "device=$GPU_UUID" "$IMAGE" python -m atlantis.api.gpu

docker volume create "$VOLUME"
docker run -d --name "$CONTAINER" --restart unless-stopped --init \
  --gpus "device=$GPU_UUID" --env-file "$ATLANTIS_ENV" \
  --mount "type=volume,source=$VOLUME,target=/var/lib/atlantis" \
  --publish 127.0.0.1:8000:8000 --memory=8g --cpus=4 --pids-limit=128 \
  --cap-drop=ALL --security-opt=no-new-privileges "$IMAGE"
docker logs --tail 50 "$CONTAINER"
```

The probe requires exactly one CUDA-visible device, working device-0 telemetry, and expected output from a native GPU circuit. Record its driver, runtime, and memory report. Adjust the container resource values and service caps to BIRL's allocation. The service serializes jobs sharing its local volume. Exclusive GPU allocation prevents interference from other services.

### Host startup alternative

On a Linux host with an isolated GPU and working device-0 telemetry, run from the release's ATLANTIS_Python directory. These commands load the operator-owned environment file created above. Use BIRL's service manager for supervised startup and logs.

```bash
python3.12 -m venv .venv-api
.venv-api/bin/python -m pip install --only-binary=:all: -r deploy/requirements-api-gpu-cu12.txt
.venv-api/bin/python -m pip check
.venv-api/bin/python -m atlantis.api.gpu
set -a
. "$ATLANTIS_ENV"
set +a
export ATLANTIS_DATA_DIR="$HOME/.local/share/atlantis/jobs"
export ATLANTIS_PYTHON="$PWD/.venv-api/bin/python"
sh deploy/start-api.sh
```

## Acceptance before enabling TISON traffic

Run this against the loopback service, then repeat the authenticated health and capabilities checks through the private ingress. Use an integration credential supplied through the secret store.

```bash
set -eu
BASE=http://127.0.0.1:8000
read -r -s -p 'ATLANTIS integration key: ' API_KEY
printf '\n'
auth="X-API-Key: $API_KEY"
curl -fsS --retry 15 --retry-connrefused --retry-max-time 70 "$BASE/health"
test "$(curl -sS -o /dev/null -w '%{http_code}' "$BASE/capabilities")" = 401
curl -fsS -H "$auth" "$BASE/capabilities" | python3 -c \
  'import json,sys; c=json.load(sys.stdin); assert c["backends"]["native"]["available"], c'
curl -fsS "$BASE/openapi.json" -o /dev/null

temp_dir=$(mktemp -d)
printf 'targets,factors\nA,!A\nB,A\n' > "$temp_dir/toggle.bnet"
run_job() {
  kind=$1
  config=$2
  job=$(curl -fsS -H "$auth" "$BASE/analysis/$kind" \
    -F "bnet=@$temp_dir/toggle.bnet;type=text/plain" -F "config=$config" |
    python3 -c 'import json,sys; print(json.load(sys.stdin)["job_id"])')
  for attempt in $(seq 1 80); do
    record=$(curl -fsS -H "$auth" "$BASE/jobs/$job")
    state=$(printf '%s' "$record" | python3 -c 'import json,sys; print(json.load(sys.stdin)["status"])')
    case "$state" in
      succeeded)
        curl -fsS -H "$auth" "$BASE/jobs/$job/results" > "$temp_dir/$kind.json"
        printf '%s\n' "$job"
        return 0 ;;
      failed|cancelled) printf '%s\n' "$record" >&2; return 1 ;;
    esac
    sleep 1
  done
  printf 'Job exceeded acceptance polling deadline: %s\n' "$job" >&2
  return 1
}

DA_JOB=$(run_job da '{"backend":"native","horizon":4,"initial_domain":{"states":[[0,0],[0,1],[1,0],[1,1]]}}')
PA_JOB=$(run_job pa '{"backend":"native","horizon":4,"initial_domain":{"states":[[0,0],[0,1],[1,0],[1,1]]},"perturbations":[{"node":"A","kind":"knockout"}]}')
python3 - "$temp_dir" <<'PY'
import json
import sys
from pathlib import Path

directory = Path(sys.argv[1])
da = json.loads((directory / "da.json").read_text())["result"]
pa = json.loads((directory / "pa.json").read_text())["result"]
for arm in (da, pa["baseline"], pa["perturbed"]):
    assert arm["backend"] == "native", arm
    assert arm["completed_trajectories"] == 4 and arm["unresolved_trajectories"] == 0, arm
    assert arm["coverage"]["classical_regulatory_rule_fallback"] == 0, arm
    assert arm["verification"]["verified_transition_rows"] > 0, arm
assert da["attractors"][0]["states"] == [[0, 1], [1, 0]], da
assert pa["baseline"]["attractors"] == da["attractors"], pa
assert pa["perturbed"]["attractors"][0]["states"] == [[0, 0]], pa
print("Native DA and PA passed")
PY
printf 'DA job %s\nPA job %s\n' "$DA_JOB" "$PA_JOB"
```

During the acceptance window, restart the service and fetch `/jobs/$DA_JOB/results` again with the same key. Compare the returned result against the saved DA JSON. Confirm that the public-facing route requires authentication, and record the release tag, image ID, GPU probe, and acceptance job IDs. The [TISON API guide](TISON_API.md) describes the client contract.

## Rollback

Before an upgrade, pause ingress and drain or cancel active jobs. Keep the previous image, service configuration and a backup of the stopped SQLite volume. The example below preserves the previous container and its image. Run it before starting the new container so both versions share only the intended volume.

```bash
umask 077
docker stop atlantis-api
previous_image=$(docker inspect --format '{{.Image}}' atlantis-api)
docker run --rm --user 0:0 \
  --mount type=volume,source=atlantis-api-jobs,target=/data,readonly \
  --entrypoint tar "$previous_image" -C /data -czf - . > atlantis-api-jobs-before-upgrade.tgz
docker rename atlantis-api atlantis-api-previous
```

If acceptance fails on an upgrade, keep ingress paused and retain the failed candidate for diagnosis. Restart the previous container only if its SQLite schema is compatible with the volume. If compatibility is uncertain, have the operator restore the pre-upgrade backup to a separate volume and relaunch the previous image against it.

```bash
if docker container inspect atlantis-api >/dev/null 2>&1; then
  docker stop atlantis-api
  docker rename atlantis-api "atlantis-api-failed-$(date -u +%Y%m%dT%H%M%SZ)"
fi
docker rename atlantis-api-previous atlantis-api
docker start atlantis-api
curl -fsS --retry 15 --retry-connrefused --retry-max-time 70 http://127.0.0.1:8000/health
```

On first deployment, rollback is to stop the candidate and leave TISON routing disabled. For the host path, stop the candidate service and restore its previously pinned checkout, virtual environment and configuration. Preserve the data directory and apply the same SQLite compatibility check before restarting.
