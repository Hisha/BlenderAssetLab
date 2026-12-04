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
import json
import math
import os
import posixpath
import re
import secrets
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .paths import REPOSITORY_ROOT, output_root
from .version import __version__

SOURCE_PATHS = ("VERSION", "assetlab", "references", "tests")
EXCLUDED_DIRS = {"__pycache__", ".git", ".pytest_cache", "output", "reports"}
EXCLUDED_SUFFIXES = (".pyc", ".pyo")
JOB_TIMEOUTS = {"suite": 3600.0, "acceptance": 1800.0, "command": 600.0}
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


def _copy_ignore(directory, names):
    ignored = set()
    for name in names:
        if name in EXCLUDED_DIRS or name.endswith(EXCLUDED_SUFFIXES):
            ignored.add(name)
    return ignored


def sha256_tree(root):
    """Return a deterministic digest of relative file paths and content."""
    import hashlib

    root = Path(root)
    digest = hashlib.sha256()
    files = sorted(path for path in root.rglob("*") if path.is_file())
    for path in files:
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest(), [path.relative_to(root).as_posix() for path in files]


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
        if not source.exists():
            raise ConfigError("source path is missing: {}".format(source))
        target = destination / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            import shutil

            shutil.copytree(source, target, ignore=_copy_ignore, dirs_exist_ok=True)
        else:
            import shutil

            shutil.copy2(source, target)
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


def _ssh_base(worker):
    return [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout={}".format(int(worker.connect_timeout)),
        "-p",
        str(worker.port),
        "{}@{}".format(worker.user, worker.host),
    ]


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
        parts = ["python3", "tests/run_reference_suite.py"]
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


def compose_remote_run(remote_source, remote_output, remote_blender, job_command, timeout):
    return (
        "cd {source} && export BAL_OUTPUT_DIR={output} && export BLENDER={blender} && "
        "timeout --kill-after=10s {seconds}s {job}"
    ).format(
        source=shlex.quote(remote_source),
        output=shlex.quote(remote_output),
        blender=shlex.quote(remote_blender),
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
    job_command = build_job_command(args.job, args.command, args.skip_integration)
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
        "blender_requested": worker.blender,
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
        with tempfile.TemporaryDirectory(prefix="blenderassetlab-stage-") as stage:
            snapshot = stage_source(REPOSITORY_ROOT, Path(stage) / "source")
            manifest["source_snapshot"] = {
                "source_paths": snapshot["source_paths"],
                "file_count": snapshot["file_count"],
                "digest_sha256": snapshot["digest_sha256"],
            }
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
            remote_source = posixpath.join(remote_workspace, "source")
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

            mkdir_log = local_job / "logs" / "remote_mkdir.log"
            manifest["logs"]["remote_mkdir"] = str(mkdir_log)
            mkdir = _run_capture(
                _ssh_base(worker)
                + ["mkdir -p {} {}".format(shlex.quote(remote_source), shlex.quote(remote_output))],
                mkdir_log,
                worker.connect_timeout + 30,
            )
            _require_ok(mkdir, "remote workspace creation")

            stage_log = local_job / "logs" / "rsync_stage.log"
            manifest["logs"]["rsync_stage"] = str(stage_log)
            stage = _run_to_log(
                [
                    "rsync",
                    "-a",
                    "--checksum",
                    str(Path(stage) / "source") + "/",
                    _remote_target(worker, remote_source) + "/",
                ],
                stage_log,
                worker.transfer_timeout,
            )
            _require_ok(stage, "source snapshot transfer")
            manifest["transfer"] = {"stage": stage}
            write_manifest(manifest_path, manifest)

            version_log = local_job / "logs" / "blender_version.log"
            manifest["logs"]["blender_version"] = str(version_log)
            version, version_lines = remote_blender_version(worker, resolved_blender, version_log)
            manifest["blender_version"] = version
            manifest["blender_version_lines"] = version_lines
            write_manifest(manifest_path, manifest)

            run_log = local_job / "logs" / "run.log"
            manifest["logs"]["run"] = str(run_log)
            run = _run_to_log(
                _ssh_base(worker)
                + [compose_remote_run(remote_source, remote_output, resolved_blender, job_command, run_timeout)],
                run_log,
                run_timeout + worker.connect_timeout + 30,
            )
            manifest["exit_code"] = run["exit_code"]
            manifest["timed_out"] = run["timed_out"]
            manifest["run"] = run
            write_manifest(manifest_path, manifest)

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
                    _remote_target(worker, remote_output) + "/",
                    str(local_output) + "/",
                ],
                retrieve_log,
                worker.transfer_timeout,
            )
            _require_ok(retrieve, "output retrieval")
            manifest["transfer"] = {"stage": stage, "retrieve": retrieve}
            if run["timed_out"]:
                manifest["status"] = "FAIL"
            elif run["exit_code"] == 0:
                manifest["status"] = "PASS"
            else:
                manifest["status"] = "FAIL"
    except (ConfigError, RemoteError, OSError) as error:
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
    print("  snapshot digest: {}".format(manifest["source_snapshot"]["digest_sha256"]))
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
