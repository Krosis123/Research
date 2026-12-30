"""Service limits and explicit GPU provisioning."""
from dataclasses import dataclass, field
import os
from pathlib import Path
import sqlite3


def exclusive(path, timeout=0):
    db = sqlite3.connect(path, timeout=timeout)
    try:
        db.execute("BEGIN EXCLUSIVE")
    except BaseException:
        db.close()
        raise
    return db


def env_int(name, default, minimum, maximum):
    value = int(os.getenv("ATLANTIS_" + name, str(default)))
    if not minimum <= value <= maximum:
        raise ValueError(f"ATLANTIS_{name} must be in {minimum}..{maximum}")
    return value


@dataclass(frozen=True)
class ServiceConfig:
    data_dir: Path
    api_key: str = field(repr=False)
    max_upload_bytes: int = 2 * 1024 * 1024
    max_config_bytes: int = 256 * 1024
    max_active: int = 8
    max_records: int = 512
    retention_hours: int = 168
    max_memory_mib: int = 512
    max_timeout_seconds: int = 295
    max_circuit_budget: int = 50000
    gpu_enabled: bool = False
    gpu_headroom_mib: int = 512

    @classmethod
    def from_env(cls):
        key = os.environ.get("ATLANTIS_API_KEY", "")
        if len(key) < 16 or not key.isascii() or not key.isprintable() or key != key.strip():
            raise ValueError("Set ATLANTIS_API_KEY to a printable ASCII secret of at least 16 characters")
        return cls(
            data_dir=Path(os.getenv("ATLANTIS_DATA_DIR", "atlantis-jobs")),
            api_key=key,
            max_upload_bytes=env_int("MAX_UPLOAD_BYTES", 2 * 1024**2, 1, 4 * 1024**2),
            max_config_bytes=env_int("MAX_CONFIG_BYTES", 256 * 1024, 1024, 1024**2),
            max_active=env_int("MAX_ACTIVE_JOBS", 8, 1, 128),
            max_records=env_int("MAX_JOB_RECORDS", 512, 1, 100000),
            retention_hours=env_int("RETENTION_HOURS", 168, 1, 8760),
            max_memory_mib=env_int("MAX_MEMORY_MIB", 512, 1, 4096),
            max_timeout_seconds=env_int("MAX_TIMEOUT_SECONDS", 295, 1, 295),
            max_circuit_budget=env_int("MAX_CIRCUIT_BUDGET", 50000, 1, 500000),
            gpu_enabled=bool(env_int("GPU_ENABLED", 0, 0, 1)),
            gpu_headroom_mib=env_int("GPU_HEADROOM_MIB", 512, 0, 65536),
        )
