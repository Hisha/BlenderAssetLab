"""Bounded job execution with a fail-closed Bubblewrap script sandbox."""

import os
import resource
import signal
import struct
import subprocess
import tarfile
import tempfile
import threading
import time
from pathlib import Path

from .deployment import resolve_version
from .environment import require_blender_version
from .release import MANIFEST_NAME, load_manifest, sha256_file, verify_installed
from .worker_artifacts import ArtifactError, inventory, safe_name


_STORAGE_WRITE_LOCK = threading.Lock()
_CGROUP_LOCK = threading.Lock()
_CGROUP_ROOT = None
_CGROUP_DIAGNOSTIC = {"available": False, "error": "cgroup v2 has not been initialized"}


def _diagnostic_text(value, limit=2000):
    """Return bounded printable subprocess/error text suitable for the API."""
    text = "" if value is None else str(value)
    text = "".join(character if character in "\n\t" or 32 <= ord(character) < 127
                   else "?" for character in text)
    return text[-limit:]


def _seccomp_filter_bytes():
    """Return x86_64 classic-BPF that blocks namespace/escalation syscalls."""
    # Linux seccomp_data: nr@0, arch@4, args[0] low word@16.
    load = 0x20; jump_eq = 0x15; jump_set = 0x45; ret = 0x06
    allow = 0x7FFF0000; errno_eperm = 0x00050001; errno_enosys = 0x00050026
    kill = 0x80000000; audit_arch_x86_64 = 0xC000003E
    instructions = [
        (load, 0, 0, 4),
        (jump_eq, 1, 0, audit_arch_x86_64),
        (ret, 0, 0, kill),
        (load, 0, 0, 0),
    ]
    # Deny outright. clone3 returns ENOSYS so libc can fall back to clone for threads.
    deny = {
        101: errno_eperm,  # ptrace
        155: errno_eperm,  # pivot_root
        165: errno_eperm,  # mount
        166: errno_eperm,  # umount2
        175: errno_eperm, 176: errno_eperm, 313: errno_eperm,  # kernel modules
        246: errno_eperm,  # kexec_load
        248: errno_eperm, 249: errno_eperm, 250: errno_eperm,  # keyrings
        272: errno_eperm,  # unshare
        298: errno_eperm,  # perf_event_open
        304: errno_eperm,  # open_by_handle_at
        308: errno_eperm,  # setns
        321: errno_eperm,  # bpf
        323: errno_eperm,  # userfaultfd
        435: errno_enosys, # clone3
    }
    for syscall, result in sorted(deny.items()):
        instructions.extend(((jump_eq, 0, 1, syscall), (ret, 0, 0, result)))
    # clone is allowed for ordinary processes/threads, but not namespace flags.
    namespace_flags = 0x7E020000  # NEWNS,NEWCGROUP,NEWUTS,NEWIPC,NEWUSER,NEWPID,NEWNET
    instructions.extend((
        (jump_eq, 0, 3, 56),
        (load, 0, 0, 16),
        (jump_set, 0, 1, namespace_flags),
        (ret, 0, 0, errno_eperm),
        (ret, 0, 0, allow),
    ))
    return b"".join(struct.pack("=HBBI", *instruction) for instruction in instructions)


def _seccomp_fd():
    descriptor = os.memfd_create("bal-seccomp", getattr(os, "MFD_CLOEXEC", 0))
    os.write(descriptor, _seccomp_filter_bytes())
    os.lseek(descriptor, 0, os.SEEK_SET)
    return descriptor


class ExecutionError(RuntimeError):
    def __init__(self, code, message, **result):
        super().__init__(message)
        self.code = code
        self.result = result


def _bubblewrap_probe_command(executable, mountpoint):
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    command = [
        "/usr/bin/unshare", "--user", "--map-root-user", "--mount", "--",
        "/usr/bin/python3", str(scripts / "bal_sandbox_bootstrap.py"),
        "--mountpoint", str(mountpoint), "--size-bytes", "1048576", "--",
        str(executable), "--unshare-user", "--unshare-pid", "--unshare-net",
        "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
        "--proc", "/proc", "--dev", "/dev",
    ]
    for path in ("/usr", "/bin", "/lib", "/lib64"):
        if Path(path).exists():
            command.extend(("--ro-bind", path, path))
    command.extend([
        "--bind", str(mountpoint), "/job", "--dir", "/job/tmp",
        "--symlink", "job/tmp", "/tmp", "--chdir", "/job/tmp",
        "/usr/bin/python3", "-c",
        "import os; s=os.statvfs('/job'); raise SystemExit(0 if s.f_blocks*s.f_frsize <= 1052672 else 9)",
    ])
    return command


