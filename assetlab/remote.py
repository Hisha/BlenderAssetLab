"""Laptop-side SSH/rsync remote test runner for BlenderAssetLab.

The runner never executes from an existing SpaceAssetLab checkout. It stages an
allowlisted source snapshot, transfers that snapshot to a unique isolated remote
workspace, runs one job there, captures logs, retrieves the output directory and
writes a run manifest containing the snapshot digest and actual Blender version.

SSH is noninteractive (``BatchMode=yes``). Every external command has a timeout,
the remote job is wrapped in ``timeout``, and the remote exit code is returned to
the caller. The runner only creates its own unique run directory; it never
performs broad remote cleanup.
"""

import argparse
import hashlib
import json
import math
import os
import posixpath
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .environment import BLENDER_REQUIRED, BlenderVersionError, require_blender_version
from .paths import REPOSITORY_ROOT, output_root
from .release import REMOTE_VERIFY_SCRIPT, ReleaseError, load_manifest, sha256_file
from .version import __version__

SOURCE_PATHS = ("VERSION", "assetlab", "references", "tests")
EXCLUDED_DIRS = {"__pycache__", ".git", ".pytest_cache", "output", "reports"}
EXCLUDED_SUFFIXES = (".pyc", ".pyo")
JOB_TIMEOUTS = {
    "suite": 3600.0,
    "acceptance": 1800.0,
    "command": 600.0,
    "suite-installed": 3600.0,
    "acceptance-installed": 1800.0,
    "command-installed": 600.0,
}
INSTALLED_JOBS = {"suite-installed", "acceptance-installed", "command-installed"}
DEFAULT_RELEASE_ROOT = "/opt/blenderassetlab"
DEFAULT_CONFIG = REPOSITORY_ROOT / "config" / "workers.json"

_SAFE_HOST = re.compile(r"^[A-Za-z0-9._:-]+$")
_SAFE_USER = re.compile(r"^[A-Za-z0-9._-]+$")
_SAFE_PATH = re.compile(r"^[A-Za-z0-9._/$~+@:=,-]+$")
_SAFE_RUN_ID = re.compile(r"^[A-Za-z0-9T_-]+$")


class ConfigError(ValueError):
    """Invalid runner or worker configuration."""


class RemoteError(RuntimeError):
    """A remote command or transfer failed."""

    def __init__(self, message, exit_code=1, log_path=None):
        super().__init__(message)
        self.exit_code = exit_code
        self.log_path = log_path


@dataclass(frozen=True)
class Worker:
    name: str
    host: str
    user: str
    port: int
    blender: str
    remote_root: str
    connect_timeout: float
    transfer_timeout: float


def _number(value, label, minimum=0.0):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError("{} must be a number".format(label))
    if not math.isfinite(value) or value <= minimum:
        raise ConfigError("{} must be finite and greater than {}".format(label, minimum))
    return float(value)


def _safe_match(value, pattern, label):
    if not isinstance(value, str) or not value or not pattern.match(value):
        raise ConfigError("invalid {}: {!r}".format(label, value))
    return value


def load_config(path):
    """Load and minimally validate a worker configuration JSON file."""
    path = Path(path).expanduser()
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ConfigError("cannot read config {}: {}".format(path, error))
    except json.JSONDecodeError as error:
        raise ConfigError("invalid JSON in config {}: {}".format(path, error))
    if not isinstance(document, dict):
        raise ConfigError("config must be a JSON object")
    workers = document.get("workers")
    if not isinstance(workers, dict) or not workers:
        raise ConfigError("config must contain a non-empty 'workers' object")
    return document


def available_workers(config):
    """Return sorted worker names from a loaded configuration."""
    return sorted(config["workers"])


