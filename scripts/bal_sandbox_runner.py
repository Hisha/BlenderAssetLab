#!/usr/bin/env python3
"""Run Blender in the sandbox and stream validated output as a tar archive.

This file executes inside Bubblewrap.  Blender sees only the size-capped
``/job`` tmpfs.  Its stdout/stderr are sent to this process's stderr; stdout is
reserved for the artifact tar stream consumed by the trusted worker parent.
"""

import argparse
import ctypes
import os
import signal
import stat
import subprocess
import sys
import tarfile
import time
from pathlib import Path


LOG_TAIL_BYTES = 4 * 1024 * 1024


def _protect_runner_descriptors():
    """Deny same-UID ptrace/proc-fd access from the submitted child."""
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(4, 0, 0, 0, 0) != 0:  # PR_SET_DUMPABLE
        raise OSError(ctypes.get_errno(), "prctl(PR_SET_DUMPABLE) failed")


def _sandbox_pids():
    own = os.getpid()
    result = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            pid = int(entry.name)
            if pid not in (1, own): result.append(pid)
    return result


def _terminate_remaining_processes():
    """Stop detached descendants before artifact validation/streaming."""
    for sig, delay in ((signal.SIGTERM, 0.2), (signal.SIGKILL, 0.1)):
        pids = _sandbox_pids()
        if not pids: return
        for pid in pids:
            try: os.kill(pid, sig)
            except ProcessLookupError: pass
        time.sleep(delay)
    if _sandbox_pids():
        raise RuntimeError("sandbox descendants survived termination")


def _regular_tree(root):
    for current, dirnames, filenames in os.walk(str(root), followlinks=False):
        current_path = Path(current)
        for name in sorted(dirnames):
            path = current_path / name
            status = os.lstat(str(path))
            if stat.S_ISLNK(status.st_mode) or not stat.S_ISDIR(status.st_mode):
                kind = "symlink" if stat.S_ISLNK(status.st_mode) else "non-directory"
                raise RuntimeError("{} output directory: {}".format(kind, path))
        for name in sorted(filenames):
            path = current_path / name
            status = os.lstat(str(path))
            if (stat.S_ISLNK(status.st_mode) or not stat.S_ISREG(status.st_mode)
                    or status.st_nlink != 1):
                if stat.S_ISLNK(status.st_mode): kind = "symlink"
                elif stat.S_ISFIFO(status.st_mode): kind = "fifo"
                elif not stat.S_ISREG(status.st_mode): kind = "special"
                else: kind = "hardlink"
                raise RuntimeError("{} output file: {}".format(kind, path))
            yield path


def main():
    _protect_runner_descriptors()
    parser = argparse.ArgumentParser()
    parser.add_argument("--blender")
    parser.add_argument("--script")
    parser.add_argument("--command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command:
        command = args.command
    elif args.blender and args.script:
        command = [args.blender, "--background", "--factory-startup", "--python-exit-code", "1",
                   "--python", args.script]
    else:
        parser.error("use --command or both --blender and --script")
    log_path = Path("/job/tmp/child-execution.log")
    descriptor = os.open(str(log_path), os.O_RDWR | os.O_CREAT | os.O_EXCL |
                         getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(descriptor, "w+b", buffering=0) as child_log:
        child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=child_log,
                                 stderr=subprocess.STDOUT, close_fds=True)
        print("BAL_CHILD_STARTED pid={}".format(child.pid), file=sys.stderr, flush=True)
        returncode = child.wait()
        signal_name = ""
        if returncode < 0:
            try: signal_name = signal.Signals(-returncode).name
            except ValueError: signal_name = "UNKNOWN"
        print("BAL_CHILD_EXIT returncode={} signal={}".format(returncode, signal_name),
              file=sys.stderr, flush=True)
        _terminate_remaining_processes()
        size = os.fstat(child_log.fileno()).st_size
        child_log.seek(max(0, size - LOG_TAIL_BYTES))
        while True:
            block = child_log.read(1024 * 1024)
            if not block: break
            sys.stderr.buffer.write(block)
        sys.stderr.buffer.flush()
    output = Path("/job/output")
    try:
        paths = list(_regular_tree(output))
        with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
            for path in paths:
                archive.add(str(path), arcname=path.relative_to(output).as_posix(), recursive=False)
        sys.stdout.buffer.flush()
    except (OSError, RuntimeError, tarfile.TarError) as error:
        print("BAL_ARTIFACT_REJECTED {}".format(error), file=sys.stderr, flush=True)
        return 125
    return returncode


if __name__ == "__main__":
    sys.exit(main())
