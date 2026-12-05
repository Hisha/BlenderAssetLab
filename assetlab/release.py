"""Deterministic release packages built from committed Git objects.

The builder never reads release payloads from the working tree. It resolves a
commit, reads the allowlisted blobs through ``git cat-file``, records a SHA-256
inventory, and writes a reproducible gzip tar archive plus a sidecar manifest.

The manifest is only an integrity description. A manifest received from an
untrusted channel is not authentic merely because its checksums are
self-consistent; the installer accepts an owner-supplied manifest digest as the
trust anchor.
"""

import gzip
import hashlib
import io
import json
import os
import posixpath
import re
import secrets
import stat
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .environment import BLENDER_REQUIRED

RELEASE_SCHEMA = "blenderassetlab.release.v1"
MANIFEST_NAME = "RELEASE_MANIFEST.json"
DEFAULT_ALLOWLIST = (
    "VERSION",
    "README.md",
    "AGENTS.md",
    "CHANGELOG.md",
    "assetlab",
    "references",
    "tests",
    "documentation",
)
DEFAULT_OUTPUT_DIR = Path("output") / "releases"

MAX_FILES = 5000
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
MAX_PATH_LENGTH = 512

_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_TAG = re.compile(r"^[A-Za-z0-9._/-]+$")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]+$")


class ReleaseError(ValueError):
    """A release package, manifest or installed tree is invalid."""


def validate_version(value):
    """Return a strict ``major.minor.patch`` version or raise."""
    if not isinstance(value, str) or not _VERSION.match(value):
        raise ReleaseError("invalid release version: {!r}".format(value))
    return value


def version_key(value):
    """Return a numerically sortable version tuple."""
    validate_version(value)
    return tuple(int(part) for part in value.split("."))