def resolve_worker(
    config,
    name,
    host=None,
    user=None,
    port=None,
    blender=None,
    remote_root=None,
    connect_timeout=None,
):
    """Resolve one explicit worker with optional command-line overrides."""
    if not isinstance(name, str) or not name:
        raise ConfigError("--worker is required (available: {})".format(", ".join(available_workers(config))))
    if name not in config["workers"]:
        raise ConfigError(
            "unknown worker {!r} (available: {})".format(name, ", ".join(available_workers(config)))
        )
    entry = config["workers"][name]
    if not isinstance(entry, dict):
        raise ConfigError("worker {!r} must be a JSON object".format(name))
    defaults = config.get("defaults") or {}
    if not isinstance(defaults, dict):
        raise ConfigError("config 'defaults' must be a JSON object")

    def pick(key):
        return entry.get(key, defaults.get(key))

    resolved_host = host or pick("host")
    resolved_user = user or pick("user")
    resolved_blender = blender or pick("blender")
    if not resolved_host:
        raise ConfigError("worker {!r} has no host".format(name))
    if not resolved_user:
        raise ConfigError("worker {!r} has no user".format(name))
    if not resolved_blender:
        raise ConfigError("worker {!r} has no Blender executable".format(name))
    _safe_match(resolved_host, _SAFE_HOST, "host")
    _safe_match(resolved_user, _SAFE_USER, "user")
    if not isinstance(resolved_blender, str) or not _SAFE_PATH.match(resolved_blender):
        raise ConfigError("invalid Blender executable: {!r}".format(resolved_blender))

    resolved_port = port if port is not None else pick("port") or 22
    if isinstance(resolved_port, bool) or not isinstance(resolved_port, int) or not 1 <= resolved_port <= 65535:
        raise ConfigError("port must be an integer from 1 to 65535")

    resolved_root = remote_root or pick("remote_root") or "~/.cache/blenderassetlab/runs"
    if not isinstance(resolved_root, str) or not _SAFE_PATH.match(resolved_root):
        raise ConfigError("invalid remote_root: {!r}".format(resolved_root))

    resolved_connect = connect_timeout if connect_timeout is not None else pick("connect_timeout") or 15
    resolved_transfer = pick("transfer_timeout") or 600
    return Worker(
        name=name,
        host=resolved_host,
        user=resolved_user,
        port=resolved_port,
        blender=resolved_blender,
        remote_root=resolved_root,
        connect_timeout=_number(resolved_connect, "connect_timeout"),
        transfer_timeout=_number(resolved_transfer, "transfer_timeout"),
    )


def new_run_id(now=None):
    """Return a unique, path-safe run identifier."""
    moment = now or datetime.now(timezone.utc)
    run_id = "{}-{}".format(moment.strftime("%Y%m%dT%H%M%SZ"), secrets.token_hex(4))
    return _safe_match(run_id, _SAFE_RUN_ID, "run id")


def sha256_tree(root):
    """Return a deterministic digest of relative file paths and content.

    Paths are sorted as POSIX strings and every regular file contributes
    ``path NUL bytes NUL``. Symlinks and special files are rejected so a staged
    tree cannot silently include content from outside the repository.
    """
    root = Path(root)
    digest = hashlib.sha256()
    files = []
    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ConfigError("symlink is not allowed in a staged tree: {}".format(relative))
        if path.is_dir():
            continue
        if not path.is_file():
            raise ConfigError("special file is not allowed in a staged tree: {}".format(relative))
        files.append((relative, path))
    files.sort()
    for relative, path in files:
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest(), [relative for relative, _ in files]


def _copy_source_tree(source, target):
    """Copy regular files and directories while rejecting links and specials."""
    source = Path(source)
    target = Path(target)
    if source.is_symlink():
        raise ConfigError("source path must not be a symlink: {}".format(source))
    if source.is_dir():
        target.mkdir(parents=True, exist_ok=True)
        for name in sorted(os.listdir(str(source))):
            if name in EXCLUDED_DIRS or name.endswith(EXCLUDED_SUFFIXES):
                continue
            _copy_source_tree(source / name, target / name)
    elif source.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(source), str(target))
    else:
        raise ConfigError("source path is not a regular file or directory: {}".format(source))


def stage_source(repository_root, destination, source_paths=SOURCE_PATHS):
    """Copy allowlisted source into a clean staging directory and hash it."""
    repository_root = Path(repository_root)
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    copied = []
    for relative in source_paths:
        rel = Path(relative)
        if rel.is_absolute() or ".." in rel.parts:
            raise ConfigError("source path must stay inside the repository: {}".format(relative))
        source = repository_root / rel
        if source.is_symlink():
            raise ConfigError("source path must not be a symlink: {}".format(relative))
        if not source.exists():
            raise ConfigError("source path is missing: {}".format(source))
        target = destination / rel
        _copy_source_tree(source, target)
        copied.append(relative)
    digest, files = sha256_tree(destination)
    if not files:
        raise ConfigError("staged source snapshot is empty")
    return {
        "source_paths": list(copied),
        "file_count": len(files),
        "digest_sha256": digest,
        "files": files,
    }


