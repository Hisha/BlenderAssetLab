"""Installation, activation, listing and rollback for release packages.

Privileged operations are explicit: production installation requires an
effective uid of 0 and a trusted manifest digest. The same code can install
into a disposable prefix for unprivileged fixture tests, but that is never
evidence of production protection.
"""

import fcntl
import json
import os
import re
import secrets
import shutil
import stat
from contextlib import contextmanager
from pathlib import Path

from .release import (
    MANIFEST_NAME,
    ReleaseError,
    extract_archive,
    inspect_installed,
    load_manifest,
    safe_relative_path,
    sha256_file,
    validate_version,
    verify_archive,
    verify_installed,
    version_key,
)

DEFAULT_PREFIX = Path("/opt/blenderassetlab")
_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


def _absolute_prefix(prefix):
    value = os.path.abspath(os.path.expanduser(str(prefix)))
    if value == "/" or ".." in Path(value).parts:
        raise ReleaseError("unsafe deployment prefix: {!r}".format(prefix))
    return Path(value)


def _require_root(require_root):
    if require_root and os.geteuid() != 0:
        raise PermissionError(
            "this operation requires root; run it as the owner with sudo or use "
            "an explicitly disposable fixture prefix"
        )


def _prepare_prefix(prefix, require_root):
    prefix = _absolute_prefix(prefix)
    _require_root(require_root)
    if require_root:
        parent = prefix.parent
        try:
            parent_status = os.lstat(str(parent))
        except OSError as error:
            raise ReleaseError("cannot inspect deployment parent: {}".format(error))
        if (
            os.path.islink(str(parent))
            or not stat.S_ISDIR(parent_status.st_mode)
            or parent_status.st_uid != 0
            or parent_status.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
        ):
            raise ReleaseError(
                "deployment parent must be a root-owned, non-writable directory: "
                "{}".format(parent)
            )
    if prefix.exists() and (prefix.is_symlink() or not prefix.is_dir()):
        raise ReleaseError("deployment prefix is not a real directory: {}".format(prefix))
    prefix.mkdir(parents=True, mode=0o755, exist_ok=True)
    versions = prefix / "versions"
    if versions.exists() and (versions.is_symlink() or not versions.is_dir()):
        raise ReleaseError("versions path is not a real directory: {}".format(versions))
    versions.mkdir(mode=0o755, exist_ok=True)
    os.chmod(str(prefix), 0o755)
    os.chmod(str(versions), 0o755)
    if os.geteuid() == 0:
        os.chown(str(prefix), 0, 0)
        os.chown(str(versions), 0, 0)
    return prefix, versions


@contextmanager
def _prefix_lock(prefix):
    lock_path = prefix / ".lock"
    descriptor = os.open(str(lock_path), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        if os.geteuid() == 0:
            os.fchmod(descriptor, 0o644)
            os.fchown(descriptor, 0, 0)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)


def _chown_tree(root):
    if os.geteuid() != 0:
        return
    os.lchown(str(root), 0, 0)
    for current, dirnames, filenames in os.walk(str(root), followlinks=False):
        for name in dirnames + filenames:
            path = os.path.join(current, name)
            os.lchown(path, 0, 0)


def _set_tree_modes(root):
    os.chmod(str(root), 0o755)
    for current, dirnames, filenames in os.walk(str(root), followlinks=False):
        for name in dirnames:
            path = os.path.join(current, name)
            if os.path.islink(path):
                raise ReleaseError("unexpected symlink in staged release: {}".format(path))
            os.chmod(path, 0o755)
        for name in filenames:
            path = os.path.join(current, name)
            if os.path.islink(path):
                raise ReleaseError("unexpected symlink in staged release: {}".format(path))
            os.chmod(path, 0o644)


def _write_new_file(path, data, mode=0o644):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(str(path), flags, mode)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
    finally:
        os.chmod(str(path), mode)


