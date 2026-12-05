#!/usr/bin/env python3
"""Build, verify, and safely extract an allowlisted BAL worker-code snapshot."""

import argparse
import hashlib
import json
import os
import stat
import sys
import tarfile
from pathlib import Path, PurePosixPath


ALLOWLIST = (
    "VERSION",
    "assetlab/__init__.py", "assetlab/deployment.py", "assetlab/environment.py",
    "assetlab/paths.py", "assetlab/release.py", "assetlab/version.py",
    "assetlab/worker_artifacts.py", "assetlab/worker_config.py",
    "assetlab/worker_executor.py", "assetlab/worker_jobs.py", "assetlab/worker_service.py",
    "scripts/bal_worker.py", "scripts/bal_worker_cleanup.py",
    "scripts/bal_sandbox_bootstrap.py", "scripts/bal_sandbox_runner.py",
    "config/worker.example.json", "deployment/blenderassetlab-worker.service",
)


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def digest_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""): digest.update(block)
    return digest.hexdigest()


def safe_name(name):
    path = PurePosixPath(name)
    if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError("unsafe snapshot path: {!r}".format(name))
    return path.as_posix()


def source_files(root):
    result = []
    for name in ALLOWLIST:
        path = root / name
        status = os.lstat(str(path))
        if stat.S_ISLNK(status.st_mode) or not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
            raise ValueError("allowlisted source is not a safe regular file: {}".format(name))
        data = path.read_bytes()
        result.append((name, path, data, status.st_mode & 0o777))
    return result


def build(root, destination, version):
    if destination.exists(): raise ValueError("destination already exists: {}".format(destination))
    destination.mkdir(parents=True, mode=0o700)
    archive = destination / "blenderassetlab-worker-code-{}.tar".format(version)
    files = source_files(root)
    with tarfile.open(str(archive), "w", format=tarfile.PAX_FORMAT) as bundle:
        for name, _, data, mode in files:
            info = tarfile.TarInfo(name)
            info.size = len(data); info.mode = 0o755 if mode & 0o111 else 0o644
            info.uid = info.gid = 0; info.uname = info.gname = "root"; info.mtime = 0
            import io
            bundle.addfile(info, io.BytesIO(data))
    document = {
        "schema": "blenderassetlab.worker-code-inventory.v1", "service_code_version": version,
        "archive": archive.name, "archive_sha256": digest_file(archive),
        "files": [{"path": name, "size": len(data), "sha256": digest_bytes(data),
                   "mode": "0755" if mode & 0o111 else "0644"}
                  for name, _, data, mode in files],
    }
    inventory = destination / "blenderassetlab-worker-code-{}.inventory.json".format(version)
    inventory.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"archive": str(archive), "inventory": str(inventory),
            "inventory_sha256": digest_file(inventory), "file_count": len(files)}


def verify(archive, inventory, extract=None):
    document = json.loads(inventory.read_text(encoding="utf-8"))
    if document.get("schema") != "blenderassetlab.worker-code-inventory.v1":
        raise ValueError("unsupported inventory schema")
    if archive.name != document.get("archive") or digest_file(archive) != document.get("archive_sha256"):
        raise ValueError("archive identity does not match inventory")
    expected = {safe_name(item["path"]): item for item in document.get("files", [])}
    if set(expected) != set(ALLOWLIST): raise ValueError("inventory does not exactly match service allowlist")
    if extract is not None and extract.exists(): raise ValueError("extract destination already exists")
    if extract is not None: extract.mkdir(parents=True, mode=0o700)
    seen = set()
    try:
        with tarfile.open(str(archive), "r:") as bundle:
            for member in bundle:
                name = safe_name(member.name)
                if name in seen or name not in expected or not member.isfile() or member.islnk() or member.issym():
                    raise ValueError("unsafe or unexpected archive member: {}".format(name))
                source = bundle.extractfile(member)
                if source is None: raise ValueError("unreadable member: {}".format(name))
                data = source.read(); item = expected[name]
                if len(data) != item["size"] or digest_bytes(data) != item["sha256"]:
                    raise ValueError("member identity mismatch: {}".format(name))
                seen.add(name)
                if extract is not None:
                    target = extract.joinpath(*PurePosixPath(name).parts)
                    target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
                    descriptor = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                                         getattr(os, "O_NOFOLLOW", 0), int(item["mode"], 8))
                    with os.fdopen(descriptor, "wb") as handle: handle.write(data)
        if seen != set(expected): raise ValueError("archive is missing allowlisted files")
    except Exception:
        if extract is not None:
            import shutil
            shutil.rmtree(str(extract), ignore_errors=True)
        raise
    return {"status": "PASS", "service_code_version": document["service_code_version"],
            "archive_sha256": document["archive_sha256"], "inventory_sha256": digest_file(inventory),
            "file_count": len(seen), "extracted_to": str(extract) if extract else None}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("build"); create.add_argument("--source", required=True)
    create.add_argument("--destination", required=True); create.add_argument("--version", required=True)
    check = sub.add_parser("verify"); check.add_argument("--archive", required=True)
    check.add_argument("--inventory", required=True); check.add_argument("--extract")
    args = parser.parse_args(argv)
    try:
        if args.command == "build": result = build(Path(args.source).resolve(), Path(args.destination).resolve(), args.version)
        else: result = verify(Path(args.archive).resolve(), Path(args.inventory).resolve(), Path(args.extract).resolve() if args.extract else None)
        print(json.dumps(result, sort_keys=True)); return 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError, tarfile.TarError) as error:
        print("snapshot error: {}".format(error), file=sys.stderr); return 2


if __name__ == "__main__": sys.exit(main())