def bubblewrap_readiness(executable):
    """Probe the complete Ubuntu-22.04-compatible namespace/storage boundary."""
    executable = Path(executable)
    if not executable.is_file() or not os.access(str(executable), os.X_OK):
        return {"available": False, "exit_status": None,
                "stderr": "Bubblewrap executable is missing or not executable"}
    for required in (Path("/usr/bin/unshare"),
                     Path(__file__).resolve().parents[1] / "scripts" / "bal_sandbox_bootstrap.py"):
        if not required.is_file():
            return {"available": False, "exit_status": None,
                    "stderr": "required sandbox helper is unavailable: {}".format(required.name)}
    descriptor = None
    try:
        with tempfile.TemporaryDirectory(prefix="bal-isolation-probe-") as directory:
            mountpoint = Path(directory) / "job"
            mountpoint.mkdir(mode=0o700)
            descriptor = _seccomp_fd()
            command = _bubblewrap_probe_command(executable, mountpoint)
            index = command.index(str(executable)) + 1
            command[index:index] = ["--seccomp", str(descriptor)]
            result = subprocess.run(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE, text=True, timeout=10, check=False,
                pass_fds=(descriptor,),
            )
        return {"available": result.returncode == 0, "exit_status": result.returncode,
                "stderr": _diagnostic_text(result.stderr)}
    except subprocess.TimeoutExpired as error:
        return {"available": False, "exit_status": None,
                "stderr": "isolation probe timed out: {}".format(_diagnostic_text(error.stderr))}
    except OSError as error:
        return {"available": False, "exit_status": None,
                "stderr": _diagnostic_text("{}: {}".format(type(error).__name__, error))}
    finally:
        if descriptor is not None: os.close(descriptor)


def bubblewrap_available(executable):
    return bubblewrap_readiness(executable)["available"]


def toolkit_identity(path, require_root_owner=True):
    report = verify_installed(path, require_root_owner=require_root_owner)
    manifest_path = Path(path) / MANIFEST_NAME
    manifest = load_manifest(manifest_path)
    return {
        "version": report["version"], "commit": report["commit"],
        "manifest_sha256": sha256_file(manifest_path),
        "content_digest_sha256": report["content_digest_sha256"],
        "archive_sha256": report["archive_sha256"], "file_count": report["file_count"],
        "blender_required": manifest["blender_required"],
    }