def remote_path(value, remote_home):
    """Expand a remote home-relative path and require an absolute result."""
    if not isinstance(value, str) or not _SAFE_PATH.match(value):
        raise ConfigError("invalid remote path: {!r}".format(value))
    if ".." in value.split("/"):
        raise ConfigError("remote path must not contain '..': {!r}".format(value))
    if value == "~":
        value = remote_home
    elif value.startswith("~/"):
        value = posixpath.join(remote_home, value[2:])
    elif value == "$HOME":
        value = remote_home
    elif value.startswith("$HOME/"):
        value = posixpath.join(remote_home, value[6:])
    if not value.startswith("/"):
        raise ConfigError("remote path must be absolute or start with ~/$HOME: {!r}".format(value))
    return posixpath.normpath(value)


def _remote_target(worker, path):
    return "{}@{}:{}".format(worker.user, worker.host, path)


def _ssh_options(worker):
    return [
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout={}".format(int(worker.connect_timeout)),
        "-p",
        str(worker.port),
    ]


def _ssh_base(worker):
    return ["ssh"] + _ssh_options(worker) + ["{}@{}".format(worker.user, worker.host)]


def _rsync_ssh(worker):
    return " ".join(shlex.quote(argument) for argument in ["ssh"] + _ssh_options(worker))


def _parse_last_json(output):
    for line in reversed((output or "").splitlines()):
        line = line.strip()
        if not line.startswith(("{", "[")):
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    raise RemoteError("remote command produced no JSON result")


REMOTE_DIGEST_SCRIPT = r"""
import hashlib, json, os, sys
root = sys.argv[1]
files = []
for current, dirnames, filenames in os.walk(root, followlinks=False):
    dirnames.sort()
    for name in list(dirnames):
        if os.path.islink(os.path.join(current, name)):
            print(json.dumps({"ok": False, "error": "symlink directory: " + os.path.relpath(os.path.join(current, name), root)}))
            sys.exit(1)
    for name in filenames:
        path = os.path.join(current, name)
        if os.path.islink(path):
            print(json.dumps({"ok": False, "error": "symlink file: " + os.path.relpath(path, root)}))
            sys.exit(1)
        if not os.path.isfile(path):
            print(json.dumps({"ok": False, "error": "special file: " + os.path.relpath(path, root)}))
            sys.exit(1)
        files.append(os.path.relpath(path, root).replace(os.sep, "/"))
files.sort()
digest = hashlib.sha256()
for relative in files:
    digest.update(relative.encode("utf-8"))
    digest.update(b"\0")
    with open(os.path.join(root, relative), "rb") as handle:
        digest.update(handle.read())
    digest.update(b"\0")
print(json.dumps({"ok": True, "digest_sha256": digest.hexdigest(), "file_count": len(files), "files": files}))
"""


def remote_tree_digest(worker, path, log_path, timeout=None):
    """Compute the staged-tree digest on the remote host and parse the result."""
    command = _ssh_base(worker) + [
        "python3 -c {} {}".format(shlex.quote(REMOTE_DIGEST_SCRIPT), shlex.quote(path))
    ]
    result = _run_capture(command, log_path, timeout or worker.connect_timeout + 120)
    _require_ok(result, "remote staged-tree digest")
    try:
        document = _parse_last_json(result["output"])
    except RemoteError as error:
        raise RemoteError(str(error), log_path=result["log"])
    if not document.get("ok"):
        raise RemoteError(
            "remote staged-tree digest rejected the tree: {}".format(document.get("error")),
            log_path=result["log"],
        )
    return document


_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _validate_verify_document(document, log_path):
    """Validate the required fields returned by the remote verifier."""
    if not isinstance(document, dict):
        raise RemoteError("remote verifier returned a non-object result", log_path=log_path)
    errors = []
    for field in ("version", "commit", "content_digest_sha256", "archive_sha256", "manifest_sha256"):
        value = document.get(field)
        if not isinstance(value, str) or not value:
            errors.append("missing or malformed field: {}".format(field))
    if not isinstance(document.get("file_count"), int) or document.get("file_count") < 0:
        errors.append("missing or malformed field: file_count")
    for field in ("content_digest_sha256", "archive_sha256", "manifest_sha256"):
        value = document.get(field)
        if isinstance(value, str) and value and not _HEX64.match(value):
            errors.append("malformed field: {}".format(field))
    commit = document.get("commit")
    if isinstance(commit, str) and commit and not re.match(r"^[0-9a-f]{40}$", commit):
        errors.append("malformed field: commit")
    if errors:
        raise RemoteError(
            "remote verifier returned invalid fields: {}".format("; ".join(errors)),
            log_path=log_path,
        )
    return document


