"""Persistent authenticated HTTP worker and queue scheduler."""

import base64
import binascii
import hmac
import json
import os
import re
import shutil
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .deployment import list_installed
from .release import ReleaseError, validate_version
from .worker_artifacts import ArtifactError, open_download, safe_name
from .worker_executor import (ExecutionError, WorkerExecutor, blender_version,
                              bubblewrap_readiness, cgroup_v2_readiness,
                              initialize_cgroup_v2)
from .worker_jobs import FINAL_STATES, JobError, JobStore


API_PREFIX = "/api/v1"
JOB_TYPES = frozenset(("reference_suite", "hardware_acceptance", "asset_script"))


class APIError(ValueError):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


def public_job(job):
    return {key: value for key, value in job.items() if key != "request"}


class WorkerRuntime:
    def __init__(self, config, token):
        self.config = config
        self.token = token
        self._prepare_state()
        if config.execution_backend == "bubblewrap" and config.require_cgroup_v2:
            self.cgroup_diagnostic = initialize_cgroup_v2(
                config.service_memory_bytes, config.service_process_limit)
        else:
            self.cgroup_diagnostic = {
                "available": not config.require_cgroup_v2,
                "error": None if not config.require_cgroup_v2 else "execution backend is disabled",
            }
        self.store = JobStore(config.database_path)
        self.recovered_jobs = self.store.recover()
        self.executor = WorkerExecutor(config)
        self.stop_event = threading.Event()
        self.wake_event = threading.Event()
        self._active_lock = threading.Lock()
        self._active = {}
        self._threads = []

    def _prepare_state(self):
        self.config.state_dir.mkdir(parents=True, exist_ok=True, mode=0o750)
        if self.config.state_dir.is_symlink():
            raise RuntimeError("state directory must not be a symlink")
        self.config.jobs_dir.mkdir(exist_ok=True, mode=0o750)
        os.chmod(str(self.config.state_dir), 0o750)
        os.chmod(str(self.config.jobs_dir), 0o750)

    def start(self):
        for index in range(self.config.concurrency):
            thread = threading.Thread(target=self._worker_loop, name="bal-worker-{}".format(index), daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self):
        self.stop_event.set()
        self.wake_event.set()
        with self._active_lock:
            for event in self._active.values():
                event.set()
        for thread in self._threads:
            thread.join(timeout=10)
        self.store.close()

    def _job_root(self, job_id):
        return self.config.jobs_dir / job_id

    def submit(self, document):
        if not isinstance(document, dict):
            raise APIError(400, "invalid_request", "request body must be a JSON object")
        allowed = {"job_type", "toolkit_version", "timeout_seconds", "script", "inputs",
                   "cpu_seconds", "memory_bytes", "process_limit", "output_bytes"}
        unknown = sorted(set(document) - allowed)
        if unknown:
            raise APIError(400, "unknown_fields", "unknown fields: {}".format(", ".join(unknown)))
        job_type = document.get("job_type")
        if job_type not in JOB_TYPES:
            raise APIError(400, "invalid_job_type", "unsupported job_type")
        try:
            version = validate_version(document.get("toolkit_version"))
        except ReleaseError as error:
            raise APIError(400, "invalid_toolkit_version", str(error))
        timeout = document.get("timeout_seconds", self.config.default_timeout_seconds)
        if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= self.config.max_timeout_seconds:
            raise APIError(400, "invalid_timeout", "timeout_seconds is outside the configured range")
        requested_limits = {}
        limit_rules = {
            "cpu_seconds": (1, self.config.cpu_seconds),
            "memory_bytes": (64 * 1024 ** 2, self.config.memory_bytes),
            "process_limit": (1, self.config.process_limit),
            "output_bytes": (1024 * 1024, self.config.max_output_bytes),
        }
        for name, (minimum, maximum) in limit_rules.items():
            value = document.get(name, maximum)
            if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
                raise APIError(400, "invalid_limit", "{} must be from {} through {}".format(name, minimum, maximum))
            requested_limits[name] = value
        request = {}
        staged = []
        total = 0
        if job_type == "asset_script":
            script = document.get("script")
            if not isinstance(script, str) or not script or "\x00" in script:
                raise APIError(400, "invalid_script", "script must be non-empty UTF-8 text")
            script_bytes = script.encode("utf-8")
            staged.append(("script.py", script_bytes))
            total += len(script_bytes)
            inputs = document.get("inputs", [])
            if not isinstance(inputs, list) or len(inputs) > 256:
                raise APIError(400, "invalid_inputs", "inputs must be an array of at most 256 files")
            names = {"script.py"}
            for item in inputs:
                if not isinstance(item, dict) or set(item) != {"name", "content_base64"}:
                    raise APIError(400, "invalid_input", "each input requires name and content_base64")
                try:
                    name = safe_name(item["name"])
                except ArtifactError as error:
                    raise APIError(400, "invalid_input_name", str(error))
                if name in names:
                    raise APIError(400, "duplicate_input", "duplicate input name")
                names.add(name)
                try:
                    data = base64.b64decode(item["content_base64"], validate=True)
                except (TypeError, ValueError, binascii.Error):
                    raise APIError(400, "invalid_input", "input content is not valid base64")
                total += len(data)
                staged.append((name, data))
            if total > self.config.max_input_bytes:
                raise APIError(413, "input_too_large", "decoded job input exceeds configured limit")
            request = {"script_name": "script.py", "input_bytes": total, "input_files": len(staged)}
        elif "script" in document or "inputs" in document:
            raise APIError(400, "invalid_request", "script and inputs apply only to asset_script jobs")
        job_id = "job_{}".format(uuid.uuid4().hex)
        root = self._job_root(job_id)
        try:
            root.mkdir(mode=0o700)
            for name in ("input", "output", "logs", "tmp"):
                (root / name).mkdir(mode=0o700)
            for name, data in staged:
                target = root / "input" / name
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                descriptor = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
                with os.fdopen(descriptor, "wb") as handle:
                    handle.write(data)
            limits = {
                "timeout_seconds": timeout,
                "cpu_seconds": min(requested_limits["cpu_seconds"], timeout + 5),
                "memory_bytes": requested_limits["memory_bytes"],
                "process_limit": requested_limits["process_limit"],
                "retention_days": self.config.retention_days,
                "storage_reserve_bytes": self.config.storage_reserve_bytes,
                "input_bytes": self.config.max_input_bytes,
                "output_bytes": requested_limits["output_bytes"],
            }
            job = self.store.create(job_id, job_type, self.config.worker_id, version, limits, request)
        except Exception:
            shutil.rmtree(str(root), ignore_errors=True)
            raise
        self.wake_event.set()
        return job

    def cancel(self, job_id):
        try:
            accepted, job = self.store.cancel(job_id)
        except JobError:
            raise APIError(404, "job_not_found", "job does not exist")
        if accepted:
            with self._active_lock:
                event = self._active.get(job_id)
                if event:
                    event.set()
        return accepted, job

    def _worker_loop(self):
        try:
            while not self.stop_event.is_set():
                job = self.store.claim_next()
                if job is None:
                    self.wake_event.wait(0.5)
                    self.wake_event.clear()
                    continue
                cancel_event = threading.Event()
                with self._active_lock:
                    self._active[job["id"]] = cancel_event
                try:
                    result = self.executor.execute(job, self._job_root(job["id"]), cancel_event)
                except ExecutionError as error:
                    result = {
                        "state": "cancelled" if cancel_event.is_set() else "failed",
                        "exit_status": error.result.get("exit_status"),
                        "failure_code": error.code, "failure_message": str(error),
                        "verified_toolkit": error.result.get("verified_toolkit"),
                        "blender_version": error.result.get("blender_version"), "artifacts": [],
                        "resource_usage": error.result.get("resource_usage", {}),
                    }
                except Exception as error:
                    result = {
                        "state": "failed", "exit_status": None, "failure_code": "internal_execution_error",
                        "failure_message": "{}: {}".format(type(error).__name__, error),
                        "verified_toolkit": None, "blender_version": None, "artifacts": [],
                        "resource_usage": {},
                    }
                finally:
                    with self._active_lock:
                        self._active.pop(job["id"], None)
                try:
                    self.store.finish(job["id"], **result)
                except JobError:
                    pass
        finally:
            self.store.close()

    def status(self):
        with self._active_lock:
            active = len(self._active)
        return {
            "worker_id": self.config.worker_id, "status": "ok", "api_version": "v1",
            "service_pid": os.getpid(),
            "active_jobs": active, "concurrency": self.config.concurrency,
            "queue_depth": len(self.store.list(state="queued", limit=1000)),
            "recovered_interrupted_jobs": self.recovered_jobs,
        }

    def capabilities(self):
        bwrap_diagnostic = bubblewrap_readiness(self.config.bubblewrap)
        bwrap = self.config.execution_backend == "bubblewrap" and bwrap_diagnostic["available"]
        cgroup_diagnostic = cgroup_v2_readiness(
            self.config.service_memory_bytes, self.config.service_process_limit)
        cgroup = cgroup_diagnostic["available"] if self.config.require_cgroup_v2 else True
        isolated = bwrap and cgroup
        try:
            version = blender_version(self.config.blender)
        except ExecutionError as error:
            version = None
            blender_error = str(error)
        else:
            blender_error = None
        return {
            "worker_id": self.config.worker_id, "job_types": sorted(JOB_TYPES),
            "asset_script_enabled": isolated, "isolation_backend": self.config.execution_backend,
            "isolation_available": isolated, "network_isolated_for_asset_scripts": isolated,
            "bubblewrap_available": bwrap, "cgroup_v2_available": cgroup,
            "hard_aggregate_job_storage": bwrap,
            "bubblewrap_diagnostic": bwrap_diagnostic,
            "cgroup_v2_diagnostic": cgroup_diagnostic,
            "trusted_runner_enabled": self.config.trusted_runner_enabled,
            "blender_version": version, "blender_error": blender_error,
            "limits": {
                "max_request_bytes": self.config.max_request_bytes,
                "max_input_bytes": self.config.max_input_bytes,
                "max_output_bytes": self.config.max_output_bytes,
                "max_timeout_seconds": self.config.max_timeout_seconds,
                "memory_bytes": self.config.memory_bytes, "process_limit": self.config.process_limit,
                "aggregate_job_storage_bytes": self.config.max_output_bytes,
                "persistent_storage_reserve_bytes": self.config.storage_reserve_bytes,
                "service_memory_bytes": self.config.service_memory_bytes,
                "api_memory_reserve_bytes": self.config.api_memory_reserve_bytes,
                "service_process_limit": self.config.service_process_limit,
                "api_process_reserve": self.config.api_process_reserve,
            },
        }


class WorkerHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, runtime):
        self.runtime = runtime
        super().__init__(address, WorkerRequestHandler)


class WorkerRequestHandler(BaseHTTPRequestHandler):
    server_version = "BlenderAssetLabWorker/1"

    def log_message(self, format_value, *args):
        super().log_message(format_value, *args)

    def _json(self, status, document, headers=None):
        data = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _error(self, status, code, message):
        self._json(status, {"error": {"code": code, "message": message, "status": status}})

    def _authorized(self):
        supplied = self.headers.get("Authorization", "")
        expected = "Bearer {}".format(self.server.runtime.token)
        return hmac.compare_digest(supplied, expected)

    def _dispatch(self, method):
        path = urlsplit(self.path)
        if path.path == "/healthz" and method == "GET":
            self._json(200, {"status": "ok", "api_version": "v1"})
            return
        if not self._authorized():
            self._error(401, "unauthorized", "a valid bearer token is required")
            return
        runtime = self.server.runtime
        if path.path == API_PREFIX + "/status" and method == "GET":
            self._json(200, runtime.status()); return
        if path.path == API_PREFIX + "/capabilities" and method == "GET":
            self._json(200, runtime.capabilities()); return
        if path.path == API_PREFIX + "/toolkits" and method == "GET":
            self._json(200, list_installed(runtime.config.toolkit_root, verify=True, require_root_owner=False)); return
        if path.path == API_PREFIX + "/jobs" and method == "POST":
            document = self._read_json()
            job = runtime.submit(document)
            self._json(202, public_job(job), {"Location": API_PREFIX + "/jobs/" + job["id"]}); return
        if path.path == API_PREFIX + "/jobs" and method == "GET":
            query = parse_qs(path.query)
            state = query.get("state", [None])[0]
            try:
                limit = int(query.get("limit", ["100"])[0])
                jobs = runtime.store.list(state=state, limit=limit)
            except (ValueError, JobError) as error:
                raise APIError(400, "invalid_query", str(error))
            self._json(200, {"jobs": [public_job(job) for job in jobs]}); return
        prefix = API_PREFIX + "/jobs/"
        if path.path.startswith(prefix):
            remainder = path.path[len(prefix):]
            parts = remainder.split("/")
            job_id = parts[0]
            if not re.fullmatch(r"job_[0-9a-f]{32}", job_id):
                raise APIError(404, "job_not_found", "job does not exist")
            job = runtime.store.get(job_id)
            if job is None:
                raise APIError(404, "job_not_found", "job does not exist")
            if len(parts) == 1 and method == "GET":
                self._json(200, public_job(job)); return
            if len(parts) == 2 and parts[1] == "cancel" and method == "POST":
                accepted, changed = runtime.cancel(job_id)
                self._json(202 if accepted else 409, {"accepted": accepted, "job": public_job(changed)}); return
            if len(parts) == 2 and parts[1] == "logs" and method == "GET":
                log = runtime._job_root(job_id) / "logs" / "execution.log"
                data = log.read_bytes() if log.is_file() and not log.is_symlink() else b""
                if len(data) > 4 * 1024 * 1024:
                    data = data[-4 * 1024 * 1024:]
                self._bytes(200, data, "text/plain; charset=utf-8"); return
            if len(parts) == 2 and parts[1] == "artifacts" and method == "GET":
                self._json(200, {"job_id": job_id, "artifacts": job["artifacts"]}); return
            if len(parts) >= 3 and parts[1] == "artifacts" and method == "GET":
                name = unquote("/".join(parts[2:]))
                try:
                    artifact = open_download(runtime._job_root(job_id) / "output", name, job["artifacts"])
                except (ArtifactError, OSError) as error:
                    raise APIError(404, "artifact_not_found", str(error))
                self._file(artifact, "application/octet-stream",
                           {"Content-Disposition": 'attachment; filename="{}"'.format(Path(name).name)}); return
        raise APIError(404, "not_found", "route does not exist")

    def _read_json(self):
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise APIError(415, "unsupported_media_type", "Content-Type must be application/json")
        value = self.headers.get("Content-Length")
        try:
            length = int(value)
        except (TypeError, ValueError):
            raise APIError(411, "length_required", "a valid Content-Length is required")
        if length < 0 or length > self.server.runtime.config.max_request_bytes:
            raise APIError(413, "request_too_large", "request exceeds configured size limit")
        data = self.rfile.read(length)
        try:
            return json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise APIError(400, "malformed_json", "request body is not valid UTF-8 JSON")

    def _bytes(self, status, data, content_type, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for name, value in (headers or {}).items(): self.send_header(name, value)
        self.end_headers(); self.wfile.write(data)

    def _file(self, handle, content_type, headers=None):
        size = os.fstat(handle.fileno()).st_size
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        for name, value in (headers or {}).items(): self.send_header(name, value)
        self.end_headers()
        with handle:
            while True:
                block = handle.read(1024 * 1024)
                if not block: break
                self.wfile.write(block)

    def do_GET(self):
        try: self._dispatch("GET")
        except APIError as error: self._error(error.status, error.code, str(error))
        except Exception: self._error(500, "internal_error", "internal server error")

    def do_POST(self):
        try: self._dispatch("POST")
        except APIError as error: self._error(error.status, error.code, str(error))
        except Exception: self._error(500, "internal_error", "internal server error")

    def do_PUT(self): self._error(405, "method_not_allowed", "method is not allowed")
    def do_DELETE(self): self._error(405, "method_not_allowed", "method is not allowed")


def serve(config, token):
    runtime = WorkerRuntime(config, token)
    runtime.start()
    server = WorkerHTTPServer((config.bind_host, config.port), runtime)
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        server.server_close()
        runtime.stop()