def blender_version(executable):
    try:
        result = subprocess.run(
            [str(executable), "--version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ExecutionError("blender_unavailable", "cannot inspect Blender: {}".format(error))
    first = result.stdout.splitlines()[0] if result.stdout else ""
    try:
        version = require_blender_version(first)
    except Exception as error:
        raise ExecutionError("blender_version", str(error))
    return "Blender {} LTS".format(".".join(str(part) for part in version))


def _limits(limits):
    def apply():
        resource.setrlimit(resource.RLIMIT_CPU, (limits["cpu_seconds"], limits["cpu_seconds"] + 1))
        # memory.max is the requested aggregate limit.  Keep RLIMIT_AS as
        # defense in depth, but do not let a small aggregate test ceiling stop
        # Blender during dynamic-loader/virtual-address initialization.
        address_space = limits.get("address_space_bytes", limits["memory_bytes"])
        resource.setrlimit(resource.RLIMIT_AS, (address_space, address_space))
        # RLIMIT_NPROC is real-UID-wide and Linux counts threads, not just the
        # processes in this job.  Applying the per-job ceiling here lets API
        # threads (and any sibling job) consume the allowance before the job
        # cgroup reaches pids.max.  Keep it as a bounded service-wide backstop;
        # the job cgroup remains the authoritative per-job aggregate limit.
        uid_process_limit = limits.get("uid_process_limit", limits["process_limit"])
        resource.setrlimit(resource.RLIMIT_NPROC,
                           (uid_process_limit, uid_process_limit))
        resource.setrlimit(resource.RLIMIT_FSIZE, (limits["output_bytes"], limits["output_bytes"]))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.umask(0o077)
    return apply


class CgroupError(RuntimeError):
    pass


class CgroupV2:
    """A delegated cgroup-v2 child used for whole-job memory/pid containment."""

    def __init__(self, root=None):
        if root is None:
            if _CGROUP_ROOT is not None:
                root = _CGROUP_ROOT
            else:
                root = self.current()
        self.root = Path(root)

    @staticmethod
    def current():
        entry = next((line for line in Path("/proc/self/cgroup").read_text().splitlines()
                      if line.startswith("0::")), None)
        if entry is None:
            raise CgroupError("unified cgroup v2 is unavailable")
        return Path("/sys/fs/cgroup") / entry[3:].lstrip("/")

    def probe(self):
        """Prove child limits and cgroup-wide kill support, then clean up."""
        probe = self.root / ".bal-probe-{}-{}".format(os.getpid(), threading.get_ident())
        try:
            enabled = set((self.root / "cgroup.subtree_control").read_text().split())
            if not {"memory", "pids"} <= enabled or not (self.root / "cgroup.kill").is_file():
                return False
            probe.mkdir(mode=0o700)
            (probe / "memory.max").write_text(str(64 * 1024 ** 2))
            (probe / "memory.swap.max").write_text("0")
            (probe / "pids.max").write_text("1")
            valid = ((probe / "memory.max").read_text().strip() == str(64 * 1024 ** 2)
                     and (probe / "memory.swap.max").read_text().strip() == "0"
                     and (probe / "pids.max").read_text().strip() == "1")
            probe.rmdir()
            return valid
        except OSError:
            return False
        finally:
            try: probe.rmdir()
            except OSError: pass

    def capacity_satisfies(self, memory_bytes, process_limit):
        try:
            memory = (self.root / "memory.max").read_text().strip()
            pids = (self.root / "pids.max").read_text().strip()
            return (memory != "max" and int(memory) >= memory_bytes and
                    pids != "max" and int(pids) >= process_limit)
        except (OSError, ValueError):
            return False

    def create(self, name, limits):
        path = self.root / name
        try:
            path.mkdir(mode=0o700)
            (path / "memory.max").write_text(str(limits["memory_bytes"]))
            (path / "memory.swap.max").write_text("0")
            (path / "pids.max").write_text(str(limits["process_limit"]))
        except OSError as error:
            try: path.rmdir()
            except OSError: pass
            raise CgroupError("cannot establish job cgroup: {}".format(error))
        return path

    @staticmethod
    def attach(path, pid):
        (path / "cgroup.procs").write_text(str(pid))

    @staticmethod
    def kill(path):
        try:
            (path / "cgroup.kill").write_text("1")
        except OSError:
            pass

    @staticmethod
    def evidence(path):
        """Capture bounded cgroup counters before the ephemeral group is removed."""
        result = {}
        scalar_files = ("memory.current", "memory.peak", "memory.max",
                        "memory.swap.current", "memory.swap.max", "pids.current",
                        "pids.peak", "pids.max", "cgroup.events")
        for name in scalar_files:
            try:
                result[name] = (path / name).read_text().strip()
            except OSError:
                pass
        for name in ("memory.events", "pids.events"):
            try:
                result[name] = {
                    key: int(value) for key, value in
                    (line.split() for line in (path / name).read_text().splitlines())
                }
            except (OSError, ValueError):
                pass
        return result

    @staticmethod
    def remove(path):
        for _ in range(50):
            try:
                path.rmdir(); return True
            except OSError:
                time.sleep(0.02)
        return False


def cgroup_v2_available(memory_bytes=None, process_limit=None):
    try:
        group = CgroupV2()
        return (group.probe() and
                (memory_bytes is None or group.capacity_satisfies(memory_bytes, process_limit)))
    except (OSError, CgroupError):
        return False


def initialize_cgroup_v2(memory_bytes, process_limit):
    """Prepare a delegated service root without violating no-internal-process.

    The API process moves into ``api`` first.  The now-empty delegated service
    root can then enable memory/pids for sibling per-job cgroups.
    """
    global _CGROUP_ROOT, _CGROUP_DIAGNOSTIC
    with _CGROUP_LOCK:
        try:
            root = CgroupV2.current()
            controllers = set((root / "cgroup.controllers").read_text().split())
            if not {"memory", "pids"} <= controllers:
                raise CgroupError("delegated root does not expose memory and pids controllers")
            group = CgroupV2(root)
            if not group.capacity_satisfies(memory_bytes, process_limit):
                raise CgroupError("service cgroup limits do not cover configured capacity")
            api = root / "api"
            api.mkdir(mode=0o700, exist_ok=True)
            (api / "cgroup.procs").write_text(str(os.getpid()))
            (root / "cgroup.subtree_control").write_text("+memory +pids")
            _CGROUP_ROOT = root
            if not group.probe():
                raise CgroupError("cannot create and limit a delegated child cgroup")
            _CGROUP_DIAGNOSTIC = {
                "available": True, "error": None,
                "controllers": sorted(controllers),
                "enabled_controllers": sorted(set(
                    (root / "cgroup.subtree_control").read_text().split())),
                "api_process_placement": "child",
            }
        except (OSError, ValueError, CgroupError) as error:
            _CGROUP_DIAGNOSTIC = {"available": False,
                                  "error": _diagnostic_text("{}: {}".format(
                                      type(error).__name__, error))}
        return dict(_CGROUP_DIAGNOSTIC)


def cgroup_v2_readiness(memory_bytes=None, process_limit=None):
    diagnostic = dict(_CGROUP_DIAGNOSTIC)
    if _CGROUP_ROOT is None:
        try:
            group = CgroupV2(CgroupV2.current())
            available = group.probe() and (memory_bytes is None or
                group.capacity_satisfies(memory_bytes, process_limit))
            diagnostic = {"available": available,
                          "error": None if available else "delegated cgroup v2 is not initialized"}
        except (OSError, CgroupError) as error:
            diagnostic = {"available": False, "error": _diagnostic_text(error)}
    return diagnostic


def _receive_tar(stream, destination, maximum_bytes, reserve_bytes, errors):
    staging = Path(tempfile.mkdtemp(prefix=".incoming-", dir=str(destination.parent)))
    total = 0
    try:
        with tarfile.open(fileobj=stream, mode="r|") as archive:
            for member in archive:
                if not member.isfile() or member.issym() or member.islnk():
                    raise ArtifactError("sandbox returned a non-regular artifact")
                name = safe_name(member.name)
                total += member.size
                if total > maximum_bytes:
                    raise ArtifactError("artifact stream exceeds {} bytes".format(maximum_bytes))
                target = staging.joinpath(*Path(name).parts)
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                source = archive.extractfile(member)
                if source is None:
                    raise ArtifactError("cannot read streamed artifact")
                descriptor = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                                     getattr(os, "O_NOFOLLOW", 0), 0o600)
                with source, os.fdopen(descriptor, "wb") as handle:
                    remaining = member.size
                    while remaining:
                        block = source.read(min(1024 * 1024, remaining))
                        if not block: raise ArtifactError("truncated artifact stream")
                        with _STORAGE_WRITE_LOCK:
                            import shutil
                            free = shutil.disk_usage(str(destination.parent)).free
                            if free - len(block) < reserve_bytes:
                                raise ArtifactError("persistent storage reserve would be violated")
                            handle.write(block)
                        remaining -= len(block)
        for path in sorted(staging.rglob("*")):
            if path.is_dir():
                (destination / path.relative_to(staging)).mkdir(parents=True, exist_ok=True, mode=0o700)
            else:
                target = destination / path.relative_to(staging)
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                os.replace(str(path), str(target))
    except Exception as error:
        errors.append(error)
    finally:
        import shutil
        shutil.rmtree(str(staging), ignore_errors=True)


def _log_tail(path, limit=4000):
    try:
        data = Path(path).read_bytes()[-limit:]
    except OSError:
        return ""
    return _diagnostic_text(data.decode("utf-8", "replace"), limit)


def _run(command, cwd, environment, log_path, limits, cancel_event,
         artifact_destination=None, cgroup_root=None, isolation_executable=None,
         resource_evidence=None):
    timed_out = False
    cancelled = False
    with Path(log_path).open("ab", buffering=0) as log:
        log.write(("COMMAND: {}\n".format(" ".join(command))).encode("utf-8", "replace"))
        stdout = subprocess.PIPE if artifact_destination is not None else log
        gate_read = gate_write = seccomp = None
        launch_command = list(command)
        pass_fds = ()
        if cgroup_root is not None:
            gate_read, gate_write = os.pipe()
            if isolation_executable is None:
                raise ValueError("isolation_executable is required with a cgroup")
            executable_index = launch_command.index(str(isolation_executable)) + 1
            seccomp = _seccomp_fd()
            launch_command[executable_index:executable_index] = [
                "--block-fd", str(gate_read), "--seccomp", str(seccomp)]
            pass_fds = (gate_read, seccomp)
        process = subprocess.Popen(
            launch_command, cwd=str(cwd), env=environment, stdin=subprocess.DEVNULL,
            stdout=stdout, stderr=log if artifact_destination is not None else subprocess.STDOUT,
            start_new_session=True,
            preexec_fn=_limits(limits), close_fds=True, pass_fds=pass_fds,
        )
        if cgroup_root is not None:
            try:
                os.close(gate_read); gate_read = None
                CgroupV2.attach(cgroup_root, process.pid)
                os.write(gate_write, b"1")
            except Exception:
                # Keep the gate writer open until the launcher is dead.  An
                # EOF would release Bubblewrap outside the intended cgroup.
                try: os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError: pass
                process.wait(timeout=5)
                raise
            finally:
                os.close(gate_write); gate_write = None
                os.close(seccomp); seccomp = None
        stream_errors = []
        reader = None
        if artifact_destination is not None:
            reader = threading.Thread(target=_receive_tar,
                args=(process.stdout, artifact_destination, limits["output_bytes"],
                      limits.get("storage_reserve_bytes", 0), stream_errors),
                daemon=True)
            reader.start()
        deadline = time.monotonic() + limits["timeout_seconds"]
        while process.poll() is None:
            if cancel_event.wait(0.05):
                cancelled = True
                break
            if time.monotonic() >= deadline:
                timed_out = True
                break
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=5)
        if cgroup_root is not None:
            CgroupV2.kill(cgroup_root)
            for _ in range(50):
                try:
                    if "populated 0" in (cgroup_root / "cgroup.events").read_text():
                        break
                except OSError:
                    break
                time.sleep(0.02)
            if resource_evidence is not None:
                resource_evidence.update(CgroupV2.evidence(cgroup_root))
        if reader is not None:
            reader.join(timeout=10)
            if reader.is_alive():
                stream_errors.append(ArtifactError("artifact receiver did not terminate"))
        if stream_errors and not (timed_out or cancelled):
            tail = _log_tail(log_path)
            rejection = next((line for line in reversed(tail.splitlines())
                              if line.startswith("BAL_ARTIFACT_REJECTED ")), None)
            if rejection:
                raise ExecutionError("artifact_validation", rejection,
                                     exit_status=process.returncode)
            detail = str(stream_errors[0])
            if tail:
                detail = "{}; execution log tail: {}".format(detail, tail)
            raise ExecutionError("artifact_stream", detail,
                                 exit_status=process.returncode)
        return process.returncode, timed_out, cancelled