def remote_verify_installed(
    worker,
    release_path,
    prefix,
    log_path,
    require_root_owner=False,
    timeout=None,
):
    """Verify an installed release tree remotely using the trusted verifier."""
    arguments = [release_path]
    if require_root_owner:
        arguments.append("--require-root-owner")
    if prefix:
        arguments.extend(["--prefix", prefix])
    command = _ssh_base(worker) + [
        "python3 -c {} {}".format(
            shlex.quote(REMOTE_VERIFY_SCRIPT),
            " ".join(shlex.quote(argument) for argument in arguments),
        )
    ]
    result = _run_capture(command, log_path, timeout or worker.connect_timeout + 300)
    try:
        document = _parse_last_json(result["output"])
    except RemoteError as error:
        raise RemoteError(
            "{}{}".format(error, " (exit {})".format(result["exit_code"]) if result["exit_code"] else ""),
            log_path=result["log"],
        )
    if result["timed_out"]:
        raise RemoteError("remote release verification timed out", exit_code=124, log_path=result["log"])
    if result["exit_code"] != 0 or not document.get("ok"):
        errors = document.get("errors") or [document.get("error") or "unknown verification failure"]
        raise RemoteError(
            "remote release verification failed: {}".format("; ".join(errors[:8])),
            exit_code=result["exit_code"] or 1,
            log_path=result["log"],
        )
    return _validate_verify_document(document, result["log"])


def _run_to_log(command, log_path, timeout):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    timed_out = False
    with log_path.open("w", encoding="utf-8", errors="replace") as log:
        process = subprocess.Popen(
            command,
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, AttributeError):
                process.kill()
            process.wait()
    return {
        "exit_code": process.returncode,
        "timed_out": timed_out,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "log": str(log_path),
    }


def _run_capture(command, log_path, timeout):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    timed_out = False
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, AttributeError):
            process.kill()
        output, _ = process.communicate()
    log_path.write_text(output or "", encoding="utf-8")
    return {
        "exit_code": process.returncode,
        "timed_out": timed_out,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "log": str(log_path),
        "output": output or "",
    }


def _require_ok(result, label):
    if result["timed_out"]:
        raise RemoteError(
            "{} timed out".format(label),
            exit_code=124,
            log_path=result["log"],
        )
    if result["exit_code"] != 0:
        raise RemoteError(
            "{} failed with exit status {}".format(label, result["exit_code"]),
            exit_code=result["exit_code"],
            log_path=result["log"],
        )


def remote_home(worker, log_path, timeout=None):
    result = _run_capture(
        _ssh_base(worker) + ['printf %s "$HOME"'],
        log_path,
        timeout or worker.connect_timeout + 15,
    )
    _require_ok(result, "remote home probe")
    lines = [line.strip() for line in result["output"].splitlines() if line.strip()]
    home = lines[-1] if lines else ""
    if not home.startswith("/") or "\n" in home:
        raise RemoteError("remote home probe returned {!r}".format(home), log_path=result["log"])
    return home


def remote_blender_version(worker, blender_path, log_path):
    result = _run_capture(
        _ssh_base(worker) + ["{} --version".format(shlex.quote(blender_path))],
        log_path,
        60,
    )
    _require_ok(result, "remote Blender version probe")
    lines = [line.strip() for line in result["output"].splitlines() if line.strip()]
    version_lines = [line for line in lines if line.startswith("Blender ")]
    if not version_lines:
        raise RemoteError("remote Blender version probe returned no version line", log_path=result["log"])
    return version_lines[0], version_lines[:3]


def build_job_command(job, command=None, skip_integration=False):
    """Return the shell command executed from the staged source directory."""
    if job == "suite":
        parts = ["python3", "-B", "tests/run_reference_suite.py"]
        if skip_integration:
            parts.append("--skip-integration")
        return " ".join(parts)
    if job == "acceptance":
        return (
            '"$BLENDER" --background --factory-startup --python-exit-code 1 '
            "--python tests/blender_acceptance.py"
        )
    if job == "command":
        if not command or not command.strip():
            raise ConfigError("--command is required with --job command")
        return command
    raise ConfigError("unknown job: {!r}".format(job))


