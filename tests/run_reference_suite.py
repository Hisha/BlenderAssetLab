#!/usr/bin/env python3
"""Execute the complete BlenderAssetLab reference suite and integration scene.

Each test runs in its own headless Blender process with a hard timeout. Results
are combined into ``<output>/reference_suite/suite_report.json``. The exit
status is nonzero if any test process fails, times out, or does not produce a
passing machine-readable report.

Output defaults to ``<repository>/output`` and can be selected with
``--output-dir`` or ``BAL_OUTPUT_DIR``. The Blender executable can be selected
with ``--blender``, ``BLENDER`` or ``PATH``.
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
if str(WORKSPACE) not in sys.path:
    sys.path.insert(0, str(WORKSPACE))

from assetlab.environment import BLENDER_REQUIRED, BlenderVersionError, require_blender_version
from assetlab.paths import blender_executable, output_root
from assetlab.version import __version__

TEST_DIR = WORKSPACE / "tests" / "references"
INTEGRATION_SCRIPT = WORKSPACE / "tests" / "integration_scene.py"

EXPECTED_MODULES = [
    "primitives",
    "mesh_creation",
    "transformations",
    "beveled_geometry",
    "extrusion",
    "boolean_operations",
    "curves",
    "modifiers",
    "geometry_nodes",
    "materials",
    "camera_lighting",
    "rendering",
    "uv_mapping",
    "validation",
    "export",
]

DEFAULT_TIMEOUT = 300.0
INTEGRATION_TIMEOUT = 900.0


def blender_version(blender):
    result = subprocess.run(
        [blender, "--version"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=60,
    )
    first = result.stdout.splitlines()[0] if result.stdout else ""
    return first.strip()


def release_context():
    """Return the installed release identity attached to this job, if any."""
    context = {
        "version": os.environ.get("BAL_RELEASE_VERSION"),
        "commit": os.environ.get("BAL_RELEASE_COMMIT"),
        "manifest_sha256": os.environ.get("BAL_RELEASE_MANIFEST_SHA256"),
        "content_digest_sha256": os.environ.get("BAL_RELEASE_CONTENT_DIGEST"),
        "path": os.environ.get("BAL_RELEASE_PATH"),
        "installed": os.environ.get("BAL_INSTALLED_RELEASE") == "1",
    }
    manifest_path = WORKSPACE / "RELEASE_MANIFEST.json"
    if manifest_path.is_file():
        try:
            document = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
        else:
            context.setdefault("version", document.get("toolkit_version"))
            context["manifest_version"] = document.get("toolkit_version")
            context["manifest_commit"] = document.get("commit")
            context["manifest_content_digest_sha256"] = document.get("content_digest_sha256")
    return context


def run_process(command, log_path, timeout, env=None):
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
            env=env,
        )
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
    return {
        "exit_code": process.returncode,
        "timed_out": timed_out,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "log": str(log_path),
    }


def read_report(path, started_at):
    if not path.is_file():
        return None, "report file is missing: {}".format(path)
    if path.stat().st_mtime < started_at - 1.0:
        return None, "report file is stale (not rewritten by this run): {}".format(path)
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return None, "cannot read report {}: {}".format(path, error)
    if not isinstance(report, dict):
        return None, "report is not a JSON object: {}".format(path)
    if report.get("failed", 1) != 0:
        return report, "report records {} failed check(s)".format(report.get("failed"))
    if report.get("passed", 0) <= 0:
        return report, "report records no passed checks"
    if "status" in report and report["status"] != "PASS":
        return report, "report status is {!r}".format(report["status"])
    return report, None


def run_suite(blender, skip_integration, timeout, output_path):
    report_dir = output_path / "reference_suite"
    log_dir = report_dir / "logs" / "suite"
    integration_report = report_dir / "integration" / "integration_report.json"
    child_env = os.environ.copy()
    child_env["BAL_OUTPUT_DIR"] = str(output_path)
    child_env["BLENDER"] = blender

    results = []
    started_at = time.time()
    for module in EXPECTED_MODULES:
        test_path = TEST_DIR / "test_{}.py".format(module)
        report_path = report_dir / "test_{}.json".format(module)
        log_path = log_dir / "test_{}.log".format(module)
        entry = {
            "name": module,
            "test": str(test_path),
            "report": str(report_path),
            "command": [
                blender,
                "--background",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                str(test_path),
            ],
        }
        if not test_path.is_file():
            entry.update({"status": "FAIL", "reason": "test file is missing"})
            results.append(entry)
            continue
        if report_path.exists():
            report_path.unlink()
        process = run_process(entry["command"], log_path, timeout, child_env)
        entry.update(process)
        report, error = read_report(report_path, started_at)
        entry["internal_duration_seconds"] = (
            report.get("duration_seconds") if isinstance(report, dict) else None
        )
        entry["passed"] = report.get("passed") if isinstance(report, dict) else None
        entry["failed"] = report.get("failed") if isinstance(report, dict) else None
        reason = error
        if process["timed_out"]:
            reason = "timed out after {:.0f}s".format(timeout)
        elif process["exit_code"] != 0:
            reason = "process exited with status {}".format(process["exit_code"])
        entry["status"] = "PASS" if reason is None else "FAIL"
        entry["reason"] = reason
        results.append(entry)

    integration = None
    if not skip_integration:
        log_path = log_dir / "integration_scene.log"
        entry = {
            "name": "integration_scene",
            "test": str(INTEGRATION_SCRIPT),
            "report": str(integration_report),
            "command": [
                blender,
                "--background",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                str(INTEGRATION_SCRIPT),
            ],
        }
        if not INTEGRATION_SCRIPT.is_file():
            entry.update({"status": "FAIL", "reason": "integration script is missing"})
        else:
            if integration_report.exists():
                integration_report.unlink()
            process = run_process(entry["command"], log_path, INTEGRATION_TIMEOUT, child_env)
            entry.update(process)
            report, error = read_report(integration_report, started_at)
            entry["internal_duration_seconds"] = (
                report.get("duration_seconds") if isinstance(report, dict) else None
            )
            entry["passed"] = report.get("passed") if isinstance(report, dict) else None
            entry["failed"] = report.get("failed") if isinstance(report, dict) else None
            reason = error
            if process["timed_out"]:
                reason = "timed out after {:.0f}s".format(INTEGRATION_TIMEOUT)
            elif process["exit_code"] != 0:
                reason = "process exited with status {}".format(process["exit_code"])
            entry["status"] = "PASS" if reason is None else "FAIL"
            entry["reason"] = reason
        integration = entry

    total = len(results) + (1 if integration else 0)
    passed = sum(1 for item in results if item["status"] == "PASS")
    if integration and integration["status"] == "PASS":
        passed += 1
    failed = total - passed
    module_assertions = sum(item.get("passed") or 0 for item in results)
    integration_assertions = (integration.get("passed") or 0) if integration else 0
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "toolkit_version": __version__,
        "workspace": str(WORKSPACE),
        "release": release_context(),
        "output_root": str(output_path),
        "report_dir": str(report_dir),
        "blender": blender,
        "blender_version": blender_version(blender),
        "python": sys.version.split()[0],
        "timeouts": {"test": timeout, "integration": INTEGRATION_TIMEOUT},
        "tests": results,
        "integration": integration,
        "total": total,
        "module_assertions": module_assertions,
        "integration_assertions": integration_assertions,
        "assertions_total": module_assertions + integration_assertions,
        "passed": passed,
        "failed": failed,
        "status": "PASS" if failed == 0 else "FAIL",
    }


def print_summary(report):
    print("BlenderAssetLab reference suite")
    print("  Toolkit: {}".format(report["toolkit_version"]))
    print("  Blender: {}".format(report["blender_version"]))
    print("  Time:    {}".format(report["timestamp_utc"]))
    print("  {:<22s} {:>5s} {:>9s}  {:>5s} {:>5s}".format("test", "exit", "seconds", "pass", "fail"))
    for item in report["tests"]:
        print(
            "  {:<22s} {:>5} {:>9.3f}  {:>5} {:>5}  {}".format(
                item["name"],
                item.get("exit_code", "?"),
                item.get("duration_seconds", 0.0),
                item.get("passed", "-"),
                item.get("failed", "-"),
                "" if item["status"] == "PASS" else item.get("reason", ""),
            )
        )
    integration = report.get("integration")
    if integration:
        print(
            "  {:<22s} {:>5} {:>9.3f}  {:>5} {:>5}  {}".format(
                integration["name"],
                integration.get("exit_code", "?"),
                integration.get("duration_seconds", 0.0),
                integration.get("passed", "-"),
                integration.get("failed", "-"),
                "" if integration["status"] == "PASS" else integration.get("reason", ""),
            )
        )
    print(
        "  Assertions: {} module + {} integration = {}".format(
            report["module_assertions"],
            report["integration_assertions"],
            report["assertions_total"],
        )
    )
    print(
        "  Result: {} ({} passed, {} failed of {})".format(
            report["status"], report["passed"], report["failed"], report["total"]
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-integration", action="store_true", help="run reference tests only")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="per-test timeout seconds")
    parser.add_argument(
        "--output-dir",
        help="generated-output root (default: BAL_OUTPUT_DIR or <repo>/output)",
    )
    parser.add_argument(
        "--blender",
        help="Blender executable (default: BLENDER or PATH)",
    )
    parser.add_argument(
        "--require-blender",
        default=os.environ.get("BAL_REQUIRE_BLENDER_VERSION", BLENDER_REQUIRED),
        help="require this exact Blender version (default: 4.5.17)",
    )
    args = parser.parse_args()
    if args.timeout <= 0:
        raise SystemExit("--timeout must be positive")
    output_path = output_root(args.output_dir)
    blender = blender_executable(args.blender)
    try:
        require_blender_version(blender_version(blender), args.require_blender)
    except BlenderVersionError as error:
        print("BLENDER VERSION ERROR: {}".format(error), file=sys.stderr)
        return 2
    report = run_suite(blender, args.skip_integration, args.timeout, output_path)
    report_dir = output_path / "reference_suite"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / "suite_report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print_summary(report)
    print("  Report:  {}".format(report_path))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