def safe_relative_path(value, label="path"):
    """Validate an archive or inventory path relative to the release root."""
    if not isinstance(value, str) or not value:
        raise ReleaseError("empty {} is not allowed".format(label))
    if len(value) > MAX_PATH_LENGTH:
        raise ReleaseError("{} is too long: {!r}".format(label, value[:80]))
    if value.startswith("/") or posixpath.isabs(value):
        raise ReleaseError("absolute {} is not allowed: {!r}".format(label, value))
    if "\\" in value:
        raise ReleaseError("backslash in {} is not allowed: {!r}".format(label, value))
    if any(character in value for character in ("\0", "\n", "\r")):
        raise ReleaseError("control character in {}: {!r}".format(label, value))
    if value.endswith("/"):
        raise ReleaseError("directory suffix in {} is not allowed: {!r}".format(label, value))
    if value != posixpath.normpath(value):
        raise ReleaseError("non-canonical {} is not allowed: {!r}".format(label, value))
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ReleaseError("unsafe {} component: {!r}".format(label, value))
    return value


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    try:
        with open(str(path), "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as error:
        raise ReleaseError("cannot read {}: {}".format(path, error))
    return digest.hexdigest()


def content_digest(files):
    """Digest the inventory independently of file ordering or JSON layout."""
    digest = hashlib.sha256()
    for item in sorted(files, key=lambda entry: entry["path"]):
        digest.update(item["path"].encode("utf-8"))
        digest.update(b"\0")
        digest.update(bytes.fromhex(item["sha256"]))
        digest.update(b"\0")
    return digest.hexdigest()


def _git(repository_root, arguments, binary=True, timeout=120):
    command = ["git", "-C", str(repository_root)] + list(arguments)
    try:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ReleaseError("git command failed: {}".format(error))
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", "replace").strip()
        raise ReleaseError(
            "git {} failed ({}): {}".format(" ".join(arguments), result.returncode, message)
        )
    return result.stdout if binary else result.stdout.decode("utf-8", "replace")


def resolve_commit(repository_root, reference):
    """Resolve any Git revision to a full commit id."""
    output = _git(repository_root, ["rev-parse", "--verify", "--quiet", reference + "^{commit}"], False)
    commit = output.strip()
    if not _COMMIT.match(commit):
        raise ReleaseError("reference does not resolve to a commit: {!r}".format(reference))
    return commit


def resolve_tag(repository_root, tag):
    """Resolve an existing Git tag to a full commit id."""
    if not isinstance(tag, str) or not tag or not _TAG.match(tag) or ".." in tag.split("/"):
        raise ReleaseError("invalid tag name: {!r}".format(tag))
    return resolve_commit(repository_root, "refs/tags/" + tag)


def commit_time(repository_root, commit):
    output = _git(repository_root, ["show", "-s", "--format=%ct", commit], False).strip()
    try:
        return int(output)
    except ValueError:
        raise ReleaseError("cannot read commit time for {}".format(commit))


def _allowed(path, allowlist):
    first = path.split("/", 1)[0]
    return first in allowlist or path in allowlist


def collect_git_files(repository_root, commit, allowlist=DEFAULT_ALLOWLIST):
    """Return allowlisted regular-file blobs from one commit.

    Symlinks, submodules, trees and every non-regular entry are rejected when
    selected by the allowlist. Unselected repository content is not read.
    """
    if not _COMMIT.match(commit):
        raise ReleaseError("invalid commit: {!r}".format(commit))
    allowlist = tuple(allowlist)
    for entry in allowlist:
        safe_relative_path(entry, "allowlist entry")
    raw = _git(repository_root, ["ls-tree", "-r", "-z", commit])
    selected = []
    seen = set()
    for record in raw.split(b"\0"):
        if not record:
            continue
        try:
            header, raw_path = record.split(b"\t", 1)
            mode, kind, oid = header.decode("ascii").split(" ")
            path = raw_path.decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            raise ReleaseError("cannot parse git tree entry")
        if not _allowed(path, allowlist):
            continue
        path = safe_relative_path(path, "git path")
        if path in seen:
            raise ReleaseError("duplicate git path: {}".format(path))
        seen.add(path)
        if kind != "blob" or mode not in ("100644", "100755"):
            raise ReleaseError(
                "unsupported Git entry for {}: mode={} type={} (symlinks and "
                "submodules are not allowed)".format(path, mode, kind)
            )
        if not re.match(r"^[0-9a-f]{40,64}$", oid):
            raise ReleaseError("invalid Git object id for {}".format(path))
        data = _git(repository_root, ["cat-file", "blob", oid])
        if len(data) > MAX_FILE_BYTES:
            raise ReleaseError("file is too large: {}".format(path))
        selected.append({"path": path, "data": data, "mode": "0644"})
    if not selected:
        raise ReleaseError("no allowlisted files found at {}".format(commit))
    if len(selected) > MAX_FILES:
        raise ReleaseError("release contains too many files")
    total = sum(len(item["data"]) for item in selected)
    if total > MAX_TOTAL_BYTES:
        raise ReleaseError("release payload is too large")
    selected.sort(key=lambda item: item["path"])
    return selected


def _tar_info(name, mode, size, mtime, directory=False):
    info = tarfile.TarInfo(name)
    info.mode = mode
    info.uid = 0
    info.gid = 0
    info.uname = ""
    info.gname = ""
    info.mtime = mtime
    info.size = 0 if directory else size
    info.type = tarfile.DIRTYPE if directory else tarfile.REGTYPE
    return info


def _write_archive(entries, destination, mtime):
    directories = set()
    for item in entries:
        parts = item["path"].split("/")[:-1]
        for index in range(1, len(parts) + 1):
            directories.add("/".join(parts[:index]))
    with open(str(destination), "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=9) as compressed:
            with tarfile.open(
                fileobj=compressed,
                mode="w",
                format=tarfile.PAX_FORMAT,
                encoding="utf-8",
            ) as archive:
                for name in sorted(directories):
                    archive.addfile(_tar_info(name, 0o755, 0, mtime, directory=True))
                for item in entries:
                    info = _tar_info(item["path"], 0o644, len(item["data"]), mtime)
                    archive.addfile(info, io.BytesIO(item["data"]))


def _atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(".{}.{}.tmp".format(path.name, secrets.token_hex(6)))
    try:
        with open(str(temporary), "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if path.exists():
            if path.read_bytes() != data:
                raise ReleaseError(
                    "refusing to overwrite existing release artifact with different "
                    "contents: {}".format(path)
                )
            temporary.unlink()
            return path
        os.replace(str(temporary), str(path))
    finally:
        if temporary.exists():
            temporary.unlink()
    return path


def _manifest_document(entries, version, commit, commit_time_value, tag, archive_path, allowlist):
    files = []
    total = 0
    for item in entries:
        digest = sha256_bytes(item["data"])
        files.append(
            {
                "path": item["path"],
                "sha256": digest,
                "size": len(item["data"]),
                "mode": item["mode"],
            }
        )
        total += len(item["data"])
    files.sort(key=lambda entry: entry["path"])
    archive_size = archive_path.stat().st_size
    return {
        "schema": RELEASE_SCHEMA,
        "toolkit_version": version,
        "tag": tag,
        "commit": commit,
        "commit_time_utc": datetime.fromtimestamp(commit_time_value, timezone.utc).isoformat(),
        "blender_required": BLENDER_REQUIRED,
        "allowlist": list(allowlist),
        "archive": {
            "filename": archive_path.name,
            "sha256": sha256_file(archive_path),
            "size": archive_size,
        },
        "file_count": len(files),
        "total_bytes": total,
        "content_digest_sha256": content_digest(files),
        "files": files,
    }


def build_release(
    repository_root,
    reference,
    output_dir=None,
    tag=None,
    allowlist=DEFAULT_ALLOWLIST,
    expected_version=None,
):
    """Build a deterministic archive and manifest from committed Git objects.

    ``reference`` may be a commit, branch or tag. When ``tag`` is supplied it
    must resolve to the same commit. The working tree is not consulted.
    """
    repository_root = Path(repository_root).resolve()
    output_dir = Path(output_dir) if output_dir is not None else repository_root / DEFAULT_OUTPUT_DIR
    commit = resolve_commit(repository_root, reference)
    if tag is not None:
        tag_commit = resolve_tag(repository_root, tag)
        if tag_commit != commit:
            raise ReleaseError(
                "tag {} resolves to {}, not {}".format(tag, tag_commit, commit)
            )
    entries = collect_git_files(repository_root, commit, allowlist)
    version_entry = next((item for item in entries if item["path"] == "VERSION"), None)
    if version_entry is None:
        raise ReleaseError("VERSION is missing from the committed release")
    try:
        version = version_entry["data"].decode("utf-8").strip()
    except UnicodeDecodeError:
        raise ReleaseError("VERSION is not UTF-8")
    validate_version(version)
    if expected_version is not None and version != expected_version:
        raise ReleaseError(
            "VERSION is {}, not the expected {}".format(version, expected_version)
        )
    if version_entry["data"].decode("utf-8").strip() != version or len(version.split()) != 1:
        raise ReleaseError("VERSION must contain exactly one non-empty line")

    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_dir / "blenderassetlab-{}.tar.gz".format(version)
    manifest_path = output_dir / "blenderassetlab-{}.manifest.json".format(version)
    mtime = commit_time(repository_root, commit)

    with tempfile.TemporaryDirectory(prefix="bal-release-", dir=str(output_dir)) as temporary:
        temporary_archive = Path(temporary) / archive_path.name
        _write_archive(entries, temporary_archive, mtime)
        manifest = _manifest_document(
            entries, version, commit, mtime, tag, temporary_archive, allowlist
        )
        archive_bytes = temporary_archive.read_bytes()
        manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
        _atomic_write(archive_path, archive_bytes)
        _atomic_write(manifest_path, manifest_bytes)

    loaded = load_manifest(manifest_path)
    verify_archive(
        archive_path,
        loaded,
        expected_manifest_sha256=sha256_file(manifest_path),
        manifest_path=manifest_path,
    )
    return {
        "archive": str(archive_path),
        "manifest": str(manifest_path),
        "manifest_sha256": sha256_file(manifest_path),
        "archive_sha256": loaded["archive"]["sha256"],
        "version": version,
        "commit": commit,
        "file_count": loaded["file_count"],
        "content_digest_sha256": loaded["content_digest_sha256"],
    }


def load_manifest(path):
    """Read and strictly validate a release manifest."""
    path = Path(path)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ReleaseError("cannot read manifest {}: {}".format(path, error))
    except json.JSONDecodeError as error:
        raise ReleaseError("invalid manifest JSON {}: {}".format(path, error))
    if not isinstance(document, dict):
        raise ReleaseError("manifest must be a JSON object")
    if document.get("schema") != RELEASE_SCHEMA:
        raise ReleaseError("unsupported manifest schema: {!r}".format(document.get("schema")))
    validate_version(document.get("toolkit_version"))
    commit = document.get("commit")
    if not isinstance(commit, str) or not _COMMIT.match(commit):
        raise ReleaseError("manifest commit is invalid")
    tag = document.get("tag")
    if tag is not None and (not isinstance(tag, str) or not _TAG.match(tag) or ".." in tag.split("/")):
        raise ReleaseError("manifest tag is invalid")
    if document.get("blender_required") != BLENDER_REQUIRED:
        raise ReleaseError(
            "manifest requires Blender {}, expected {}".format(
                document.get("blender_required"), BLENDER_REQUIRED
            )
        )
    allowlist = document.get("allowlist")
    if not isinstance(allowlist, list) or not allowlist:
        raise ReleaseError("manifest allowlist is invalid")
    for entry in allowlist:
        safe_relative_path(entry, "allowlist entry")

    archive = document.get("archive")
    if not isinstance(archive, dict):
        raise ReleaseError("manifest archive metadata is missing")
    filename = archive.get("filename")
    if not isinstance(filename, str) or not _SAFE_NAME.match(filename):
        raise ReleaseError("invalid archive filename: {!r}".format(filename))
    archive_sha = archive.get("sha256")
    if not isinstance(archive_sha, str) or not _SHA256.match(archive_sha):
        raise ReleaseError("invalid archive SHA-256")
    archive_size = archive.get("size")
    if isinstance(archive_size, bool) or not isinstance(archive_size, int) or archive_size <= 0:
        raise ReleaseError("invalid archive size")

    files = document.get("files")
    if not isinstance(files, list) or not files:
        raise ReleaseError("manifest file inventory is missing")
    if len(files) > MAX_FILES:
        raise ReleaseError("manifest contains too many files")
    seen = set()
    normalised = []
    total = 0
    for item in files:
        if not isinstance(item, dict):
            raise ReleaseError("manifest file entry must be an object")
        path_value = safe_relative_path(item.get("path"))
        if path_value == MANIFEST_NAME:
            raise ReleaseError("manifest file must not be part of its own inventory")
        if not _allowed(path_value, allowlist):
            raise ReleaseError("inventory path is outside the release allowlist: {}".format(path_value))
        if path_value in seen:
            raise ReleaseError("duplicate inventory path: {}".format(path_value))
        seen.add(path_value)
        digest = item.get("sha256")
        if not isinstance(digest, str) or not _SHA256.match(digest):
            raise ReleaseError("invalid file SHA-256 for {}".format(path_value))
        size = item.get("size")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0 or size > MAX_FILE_BYTES:
            raise ReleaseError("invalid file size for {}".format(path_value))
        mode = item.get("mode")
        if mode != "0644":
            raise ReleaseError("invalid file mode for {}: {!r}".format(path_value, mode))
        total += size
        normalised.append({"path": path_value, "sha256": digest, "size": size, "mode": mode})
    if total > MAX_TOTAL_BYTES:
        raise ReleaseError("manifest payload is too large")
    if document.get("file_count") != len(normalised):
        raise ReleaseError("manifest file_count does not match the inventory")
    if document.get("total_bytes") != total:
        raise ReleaseError("manifest total_bytes does not match the inventory")
    if document.get("content_digest_sha256") != content_digest(normalised):
        raise ReleaseError("manifest content digest does not match the inventory")
    document = dict(document)
    document["files"] = normalised
    return document


def _bounded_list(values):
    values = list(values)
    if len(values) <= 10:
        return values
    return values[:10] + ["... {} more".format(len(values) - 10)]


def verify_archive(
    archive_path,
    manifest,
    expected_manifest_sha256=None,
    expected_archive_sha256=None,
    manifest_path=None,
):
    """Validate an archive against an already parsed manifest.

    Returns a report. Every manifest file must appear exactly once, every
    archive file must be expected, and no links, devices or unsafe paths are
    accepted.
    """
    archive_path = Path(archive_path)
    if expected_manifest_sha256 is not None:
        if manifest_path is None:
            raise ReleaseError("trusted manifest digest requires a manifest path")
        actual_manifest_digest = sha256_file(manifest_path)
        if actual_manifest_digest != expected_manifest_sha256:
            raise ReleaseError(
                "manifest SHA-256 does not match the trusted value ({} != {})".format(
                    actual_manifest_digest, expected_manifest_sha256
                )
            )
    archive_sha = sha256_file(archive_path)
    expected_archive = manifest["archive"]["sha256"]
    if archive_sha != expected_archive:
        raise ReleaseError(
            "archive SHA-256 does not match the manifest ({} != {})".format(
                archive_sha, expected_archive
            )
        )
    if expected_archive_sha256 is not None and archive_sha != expected_archive_sha256:
        raise ReleaseError(
            "archive SHA-256 does not match the trusted value ({} != {})".format(
                archive_sha, expected_archive_sha256
            )
        )
    if archive_path.stat().st_size != manifest["archive"]["size"]:
        raise ReleaseError("archive size does not match the manifest")

    expected = {item["path"]: item for item in manifest["files"]}
    actual = {}
    directories = set()
    all_names = set()
    total = 0
    try:
        with tarfile.open(str(archive_path), mode="r:gz") as archive:
            members = archive.getmembers()
            if len(members) > MAX_FILES * 2:
                raise ReleaseError("archive contains too many entries")
            for member in members:
                if member.issym() or member.islnk():
                    raise ReleaseError("archive contains a link entry: {}".format(member.name))
                if not (member.isdir() or member.isreg()) or member.issparse():
                    raise ReleaseError("archive contains a special entry: {}".format(member.name))
                if member.name in ("", ".", "./"):
                    raise ReleaseError("archive contains an empty root entry")
                relative = safe_relative_path(member.name.rstrip("/"), "archive path")
                if relative == MANIFEST_NAME:
                    raise ReleaseError("archive must not contain {}".format(MANIFEST_NAME))
                if relative in all_names:
                    raise ReleaseError("duplicate archive entry: {}".format(relative))
                all_names.add(relative)
                if member.isdir():
                    directories.add(relative)
                    continue
                if member.size > MAX_FILE_BYTES:
                    raise ReleaseError("archive file is too large: {}".format(relative))
                if relative not in expected:
                    raise ReleaseError("unexpected archive file: {}".format(relative))
                handle = archive.extractfile(member)
                if handle is None:
                    raise ReleaseError("cannot read archive file: {}".format(relative))
                data = handle.read()
                if len(data) != member.size:
                    raise ReleaseError("truncated archive file: {}".format(relative))
                total += len(data)
                if total > MAX_TOTAL_BYTES:
                    raise ReleaseError("archive payload is too large")
                digest = sha256_bytes(data)
                if digest != expected[relative]["sha256"]:
                    raise ReleaseError("archive file hash mismatch: {}".format(relative))
                if len(data) != expected[relative]["size"]:
                    raise ReleaseError("archive file size mismatch: {}".format(relative))
                actual[relative] = {"sha256": digest, "size": len(data)}
    except (OSError, tarfile.TarError) as error:
        raise ReleaseError("cannot read archive {}: {}".format(archive_path, error))
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    if missing:
        raise ReleaseError("archive is missing files: {}".format(_bounded_list(missing)))
    if extra:
        raise ReleaseError("archive contains extra files: {}".format(_bounded_list(extra)))
    version_entry = actual.get("VERSION")
    if version_entry is None:
        raise ReleaseError("archive does not contain VERSION")
    with tarfile.open(str(archive_path), mode="r:gz") as archive:
        member = archive.getmember("VERSION")
        version = archive.extractfile(member).read().decode("utf-8").strip()
    if version != manifest["toolkit_version"]:
        raise ReleaseError(
            "archive VERSION {} does not match manifest {}".format(
                version, manifest["toolkit_version"]
            )
        )
    return {
        "archive": str(archive_path),
        "sha256": archive_sha,
        "size": archive_path.stat().st_size,
        "file_count": len(actual),
        "total_bytes": total,
        "content_digest_sha256": content_digest(
            [{"path": path, "sha256": item["sha256"]} for path, item in actual.items()]
        ),
        "directories": len(directories),
    }


def extract_archive(archive_path, destination, manifest):
    """Extract an already verified archive without links or path escapes."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(str(archive_path), mode="r:gz") as archive:
            for member in archive.getmembers():
                if member.issym() or member.islnk():
                    raise ReleaseError("archive contains a link entry: {}".format(member.name))
                if not (member.isdir() or member.isreg()) or member.issparse():
                    raise ReleaseError("archive contains a special entry: {}".format(member.name))
                relative = safe_relative_path(member.name.rstrip("/"), "archive path")
                if relative == MANIFEST_NAME:
                    raise ReleaseError("archive must not contain {}".format(MANIFEST_NAME))
                target = destination / relative
                parent = target.parent
                os.makedirs(str(parent), mode=0o755, exist_ok=True)
                if member.isdir():
                    if target.exists() and not target.is_dir():
                        raise ReleaseError("archive directory conflicts with a file: {}".format(relative))
                    os.makedirs(str(target), mode=0o755, exist_ok=True)
                    os.chmod(str(target), 0o755)
                    continue
                data = archive.extractfile(member).read()
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
                if hasattr(os, "O_NOFOLLOW"):
                    flags |= os.O_NOFOLLOW
                descriptor = os.open(str(target), flags, 0o644)
                try:
                    with os.fdopen(descriptor, "wb") as handle:
                        handle.write(data)
                finally:
                    os.chmod(str(target), 0o644)
    except (OSError, tarfile.TarError) as error:
        raise ReleaseError("cannot extract archive: {}".format(error))
    return {
        "destination": str(destination),
        "file_count": len(manifest["files"]),
        "content_digest_sha256": manifest["content_digest_sha256"],
    }


def _walk_release(root, manifest):
    """Collect actual files and directories while rejecting links/specials."""
    root = Path(root)
    errors = []
    files = {}
    directories = set()
    owners = set()
    for current, dirnames, filenames in os.walk(str(root), followlinks=False):
        dirnames.sort()
        filenames.sort()
        current_path = Path(current)
        relative_dir = current_path.relative_to(root).as_posix()
        if relative_dir != ".":
            directories.add(relative_dir)
        for name in list(dirnames):
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                errors.append("symlink directory: {}".format(relative))
                dirnames.remove(name)
                continue
            mode = os.lstat(str(path)).st_mode
            owners.add(os.lstat(str(path)).st_uid)
            if mode & (stat.S_IWGRP | stat.S_IWOTH):
                errors.append("group/world-writable directory: {}".format(relative))
        for name in filenames:
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                errors.append("symlink file: {}".format(relative))
                continue
            status = os.lstat(str(path))
            owners.add(status.st_uid)
            if not stat.S_ISREG(status.st_mode):
                errors.append("special file: {}".format(relative))
                continue
            if status.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
                errors.append("group/world-writable file: {}".format(relative))
            if relative == MANIFEST_NAME:
                continue
            if status.st_size > MAX_FILE_BYTES:
                errors.append("file is too large: {}".format(relative))
                continue
            digest = hashlib.sha256()
            with open(str(path), "rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            files[relative] = {"sha256": digest.hexdigest(), "size": status.st_size}
    expected = {item["path"]: item for item in manifest["files"]}
    missing = sorted(set(expected) - set(files))
    extra = sorted(set(files) - set(expected))
    for path in missing:
        errors.append("missing file: {}".format(path))
    for path in extra:
        errors.append("unexpected file: {}".format(path))
    expected_directories = set()
    for path in expected:
        parts = path.split("/")[:-1]
        for index in range(1, len(parts) + 1):
            expected_directories.add("/".join(parts[:index]))
    for path in sorted(directories - expected_directories):
        errors.append("unexpected directory: {}".format(path))
    for path in sorted(expected_directories - directories):
        errors.append("missing directory: {}".format(path))
    actual_files = [
        {"path": path, "sha256": item["sha256"], "size": item["size"]}
        for path, item in files.items()
        if path in expected
    ]
    for path in sorted(set(expected) & set(files)):
        if files[path]["sha256"] != expected[path]["sha256"]:
            errors.append("file hash mismatch: {}".format(path))
        if files[path]["size"] != expected[path]["size"]:
            errors.append("file size mismatch: {}".format(path))
    actual_digest = content_digest(actual_files)
    if actual_digest != manifest["content_digest_sha256"]:
        errors.append("installed content digest does not match the manifest")
    version_path = root / "VERSION"
    if version_path.is_file() and not version_path.is_symlink():
        try:
            version = version_path.read_text(encoding="utf-8").strip()
        except OSError as error:
            errors.append("cannot read VERSION: {}".format(error))
        else:
            if version != manifest["toolkit_version"]:
                errors.append(
                    "VERSION {} does not match manifest {}".format(
                        version, manifest["toolkit_version"]
                    )
                )
    else:
        errors.append("VERSION is missing")
    manifest_path = root / MANIFEST_NAME
    if not manifest_path.is_file() or manifest_path.is_symlink():
        errors.append("{} is missing".format(MANIFEST_NAME))
    else:
        status = os.lstat(str(manifest_path))
        owners.add(status.st_uid)
        if status.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            errors.append("group/world-writable manifest")
    return {
        "root": str(root),
        "files": files,
        "directories": directories,
        "errors": errors,
        "owners": sorted(owners),
        "content_digest_sha256": actual_digest,
    }


def inspect_installed(root, manifest=None, require_root_owner=False):
    """Inspect an installed release and return a detailed report."""
    root = Path(root)
    if not root.is_dir() or root.is_symlink():
        raise ReleaseError("release directory is missing or unsafe: {}".format(root))
    if manifest is None:
        manifest_path = root / MANIFEST_NAME
        manifest = load_manifest(manifest_path)
    root_status = os.lstat(str(root))
    report = {
        "root": str(root),
        "version": manifest["toolkit_version"],
        "commit": manifest["commit"],
        "file_count": manifest["file_count"],
        "content_digest_sha256": manifest["content_digest_sha256"],
        "archive_sha256": manifest["archive"]["sha256"],
        "errors": [],
        "owners": [],
    }
    if root_status.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        report["errors"].append("group/world-writable release directory")
    try:
        walk = _walk_release(root, manifest)
    except OSError as error:
        report["errors"].append("cannot inspect release: {}".format(error))
        return report
    report["errors"] = report["errors"] + walk["errors"]
    report["owners"] = sorted(set(walk["owners"]) | {root_status.st_uid})
    if require_root_owner:
        for owner in report["owners"]:
            if owner != 0:
                report["errors"].append(
                    "release is not root-owned (uid {})".format(owner)
                )
                break
    report["ok"] = not report["errors"]
    report["status"] = "PASS" if report["ok"] else "FAIL"
    return report


def verify_installed(root, manifest=None, require_root_owner=False):
    """Verify an installed release and raise on any integrity problem."""
    report = inspect_installed(root, manifest=manifest, require_root_owner=require_root_owner)
    if report["errors"]:
        raise ReleaseError(
            "installed release verification failed: {}".format(
                "; ".join(_bounded_list(report["errors"]))
            )
        )
    return report


REMOTE_VERIFY_SCRIPT = r"""
import hashlib, json, os, re, stat, sys

VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")

def fail(message):
    print(json.dumps({"ok": False, "errors": [message]}))
    sys.exit(1)

root = os.path.abspath(sys.argv[1])
require_root = "--require-root-owner" in sys.argv[2:]
require_current = "--require-current" in sys.argv[2:]
prefix = None
if "--prefix" in sys.argv[2:]:
    position = sys.argv.index("--prefix")
    if position + 1 >= len(sys.argv):
        fail("--prefix requires a value")
    prefix = os.path.abspath(sys.argv[position + 1])
manifest_path = os.path.join(root, "RELEASE_MANIFEST.json")
try:
    with open(manifest_path, "rb") as handle:
        manifest_bytes = handle.read()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
except Exception as error:
    fail("cannot read manifest: %s" % error)
manifest_sha256 = hashlib.sha256(manifest_bytes).hexdigest()
expected = {}
for item in manifest.get("files", []):
    expected[item["path"]] = item
errors = []
directories = set()
owners = set()
actual = {}
try:
    root_status = os.lstat(root)
except OSError as error:
    fail("cannot inspect release root: %s" % error)
owners.add(root_status.st_uid)
if not stat.S_ISDIR(root_status.st_mode) or os.path.islink(root):
    errors.append("release root is not a real directory")
if root_status.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
    errors.append("group/world-writable release root")
for current, dirnames, filenames in os.walk(root, followlinks=False):
    dirnames.sort()
    filenames.sort()
    relative_dir = os.path.relpath(current, root).replace(os.sep, "/")
    if relative_dir != ".":
        directories.add(relative_dir)
    for name in list(dirnames):
        path = os.path.join(current, name)
        relative = os.path.relpath(path, root).replace(os.sep, "/")
        if os.path.islink(path):
            errors.append("symlink directory: " + relative)
            dirnames.remove(name)
            continue
        status = os.lstat(path)
        owners.add(status.st_uid)
        if status.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            errors.append("group/world-writable directory: " + relative)
    for name in filenames:
        path = os.path.join(current, name)
        relative = os.path.relpath(path, root).replace(os.sep, "/")
        if os.path.islink(path):
            errors.append("symlink file: " + relative)
            continue
        status = os.lstat(path)
        owners.add(status.st_uid)
        if not stat.S_ISREG(status.st_mode):
            errors.append("special file: " + relative)
            continue
        if status.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            errors.append("group/world-writable file: " + relative)
        if relative == "RELEASE_MANIFEST.json":
            continue
        try:
            with open(path, "rb") as handle:
                data = handle.read()
        except Exception as error:
            errors.append("cannot read %s: %s" % (relative, error))
            continue
        actual[relative] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
for path in sorted(set(expected) - set(actual)):
    errors.append("missing file: " + path)
for path in sorted(set(actual) - set(expected)):
    errors.append("unexpected file: " + path)
for path in sorted(set(expected) & set(actual)):
    if expected[path].get("sha256") != actual[path]["sha256"]:
        errors.append("file hash mismatch: " + path)
    if expected[path].get("size") != actual[path]["size"]:
        errors.append("file size mismatch: " + path)
expected_directories = set()
for path in expected:
    parts = path.split("/")[:-1]
    for index in range(1, len(parts) + 1):
        expected_directories.add("/".join(parts[:index]))
for path in sorted(directories - expected_directories):
    errors.append("unexpected directory: " + path)
for path in sorted(expected_directories - directories):
    errors.append("missing directory: " + path)
digest = hashlib.sha256()
for path in sorted(actual):
    digest.update(path.encode("utf-8"))
    digest.update(b"\0")
    digest.update(bytes.fromhex(actual[path]["sha256"]))
    digest.update(b"\0")
if digest.hexdigest() != manifest.get("content_digest_sha256"):
    errors.append("installed content digest does not match the manifest")
version_path = os.path.join(root, "VERSION")
try:
    with open(version_path, "r", encoding="utf-8") as handle:
        version = handle.read().strip()
    if version != manifest.get("toolkit_version"):
        errors.append("VERSION does not match the manifest")
except Exception as error:
    errors.append("cannot read VERSION: %s" % error)
if not os.path.isfile(manifest_path) or os.path.islink(manifest_path):
    errors.append("manifest is missing")
else:
    status = os.lstat(manifest_path)
    owners.add(status.st_uid)
    if status.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        errors.append("group/world-writable manifest")
prefix_report = None
if prefix is not None:
    prefix_report = {}
    for label, path in (("prefix", prefix), ("versions", os.path.join(prefix, "versions"))):
        try:
            status = os.lstat(path)
        except OSError as error:
            errors.append("cannot inspect %s: %s" % (label, error))
            continue
        owners.add(status.st_uid)
        prefix_report[label] = {"mode": stat.S_IMODE(status.st_mode), "uid": status.st_uid}
        if not stat.S_ISDIR(status.st_mode) or os.path.islink(path):
            errors.append("%s is not a real directory" % label)
        if status.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            errors.append("group/world-writable %s" % label)
    if require_root:
        parent = os.path.dirname(prefix)
        try:
            status = os.lstat(parent)
        except OSError as error:
            errors.append("cannot inspect deployment parent: %s" % error)
        else:
            owners.add(status.st_uid)
            if not stat.S_ISDIR(status.st_mode) or os.path.islink(parent):
                errors.append("deployment parent is not a real directory")
            if status.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
                errors.append("group/world-writable deployment parent")
    current = os.path.join(prefix, "current")
    if os.path.lexists(current):
        if not os.path.islink(current):
            errors.append("current is not a symlink")
        else:
            target = os.readlink(current)
            expected_target = "versions/" + manifest.get("toolkit_version", "")
            prefix_report["current"] = target
            parts = target.split("/")
            if (
                len(parts) != 2
                or parts[0] != "versions"
                or not VERSION.match(parts[1])
            ):
                errors.append("current has an unsafe target: %s" % target)
            elif not os.path.isdir(os.path.join(prefix, target)):
                errors.append("current target is missing")
            if require_current and target != expected_target:
                errors.append("current does not point to the verified version")
            try:
                owners.add(os.lstat(current).st_uid)
            except OSError as error:
                errors.append("cannot inspect current: %s" % error)
if require_root:
    for owner in sorted(owners):
        if owner != 0:
            errors.append("release is not root-owned (uid %d)" % owner)
            break
print(json.dumps({
    "ok": not errors,
    "errors": errors,
    "version": manifest.get("toolkit_version"),
    "commit": manifest.get("commit"),
    "file_count": len(actual),
    "content_digest_sha256": digest.hexdigest(),
    "archive_sha256": manifest.get("archive", {}).get("sha256"),
    "manifest_sha256": manifest_sha256,
    "owners": sorted(owners),
    "prefix": prefix_report,
}))
sys.exit(0 if not errors else 1)
"""
