"""Production acceptance report semantics and probe syntax tests."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))

from scripts.worker_production_acceptance import (
    HARDWARE_TESTS, MEMORY_PROBE, PROCESS_PROBE, Report, SECURITY_PROBE, SkipTest,
    event_count, hardware_acceptance_result, listed_jobs, main,
    reference_suite_result, toolkit_releases,
)


class AcceptanceClientTests(unittest.TestCase):
    def test_mandatory_skip_prevents_pass(self):
        report = Report("worker", "http://example.invalid")
        report.test("blocked", "available", lambda: (_ for _ in ()).throw(SkipTest("missing")))
        self.assertEqual(report.finish()["status"], "FAIL")

    def test_optional_skip_does_not_prevent_pass(self):
        report = Report("worker", "http://example.invalid")
        report.test("core", "pass", lambda: {"passed": True})
        report.test("optional", "available", lambda: (_ for _ in ()).throw(SkipTest("missing")), mandatory=False)
        self.assertEqual(report.finish()["status"], "PASS")

    def test_submitted_security_probe_is_valid_python(self):
        source = SECURITY_PROBE.replace("__HOST_SERVICE_PID__", "12345")
        compile(source, "security_probe.py", "exec")
        self.assertNotIn("Bearer", source)
        compile(MEMORY_PROBE, "memory_probe.py", "exec")
        self.assertIn("BAL_MEMORY_WORKLOAD_STARTED", MEMORY_PROBE)
        compile(PROCESS_PROBE, "process_probe.py", "exec")
        self.assertIn("RLIMIT_NPROC", PROCESS_PROBE)
        self.assertIn("all_children_reaped", PROCESS_PROBE)

    @staticmethod
    def _artifact_client(document, name="acceptance/acceptance_report.json"):
        payload = json.dumps(document).encode()
        digest = __import__("hashlib").sha256(payload).hexdigest()
        job = {
            "id": "job_" + "a" * 32, "job_type": "hardware_acceptance",
            "state": "succeeded", "exit_status": 0, "started_at": "now",
            "failure_code": None,
            "verified_toolkit": {
                "version": "1.0.0",
                "blender_required": "4.5.17",
            },
            "artifacts": [{"name": name, "size": len(payload), "sha256": digest}],
        }
        client = mock.Mock()
        client.call.return_value = (200, payload)
        return client, job

    @staticmethod
    def _hardware_report():
        return {
            "hostname": "fixture", "blender_version": "4.5.17 LTS",
            "cpu_threads": 32,
            "passed": 7, "failed": 0, "total_seconds": 3.533,
            "tests": {name: {"status": "PASS", "seconds": 0.1, "details": {}}
                      for name in HARDWARE_TESTS},
        }

    def test_actual_hardware_report_schema_passes_without_top_level_status(self):
        document = self._hardware_report()
        self.assertNotIn("status", document)
        self.assertNotIn("blender_required", document)
        client, job = self._artifact_client(document)
        actual = hardware_acceptance_result(client, job)
        self.assertTrue(actual["passed"])
        self.assertEqual(actual["passed_checks"], 7)
        self.assertEqual(actual["test_names"], sorted(HARDWARE_TESTS))

    def test_hardware_report_rejects_missing_malformed_and_contradictory_data(self):
        mutations = (
            lambda report: report["tests"].pop("Cycles CPU Render"),
            lambda report: report["tests"].update({"Unexpected": {"status": "PASS"}}),
            lambda report: report["tests"]["FBX Export"].update(status="FAIL"),
            lambda report: report.update(passed=6),
            lambda report: report.update(failed=1),
            lambda report: report.update(passed=True),
            lambda report: report.update(total_seconds=-1),
            lambda report: report.update(blender_version="4.5.18 LTS"),
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                document = self._hardware_report(); mutation(document)
                client, job = self._artifact_client(document)
                self.assertFalse(hardware_acceptance_result(client, job)["passed"])

    def test_hardware_report_requires_successful_executed_job_and_verified_artifact(self):
        client, job = self._artifact_client(self._hardware_report())
        for field, value in (("state", "failed"), ("exit_status", 1),
                             ("job_type", "reference_suite"), ("started_at", None)):
            with self.subTest(field=field):
                changed = dict(job); changed[field] = value
                self.assertFalse(hardware_acceptance_result(client, changed)["passed"])
        client.call.return_value = (200, b"{}")
        self.assertFalse(hardware_acceptance_result(client, job)["passed"])

    def test_hardware_report_requires_verified_blender_requirement(self):
        client, job = self._artifact_client(self._hardware_report())

        for metadata in (None, {}, {"blender_required": "4.5.18"}):
            with self.subTest(metadata=metadata):
                changed = dict(job)
                changed["verified_toolkit"] = metadata
                self.assertFalse(
                    hardware_acceptance_result(client, changed)["passed"]
                )

    def test_reference_suite_retains_status_and_exact_assertion_requirements(self):
        document = {"status": "PASS", "assertions_total": 1051}
        client, job = self._artifact_client(document, "reference_suite/suite_report.json")
        job["job_type"] = "reference_suite"
        self.assertTrue(reference_suite_result(client, job)["passed"])
        document["status"] = "FAIL"
        client, job = self._artifact_client(document, "reference_suite/suite_report.json")
        self.assertFalse(reference_suite_result(client, job)["passed"])

    def test_cgroup_event_count_defaults_closed(self):
        self.assertEqual(event_count({}, "memory", "oom_kill"), 0)
        self.assertEqual(event_count({"resource_usage": {
            "memory.events": {"oom_kill": 2}}}, "memory", "oom_kill"), 2)

    def test_production_response_envelopes_are_parsed(self):
        toolkits = {"current": "1.0.0", "prefix": "/opt/blenderassetlab", "releases": [
            {"version": "1.0.0", "status": "PASS", "current": True}]}
        jobs = {"jobs": [{"id": "job_" + "a" * 32, "state": "failed"}]}
        self.assertEqual(toolkit_releases(toolkits)[0]["version"], "1.0.0")
        self.assertEqual(listed_jobs(jobs)[0]["state"], "failed")
        with self.assertRaises(ValueError): toolkit_releases(toolkits["releases"])
        with self.assertRaises(ValueError): listed_jobs(jobs["jobs"])

    def test_infrastructure_failure_blocks_jobs_and_still_writes_report(self):
        class FakeClient:
            def __init__(self):
                self.authenticated_status_calls = 0
                self.submissions = []

            def call(self, method, path, document=None, authenticated=True, raw=False):
                if path == "/healthz": return 200, {"status": "ok", "api_version": "v1"}
                if path == "/api/v1/status":
                    if not authenticated: return 401, {"error": {"code": "unauthorized"}}
                    self.authenticated_status_calls += 1
                    if self.authenticated_status_calls == 1:
                        return 401, {"error": {"code": "unauthorized"}}
                    return 200, {"worker_id": "fluxbox", "service_pid": 123}
                if path == "/api/v1/capabilities":
                    return 200, {"worker_id": "fluxbox", "blender_version": "Blender 4.5.17 LTS",
                        "asset_script_enabled": False, "isolation_available": False,
                        "bubblewrap_available": False, "cgroup_v2_available": False,
                        "hard_aggregate_job_storage": False, "limits": {"max_input_bytes": 4}}
                if path == "/api/v1/toolkits":
                    return 200, {"current": "1.0.0", "prefix": "/opt/blenderassetlab",
                        "releases": [{"version": "1.0.0", "status": "PASS", "current": True}]}
                if path.startswith("/api/v1/jobs?"):
                    return 200, {"jobs": []}
                if method == "POST" and path == "/api/v1/jobs":
                    self.submissions.append(document)
                    code = "invalid_input_name" if document.get("inputs") else "input_too_large"
                    return (400 if document.get("inputs") else 413), {"error": {"code": code}}
                raise AssertionError((method, path))

        fake = FakeClient()
        with tempfile.TemporaryDirectory() as directory:
            report_path = Path(directory) / "acceptance.json"
            arguments = ["--worker-id", "fluxbox", "--url", "http://worker.invalid",
                         "--report", str(report_path), "--toolkit-version", "1.0.0"]
            with mock.patch("scripts.worker_production_acceptance.read_token", return_value="x" * 32), \
                 mock.patch("scripts.worker_production_acceptance.Client", return_value=fake):
                self.assertEqual(main(arguments), 1)
            document = json.loads(report_path.read_text())
        self.assertEqual(document["status"], "FAIL")
        self.assertEqual(len(document["tests"]), 31)
        self.assertTrue(all(item["mandatory"] for item in document["tests"]))
        self.assertGreater(document["counts"]["BLOCKED"], 0)
        self.assertFalse(any(item.get("job_type") == "reference_suite" for item in fake.submissions))


if __name__ == "__main__": unittest.main()