def install_release(
    archive_path,
    manifest_path,
    prefix=DEFAULT_PREFIX,
    trusted_manifest_sha256=None,
    require_root=True,
):
    """Validate and atomically publish one release into ``prefix``.

    Existing version directories are never replaced, including identical
    duplicates. Publication is a rename from a verified staging directory, so a
    failed validation leaves no visible release behind.
    """
    archive_path = Path(archive_path)
    manifest_path = Path(manifest_path)
    prefix = _absolute_prefix(prefix)
    _require_root(require_root)
    if require_root and not trusted_manifest_sha256:
        raise ReleaseError(
            "production installation requires --trusted-manifest-sha256 from a "
            "trusted local build or transfer"
        )
    manifest = load_manifest(manifest_path)
    verify_archive(
        archive_path,
        manifest,
        expected_manifest_sha256=trusted_manifest_sha256,
        manifest_path=manifest_path,
    )
    if archive_path.name != manifest["archive"]["filename"]:
        raise ReleaseError(
            "archive filename {} does not match manifest {}".format(
                archive_path.name, manifest["archive"]["filename"]
            )
        )
    version = manifest["toolkit_version"]
    manifest_bytes = manifest_path.read_bytes()

    prefix, versions = _prepare_prefix(prefix, require_root)
    final = versions / version
    with _prefix_lock(prefix):
        if os.path.lexists(str(final)):
            raise ReleaseError("release {} is already installed at {}".format(version, final))
        staging = versions / ".staging-{}-{}-{}".format(
            version, os.getpid(), secrets.token_hex(6)
        )
        if os.path.lexists(str(staging)):
            raise ReleaseError("staging path already exists: {}".format(staging))
        os.mkdir(str(staging), 0o700)
        try:
            extract_archive(archive_path, staging, manifest)
            _write_new_file(staging / MANIFEST_NAME, manifest_bytes, 0o644)
            _set_tree_modes(staging)
            _chown_tree(staging)
            verify_installed(
                staging,
                manifest=manifest,
                require_root_owner=require_root,
            )
            if os.path.lexists(str(final)):
                raise ReleaseError("release appeared during installation: {}".format(final))
            os.rename(str(staging), str(final))
            _set_tree_modes(final)
            _chown_tree(final)
        except Exception:
            if os.path.lexists(str(staging)) and not os.path.islink(str(staging)):
                shutil.rmtree(str(staging), ignore_errors=True)
            raise
    report = inspect_installed(
        final, manifest=manifest, require_root_owner=require_root
    )
    if not report["ok"]:
        raise ReleaseError(
            "published release failed verification: {}".format("; ".join(report["errors"]))
        )
    return {
        "status": "PASS",
        "version": version,
        "commit": manifest["commit"],
        "path": str(final),
        "manifest": str(final / MANIFEST_NAME),
        "manifest_sha256": sha256_file(final / MANIFEST_NAME),
        "archive_sha256": manifest["archive"]["sha256"],
        "content_digest_sha256": manifest["content_digest_sha256"],
        "file_count": manifest["file_count"],
    }


def current_version(prefix=DEFAULT_PREFIX):
    """Return the version selected by ``current`` or ``None`` if unset."""
    prefix = _absolute_prefix(prefix)
    current = prefix / "current"
    if not os.path.lexists(str(current)):
        return None
    if not current.is_symlink():
        raise ReleaseError("current is not a symlink: {}".format(current))
    target = os.readlink(str(current))
    parts = target.split("/")
    if len(parts) != 2 or parts[0] != "versions" or not _VERSION.match(parts[1]):
        raise ReleaseError("current has an unsafe target: {!r}".format(target))
    version = parts[1]
    target_path = prefix / "versions" / version
    if not target_path.is_dir() or target_path.is_symlink():
        raise ReleaseError("current target is missing or unsafe: {}".format(target_path))
    return version


