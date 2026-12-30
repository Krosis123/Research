"""FastAPI entry point for the ATLANTIS BNET service."""
import asyncio
from contextlib import asynccontextmanager
from hmac import compare_digest
import json
import logging
import sqlite3
import subprocess
import sys
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import Json
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException

from .config import ServiceConfig, exclusive
from .jobs import JobStore, Scheduler
from .schemas import AnalysisConfig, ErrorResponse, Job, JobResult, PAConfig, Problem

log = logging.getLogger(__name__)


class APIError(Exception):
    def __init__(self, status, code, message, details=None):
        self.status = status
        self.body = ErrorResponse(error=Problem(code=code, message=message, details=details))


def error_response(error):
    headers = {"WWW-Authenticate": "APIKey"} if error.status == 401 else None
    return JSONResponse(status_code=error.status, content=error.body.model_dump(exclude_none=True), headers=headers)


def valid_key(value, secret):
    return value is not None and compare_digest(value.encode(), secret.encode())


class UploadLimits:
    def __init__(self, app, config):
        self.app = app
        self.config = config

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if not valid_key(headers.get("X-API-Key"), self.config.api_key):
            await error_response(APIError(401, "unauthorized", "A valid X-API-Key is required"))(scope, receive, send)
            return
        limit = self.config.max_upload_bytes + self.config.max_config_bytes + 65536
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > limit:
                await error_response(APIError(413, "upload_too_large", "Multipart body exceeds the service limit"))(scope, receive, send)
                return
            body.extend(chunk)
            if not message.get("more_body"):
                break
        buffered = True

        async def replay():
            nonlocal buffered
            if buffered:
                buffered = False
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


def check_gpu(config):
    if not config.gpu_enabled:
        return None
    lease = exclusive(config.data_dir / "execution.lock.sqlite3", timeout=10)
    try:
        result = subprocess.run([sys.executable, "-m", "atlantis.api.gpu"], capture_output=True, text=True,
                                timeout=60, check=False)
    finally:
        lease.close()
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "CUDA preflight failed")
    return json.loads(result.stdout)


