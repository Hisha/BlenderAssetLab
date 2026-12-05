"""Safe job input and output inventory helpers."""

import hashlib
import os
import stat
from pathlib import Path, PurePosixPath


class ArtifactError(ValueError):
    pass


def safe_name(value):
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        raise ArtifactError("artifact path is invalid")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise ArtifactError("artifact path is unsafe: {!r}".format(value))
    return path.as_posix()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inventory(root, maximum_bytes):
    root = Path(root)
    items = []
    total = 0
    if not root.exists():
        return items
    root_status = os.lstat(str(root))
    if not stat.S_ISDIR(root_status.st_mode) or stat.S_ISLNK(root_status.st_mode):
        raise ArtifactError("artifact root is not a real directory")
    for current, dirnames, filenames in os.walk(str(root), followlinks=False):
        current_path = Path(current)
        for name in list(dirnames):
            status = os.lstat(str(current_path / name))
            if stat.S_ISLNK(status.st_mode) or not stat.S_ISDIR(status.st_mode):
                raise ArtifactError("unsafe artifact directory: {}".format(current_path / name))
        for name in filenames:
            path = current_path / name
            status = os.lstat(str(path))
            if (stat.S_ISLNK(status.st_mode) or not stat.S_ISREG(status.st_mode)
                    or status.st_nlink != 1):
                raise ArtifactError("unsafe artifact file: {}".format(path))
            relative = safe_name(path.relative_to(root).as_posix())
            total += status.st_size
            if total > maximum_bytes:
                raise ArtifactError("artifact output exceeds {} bytes".format(maximum_bytes))
            items.append({"name": relative, "size": status.st_size, "sha256": sha256_file(path)})
    items.sort(key=lambda item: item["name"])
    return items


def resolve_download(root, name, expected=None):
    name = safe_name(name)
    root = Path(root).resolve()
    candidate = root.joinpath(*PurePosixPath(name).parts)
    status = os.lstat(str(candidate))
    if stat.S_ISLNK(status.st_mode) or not stat.S_ISREG(status.st_mode):
        raise ArtifactError("artifact is not a regular file")
    resolved = candidate.resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        raise ArtifactError("artifact escapes its job directory")
    if expected is not None:
        match = next((item for item in expected if item["name"] == name), None)
        if match is None or status.st_size != match["size"] or sha256_file(resolved) != match["sha256"]:
            raise ArtifactError("artifact no longer matches its recorded inventory")
    return resolved


def open_download(root, name, expected=None):
    """Open and verify an artifact through one descriptor, avoiding path races."""
    name = safe_name(name)
    root = Path(root).resolve()
    candidate = root.joinpath(*PurePosixPath(name).parts)
    descriptor = os.open(str(candidate), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        status = os.fstat(descriptor)
        if not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
            raise ArtifactError("artifact is not a regular unlinked file")
        resolved = Path("/proc/self/fd/{}".format(descriptor)).resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            raise ArtifactError("artifact escapes its job directory")
        if expected is not None:
            match = next((item for item in expected if item["name"] == name), None)
            digest = hashlib.sha256()
            while True:
                block = os.read(descriptor, 1024 * 1024)
                if not block: break
                digest.update(block)
            os.lseek(descriptor, 0, os.SEEK_SET)
            if match is None or status.st_size != match["size"] or digest.hexdigest() != match["sha256"]:
                raise ArtifactError("artifact no longer matches its recorded inventory")
        return os.fdopen(descriptor, "rb")
    except Exception:
        os.close(descriptor)
        raise
