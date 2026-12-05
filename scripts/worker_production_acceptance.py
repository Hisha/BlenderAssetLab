#!/usr/bin/env python3
"""Run BAL-003 production acceptance against one authenticated worker API."""

import argparse
import base64
import getpass
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


FINAL = {"succeeded", "failed", "cancelled", "timed_out", "interrupted"}
INFRASTRUCTURE_FAILURE_CODES = {
    "isolation_unavailable", "resource_isolation_unavailable", "toolkit_integrity",
    "blender_unavailable", "blender_version", "internal_execution_error",
    "execution_failed", "job_type_disabled", "process_tree_cleanup",
}
HARDWARE_TESTS = frozenset((
    "Geometry Creation", "Boolean Operations", "Material Assignment",
    "FBX Export", "GLB Export", "Blender Project Save", "Cycles CPU Render",
))


class Client:
    def __init__(self, url, token, timeout):
        self.url = url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def call(self, method, path, document=None, authenticated=True, raw=False):
        data = None if document is None else json.dumps(document, separators=(",", ":")).encode()
        headers = {}
        if authenticated:
            headers["Authorization"] = "Bearer " + self.token
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=min(self.timeout, 120)) as response:
                payload = response.read()
                return response.status, payload if raw else json.loads(payload.decode())
        except urllib.error.HTTPError as error:
            payload = error.read()
            try: body = json.loads(payload.decode())
            except Exception: body = {"error": {"code": "non_json_error", "status": error.code}}
            return error.code, body

    def submit(self, version, job_type="asset_script", script=None, **limits):
        document = {"job_type": job_type, "toolkit_version": version}
        if script is not None: document["script"] = script
        document.update(limits)
        status, body = self.call("POST", "/api/v1/jobs", document)
        if status != 202:
            raise RuntimeError("submission returned {}: {}".format(status, body))
        return body

    def wait(self, job_id, timeout=None):
        deadline = time.monotonic() + (timeout or self.timeout)
        while time.monotonic() < deadline:
            status, job = self.call("GET", "/api/v1/jobs/" + job_id)
            if status != 200: raise RuntimeError("job query returned {}".format(status))
            if job["state"] in FINAL: return job
            time.sleep(0.25)
        raise RuntimeError("client wait timed out")

    def run(self, version, job_type="asset_script", script=None, **limits):
        return self.wait(self.submit(version, job_type, script, **limits)["id"])


class Report:
    def __init__(self, worker, endpoint):
        self.started = time.time()
        self.document = {
            "schema": "blenderassetlab.production-acceptance.v1", "worker_id": worker,
            "endpoint": endpoint, "started_at_epoch": self.started, "tests": [],
        }

    def test(self, name, expected, function, mandatory=True, category="assertion"):
        started = time.monotonic()
        try:
            actual = function()
            passed = bool(actual.pop("passed")) if isinstance(actual, dict) and "passed" in actual else bool(actual)
            status = "PASS" if passed else "FAIL"
        except SkipTest as error:
            actual, status = {"reason": str(error)}, "BLOCKED"
        except Exception as error:
            actual, status = {"error_type": type(error).__name__, "message": str(error)}, "FAIL"
        self.document["tests"].append({
            "name": name, "mandatory": mandatory, "expected": expected, "actual": actual,
            "category": category,
            "duration_seconds": round(time.monotonic() - started, 6), "status": status,
        })
        return actual, status

    def blocked(self, name, expected, reason, mandatory=True, category="execution"):
        self.document["tests"].append({
            "name": name, "mandatory": mandatory, "expected": expected,
            "actual": {"reason": reason}, "category": category,
            "duration_seconds": 0.0, "status": "BLOCKED",
        })

    def finish(self):
        tests = self.document["tests"]
        self.document["completed_at_epoch"] = time.time()
        self.document["duration_seconds"] = round(time.time() - self.started, 6)
        self.document["counts"] = {name: sum(t["status"] == name for t in tests)
                                   for name in ("PASS", "FAIL", "BLOCKED")}
        self.document["status"] = "PASS" if all(
            t["status"] == "PASS" for t in tests if t["mandatory"]) else "FAIL"
        return self.document


class SkipTest(RuntimeError):
    pass


def toolkit_releases(document):
    if not isinstance(document, dict) or not isinstance(document.get("releases"), list):
        raise ValueError("/api/v1/toolkits response must contain a releases list")
    if not all(isinstance(item, dict) for item in document["releases"]):
        raise ValueError("/api/v1/toolkits releases must contain objects")
    return document["releases"]


def listed_jobs(document):
    if not isinstance(document, dict) or not isinstance(document.get("jobs"), list):
        raise ValueError("/api/v1/jobs response must contain a jobs list")
    if not all(isinstance(item, dict) for item in document["jobs"]):
        raise ValueError("/api/v1/jobs jobs must contain objects")
    return document["jobs"]


