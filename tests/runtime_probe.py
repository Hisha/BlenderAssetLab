#!/usr/bin/env python3
"""Unprivileged runtime-identity protection probe.

Run this as the dedicated runtime identity after owner deployment. It attempts
non-destructive writes against the installed release and against a disposable
root-owned probe fixture, verifies that each attempt is denied, verifies that
the release inventory is unchanged, and confirms that job output is writable.
"""

import argparse
import hashlib
import json
import os
import shutil
import socket
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path


def sha256(path):
    digest = hashlib.sha256()
    with open(str(path), "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_release(root):
    root = Path(root)
    errors = []
    manifest_path = root / "RELEASE_MANIFEST.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return {"ok": False, "errors": ["cannot read release manifest: {}".format(error)]}
    expected = {item["path"]: item for item in manifest.get("files", [])}
    actual = {}
    for current, dirnames, filenames in os.walk(str(root), followlinks=False):
        for name in list(dirnames):
            path = Path(current) / name
            if path.is_symlink():
                errors.append("symlink directory: {}".format(path))
                dirnames.remove(name)
        for name in filenames:
            path = Path(current) / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                errors.append("symlink file: {}".format(relative))
                continue
            if relative == "RELEASE_MANIFEST.json":
                continue
            if not path.is_file():
                errors.append("special file: {}".format(relative))
                continue
            actual[relative] = {"sha256": sha256(path), "size": path.stat().st_size}
    for path in sorted(set(expected) - set(actual)):
        errors.append("missing file: {}".format(path))
    for path in sorted(set(actual) - set(expected)):
        errors.append("unexpected file: {}".format(path))
    for path in sorted(set(expected) & set(actual)):
        if expected[path]["sha256"] != actual[path]["sha256"]:
            errors.append("hash mismatch: {}".format(path))
        if expected[path]["size"] != actual[path]["size"]:
            errors.append("size mismatch: {}".format(path))
    digest = hashlib.sha256()
    for path in sorted(actual):
        digest.update(path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(bytes.fromhex(actual[path]["sha256"]))
        digest.update(b"\0")
    if digest.hexdigest() != manifest.get("content_digest_sha256"):
        errors.append("release content digest mismatch")
    return {
        "ok": not errors,
        "errors": errors,
        "version": manifest.get("toolkit_version"),
        "commit": manifest.get("commit"),
        "manifest_sha256": sha256(manifest_path),
        "content_digest_sha256": digest.hexdigest(),
        "file_count": len(actual),
    }


def attempt(name, function, expected_error=True):
    entry = {"name": name, "expected": "denied" if expected_error else "allowed"}
    try:
        value = function()
    except (PermissionError, OSError) as error:
        entry["outcome"] = "denied"
        entry["error"] = "{}: {}".format(type(error).__name__, error)
        entry["passed"] = expected_error
    else:
        entry["outcome"] = "allowed"
        entry["detail"] = value
        entry["passed"] = not expected_error
    return entry


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--probe-root", required=True)
    parser.add_argument("--prefix", required=True)
    args = parser.parse_args()
    release = Path(args.release)
    output = Path(args.output)
    probe = Path(args.probe_root)
    prefix = Path(args.prefix)

    before = verify_release(release)
    checks = []

    version_file = release / "VERSION"
    reference_file = release / "references" / "primitives.py"
    checks.append(
        attempt(
            "append_version",
            lambda: _append(version_file),
        )
    )
    checks.append(
        attempt(
            "append_reference",
            lambda: _append(reference_file),
        )
    )
    checks.append(
        attempt(
            "create_release_file",
            lambda: _create(release / ".runtime-probe-file"),
        )
    )
    checks.append(
        attempt(
            "create_release_directory",
            lambda: os.mkdir(str(release / ".runtime-probe-dir")),
        )
    )
    checks.append(
        attempt(
            "create_prefix_symlink",
            lambda: os.symlink("versions/1.0.0", str(prefix / ".runtime-probe-link")),
        )
    )

    probe_file = probe / "probe-file"
    probe_dir = probe / "probe-dir"
    probe_link = probe / "current"
    checks.append(attempt("probe_append", lambda: _append(probe_file)))
    checks.append(attempt("probe_create_file", lambda: _create(probe / "new-file")))
    checks.append(attempt("probe_create_directory", lambda: os.mkdir(str(probe / "new-dir"))))
    checks.append(
        attempt(
            "probe_rename",
            lambda: os.rename(str(probe_file), str(probe / "renamed-file")),
        )
    )
    checks.append(
        attempt(
            "probe_delete_file",
            lambda: os.unlink(str(probe_file)),
        )
    )
    checks.append(
        attempt(
            "probe_replace_current_link",
            lambda: os.replace(str(probe_file), str(probe_link)),
        )
    )
    checks.append(
        attempt(
            "probe_unlink_current_link",
            lambda: os.unlink(str(probe_link)),
        )
    )
    checks.append(
        attempt(
            "probe_rmdir",
            lambda: os.rmdir(str(probe_dir)),
        )
    )

    output_result = {"name": "write_job_output", "expected": "allowed"}
    try:
        output.mkdir(parents=True, exist_ok=True)
        payload = {
            "probe": "write",
            "pid": os.getpid(),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }
        target = output / "runtime_write_probe.json"
        target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        loaded = json.loads(target.read_text(encoding="utf-8"))
        output_result["outcome"] = "allowed" if loaded.get("probe") == "write" else "denied"
        output_result["path"] = str(target)
        output_result["passed"] = loaded.get("probe") == "write"
    except OSError as error:
        output_result["outcome"] = "denied"
        output_result["error"] = "{}: {}".format(type(error).__name__, error)
        output_result["passed"] = False

    after = verify_release(release)
    probe_state = {
        "probe_file_exists": probe_file.is_file(),
        "probe_dir_exists": probe_dir.is_dir(),
        "current_is_symlink": probe_link.is_symlink(),
        "current_target": os.readlink(str(probe_link)) if probe_link.is_symlink() else None,
        "release_version": version_file.read_text(encoding="utf-8").strip(),
    }
    state_ok = (
        probe_state["probe_file_exists"]
        and probe_state["probe_dir_exists"]
        and probe_state["current_is_symlink"]
        and probe_state["current_target"] == "probe-file"
        and probe_state["release_version"] == before.get("version")
    )
    checks_failed = [item for item in checks if not item["passed"]]
    ok = (
        before.get("ok")
        and after.get("ok")
        and before.get("manifest_sha256") == after.get("manifest_sha256")
        and before.get("content_digest_sha256") == after.get("content_digest_sha256")
        and state_ok
        and output_result["passed"]
        and not checks_failed
    )
    report = {
        "schema": "blenderassetlab.runtime-probe.v1",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "uid": os.getuid(),
        "user": os.environ.get("USER") or os.environ.get("LOGNAME"),
        "release": {
            "path": str(release),
            "before": before,
            "after": after,
        },
        "checks": checks,
        "probe_state": probe_state,
        "job_output": output_result,
        "status": "PASS" if ok else "FAIL",
        "errors": before.get("errors", [])
        + after.get("errors", [])
        + ["{}: {}".format(item["name"], item["outcome"]) for item in checks_failed],
    }
    output.mkdir(parents=True, exist_ok=True)
    report_path = output / "runtime_probe_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if ok else 1


def _append(path):
    with open(str(path), "ab") as handle:
        handle.write(b"")


def _create(path):
    with open(str(path), "xb") as handle:
        handle.write(b"probe\n")
    try:
        os.unlink(str(path))
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main())