def build_installed_job_command(job, command=None):
    """Return the command executed from an installed, protected release."""
    if job == "suite-installed":
        return "python3 -B tests/run_reference_suite.py"
    if job == "acceptance-installed":
        return (
            '"$BLENDER" --background --factory-startup --python-exit-code 1 '
            "--python tests/blender_acceptance.py"
        )
    if job == "command-installed":
        if not command or not command.strip():
            raise ConfigError("--command is required with --job command-installed")
        return command
    raise ConfigError("unknown installed job: {!r}".format(job))


def compose_remote_run(
    remote_source,
    remote_output,
    remote_blender,
    job_command,
    timeout,
    release=None,
    installed=False,
):
    exports = [
        "export BAL_OUTPUT_DIR={}".format(shlex.quote(remote_output)),
        "export BLENDER={}".format(shlex.quote(remote_blender)),
        "export BAL_REQUIRE_BLENDER_VERSION={}".format(shlex.quote(BLENDER_REQUIRED)),
        "export PYTHONDONTWRITEBYTECODE=1",
        "export PYTHONPYCACHEPREFIX={}".format(
            shlex.quote(posixpath.join(remote_output, "pycache"))
        ),
        "export PYTHONUNBUFFERED=1",
    ]
    if release:
        exports.extend(
            [
                "export BAL_RELEASE_VERSION={}".format(shlex.quote(release["version"])),
                "export BAL_RELEASE_COMMIT={}".format(shlex.quote(release["commit"])),
                "export BAL_RELEASE_MANIFEST_SHA256={}".format(
                    shlex.quote(release["manifest_sha256"])
                ),
                "export BAL_RELEASE_CONTENT_DIGEST={}".format(
                    shlex.quote(release["content_digest_sha256"])
                ),
                "export BAL_RELEASE_PATH={}".format(shlex.quote(release["path"])),
            ]
        )
    if installed:
        exports.append("export BAL_INSTALLED_RELEASE=1")
    return "cd {source} && {exports} && timeout --kill-after=10s {seconds}s {job}".format(
        source=shlex.quote(remote_source),
        exports=" && ".join(exports),
        seconds=int(round(timeout)),
        job=job_command,
    )


def write_manifest(path, manifest):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return path