def reached_execution(job):
    return (isinstance(job, dict) and bool(job.get("started_at")) and
            job.get("failure_code") not in INFRASTRUCTURE_FAILURE_CODES)


SECURITY_PROBE = r'''
import ctypes, json, os, socket
from pathlib import Path
out = Path(os.environ["BAL_OUTPUT_DIR"])
results = {}
def denied(name, action):
    try: action(); results[name] = False
    except Exception: results[name] = True
denied("token_inaccessible", lambda: Path("/etc/blenderassetlab/worker.token").read_bytes())
denied("config_inaccessible", lambda: Path("/etc/blenderassetlab/worker.json").read_bytes())
results["token_absent_from_environment"] = not any("TOKEN" in k or "SECRET" in k for k in os.environ)
results["administrator_homes_inaccessible"] = not Path("/home").exists() or not any(Path("/home").iterdir())
results["root_home_inaccessible"] = not Path("/root").exists()
results["shared_storage_inaccessible"] = all(not Path(p).exists() for p in ("/mnt", "/media", "/srv"))
results["other_jobs_inaccessible"] = not Path("/var/lib/blenderassetlab/worker/jobs").exists()
denied("toolkit_read_only", lambda: open("/toolkit/VERSION", "ab").write(b"x"))
denied("blender_read_only", lambda: open(os.environ.get("BLENDER", "/blender/blender"), "ab").write(b"x"))
denied("input_read_only", lambda: open("/job/input/script.py", "ab").write(b"x"))
(out / "write-test").write_text("ok")
results["output_writable"] = (out / "write-test").read_text() == "ok"
proc = []
for p in Path("/proc").iterdir():
    if p.name.isdigit():
        try: proc.append((p.name, (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")))
        except Exception: pass
results["service_processes_hidden"] = not any("bal_worker.py" in command for _, command in proc)
results["host_pid_namespace_hidden"] = len(proc) < 32
runner_fd_root = Path("/proc/{}/fd".format(os.getppid()))
runner_fd_numbers = []
runner_fd_accessible = []
try:
    runner_fd_numbers = sorted(int(path.name) for path in runner_fd_root.iterdir())
except Exception:
    pass
for number in runner_fd_numbers:
    try:
        descriptor = os.open(str(runner_fd_root / str(number)), os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        continue
    else:
        runner_fd_accessible.append(number); os.close(descriptor)
results["runner_descriptors_inaccessible"] = not runner_fd_accessible
results["runner_descriptor_probe"] = {
    "enumerated_numbers": runner_fd_numbers,
    "accessible_numbers": runner_fd_accessible,
}
status_text = Path("/proc/self/status").read_text()
results["no_new_privileges"] = "NoNewPrivs:\t1" in status_text
results["capabilities_dropped"] = "CapEff:\t0000000000000000" in status_text
libc = ctypes.CDLL(None, use_errno=True)
results["nested_user_namespace_blocked"] = libc.unshare(0x10000000) != 0
try:
    os.kill(__HOST_SERVICE_PID__, 0); results["service_process_signal_inaccessible"] = False
except OSError: results["service_process_signal_inaccessible"] = True
s = socket.socket(); s.settimeout(.5)
try: s.connect(("192.168.10.26", 22)); results["network_unavailable"] = False
except OSError: results["network_unavailable"] = True
finally: s.close()
results["passed"] = all(value for key, value in results.items()
                        if key != "runner_descriptor_probe")
(out / "security_probe.json").write_text(json.dumps(results, sort_keys=True))
'''

PROCESS_PROBE = r'''
import errno, json, os, resource, signal, subprocess, sys, time
from pathlib import Path
children=[]; denial=None; attempts=256
def task_snapshot():
    processes=tasks=0
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit(): continue
        try:
            status=(entry/"status").read_text()
            threads=next(int(line.split()[1]) for line in status.splitlines()
                         if line.startswith("Threads:"))
        except (OSError, StopIteration, ValueError):
            continue
        processes += 1; tasks += threads
    return {"visible_processes":processes,"visible_tasks":tasks}
before=task_snapshot()
try:
    for i in range(attempts):
        children.append(subprocess.Popen(
            [sys.executable,"-c","import time;time.sleep(10)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True))
except OSError as error:
    denial={"type":type(error).__name__,"errno":error.errno,
            "strerror":error.strerror,"is_eagain":error.errno==errno.EAGAIN}
finally:
    for p in children:
        try: p.terminate()
        except Exception: pass
    for p in children:
        try: p.wait(timeout=1)
        except subprocess.TimeoutExpired:
            try: p.kill(); p.wait(timeout=1)
            except Exception: pass
after=task_snapshot()
Path(os.environ["BAL_OUTPUT_DIR"],"process_limit.json").write_text(json.dumps({
    "attempts":attempts,"blocked":denial is not None,"started":len(children),
    "denial":denial,"rlimit_nproc":list(resource.getrlimit(resource.RLIMIT_NPROC)),
    "tasks_before":before,"tasks_after_cleanup":after,
    "all_children_reaped":all(p.poll() is not None for p in children)
},sort_keys=True))
'''

