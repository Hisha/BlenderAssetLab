#!/usr/bin/env python3
"""Create a size-bounded tmpfs in a private user/mount namespace.

This helper is invoked only through ``unshare --user --map-root-user --mount``.
It exists because Ubuntu 22.04 ships Bubblewrap 0.6.1, which can create a
tmpfs but cannot set its size.  After mounting, it replaces itself with
Bubblewrap; submitted code never executes in this bootstrap process.
"""

import argparse
import ctypes
import os
import sys
from pathlib import Path


def mount_tmpfs(path, size_bytes):
    path = Path(path)
    if not path.is_dir() or path.is_symlink():
        raise RuntimeError("sandbox mountpoint must be a real directory")
    libc = ctypes.CDLL(None, use_errno=True)
    libc.mount.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
                           ctypes.c_ulong, ctypes.c_char_p]
    options = "size={},mode=0700".format(size_bytes).encode("ascii")
    result = libc.mount(b"tmpfs", os.fsencode(str(path)), b"tmpfs", 2 | 4, options)
    if result != 0:
        error = ctypes.get_errno()
        raise OSError(error, "cannot mount bounded sandbox tmpfs")
    status = os.statvfs(str(path))
    capacity = status.f_blocks * status.f_frsize
    # tmpfs rounds to pages.  A larger-than-requested mount would invalidate
    # the aggregate storage claim, so fail closed rather than approximating.
    page = os.sysconf("SC_PAGE_SIZE")
    if capacity > size_bytes + page:
        raise RuntimeError(
            "sandbox tmpfs capacity {} exceeds requested {}".format(capacity, size_bytes)
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mountpoint", required=True)
    parser.add_argument("--size-bytes", required=True, type=int)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.size_bytes < 1024 * 1024:
        parser.error("--size-bytes must be at least 1048576")
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("a command is required after --")
    try:
        mount_tmpfs(args.mountpoint, args.size_bytes)
        os.execv(command[0], command)
    except (OSError, RuntimeError) as error:
        print("sandbox bootstrap error: {}".format(error), file=sys.stderr)
        return 125


if __name__ == "__main__":
    sys.exit(main())