def resolve_version(prefix=DEFAULT_PREFIX, version=None, require_root_owner=False, verify=True):
    """Resolve an exact installed version without consulting ``current``."""
    prefix = _absolute_prefix(prefix)
    if not isinstance(version, str) or version in ("", "current") or not _VERSION.match(version):
        raise ReleaseError(
            "an exact installed version is required (not a mutable link): {!r}".format(version)
        )
    path = prefix / "versions" / version
    if path.is_symlink() or not path.is_dir():
        raise ReleaseError("release is not installed: {}".format(path))
    if verify:
        verify_installed(path, require_root_owner=require_root_owner)
    return path


def list_installed(prefix=DEFAULT_PREFIX, verify=True, require_root_owner=False):
    """Return installed releases with independent integrity status."""
    prefix = _absolute_prefix(prefix)
    versions_dir = prefix / "versions"
    entries = []
    if not versions_dir.is_dir() or versions_dir.is_symlink():
        return {"prefix": str(prefix), "current": None, "releases": []}
    try:
        current = current_version(prefix)
    except ReleaseError as error:
        current = None
        current_error = str(error)
    else:
        current_error = None
    for path in sorted(versions_dir.iterdir(), key=lambda item: item.name):
        if path.is_symlink() or not path.is_dir() or not _VERSION.match(path.name):
            continue
        item = {
            "version": path.name,
            "path": str(path),
            "current": path.name == current,
            "status": "UNVERIFIED",
            "errors": [],
        }
        try:
            manifest = load_manifest(path / MANIFEST_NAME)
            item.update(
                {
                    "commit": manifest["commit"],
                    "file_count": manifest["file_count"],
                    "content_digest_sha256": manifest["content_digest_sha256"],
                    "archive_sha256": manifest["archive"]["sha256"],
                }
            )
            if verify:
                report = inspect_installed(
                    path, manifest=manifest, require_root_owner=require_root_owner
                )
                item["status"] = report["status"]
                item["errors"] = report["errors"]
            else:
                item["status"] = "UNVERIFIED"
        except ReleaseError as error:
            item["status"] = "FAIL"
            item["errors"] = [str(error)]
        entries.append(item)
    entries.sort(key=lambda item: version_key(item["version"]))
    result = {"prefix": str(prefix), "current": current, "releases": entries}
    if current_error:
        result["current_error"] = current_error
    return result


def activate_release(prefix=DEFAULT_PREFIX, version=None, require_root=True, verify=True):
    """Atomically point ``current`` at a verified, exactly named release."""
    prefix, versions = _prepare_prefix(prefix, require_root)
    path = resolve_version(
        prefix,
        version,
        require_root_owner=require_root,
        verify=verify,
    )
    with _prefix_lock(prefix):
        current = prefix / "current"
        if os.path.lexists(str(current)) and not current.is_symlink():
            raise ReleaseError("current exists and is not a symlink: {}".format(current))
        previous = current_version(prefix)
        temporary = prefix / ".current-{}-{}".format(os.getpid(), secrets.token_hex(6))
        if os.path.lexists(str(temporary)):
            raise ReleaseError("temporary activation link already exists")
        try:
            os.symlink("versions/{}".format(version), str(temporary))
            if os.geteuid() == 0:
                os.lchown(str(temporary), 0, 0)
            os.replace(str(temporary), str(current))
        except Exception:
            if os.path.lexists(str(temporary)):
                os.unlink(str(temporary))
            raise
    selected = current_version(prefix)
    if selected != version:
        raise ReleaseError(
            "activation did not select the requested version ({} != {})".format(
                selected, version
            )
        )
    return {
        "status": "PASS",
        "previous": previous,
        "current": selected,
        "path": str(path),
        "current_link": str(prefix / "current"),
    }