def bubblewrap_command(config, release_path, job_root, script_name, storage_bytes=None):
    executable = config.bubblewrap
    readiness = bubblewrap_readiness(executable)
    if config.execution_backend != "bubblewrap" or not readiness["available"]:
        raise ExecutionError("isolation_unavailable", "Bubblewrap isolation is unavailable; submitted code is disabled")
    mountpoint = job_root / "tmp"
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    command = [
        "/usr/bin/unshare", "--user", "--map-root-user", "--mount", "--",
        "/usr/bin/python3", str(scripts / "bal_sandbox_bootstrap.py"),
        "--mountpoint", str(mountpoint),
        "--size-bytes", str(storage_bytes or config.max_output_bytes), "--",
        str(executable), "--unshare-user", "--unshare-ipc", "--unshare-pid",
        "--unshare-net", "--unshare-uts", "--die-with-parent", "--new-session",
        "--cap-drop", "ALL", "--clearenv",
        "--proc", "/proc", "--dev", "/dev", "--dir", "/run", "--dir", "/home",
    ]
    for path in ("/usr", "/bin", "/lib", "/lib64"):
        if Path(path).exists():
            command.extend(("--ro-bind", path, path))
    for path in ("/etc/fonts", "/etc/ssl/certs", "/etc/ld.so.cache", "/etc/mime.types"):
        if Path(path).exists():
            command.extend(("--ro-bind", path, path))
    command.extend((
        "--ro-bind", str(config.blender.parent), "/blender",
        "--ro-bind", str(release_path), "/toolkit",
        "--ro-bind", str(scripts / "bal_sandbox_runner.py"), "/sandbox-runner.py",
        "--bind", str(mountpoint), "/job",
        "--dir", "/job/input", "--dir", "/job/output", "--dir", "/job/tmp",
        "--ro-bind", str(job_root / "input"), "/job/input",
        "--symlink", "job/tmp", "/tmp",
        "--chdir", "/job/tmp", "--setenv", "HOME", "/job/tmp", "--setenv", "TMPDIR", "/job/tmp",
        "--setenv", "BAL_TOOLKIT_ROOT", "/toolkit", "--setenv", "BAL_INPUT_DIR", "/job/input",
        "--setenv", "BAL_OUTPUT_DIR", "/job/output", "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
        "/usr/bin/python3", "/sandbox-runner.py",
        "--blender", "/blender/{}".format(config.blender.name),
        "--script", "/job/input/{}".format(script_name),
    ))
    return command