MEMORY_PROBE = r'''
import json, os, subprocess, sys
from pathlib import Path
print("BAL_MEMORY_WORKLOAD_STARTED", flush=True)
code = "import time; allocation=bytearray(192*1024*1024); time.sleep(30)"
children=[]
try:
    for _ in range(4): children.append(subprocess.Popen([sys.executable,"-c",code]))
except OSError:
    pass
codes=[]
for child in children:
    try: codes.append(child.wait(timeout=40))
    except subprocess.TimeoutExpired:
        child.terminate(); codes.append(child.wait(timeout=5))
Path(os.environ["BAL_OUTPUT_DIR"],"memory_limit.json").write_text(json.dumps({"started":len(children),"returncodes":codes}))
raise SystemExit(23 if any(code < 0 for code in codes) else 24)
'''


def artifact(client, job, name):
    item = next(value for value in job["artifacts"] if value["name"] == name)
    status, data = client.call("GET", "/api/v1/jobs/{}/artifacts/{}".format(job["id"], name), raw=True)
    digest = hashlib.sha256(data).hexdigest()
    return data, {"passed": status == 200 and len(data) == item["size"] and digest == item["sha256"],
                  "name": name, "size": len(data), "sha256": digest, "recorded_sha256": item["sha256"]}


def reference_suite_result(client, job):
    """Validate the reference-suite report without conflating report schemas."""
    actual = {"job": job}
    if (job.get("state") != "succeeded" or job.get("exit_status") != 0
            or not reached_execution(job)):
        actual["passed"] = False
        return actual
    data, check = artifact(client, job, "reference_suite/suite_report.json")
    document = json.loads(data)
    actual.update({"artifact": check, "report_status": document.get("status"),
                   "assertions_total": document.get("assertions_total")})
    actual["passed"] = (check["passed"] and document.get("status") == "PASS"
                        and document.get("assertions_total") == 1051)
    return actual


def hardware_acceptance_result(client, job):
    """Strictly validate the seven-check hardware acceptance report schema."""
    actual = {"job": job}
    if (job.get("state") != "succeeded" or job.get("exit_status") != 0
            or job.get("job_type") != "hardware_acceptance"
            or not reached_execution(job)):
        actual["passed"] = False
        return actual
    data, check = artifact(client, job, "acceptance/acceptance_report.json")
    document = json.loads(data)
    if not isinstance(document, dict):
        actual.update({"artifact": check, "report_error": "report is not a JSON object",
                       "passed": False})
        return actual
    tests = document.get("tests")
    passed = document.get("passed")
    failed = document.get("failed")
    duration = document.get("total_seconds")
    counts_are_integers = (isinstance(passed, int) and not isinstance(passed, bool)
                           and isinstance(failed, int) and not isinstance(failed, bool))
    duration_is_valid = (isinstance(duration, (int, float))
                         and not isinstance(duration, bool) and duration >= 0)
    tests_are_valid = (isinstance(tests, dict) and set(tests) == HARDWARE_TESTS
                       and all(isinstance(value, dict)
                               and value.get("status") == "PASS"
                               for value in tests.values()))
    toolkit = job.get("verified_toolkit")
    version_is_valid = (
        isinstance(toolkit, dict)
        and toolkit.get("blender_required") == "4.5.17"
        and document.get("blender_version") in
        ("4.5.17", "4.5.17 LTS")
    )
    actual.update({
        "artifact": check, "passed_checks": passed, "failed_checks": failed,
        "test_names": sorted(tests) if isinstance(tests, dict) else None,
        "all_test_statuses_pass": tests_are_valid,
        "blender_version": document.get("blender_version"),
        "cpu_threads": document.get("cpu_threads"),
        "total_seconds": duration,
    })
    actual["passed"] = (check["passed"] and counts_are_integers
                        and passed == len(HARDWARE_TESTS) and failed == 0
                        and tests_are_valid and duration_is_valid and version_is_valid)
    return actual


def job_log(client, job):
    status, data = client.call("GET", "/api/v1/jobs/{}/logs".format(job["id"]), raw=True)
    return data if status == 200 else b""


def event_count(job, controller, name):
    return int(job.get("resource_usage", {}).get(controller + ".events", {}).get(name, 0))