def rollback_release(prefix=DEFAULT_PREFIX, to=None, require_root=True):
    """Select an already verified release, defaulting to the preceding one."""
    prefix = _absolute_prefix(prefix)
    _require_root(require_root)
    listing = list_installed(prefix, verify=True, require_root_owner=require_root)
    current = listing["current"]
    if current is None:
        raise ReleaseError("no current release is activated")
    verified = [item for item in listing["releases"] if item["status"] == "PASS"]
    if to is None:
        versions = [item["version"] for item in verified]
        if current not in versions:
            raise ReleaseError("current release is not verified; refusing rollback")
        index = versions.index(current)
        if index == 0:
            raise ReleaseError("no earlier verified release is available")
        target = versions[index - 1]
    else:
        target = validate_version(to)
        if target not in [item["version"] for item in verified]:
            raise ReleaseError("rollback target is not an installed verified release: {}".format(target))
        if target == current:
            raise ReleaseError("rollback target is already current: {}".format(target))
    result = activate_release(
        prefix=prefix, version=target, require_root=require_root, verify=True
    )
    result["rolled_back_from"] = current
    result["rolled_back_to"] = target
    return result


def verify_release(prefix=DEFAULT_PREFIX, version=None, require_root_owner=False):
    path = resolve_version(
        prefix,
        version,
        require_root_owner=require_root_owner,
        verify=False,
    )
    report = inspect_installed(path, require_root_owner=require_root_owner)
    report["path"] = str(path)
    return report


def verify_prefix(prefix=DEFAULT_PREFIX, version=None, require_root_owner=True):
    """Verify parent permissions, the current link and the selected release."""
    prefix = _absolute_prefix(prefix)
    report = {
        "prefix": str(prefix),
        "errors": [],
        "current": None,
        "release": None,
    }
    for label, path in (
        ("prefix", prefix),
        ("versions", prefix / "versions"),
    ):
        try:
            status = os.lstat(str(path))
        except OSError as error:
            report["errors"].append("cannot inspect {}: {}".format(label, error))
            continue
        if os.path.islink(str(path)) or not stat.S_ISDIR(status.st_mode):
            report["errors"].append("{} is not a real directory".format(label))
        if status.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            report["errors"].append("{} is group/world-writable".format(label))
        if require_root_owner and status.st_uid != 0:
            report["errors"].append("{} is not root-owned (uid {})".format(label, status.st_uid))
    if require_root_owner:
        parent = prefix.parent
        try:
            status = os.lstat(str(parent))
        except OSError as error:
            report["errors"].append("cannot inspect parent directory: {}".format(error))
        else:
            if status.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
                report["errors"].append("parent directory is group/world-writable")
            if status.st_uid != 0:
                report["errors"].append("parent directory is not root-owned")
    try:
        current = current_version(prefix)
    except ReleaseError as error:
        report["errors"].append(str(error))
        current = None
    report["current"] = current
    if current is None:
        report["errors"].append("current symlink is missing")
    else:
        current_path = prefix / "current"
        try:
            status = os.lstat(str(current_path))
        except OSError as error:
            report["errors"].append("cannot inspect current symlink: {}".format(error))
        else:
            report["current_link"] = {
                "path": str(current_path),
                "target": os.readlink(str(current_path)),
                "uid": status.st_uid,
            }
            if not stat.S_ISLNK(status.st_mode):
                report["errors"].append("current is not a symlink")
            if require_root_owner and status.st_uid != 0:
                report["errors"].append(
                    "current symlink is not root-owned (uid {})".format(status.st_uid)
                )
        if version is not None and current != version:
            report["errors"].append(
                "current is {}, not the requested {}".format(current, version)
            )
    selected = version or current
    if selected is not None:
        try:
            release = verify_release(
                prefix,
                selected,
                require_root_owner=require_root_owner,
            )
        except ReleaseError as error:
            report["errors"].append(str(error))
        else:
            report["release"] = release
            if release["errors"]:
                report["errors"].append(
                    "release verification failed: {}".format("; ".join(release["errors"]))
                )
    report["ok"] = not report["errors"]
    report["status"] = "PASS" if report["ok"] else "FAIL"
    return report