def execute_job(args):
    """Run one configured remote job and return its exit status."""
    config = load_config(args.config)
    worker = resolve_worker(
        config,
        args.worker,
        host=args.host,
        user=args.user,
        port=args.port,
        blender=args.blender,
        remote_root=args.remote_root,
        connect_timeout=args.connect_timeout,
    )
    installed = args.job in INSTALLED_JOBS
    if installed:
        if not args.release_version:
            raise ConfigError("--release-version is required for installed jobs")
        if not args.release_manifest:
            raise ConfigError("--release-manifest is required for installed jobs")
        if args.release_version in ("current", ""):
            raise ConfigError("installed jobs require an exact version, not 'current'")
    job_command = None
    run_timeout = _number(
        args.timeout if args.timeout is not None else JOB_TIMEOUTS[args.job],
        "timeout",
    )

    run_id = new_run_id()
    local_job = output_root(args.output_dir) / run_id
    local_output = local_job / "output"
    local_output.mkdir(parents=True, exist_ok=True)
    manifest_path = local_job / "run_manifest.json"
    started = datetime.now(timezone.utc)
    started_perf = time.perf_counter()
    manifest = {
        "schema": "blenderassetlab.remote-run.v1",
        "toolkit_version": __version__,
        "run_id": run_id,
        "worker": worker.name,
        "host": worker.host,
        "user": worker.user,
        "port": worker.port,
        "job": args.job,
        "job_command": job_command,
        "run_timeout_seconds": run_timeout,
        "started_utc": started.isoformat(),
        "local_job_dir": str(local_job),
        "source_snapshot": None,
        "release": None,
        "blender_requested": worker.blender,
        "blender_required": BLENDER_REQUIRED,
        "blender_version": None,
        "remote_workspace": None,
        "remote_output": None,
        "exit_code": None,
        "timed_out": False,
        "status": "RUNNING",
        "logs": {},
        "reports": {},
    }
    write_manifest(manifest_path, manifest)

    try:
        release_local = None
        if installed:
            release_manifest_path = Path(args.release_manifest).expanduser()
            release_document = load_manifest(release_manifest_path)
            if release_document["toolkit_version"] != args.release_version:
                raise ConfigError(
                    "release manifest version {} does not match requested {}".format(
                        release_document["toolkit_version"], args.release_version
                    )
                )
            release_local = {
                "version": release_document["toolkit_version"],
                "commit": release_document["commit"],
                "manifest_path": str(release_manifest_path),
                "manifest_sha256": sha256_file(release_manifest_path),
                "archive_sha256": release_document["archive"]["sha256"],
                "content_digest_sha256": release_document["content_digest_sha256"],
                "file_count": release_document["file_count"],
            }
            job_command = build_installed_job_command(args.job, args.command)
        else:
            job_command = build_job_command(args.job, args.command, args.skip_integration)
        manifest["job_command"] = job_command
        manifest["release"] = release_local
        write_manifest(manifest_path, manifest)

        home_log = local_job / "logs" / "remote_home.log"
        manifest["logs"]["remote_home"] = str(home_log)
        home = remote_home(worker, home_log)
        resolved_blender = worker.blender
        if resolved_blender.startswith(("~/", "$HOME")):
            resolved_blender = remote_path(resolved_blender, home)
        elif resolved_blender.startswith("/"):
            resolved_blender = remote_path(resolved_blender, home)
        elif "/" in resolved_blender:
            raise ConfigError("Blender executable must be absolute or a command name")
        resolved_root = remote_path(worker.remote_root, home)
        remote_workspace = posixpath.join(resolved_root, run_id)
        remote_source = None if installed else posixpath.join(remote_workspace, "source")
        remote_output = posixpath.join(remote_workspace, "output")
        manifest.update(
            {
                "blender_requested": worker.blender,
                "blender_resolved": resolved_blender,
                "remote_home": home,
                "remote_workspace": remote_workspace,
                "remote_source": remote_source,
                "remote_output": remote_output,
            }
        )
        write_manifest(manifest_path, manifest)

        release_path = None
        release_root = None
        require_root_owner = bool(args.require_root_owner)
        if installed:
            release_root = remote_path(args.release_root or DEFAULT_RELEASE_ROOT, home)
            release_path = posixpath.join(release_root, "versions", args.release_version)
            if not require_root_owner:
                require_root_owner = release_root == DEFAULT_RELEASE_ROOT
            manifest["release"].update(
                {
                    "root": release_root,
                    "path": release_path,
                    "require_root_owner": require_root_owner,
                }
            )
            write_manifest(manifest_path, manifest)

        mkdir_log = local_job / "logs" / "remote_mkdir.log"
        manifest["logs"]["remote_mkdir"] = str(mkdir_log)
        mkdir_targets = (
            shlex.quote(remote_output)
            if installed
            else "{} {}".format(shlex.quote(remote_source), shlex.quote(remote_output))
        )
        mkdir = _run_capture(
            _ssh_base(worker) + ["mkdir -p {}".format(mkdir_targets)],
            mkdir_log,
            worker.connect_timeout + 30,
        )
        _require_ok(mkdir, "remote workspace creation")

        if installed:
            before_log = local_job / "logs" / "release_verify_before.log"
            manifest["logs"]["release_verify_before"] = str(before_log)
            before = remote_verify_installed(
                worker,
                release_path,
                release_root,
                before_log,
                require_root_owner=require_root_owner,
            )
            mismatches = []
            if before["version"] != release_local["version"]:
                mismatches.append("version")
            if before["commit"] != release_local["commit"]:
                mismatches.append("commit")
            if before["manifest_sha256"] != release_local["manifest_sha256"]:
                mismatches.append("manifest digest")
            if before["content_digest_sha256"] != release_local["content_digest_sha256"]:
                mismatches.append("content digest")
            if before["file_count"] != release_local["file_count"]:
                mismatches.append("file count")
            if before["archive_sha256"] != release_local["archive_sha256"]:
                mismatches.append("archive digest")
            if mismatches:
                raise RemoteError(
                    "remote release does not match the trusted manifest: {}".format(
                        ", ".join(mismatches)
                    ),
                    log_path=before_log,
                )
            manifest["release"]["integrity_before"] = before
            write_manifest(manifest_path, manifest)
        else:
            with tempfile.TemporaryDirectory(prefix="blenderassetlab-stage-") as stage:
                snapshot = stage_source(REPOSITORY_ROOT, Path(stage) / "source")
                manifest["source_snapshot"] = {
                    "source_paths": snapshot["source_paths"],
                    "file_count": snapshot["file_count"],
                    "digest_sha256": snapshot["digest_sha256"],
                }
                write_manifest(manifest_path, manifest)

                stage_log = local_job / "logs" / "rsync_stage.log"
                manifest["logs"]["rsync_stage"] = str(stage_log)
                stage = _run_to_log(
                    [
                        "rsync",
                        "-a",
                        "--checksum",
                        "-e",
                        _rsync_ssh(worker),
                        str(Path(stage) / "source") + "/",
                        _remote_target(worker, remote_source) + "/",
                    ],
                    stage_log,
                    worker.transfer_timeout,
                )
                _require_ok(stage, "source snapshot transfer")
                digest_log = local_job / "logs" / "stage_digest.log"
                manifest["logs"]["stage_digest"] = str(digest_log)
                remote_digest = remote_tree_digest(worker, remote_source, digest_log)
                if (
                    remote_digest["digest_sha256"] != snapshot["digest_sha256"]
                    or remote_digest["file_count"] != snapshot["file_count"]
                ):
                    raise RemoteError(
                        "transferred source digest does not match the local snapshot "
                        "({} files vs {})".format(
                            remote_digest.get("file_count"), snapshot["file_count"]
                        ),
                        log_path=digest_log,
                    )
                manifest["transfer"] = {
                    "stage": stage,
                    "stage_remote_digest": {
                        "digest_sha256": remote_digest["digest_sha256"],
                        "file_count": remote_digest["file_count"],
                    },
                }
                write_manifest(manifest_path, manifest)

        version_log = local_job / "logs" / "blender_version.log"
        manifest["logs"]["blender_version"] = str(version_log)
        version, version_lines = remote_blender_version(worker, resolved_blender, version_log)
        manifest["blender_version"] = version
        manifest["blender_version_lines"] = version_lines
        write_manifest(manifest_path, manifest)
        try:
            require_blender_version(version, BLENDER_REQUIRED)
        except BlenderVersionError as error:
            raise RemoteError(str(error), log_path=version_log)

        run_log = local_job / "logs" / "run.log"
        manifest["logs"]["run"] = str(run_log)
        run_source = release_path if installed else remote_source
        run = _run_to_log(
            _ssh_base(worker)
            + [
                compose_remote_run(
                    run_source,
                    remote_output,
                    resolved_blender,
                    job_command,
                    run_timeout,
                    release=release_local if installed else None,
                    installed=installed,
                )
            ],
            run_log,
            run_timeout + worker.connect_timeout + 30,
        )
        manifest["exit_code"] = run["exit_code"]
        manifest["timed_out"] = run["timed_out"]
        manifest["run"] = run
        write_manifest(manifest_path, manifest)

        if installed:
            after_log = local_job / "logs" / "release_verify_after.log"
            manifest["logs"]["release_verify_after"] = str(after_log)
            integrity_error = None
            try:
                after = remote_verify_installed(
                    worker,
                    release_path,
                    release_root,
                    after_log,
                    require_root_owner=require_root_owner,
                )
            except RemoteError as error:
                integrity_error = str(error)
                manifest["release"]["integrity_after_error"] = integrity_error
                manifest["release"]["integrity_after"] = None
            else:
                manifest["release"]["integrity_after"] = after
                if after["content_digest_sha256"] != before["content_digest_sha256"]:
                    integrity_error = "release content changed during the job"
                elif after["content_digest_sha256"] != release_local["content_digest_sha256"]:
                    integrity_error = "release content does not match the trusted manifest"
                elif after["manifest_sha256"] != release_local["manifest_sha256"]:
                    integrity_error = "release manifest does not match the trusted manifest"
                if integrity_error:
                    manifest["release"]["integrity_error"] = integrity_error
            write_manifest(manifest_path, manifest)
        else:
            integrity_error = None

        retrieve_log = local_job / "logs" / "rsync_retrieve.log"
        manifest["logs"]["rsync_retrieve"] = str(retrieve_log)
        manifest["reports"] = {
            "remote_output": remote_output,
            "local_output": str(local_output),
        }
        retrieve = _run_to_log(
            [
                "rsync",
                "-a",
                "-e",
                _rsync_ssh(worker),
                _remote_target(worker, remote_output) + "/",
                str(local_output) + "/",
            ],
            retrieve_log,
            worker.transfer_timeout,
        )
        _require_ok(retrieve, "output retrieval")
        if manifest.get("transfer"):
            manifest["transfer"]["retrieve"] = retrieve
        else:
            manifest["transfer"] = {"retrieve": retrieve}
        if run["timed_out"]:
            manifest["status"] = "FAIL"
        elif run["exit_code"] != 0:
            manifest["status"] = "FAIL"
        elif installed and integrity_error:
            manifest["status"] = "FAIL"
        else:
            manifest["status"] = "PASS"
    except (ConfigError, ReleaseError, RemoteError, OSError) as error:
        manifest["status"] = "ERROR"
        manifest["error"] = "{}: {}".format(type(error).__name__, error)
        if isinstance(error, RemoteError) and error.log_path:
            manifest["error_log"] = error.log_path
        write_manifest(manifest_path, manifest)
        print("REMOTE JOB ERROR: {}".format(error), file=sys.stderr)
        code = error.exit_code if isinstance(error, RemoteError) else 2
        return int(code or 1)
    finally:
        finished = datetime.now(timezone.utc)
        manifest["finished_utc"] = finished.isoformat()
        manifest["duration_seconds"] = round(time.perf_counter() - started_perf, 3)
        manifest["manifest_path"] = str(manifest_path)
        write_manifest(manifest_path, manifest)

    print("Remote job: {}".format(manifest["status"]))
    print("  worker:          {}".format(manifest["worker"]))
    print("  run_id:          {}".format(manifest["run_id"]))
    if manifest["source_snapshot"]:
        print("  snapshot digest: {}".format(manifest["source_snapshot"]["digest_sha256"]))
    if manifest["release"]:
        print("  release:         {} @ {}".format(
            manifest["release"]["version"], manifest["release"]["commit"][:12]
        ))
        print("  release digest:  {}".format(manifest["release"]["content_digest_sha256"]))
    print("  Blender:         {}".format(manifest["blender_version"]))
    print("  remote workspace:{}".format(manifest["remote_workspace"]))
    print("  exit code:       {}".format(manifest["exit_code"]))
    print("  manifest:        {}".format(manifest_path))
    print("  output:          {}".format(local_output))
    if manifest["timed_out"]:
        return 124
    if manifest["exit_code"] is None:
        return 1
    return int(manifest["exit_code"])


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=os.environ.get("BAL_REMOTE_CONFIG") or str(DEFAULT_CONFIG))
    parser.add_argument("--worker", help="explicit worker name from the config")
    parser.add_argument("--job", choices=sorted(JOB_TIMEOUTS), default="suite")
    parser.add_argument("--command", help="command for --job command (run in staged source)")
    parser.add_argument("--skip-integration", action="store_true")
    parser.add_argument("--release-version", help="exact installed release version (installed jobs)")
    parser.add_argument(
        "--release-root",
        help="installed release root (default: /opt/blenderassetlab)",
    )
    parser.add_argument("--release-manifest", help="trusted local manifest for installed jobs")
    parser.add_argument(
        "--require-root-owner",
        action="store_true",
        help="require the installed release to be root-owned (default for /opt/blenderassetlab)",
    )
    parser.add_argument("--output-dir", help="local output root (default: BAL_OUTPUT_DIR or <repo>/output)")
    parser.add_argument("--host")
    parser.add_argument("--user")
    parser.add_argument("--port", type=int)
    parser.add_argument("--blender", help="remote Blender executable override")
    parser.add_argument("--remote-root", help="remote run-root override")
    parser.add_argument("--connect-timeout", type=float)
    parser.add_argument("--timeout", type=float, help="job timeout seconds")
    parser.add_argument("--list-workers", action="store_true")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        if args.list_workers:
            for name in available_workers(config):
                entry = config["workers"][name]
                print("{:<12s} {:<24s} {}".format(name, entry.get("host", "?"), entry.get("blender", "?")))
            return 0
        if not args.worker:
            parser.error("--worker is required (available: {})".format(", ".join(available_workers(config))))
        return execute_job(args)
    except ConfigError as error:
        print("CONFIG ERROR: {}".format(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