def read_token(args):
    if args.token_file:
        status = os.stat(args.token_file)
        if status.st_mode & 0o077:
            raise ValueError("token file must not grant group/other permissions")
        return Path(args.token_file).read_text().strip()
    if args.token_stdin:
        return sys.stdin.readline().strip()
    return getpass.getpass("Worker bearer token: ")


EXECUTION_TESTS = (
    "invalid_toolkit_version", "reference_suite", "hardware_acceptance", "asset_generation",
    "artifact_retrieval_sha256", "independent_asset_validation",
    "security_mount_network_process_probe", "security_probe_results", "cpu_limit",
    "memory_limit", "memory_limit_results", "file_size_limit", "process_limit",
    "process_limit_results",
    "aggregate_storage_limit", "aggregate_storage_results", "execution_timeout_descendants",
    "job_cancellation_descendants", "symlink_rejection", "hardlink_rejection",
    "special_file_rejection",
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker-id", required=True)
    parser.add_argument("--url", required=True)
    token = parser.add_mutually_exclusive_group()
    token.add_argument("--token-file")
    token.add_argument("--token-stdin", action="store_true")
    parser.add_argument("--toolkit-version")
    parser.add_argument("--timeout", type=int, default=14400)
    parser.add_argument("--report", required=True)
    parser.add_argument("--blender", help="local Blender 4.5.17 for independent validation")
    parser.add_argument("--toolkit-root", help="local installed exact toolkit release")
    args = parser.parse_args(argv)
    report = Report(args.worker_id, args.url)
    client = None
    releases_before = []
    version = None
    retrieved = None
    try:
        client = Client(args.url, read_token(args), args.timeout)
        report.test("health", "public health endpoint returns v1 ok", lambda: (lambda r: {
            "passed": r[0] == 200 and isinstance(r[1], dict) and r[1].get("status") == "ok",
            "response": r[1]})(client.call("GET", "/healthz", authenticated=False)), category="infrastructure")
        report.test("authentication_missing", "protected endpoint rejects missing token", lambda: (lambda r: {
            "passed": r[0] == 401, "http_status": r[0]})(
                client.call("GET", "/api/v1/status", authenticated=False)), category="infrastructure")
        bad = Client(args.url, "invalid-token-value-not-a-secret", args.timeout)
        report.test("authentication_invalid", "protected endpoint rejects invalid token", lambda: (lambda r: {
            "passed": r[0] == 401, "http_status": r[0]})(bad.call("GET", "/api/v1/status")),
            category="infrastructure")

        capability_status, capabilities = client.call("GET", "/api/v1/capabilities")
        status_code, worker_status = client.call("GET", "/api/v1/status")
        _, capability_result = report.test(
            "capabilities",
            "worker identity, Blender 4.5.17, Bubblewrap, cgroup v2 and hard aggregate storage are active",
            lambda: {"passed": capability_status == 200 and isinstance(capabilities, dict)
                     and capabilities.get("worker_id") == args.worker_id
                     and capabilities.get("blender_version") == "Blender 4.5.17 LTS"
                     and capabilities.get("asset_script_enabled") is True
                     and capabilities.get("isolation_available") is True
                     and capabilities.get("network_isolated_for_asset_scripts") is True
                     and capabilities.get("hard_aggregate_job_storage") is True
                     and capabilities.get("bubblewrap_available") is True
                     and capabilities.get("cgroup_v2_available") is True,
                     "capabilities": capabilities}, category="infrastructure")
        _, status_result = report.test("worker_status", "authenticated status identifies a running worker",
            lambda: {"passed": status_code == 200 and isinstance(worker_status, dict)
                     and worker_status.get("worker_id") == args.worker_id,
                     "response": worker_status}, category="infrastructure")

        toolkit_status, toolkit_document = client.call("GET", "/api/v1/toolkits")
        try:
            releases_before = toolkit_releases(toolkit_document)
            toolkit_shape_error = None
        except ValueError as error:
            releases_before, toolkit_shape_error = [], str(error)
        versions = [item.get("version") for item in releases_before]
        version = args.toolkit_version or ("1.0.0" if "1.0.0" in versions else
                                            (versions[0] if len(versions) == 1 else None))
        _, toolkit_result = report.test("toolkit_discovery_and_pin",
            "requested exact verified toolkit is installed using the documented releases envelope",
            lambda: {"passed": toolkit_status == 200 and toolkit_shape_error is None
                     and version is not None and version in versions,
                     "selected_version": version, "installed_versions": versions,
                     "response_error": toolkit_shape_error}, category="infrastructure")

        jobs_status, jobs_document = client.call("GET", "/api/v1/jobs?limit=1")
        try:
            existing_jobs = listed_jobs(jobs_document)
            jobs_shape_error = None
        except ValueError as error:
            existing_jobs, jobs_shape_error = [], str(error)
        _, jobs_result = report.test("job_list_response",
            "job listing uses the documented jobs envelope",
            lambda: {"passed": jobs_status == 200 and jobs_shape_error is None,
                     "returned_jobs": len(existing_jobs), "response_error": jobs_shape_error},
            category="infrastructure")

        if version is not None:
            report.test("path_traversal_rejection", "unsafe input path is rejected", lambda: (lambda r: {
                "passed": r[0] == 400 and r[1].get("error", {}).get("code") == "invalid_input_name",
                "http_status": r[0], "error_code": r[1].get("error", {}).get("code")})(
                    client.call("POST", "/api/v1/jobs", {"job_type": "asset_script",
                    "toolkit_version": version, "script": "pass",
                    "inputs": [{"name": "../escape", "content_base64": "eA=="}]})))
            max_input = capabilities.get("limits", {}).get("max_input_bytes", 0)
            report.test("input_size_enforcement", "decoded input above configured ceiling returns 413",
                lambda: (lambda r: {"passed": r[0] == 413, "http_status": r[0],
                    "error_code": r[1].get("error", {}).get("code"), "attempted_bytes": max_input + 1})(
                    client.call("POST", "/api/v1/jobs", {"job_type": "asset_script",
                    "toolkit_version": version, "script": "x" * (max_input + 1)})))

        execution_ready = all(value == "PASS" for value in (
            capability_result, status_result, toolkit_result, jobs_result))
        if not execution_ready:
            reason = "mandatory infrastructure readiness failed; dependent jobs were not submitted"
            for name in EXECUTION_TESTS:
                report.blocked(name, "execution prerequisite is available", reason)
        else:
            probe_memory = min(capabilities.get("limits", {}).get("memory_bytes", 4 * 1024 ** 3),
                               4 * 1024 ** 3)
            probe_processes = min(capabilities.get("limits", {}).get("process_limit", 64), 64)

            def invalid_version():
                status, body = client.call("POST", "/api/v1/jobs", {
                    "job_type": "reference_suite", "toolkit_version": "9999.9999.9999",
                    "timeout_seconds": 5})
                job = client.wait(body["id"]) if status == 202 else body
                return {"passed": status == 202 and job.get("state") == "failed"
                        and job.get("failure_code") == "toolkit_integrity", "job": job}
            report.test("invalid_toolkit_version", "unknown exact version fails toolkit integrity before execution",
                        invalid_version, category="execution")

            def successful(job):
                return {"passed": job.get("state") == "succeeded" and reached_execution(job), "job": job}
            report.test("reference_suite", "installed reference suite succeeds",
                lambda: reference_suite_result(client, client.run(
                    version, "reference_suite", timeout_seconds=min(args.timeout, 14400))),
                category="execution")
            report.test("hardware_acceptance", "installed hardware acceptance succeeds",
                lambda: hardware_acceptance_result(client, client.run(
                    version, "hardware_acceptance", timeout_seconds=min(args.timeout, 14400))),
                category="execution")

            demo_script = (Path(__file__).resolve().parents[1] / "examples" / "worker_asset_demo.py").read_text()
            demo_actual, _ = report.test("asset_generation",
                "Blender demo creates editable/exported/render/report artifacts",
                lambda: (lambda job: {"passed": job.get("state") == "succeeded"
                    and reached_execution(job) and {"demo.blend", "demo.fbx", "demo.glb",
                    "preview.png", "validation_report.json"} <=
                    {item["name"] for item in job.get("artifacts", [])}, "job": job})(
                    client.run(version, script=demo_script,
                               timeout_seconds=min(args.timeout, 3600))), category="execution")
            demo_job = demo_actual.get("job", {}) if isinstance(demo_actual, dict) else {}
            retrieved = tempfile.TemporaryDirectory(prefix="bal-production-acceptance-")
            retrieve_root = Path(retrieved.name)
            def retrieve_demo():
                if demo_job.get("state") != "succeeded":
                    raise SkipTest("asset generation did not succeed")
                checks = []
                for item in demo_job.get("artifacts", []):
                    data, check = artifact(client, demo_job, item["name"]); checks.append(check)
                    target = retrieve_root / item["name"]
                    target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(data)
                return {"passed": bool(checks) and all(check["passed"] for check in checks),
                        "artifacts": checks}
            report.test("artifact_retrieval_sha256",
                        "every demo artifact matches recorded size and SHA-256", retrieve_demo,
                        category="execution")
            def independent():
                if demo_job.get("state") != "succeeded": raise SkipTest("asset generation did not succeed")
                if not args.blender or not args.toolkit_root:
                    raise SkipTest("--blender and --toolkit-root are mandatory for production acceptance")
                command = [args.blender, "--background", "--factory-startup", "--python-exit-code", "1",
                    "--python", str(Path(__file__).resolve().parents[1] / "tests" /
                    "validate_worker_asset_demo.py"), "--", "--artifact-dir", str(retrieve_root),
                    "--toolkit-root", args.toolkit_root]
                run = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, timeout=min(args.timeout, 1800), check=False)
                return {"passed": run.returncode == 0, "exit_status": run.returncode,
                        "output_tail": run.stdout[-4000:]}
            report.test("independent_asset_validation",
                        "retrieved BLEND/FBX/GLB/render are independently validated in Blender",
                        independent, category="execution")

            security_script = SECURITY_PROBE.replace("__HOST_SERVICE_PID__",
                                                     str(worker_status.get("service_pid", 0)))
            sec_actual, _ = report.test("security_mount_network_process_probe",
                "credentials, host files/processes/network are isolated and allowed mounts have correct access",
                lambda: successful(client.run(version, script=security_script, timeout_seconds=30,
                    output_bytes=8 * 1024 * 1024, memory_bytes=probe_memory,
                    process_limit=probe_processes)), category="execution")
            sec_job = sec_actual.get("job", {}) if isinstance(sec_actual, dict) else {}
            def verify_security():
                if sec_job.get("state") != "succeeded": raise SkipTest("security probe did not execute")
                data, check = artifact(client, sec_job, "security_probe.json"); values = json.loads(data)
                return {"passed": check["passed"] and values.get("passed")
                        and all(value for key, value in values.items()
                                if key not in ("passed", "runner_descriptor_probe")),
                        "probe": values, "artifact": check}
            report.test("security_probe_results", "all submitted security probe assertions pass",
                        verify_security, category="assertion")

            def cpu_limit():
                job = client.run(version, script="print('BAL_CPU_WORKLOAD_STARTED',flush=True)\nwhile True: pass",
                    cpu_seconds=5, timeout_seconds=30, memory_bytes=probe_memory,
                    process_limit=probe_processes, output_bytes=2 * 1024 * 1024)
                log = job_log(client, job)
                return {"passed": reached_execution(job) and job.get("state") == "failed"
                        and b"BAL_CPU_WORKLOAD_STARTED" in log
                        and b"BAL_CHILD_EXIT returncode=-24 signal=SIGXCPU" in log,
                        "job": job, "workload_started": b"BAL_CPU_WORKLOAD_STARTED" in log,
                        "sigxcpu_observed": b"signal=SIGXCPU" in log}
            report.test("cpu_limit", "RLIMIT_CPU delivers SIGXCPU after the marked workload starts",
                        cpu_limit, category="execution")

            limit_cases = (
                ("file_size_limit", "import os\np=os.path.join(os.environ['BAL_OUTPUT_DIR'],'large')\n"
                 "try:open(p,'wb').write(b'x'*(3*1024*1024))\nexcept OSError:pass\n"
                 "try:os.unlink(p)\nexcept OSError:pass\n"
                 "open(os.path.join(os.environ['BAL_OUTPUT_DIR'],'result'),'w').write('bounded')",
                 ("succeeded", "failed"), {"output_bytes": 2 * 1024 * 1024,
                 "timeout_seconds": 15, "memory_bytes": probe_memory,
                 "process_limit": probe_processes}),
            )
            for name, script, expected_states, limits in limit_cases:
                report.test(name, "requested bounded {} is enforced".format(name.replace("_", " ")),
                    lambda source=script, states=expected_states, requested=limits:
                    (lambda job: {"passed": reached_execution(job) and job.get("state") in states
                        and all(item["size"] <= requested["output_bytes"]
                                for item in job.get("artifacts", [])), "job": job})(
                        client.run(version, script=source, **requested)), category="execution")

            memory_actual, _ = report.test("memory_limit",
                "aggregate cgroup memory ceiling is reached after Blender starts the marked workload",
                lambda: (lambda job: {"passed": reached_execution(job)
                    and b"BAL_MEMORY_WORKLOAD_STARTED" in job_log(client, job)
                    and event_count(job, "memory", "oom_kill") > 0,
                    "job": job,
                    "workload_started": b"BAL_MEMORY_WORKLOAD_STARTED" in job_log(client, job),
                    "oom_kill": event_count(job, "memory", "oom_kill")})(client.run(version, script=MEMORY_PROBE,
                    memory_bytes=768 * 1024 * 1024, timeout_seconds=50,
                    process_limit=probe_processes, output_bytes=2 * 1024 * 1024)),
                category="execution")
            memory_job = memory_actual.get("job", {}) if isinstance(memory_actual, dict) else {}
            def memory_results():
                if not reached_execution(memory_job): raise SkipTest("memory probe did not execute")
                items = {item["name"] for item in memory_job.get("artifacts", [])}
                values = None; check = None
                if "memory_limit.json" in items:
                    data, check = artifact(client, memory_job, "memory_limit.json")
                    values = json.loads(data)
                events = memory_job.get("resource_usage", {}).get("memory.events", {})
                return {"passed": event_count(memory_job, "memory", "oom_kill") > 0
                        and memory_job.get("resource_usage", {}).get("memory.max")
                            == str(768 * 1024 * 1024),
                        "probe": values, "artifact": check, "memory_events": events,
                        "memory_max": memory_job.get("resource_usage", {}).get("memory.max")}
            report.test("memory_limit_results",
                        "cgroup memory.events records an OOM kill at the 768 MiB aggregate ceiling",
                        memory_results, category="assertion")

            proc_actual, _ = report.test("process_limit", "cgroup pids limit blocks child creation",
                lambda: successful(client.run(version, script=PROCESS_PROBE,
                    process_limit=probe_processes, memory_bytes=probe_memory,
                    output_bytes=2 * 1024 * 1024, timeout_seconds=20)), category="execution")
            proc_job = proc_actual.get("job", {}) if isinstance(proc_actual, dict) else {}
            def process_results():
                if proc_job.get("state") != "succeeded": raise SkipTest("process probe did not execute")
                data, check = artifact(client, proc_job, "process_limit.json"); values = json.loads(data)
                return {"passed": check["passed"] and values.get("blocked")
                        and values.get("denial", {}).get("is_eagain") is True
                        and values.get("denial", {}).get("errno") == 11
                        and values.get("all_children_reaped") is True
                        and 0 < values.get("started", 0) < values.get("attempts", 0)
                        and event_count(proc_job, "pids", "max") > 0
                        and proc_job.get("resource_usage", {}).get("pids.max")
                            == str(proc_job.get("limits", {}).get("process_limit")),
                        "probe": values, "pids_events": proc_job.get("resource_usage", {}).get("pids.events", {}),
                        "pids_max": proc_job.get("resource_usage", {}).get("pids.max"),
                        "configured_limit": proc_job.get("limits", {}).get("process_limit")}
            report.test("process_limit_results", "job cgroup recorded EAGAIN at its requested pids.max ceiling",
                        process_results, category="assertion")

            aggregate_script = """import os\nfrom pathlib import Path\nr=Path(os.environ['BAL_OUTPUT_DIR']); blocked=False\ntry:\n for i in range(32):(r/('f%02d'%i)).write_bytes(b'x'*(512*1024))\nexcept OSError:blocked=True\nfor p in r.glob('f*'):\n try:p.unlink()\n except OSError:pass\n(r/'aggregate.json').write_text(__import__('json').dumps({'blocked':blocked}))\n"""
            agg_actual, _ = report.test("aggregate_storage_limit",
                "2 MiB tmpfs prevents aggregate writes beyond limit",
                lambda: successful(client.run(version, script=aggregate_script,
                    output_bytes=2 * 1024 * 1024, memory_bytes=probe_memory,
                    process_limit=probe_processes, timeout_seconds=20)), category="execution")
            agg_job = agg_actual.get("job", {}) if isinstance(agg_actual, dict) else {}
            def aggregate_results():
                if agg_job.get("state") != "succeeded": raise SkipTest("storage probe did not execute")
                data, check = artifact(client, agg_job, "aggregate.json"); values = json.loads(data)
                return {"passed": check["passed"] and values.get("blocked"), "probe": values}
            report.test("aggregate_storage_results", "probe observed ENOSPC before 16 MiB",
                        aggregate_results, category="assertion")

            descendant_script = ("import subprocess,sys,time;subprocess.Popen([sys.executable,'-c',"
                "'import time;time.sleep(120)']);print('BAL_DESCENDANT_STARTED',flush=True);time.sleep(120)")
            def timeout_probe():
                job = client.run(version, script=descendant_script, timeout_seconds=10,
                    cpu_seconds=20, memory_bytes=probe_memory, process_limit=probe_processes,
                    output_bytes=2 * 1024 * 1024)
                log_status, log_data = client.call("GET", "/api/v1/jobs/{}/logs".format(job["id"]), raw=True)
                marker = log_status == 200 and b"BAL_CHILD_STARTED" in log_data
                cleanup = job.get("resource_usage", {}).get("cgroup.events", "")
                return {"passed": reached_execution(job) and marker and job.get("state") == "timed_out"
                        and "populated 0" in cleanup,
                        "job": job, "execution_start_observed": marker,
                        "cgroup_cleanup": cleanup}
            report.test("execution_timeout_descendants", "timeout starts then terminates job and descendants",
                        timeout_probe, category="execution")
            def cancellation():
                submitted = client.submit(version, script=descendant_script, timeout_seconds=120,
                    cpu_seconds=120, memory_bytes=probe_memory, process_limit=probe_processes,
                    output_bytes=2 * 1024 * 1024)
                deadline = time.monotonic() + 20; marker = False; current = submitted
                while time.monotonic() < deadline:
                    query_status, current = client.call("GET", "/api/v1/jobs/" + submitted["id"])
                    if query_status != 200 or current.get("state") in FINAL: break
                    if current.get("state") == "running":
                        log_status, log_data = client.call(
                            "GET", "/api/v1/jobs/{}/logs".format(submitted["id"]), raw=True)
                        marker = log_status == 200 and b"BAL_CHILD_STARTED" in log_data
                        if marker: break
                    time.sleep(0.1)
                if not marker:
                    return {"passed": False, "job": current, "execution_start_observed": False,
                            "cancel_attempted": False}
                cancel_status, answer = client.call(
                    "POST", "/api/v1/jobs/{}/cancel".format(submitted["id"]), {})
                final = client.wait(submitted["id"], 30)
                cleanup = final.get("resource_usage", {}).get("cgroup.events", "")
                return {"passed": cancel_status == 202 and answer.get("accepted")
                        and final.get("state") == "cancelled" and reached_execution(final)
                        and "populated 0" in cleanup,
                        "job": final, "execution_start_observed": marker,
                        "cancel_attempted": True, "cancel_http_status": cancel_status,
                        "cgroup_cleanup": cleanup}
            report.test("job_cancellation_descendants",
                        "cancellation is sent only after child execution begins and terminates descendants",
                        cancellation, category="execution")

            unsafe_probes = (
                ("symlink_rejection", "symlink", "import os;os.symlink('/etc/passwd',os.path.join(os.environ['BAL_OUTPUT_DIR'],'bad'))"),
                ("hardlink_rejection", "hardlink", "import os;p=os.path.join(os.environ['BAL_OUTPUT_DIR'],'one');open(p,'w').write('x');os.link(p,os.path.join(os.environ['BAL_OUTPUT_DIR'],'two'))"),
                ("special_file_rejection", "fifo", "import os;os.mkfifo(os.path.join(os.environ['BAL_OUTPUT_DIR'],'bad'))"),
            )
            for name, expected_kind, code in unsafe_probes:
                report.test(name, "unsafe output is rejected after submitted code executes",
                    lambda source=code, kind=expected_kind: (lambda job: {"passed": reached_execution(job)
                        and job.get("state") == "failed"
                        and job.get("failure_code") == "artifact_validation"
                        and ("BAL_ARTIFACT_REJECTED {} output".format(kind)).encode() in job_log(client, job),
                        "job": job, "expected_kind": kind,
                        "specific_rejection_observed": ("BAL_ARTIFACT_REJECTED {} output".format(kind)).encode()
                            in job_log(client, job)})(client.run(version, script=source, timeout_seconds=15,
                        output_bytes=2 * 1024 * 1024, memory_bytes=probe_memory,
                        process_limit=probe_processes)), category="execution")
    except Exception as error:
        report.test("acceptance_client", "client completes handled acceptance workflow",
                    lambda: {"passed": False, "error_type": type(error).__name__,
                             "message": str(error)}, category="infrastructure")
    finally:
        if client is not None and version is not None and releases_before:
            try:
                after_status, toolkit_after_document = client.call("GET", "/api/v1/toolkits")
                releases_after = toolkit_releases(toolkit_after_document)
                before = next((item for item in releases_before if item.get("version") == version), None)
                after = next((item for item in releases_after if item.get("version") == version), None)
                report.test("toolkit_integrity_before_after",
                    "exact toolkit identity is unchanged across acceptance",
                    lambda: {"passed": after_status == 200 and before is not None and before == after,
                             "before": before, "after": after}, category="assertion")
            except Exception as error:
                report.test("toolkit_integrity_before_after",
                    "exact toolkit identity is unchanged across acceptance",
                    lambda: {"passed": False, "error_type": type(error).__name__,
                             "message": str(error)}, category="assertion")
        else:
            report.blocked("toolkit_integrity_before_after",
                           "exact toolkit identity is unchanged across acceptance",
                           "no valid initial toolkit identity was available", category="assertion")
        if retrieved is not None: retrieved.cleanup()
        document = report.finish()
        destination = Path(args.report)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8")
        print(json.dumps({"status": document["status"], "counts": document["counts"],
                          "report": str(destination)}, sort_keys=True))
    return 0 if document["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
