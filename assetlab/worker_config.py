"""Strict configuration loading for the BAL worker service."""

import ipaddress
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path


class WorkerConfigError(ValueError):
    pass


_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _integer(document, name, minimum, maximum):
    value = document.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise WorkerConfigError("{} must be an integer from {} through {}".format(name, minimum, maximum))
    return value


def _absolute(document, name):
    value = document.get(name)
    if not isinstance(value, str) or not value or not os.path.isabs(value):
        raise WorkerConfigError("{} must be an absolute path".format(name))
    path = Path(value)
    if ".." in path.parts:
        raise WorkerConfigError("{} must not contain traversal".format(name))
    return path


@dataclass(frozen=True)
class WorkerConfig:
    worker_id: str
    bind_host: str
    port: int
    state_dir: Path
    toolkit_root: Path
    blender: Path
    token_file: Path
    concurrency: int
    max_request_bytes: int
    max_input_bytes: int
    max_output_bytes: int
    default_timeout_seconds: int
    max_timeout_seconds: int
    cpu_seconds: int
    memory_bytes: int
    process_limit: int
    execution_backend: str
    bubblewrap: Path
    trusted_runner_enabled: bool
    retention_days: int
    require_cgroup_v2: bool = True
    storage_reserve_bytes: int = 4 * 1024 ** 3
    service_memory_bytes: int = 40 * 1024 ** 3
    api_memory_reserve_bytes: int = 4 * 1024 ** 3
    service_process_limit: int = 512
    api_process_reserve: int = 32

    @property
    def database_path(self):
        return self.state_dir / "worker.sqlite3"

    @property
    def jobs_dir(self):
        return self.state_dir / "jobs"


def load_worker_config(path):
    path = Path(path)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise WorkerConfigError("cannot load worker config {}: {}".format(path, error))
    if not isinstance(document, dict):
        raise WorkerConfigError("worker config must be a JSON object")
    allowed = {
        "worker_id", "bind_host", "port", "state_dir", "toolkit_root", "blender",
        "token_file", "concurrency", "max_request_bytes", "max_input_bytes",
        "max_output_bytes", "default_timeout_seconds", "max_timeout_seconds",
        "cpu_seconds", "memory_bytes", "process_limit", "execution_backend",
        "bubblewrap", "trusted_runner_enabled", "retention_days",
        "require_cgroup_v2",
        "storage_reserve_bytes",
        "service_memory_bytes", "api_memory_reserve_bytes",
        "service_process_limit", "api_process_reserve",
    }
    unknown = sorted(set(document) - allowed)
    if unknown:
        raise WorkerConfigError("unknown configuration fields: {}".format(", ".join(unknown)))
    worker_id = document.get("worker_id")
    if not isinstance(worker_id, str) or not _NAME.fullmatch(worker_id):
        raise WorkerConfigError("worker_id is invalid")
    bind_host = document.get("bind_host")
    try:
        address = ipaddress.ip_address(bind_host)
    except ValueError:
        raise WorkerConfigError("bind_host must be an IP address")
    if not (address.is_loopback or address.is_private):
        raise WorkerConfigError("bind_host must be loopback or private; public binding is refused")
    backend = document.get("execution_backend", "bubblewrap")
    if backend not in ("bubblewrap", "disabled"):
        raise WorkerConfigError("execution_backend must be bubblewrap or disabled")
    trusted = document.get("trusted_runner_enabled", True)
    if not isinstance(trusted, bool):
        raise WorkerConfigError("trusted_runner_enabled must be boolean")
    require_cgroup = document.get("require_cgroup_v2", True)
    if not isinstance(require_cgroup, bool):
        raise WorkerConfigError("require_cgroup_v2 must be boolean")
    values = {
        "port": (1, 65535), "concurrency": (1, 32),
        "max_request_bytes": (1024, 1024 ** 3), "max_input_bytes": (0, 1024 ** 3),
        "max_output_bytes": (1, 1024 ** 4), "default_timeout_seconds": (1, 86400),
        "max_timeout_seconds": (1, 604800), "cpu_seconds": (1, 604800),
        "memory_bytes": (64 * 1024 ** 2, 1024 ** 5), "process_limit": (1, 4096),
        "retention_days": (1, 3650),
        "storage_reserve_bytes": (64 * 1024 ** 2, 1024 ** 4),
        "service_memory_bytes": (256 * 1024 ** 2, 1024 ** 5),
        "api_memory_reserve_bytes": (64 * 1024 ** 2, 1024 ** 4),
        "service_process_limit": (32, 1048576),
        "api_process_reserve": (4, 65536),
    }
    numeric_document = dict(document)
    numeric_document.setdefault("storage_reserve_bytes", 4 * 1024 ** 3)
    numeric_document.setdefault("service_memory_bytes", 40 * 1024 ** 3)
    numeric_document.setdefault("api_memory_reserve_bytes", 4 * 1024 ** 3)
    numeric_document.setdefault("service_process_limit", 512)
    numeric_document.setdefault("api_process_reserve", 32)
    numbers = {name: _integer(numeric_document, name, limits[0], limits[1]) for name, limits in values.items()}
    if numbers["default_timeout_seconds"] > numbers["max_timeout_seconds"]:
        raise WorkerConfigError("default timeout exceeds maximum timeout")
    if numbers["concurrency"] * numbers["memory_bytes"] + numbers["api_memory_reserve_bytes"] > numbers["service_memory_bytes"]:
        raise WorkerConfigError("job memory ceilings plus API reserve exceed service_memory_bytes")
    if numbers["concurrency"] * numbers["process_limit"] + numbers["api_process_reserve"] > numbers["service_process_limit"]:
        raise WorkerConfigError("job process ceilings plus API reserve exceed service_process_limit")
    return WorkerConfig(
        worker_id=worker_id, bind_host=bind_host,
        state_dir=_absolute(document, "state_dir"), toolkit_root=_absolute(document, "toolkit_root"),
        blender=_absolute(document, "blender"), token_file=_absolute(document, "token_file"),
        execution_backend=backend, bubblewrap=_absolute(document, "bubblewrap"),
        trusted_runner_enabled=trusted, require_cgroup_v2=require_cgroup, **numbers
    )


def load_token(path):
    path = Path(path)
    try:
        status = path.stat()
        token = path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise WorkerConfigError("cannot read authentication token: {}".format(error))
    if not stat.S_ISREG(status.st_mode):
        raise WorkerConfigError("authentication token is not a regular file")
    if status.st_mode & 0o077:
        raise WorkerConfigError("authentication token file must not grant group/other permissions")
    if len(token) < 32 or len(token) > 4096:
        raise WorkerConfigError("authentication token must contain 32 through 4096 characters")
    return token
