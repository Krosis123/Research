"""Durable FIFO and one disposable execution process per service instance."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import multiprocessing
import sqlite3
from time import monotonic
from uuid import uuid4

from .config import exclusive
from .schemas import Job, JobResult
from .worker import run_job

log = logging.getLogger(__name__)
ACTIVE = ("queued", "running", "cancelling")
TERMINAL = ("succeeded", "failed", "cancelled")


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class JobStore:
    def __init__(self, config):
        self.config = config
        config.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lease = exclusive(config.data_dir / "service.lock.sqlite3")
        try:
            self.db = sqlite3.connect(config.data_dir / "jobs.sqlite3")
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY, analysis TEXT NOT NULL, status TEXT NOT NULL,
                progress REAL NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL, error TEXT, data BLOB, settings TEXT, result TEXT
            )""")
            with self.db:
                self.db.execute("""UPDATE jobs SET status='failed', error=?, message='Interrupted by restart',
                    updated_at=?, data=NULL, settings=NULL WHERE status='running'""",
                    (json.dumps(dict(code="interrupted", message="The service stopped during this job")), timestamp()))
                self.db.execute("""UPDATE jobs SET status='cancelled', updated_at=?, message='Cancelled',
                    data=NULL, settings=NULL WHERE status='cancelling'""", (timestamp(),))
        except BaseException:
            if hasattr(self, "db"):
                self.db.close()
            self.lease.close()
            raise

    def close(self):
        self.db.close()
        self.lease.close()

    def submit(self, kind, data, config):
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=self.config.retention_hours)).isoformat()
        now = timestamp()
        job_id = str(uuid4())
        with self.db:
            self.db.execute("DELETE FROM jobs WHERE status IN ('succeeded','failed','cancelled') AND updated_at < ?", (cutoff,))
            active, total = self.db.execute(
                "SELECT COUNT(CASE WHEN status IN ('queued','running','cancelling') THEN 1 END), COUNT(*) FROM jobs"
            ).fetchone()
            if active >= self.config.max_active or total >= self.config.max_records:
                return None
            self.db.execute("""INSERT INTO jobs
                (job_id,analysis,status,progress,message,created_at,updated_at,data,settings)
                VALUES (?,?,'queued',0,'Waiting for execution',?,?,?,?)""",
                (job_id, kind, now, now, data, config.model_dump_json()))
        return self.get(job_id)

    def get(self, job_id):
        row = self.db.execute("""SELECT job_id,analysis,status,progress,message,created_at,updated_at,error
            FROM jobs WHERE job_id=?""", (job_id,)).fetchone()
        if row is None:
            return None
        data = dict(row)
        if data["analysis"] == "pa":
            data["analysis"] = "perturbation"
        elif data["analysis"] == "weighted_pa":
            data["analysis"] = "pa"
        data["error"] = json.loads(row["error"]) if row["error"] else None
        return Job.model_validate(data)

    def result(self, job_id):
        value, = self.db.execute("SELECT result FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        result = json.loads(value)
        if result["analysis"] == "pa" and "baseline" in result["result"]:
            result["analysis"] = "perturbation"
        return result

    def update(self, job_id, *, status, message, progress=None, error=None, result=None):
        terminal = status in TERMINAL
        with self.db:
            self.db.execute("""UPDATE jobs SET status=?, message=?, updated_at=?,
                progress=COALESCE(?,progress), error=?, result=?,
                data=CASE WHEN ? THEN NULL ELSE data END,
                settings=CASE WHEN ? THEN NULL ELSE settings END WHERE job_id=?""",
                (status, message, timestamp(), progress, json.dumps(error) if error else None,
                 result, terminal, terminal, job_id))
        if terminal:
            log.info("Job %s %s (%s)", job_id, status, error["code"] if error else message)

    def cancel(self, job):
        if job.status in ACTIVE:
            status = "cancelled" if job.status == "queued" else "cancelling"
            self.update(job.job_id, status=status, message="Cancellation requested" if status == "cancelling" else "Cancelled")
            return self.get(job.job_id)
        return job

    def next_job(self):
        return self.db.execute("""SELECT job_id,analysis,data,settings FROM jobs
            WHERE status='queued' ORDER BY rowid LIMIT 1""").fetchone()


def kill_and_join(process):
    if process.is_alive():
        process.kill()
    process.join(timeout=5)
    if process.is_alive():
        raise RuntimeError("Worker did not exit after termination")


class Scheduler:
    def __init__(self, store, available_backends):
        self.store = store
        self.available_backends = available_backends
        self.context = multiprocessing.get_context("spawn")
        self.stopping = False
        self.wakeup = asyncio.Event()

    def notify(self):
        self.wakeup.set()

    async def run(self):
        while not self.stopping:
            row = self.store.next_job()
            if row is None:
                await self.wakeup.wait()
                self.wakeup.clear()
                continue
            await self.execute(row)

    async def execute(self, row):
        job_id, kind, data, settings = row
        if kind == "pa":
            kind = "perturbation"
        settings = json.loads(settings)
        if settings["backend"] not in self.available_backends:
            problem = dict(code="gpu_unavailable", message="The selected GPU backend is unavailable")
            self.store.update(job_id, status="failed", message=problem["message"], error=problem)
            return
        receiver, sender = self.context.Pipe(duplex=False)
        process = self.context.Process(
            target=run_job, name=f"atlantis-{job_id}", daemon=True,
            args=(job_id, kind, data, settings, sender, self.store.config.gpu_headroom_mib,
                  self.store.config.data_dir / "execution.lock.sqlite3"),
        )
        self.store.update(job_id, status="running", message="Starting worker")
        log.info("Job %s started (%s, %s)", job_id, kind, settings["backend"])
        deadline = monotonic() + settings["timeout_seconds"]
        outcome = None
        stop = None
        started = False
        try:
            process.start()
            started = True
            sender.close()
            while True:
                if self.store.get(job_id).status == "cancelling":
                    stop = "cancelled"
                    break
                if self.stopping:
                    stop = "interrupted"
                    break
                if monotonic() >= deadline:
                    stop = "timeout"
                    break
                exited = not process.is_alive()
                try:
                    while receiver.poll():
                        event, value = receiver.recv()
                        if event == "progress":
                            progress, message = value
                            self.store.update(job_id, status="running", progress=progress, message=message)
                        else:
                            outcome = (event, value)
                except (EOFError, BrokenPipeError):
                    pass
                if exited:
                    break
                await asyncio.sleep(.05)
        except Exception:
            log.exception("Job %s supervisor error", job_id)
            stop = "worker_failed"
        finally:
            if started:
                kill_and_join(process)
            receiver.close()
            sender.close()
            process.close()

        if stop == "cancelled":
            self.store.update(job_id, status="cancelled", message="Cancelled")
            return
        if stop is None and outcome and outcome[0] == "success":
            try:
                analysis = "pa" if kind == "weighted_pa" else kind
                response = JobResult.model_validate(dict(job_id=job_id, analysis=analysis, result=outcome[1]))
                result = response.model_dump_json()
            except ValueError:
                log.exception("Job %s returned invalid result data", job_id)
            else:
                self.store.update(job_id, status="succeeded", message="Results available", progress=1., result=result)
                return
        if stop is None and outcome and outcome[0] == "failure":
            problem = outcome[1]
        else:
            code = stop or "worker_failed"
            messages = {"timeout": "Execution exceeded the requested deadline",
                        "interrupted": "Service shut down during execution",
                        "worker_failed": "Execution process exited without publishing a valid result"}
            problem = dict(code=code, message=messages[code])
        self.store.update(job_id, status="failed", message=problem["message"], error=problem)

    async def stop(self, task):
        self.stopping = True
        self.notify()
        await task