def bubblewrap_trusted_command(config, release_path, job_root, inner_command, storage_bytes):
    """Wrap an immutable toolkit command in the same bounded job filesystem."""
    command = bubblewrap_command(config, release_path, job_root, "unused.py", storage_bytes)
    # /sandbox-runner.py occurs once as the read-only bind destination and
    # once as the executed script.  Replace the latter, not the mount tuple.
    runner = max(index for index, value in enumerate(command)
                 if value == "/sandbox-runner.py") - 1
    return command[:runner] + ["/usr/bin/python3", "/sandbox-runner.py",
                               "--command"] + list(inner_command)


class WorkerExecutor:
    def __init__(self, config):
        self.config = config

    def execute(self, job, job_root, cancel_event):
        version = job["requested_version"]
        try:
            release_path = resolve_version(
                self.config.toolkit_root, version, require_root_owner=False, verify=True
            )
            before = toolkit_identity(release_path, require_root_owner=False)
        except Exception as error:
            raise ExecutionError("toolkit_integrity", str(error))
        actual_blender = blender_version(self.config.blender)
        limits = dict(job["limits"])
        # This limit is fixed by administrator configuration and is not derived
        # from a submitted value.  Configuration validation keeps all job
        # cgroup ceilings plus the API reserve within this service ceiling.
        limits["uid_process_limit"] = self.config.service_process_limit
        limits["address_space_bytes"] = max(
            limits["memory_bytes"], min(self.config.memory_bytes, 2 * 1024 ** 3))
        log_path = job_root / "logs" / "execution.log"
        environment = {
            "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
            "HOME": str(job_root / "tmp"), "TMPDIR": str(job_root / "tmp"),
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPYCACHEPREFIX": str(job_root / "tmp" / "pycache"),
            "BAL_TOOLKIT_ROOT": str(release_path), "BAL_INPUT_DIR": str(job_root / "input"),
            "BAL_OUTPUT_DIR": str(job_root / "output"), "BLENDER": str(self.config.blender),
        }
        job_type = job["job_type"]
        production_isolation = self.config.execution_backend == "bubblewrap"
        if production_isolation and self.config.require_cgroup_v2 and not cgroup_v2_available(
                self.config.service_memory_bytes, self.config.service_process_limit):
                raise ExecutionError("resource_isolation_unavailable", "delegated cgroup v2 memory/pids controls are unavailable")
        if job_type == "asset_script":
            command = bubblewrap_command(self.config, release_path, job_root,
                                         job["request"]["script_name"], limits["output_bytes"])
            run_cwd = job_root / "tmp"
            # Bubblewrap controls the environment; retain only locale/PATH for its launcher.
            environment = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
        elif job_type == "reference_suite" and self.config.trusted_runner_enabled:
            inner = ["/usr/bin/python3", "/toolkit/tests/run_reference_suite.py", "--blender",
                     "/blender/{}".format(self.config.blender.name), "--output-dir", "/job/output"]
            command = bubblewrap_trusted_command(self.config, release_path, job_root, inner,
                                                 limits["output_bytes"]) if production_isolation else ["python3", str(release_path / "tests" / "run_reference_suite.py"), "--blender", str(self.config.blender), "--output-dir", str(job_root / "output")]
            run_cwd = job_root / "tmp" if production_isolation else release_path
        elif job_type == "hardware_acceptance" and self.config.trusted_runner_enabled:
            inner = ["/blender/{}".format(self.config.blender.name), "--background", "--factory-startup",
                     "--python-exit-code", "1", "--python", "/toolkit/tests/blender_acceptance.py"]
            command = bubblewrap_trusted_command(self.config, release_path, job_root, inner,
                                                 limits["output_bytes"]) if production_isolation else [str(self.config.blender), "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(release_path / "tests" / "blender_acceptance.py")]
            run_cwd = job_root / "tmp" if production_isolation else release_path
        else:
            raise ExecutionError("job_type_disabled", "job type is not enabled")
        try:
            cgroup = None
            try:
                if production_isolation and self.config.require_cgroup_v2:
                    cgroup = CgroupV2().create("job-{}".format(job.get("id", os.getpid())), limits)
                resource_evidence = {}
                exit_status, timed_out, cancelled = _run(
                    command, run_cwd, environment, log_path, limits, cancel_event,
                    artifact_destination=(job_root / "output") if production_isolation else None,
                    cgroup_root=cgroup, isolation_executable=self.config.bubblewrap,
                    resource_evidence=resource_evidence,
                )
            finally:
                if cgroup is not None:
                    CgroupV2.kill(cgroup)
                    if not CgroupV2.remove(cgroup):
                        raise ExecutionError("process_tree_cleanup", "job cgroup remained populated after termination")
        except CgroupError as error:
            raise ExecutionError("resource_isolation_unavailable", str(error))
        except ExecutionError as error:
            try:
                after_error = toolkit_identity(release_path, require_root_owner=False)
            except Exception as integrity_error:
                raise ExecutionError(
                    "toolkit_integrity_after", str(integrity_error),
                    exit_status=error.result.get("exit_status"),
                    blender_version=actual_blender,
                    resource_usage=locals().get("resource_evidence", {}),
                )
            if before != after_error:
                raise ExecutionError(
                    "toolkit_changed", "toolkit identity changed during execution",
                    exit_status=error.result.get("exit_status"),
                    blender_version=actual_blender,
                    resource_usage=locals().get("resource_evidence", {}),
                )
            error.result.setdefault("exit_status", locals().get("exit_status"))
            error.result.setdefault("verified_toolkit", after_error)
            error.result.setdefault("blender_version", actual_blender)
            error.result.setdefault("resource_usage", locals().get("resource_evidence", {}))
            raise
        except (OSError, ValueError) as error:
            raise ExecutionError("execution_failed", str(error))
        try:
            after = toolkit_identity(release_path, require_root_owner=False)
        except Exception as error:
            raise ExecutionError("toolkit_integrity_after", str(error))
        if before != after:
            raise ExecutionError("toolkit_changed", "toolkit identity changed during execution")
        try:
            artifacts = inventory(job_root / "output", limits["output_bytes"])
        except ArtifactError as error:
            raise ExecutionError(
                "artifact_validation", str(error), exit_status=exit_status,
                verified_toolkit=after, blender_version=actual_blender,
                resource_usage=resource_evidence,
            )
        if cancelled:
            state, code, message = "cancelled", "cancelled", "job was cancelled"
        elif timed_out:
            state, code, message = "timed_out", "timeout", "execution exceeded {} seconds".format(limits["timeout_seconds"])
        elif exit_status == 0:
            state, code, message = "succeeded", None, None
        else:
            state, code, message = "failed", "nonzero_exit", "execution exited with status {}".format(exit_status)
        return {
            "state": state, "exit_status": exit_status, "failure_code": code,
            "failure_message": message, "verified_toolkit": after,
            "blender_version": actual_blender, "artifacts": artifacts,
            "resource_usage": resource_evidence,
        }