def create_app(config=None):
    config = config if config is not None else ServiceConfig.from_env()

    @asynccontextmanager
    async def lifespan(app):
        store = JobStore(config)
        try:
            app.state.gpu = check_gpu(config)
            app.state.store = store
            available_backends = {name for name in ("native", "direct")
                                  if (app.state.gpu or {}).get(name + "_available")}
            app.state.scheduler = Scheduler(store, available_backends)
            app.state.task = asyncio.create_task(app.state.scheduler.run())
            try:
                yield
            finally:
                await app.state.scheduler.stop(app.state.task)
        finally:
            store.close()

    app = FastAPI(title="ATLANTIS BNET Analysis", version="0.1.0", lifespan=lifespan)
    app.add_middleware(UploadLimits, config=config)
    key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

    async def authenticate(key: str | None = Depends(key_header)):
        if not valid_key(key, config.api_key):
            raise APIError(401, "unauthorized", "A valid X-API-Key is required")

    auth = [Depends(authenticate)]
    errors = {code: {"model": ErrorResponse} for code in (401, 404, 409, 413, 422, 429, 503)}

    @app.exception_handler(APIError)
    async def problem_handler(request, error):
        return error_response(error)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request, error):
        details = [dict(field=".".join(map(str, item["loc"])), message=item["msg"][:240])
                   for item in error.errors()[:16]]
        return error_response(APIError(422, "invalid_request", "Request validation failed", details))

    @app.exception_handler(HTTPException)
    async def http_handler(request, error):
        return error_response(APIError(error.status_code, "http_error", str(error.detail)[:240]))

    @app.exception_handler(sqlite3.Error)
    async def storage_handler(request, error):
        log.error("Job store operation failed", exc_info=error)
        return error_response(APIError(503, "storage_unavailable", "The job store is unavailable"))

    @app.get("/health", responses={503: errors[503]})
    async def health():
        if app.state.task.done():
            raise APIError(503, "scheduler_unavailable", "Job scheduler is unavailable")
        return {"status": "ok", "gpu_enabled": config.gpu_enabled}

    @app.get("/capabilities", dependencies=auth, responses={401: errors[401]})
    async def capabilities():
        gpu = app.state.gpu or {}
        return dict(
            api_version="0.1.0", analysis=["da", "pa"],
            backends={
                "native": {"device": "GPU", "simulation": "Native FP64 cuStateVec", "domains": ["sampled"],
                           "available": gpu.get("native_available", False)},
                "direct": {"device": "GPU", "simulation": "Aer cuStateVec", "domains": ["sampled"],
                           "available": gpu.get("direct_available", False)},
            },
            perturbations=["knockout", "constitutive_activation"], gpu=app.state.gpu,
            limits=dict(upload_bytes=config.max_upload_bytes, configuration_bytes=config.max_config_bytes,
                        active_jobs=config.max_active, records=config.max_records, retention_hours=config.retention_hours,
                        memory_mib=config.max_memory_mib, timeout_seconds=config.max_timeout_seconds,
                        circuit_budget=config.max_circuit_budget),
            coverage="Bounded trajectories from a finite cohort, with classical cycle detection",
        )

    async def submit(kind, bnet, settings):
        if app.state.task.done():
            raise APIError(503, "scheduler_unavailable", "Job scheduler is unavailable")
        payload = await bnet.read(config.max_upload_bytes + 1)
        if not payload:
            raise APIError(422, "invalid_bnet", "The BNET file is empty")
        if len(payload) > config.max_upload_bytes:
            raise APIError(413, "upload_too_large", "BNET file exceeds the upload limit")
        if (settings.memory_mib > config.max_memory_mib or settings.timeout_seconds > config.max_timeout_seconds
                or settings.circuit_budget > config.max_circuit_budget):
            raise APIError(422, "resource_limit", "Requested memory, time or circuit budget exceeds the service limit")
        if not (app.state.gpu or {}).get(settings.backend + "_available", False):
            raise APIError(503, "gpu_unavailable", "The selected GPU backend is unavailable on this service instance")
        submitted = app.state.store.submit(kind, payload, settings)
        if submitted is None:
            raise APIError(429, "capacity_exhausted", "Job queue or result store is at capacity")
        app.state.scheduler.notify()
        return submitted

    post_errors = {code: errors[code] for code in (401, 413, 422, 429, 503)}

    async def settings_json(request: Request):
        form = await request.form()
        if set(form) - {"bnet", "config"} or len(form.multi_items()) != len(form):
            raise APIError(422, "invalid_request", "Use one BNET upload and at most one configuration part")
        raw = form.get("config")
        if isinstance(raw, str) and len(raw.encode("utf-8")) > config.max_config_bytes:
            raise APIError(413, "upload_too_large", "Configuration JSON exceeds the service limit")

    @app.post("/analysis/da", status_code=202, response_model=Job, dependencies=[*auth, Depends(settings_json)], responses=post_errors)
    async def da(bnet: Annotated[UploadFile, File()], config: Annotated[Json[AnalysisConfig], Form()] = None):
        return await submit("da", bnet, config if config is not None else AnalysisConfig())

    @app.post("/analysis/pa", status_code=202, response_model=Job, dependencies=[*auth, Depends(settings_json)], responses=post_errors)
    async def pa(bnet: Annotated[UploadFile, File()], config: Annotated[Json[PAConfig], Form()]):
        return await submit("pa", bnet, config)

    def find(job_id):
        job = app.state.store.get(str(job_id))
        if job is None:
            raise APIError(404, "job_not_found", "Job does not exist or has expired")
        return job

    @app.get("/jobs/{job_id}", response_model=Job, dependencies=auth, responses={401: errors[401], 404: errors[404]})
    async def status(job_id: UUID):
        return find(job_id)

    @app.get("/jobs/{job_id}/results", response_model=JobResult, dependencies=auth,
             responses={code: errors[code] for code in (401, 404, 409)})
    async def results(job_id: UUID):
        job = find(job_id)
        if job.status != "succeeded":
            if job.error is not None:
                raise APIError(409, job.error.code, job.error.message)
            raise APIError(409, "results_unavailable", f"Job is {job.status}")
        return app.state.store.result(str(job_id))

    @app.post("/jobs/{job_id}/cancel", response_model=Job, dependencies=auth,
              responses={401: errors[401], 404: errors[404]})
    async def cancel(job_id: UUID):
        return app.state.store.cancel(find(job_id))

    return app
