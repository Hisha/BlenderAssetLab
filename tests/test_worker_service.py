"""BAL-003 worker configuration, persistence, API and execution tests."""

import http.client
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import tarfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from assetlab import deployment, release
from assetlab.worker_artifacts import ArtifactError, inventory, open_download, resolve_download, safe_name
from assetlab.worker_config import WorkerConfig, WorkerConfigError, load_token, load_worker_config
from assetlab.worker_executor import (CgroupV2, ExecutionError, WorkerExecutor,
                                      _limits, _receive_tar, _run, _seccomp_filter_bytes,
                                      bubblewrap_available, bubblewrap_command,
                                      bubblewrap_trusted_command,
                                      initialize_cgroup_v2)
from assetlab.worker_jobs import JobError, JobStore
from assetlab.worker_service import WorkerHTTPServer, WorkerRuntime


def config_document(root):
    return {
        "worker_id": "test-worker", "bind_host": "127.0.0.1", "port": 8765,
        "state_dir": str(root / "state"), "toolkit_root": str(root / "toolkit"),
        "blender": "/bin/true", "token_file": str(root / "token"),
        "concurrency": 1, "max_request_bytes": 65536, "max_input_bytes": 32768,
        "max_output_bytes": 1048576, "default_timeout_seconds": 10,
        "max_timeout_seconds": 60, "cpu_seconds": 60, "memory_bytes": 536870912,
        "process_limit": 32, "execution_backend": "disabled", "bubblewrap": "/usr/bin/bwrap",
        "trusted_runner_enabled": True, "retention_days": 30,
    }


def write_config(root, change=None):
    document = config_document(root)
    if change:
        change(document)
    path = root / "worker.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


class WorkerConfigTests(unittest.TestCase):
    def test_valid_config_and_private_token(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            token = root / "token"
            token.write_text("x" * 32, encoding="utf-8")
            token.chmod(0o600)
            config = load_worker_config(write_config(root))
            self.assertEqual(config.worker_id, "test-worker")
            self.assertEqual(load_token(token), "x" * 32)

    def test_rejects_public_bind_unknown_fields_and_bad_limits(self):
        changes = (
            lambda doc: doc.update(bind_host="8.8.8.8"),
            lambda doc: doc.update(unexpected=True),
            lambda doc: doc.update(concurrency=0),
            lambda doc: doc.update(default_timeout_seconds=61),
            lambda doc: doc.update(state_dir="relative"),
            lambda doc: doc.update(concurrency=2, memory_bytes=32 * 1024 ** 3),
            lambda doc: doc.update(concurrency=32, process_limit=256),
        )
        for change in changes:
            with self.subTest(change=change), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                with self.assertRaises(WorkerConfigError):
                    load_worker_config(write_config(root, change))

    def test_rejects_exposed_or_short_token(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "token"
            path.write_text("short", encoding="utf-8")
            path.chmod(0o644)
            with self.assertRaises(WorkerConfigError): load_token(path)
            path.write_text("z" * 40, encoding="utf-8")
            with self.assertRaises(WorkerConfigError): load_token(path)


class JobStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.store = JobStore(Path(self.temporary.name) / "jobs.sqlite3")
        self.limits = {"timeout_seconds": 10}

    def tearDown(self): self.store.close(); self.temporary.cleanup()

    def create(self, name="job_a"):
        return self.store.create(name, "reference_suite", "worker", "1.0.0", self.limits, {})

    def test_queue_claim_finish_and_persistence(self):
        self.create()
        claimed = self.store.claim_next()
        self.assertEqual(claimed["state"], "running")
        done = self.store.finish("job_a", "succeeded", exit_status=0, artifacts=[],
                                 resource_usage={"memory.events": {"oom_kill": 0}})
        self.assertEqual(done["state"], "succeeded")
        self.assertEqual(done["resource_usage"]["memory.events"]["oom_kill"], 0)
        reopened = JobStore(Path(self.temporary.name) / "jobs.sqlite3")
        self.assertEqual(reopened.get("job_a")["state"], "succeeded")
        reopened.close()

    def test_cancelled_queue_is_never_claimed(self):
        self.create()
        accepted, job = self.store.cancel("job_a")
        self.assertTrue(accepted)
        self.assertEqual(job["state"], "cancelled")
        self.assertIsNone(self.store.claim_next())

    def test_running_cancel_wins_completion_race(self):
        self.create(); self.store.claim_next(); self.store.cancel("job_a")
        job = self.store.finish("job_a", "succeeded", exit_status=0)
        self.assertEqual(job["state"], "cancelled")

    def test_restart_recovery_marks_only_running_interrupted(self):
        self.create("job_running"); self.create("job_queued")
        self.store.claim_next()
        self.assertEqual(self.store.recover(), 1)
        self.assertEqual(self.store.get("job_running")["state"], "interrupted")
        self.assertEqual(self.store.get("job_queued")["state"], "queued")

    def test_retention_deletes_only_terminal_record(self):
        self.create("job_active")
        with self.assertRaises(JobError): self.store.delete_terminal("job_active")
        self.create("job_done"); self.store.claim_next(); self.store.finish("job_active", "succeeded")
        # The FIFO claim completed job_active; complete job_done separately.
        self.store.claim_next(); self.store.finish("job_done", "failed")
        self.store.delete_terminal("job_done")
        self.assertIsNone(self.store.get("job_done"))

    def test_concurrent_claim_is_unique(self):
        self.create()
        results = []
        def claim():
            try: results.append(self.store.claim_next())
            finally: self.store.close()
        threads = [threading.Thread(target=claim) for _ in range(8)]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertEqual(sum(item is not None for item in results), 1)


class ArtifactTests(unittest.TestCase):
    def test_inventory_checksum_and_download(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); (root / "nested").mkdir(); (root / "nested" / "asset.glb").write_bytes(b"GLB")
            items = inventory(root, 100)
            self.assertEqual(items[0]["name"], "nested/asset.glb")
            self.assertEqual(resolve_download(root, "nested/asset.glb", items).read_bytes(), b"GLB")

    def test_nested_empty_regular_file_is_a_valid_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); destination = root / "output"; destination.mkdir()
            stream = io.BytesIO()
            with tarfile.open(fileobj=stream, mode="w|") as archive:
                item = tarfile.TarInfo("nested/empty.log"); item.size = 0
                archive.addfile(item, io.BytesIO(b""))
            stream.seek(0); errors = []
            _receive_tar(stream, destination, 1024, 0, errors)
            self.assertEqual(errors, [])
            self.assertEqual(inventory(destination, 1024)[0]["size"], 0)

    def test_rejects_traversal_symlink_special_and_size(self):
        for value in ("../secret", "/etc/passwd", "a\\b", ""):
            with self.assertRaises(ArtifactError): safe_name(value)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); outside = root.parent / "outside-worker-test"
            outside.write_text("secret", encoding="utf-8")
            os.symlink(str(outside), str(root / "escape"))
            with self.assertRaises(ArtifactError): inventory(root, 100)
            os.unlink(str(root / "escape")); (root / "large").write_bytes(b"x" * 11)
            with self.assertRaises(ArtifactError): inventory(root, 10)
            outside.unlink()

    def test_detects_post_inventory_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); path = root / "report.json"; path.write_text("one", encoding="utf-8")
            items = inventory(root, 100); path.write_text("two", encoding="utf-8")
            with self.assertRaises(ArtifactError): resolve_download(root, "report.json", items)

    def test_open_download_uses_verified_descriptor_and_rejects_hardlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); original = root / "one"; linked = root / "two"
            original.write_bytes(b"data"); os.link(str(original), str(linked))
            with self.assertRaises(ArtifactError): inventory(root, 100)
            linked.unlink(); items = inventory(root, 100)
            with open_download(root, "one", items) as handle:
                self.assertEqual(handle.read(), b"data")


class ProcessControlTests(unittest.TestCase):
    def limits(self, timeout):
        # These local fixtures run under the developer's real UID.
        # RLIMIT_NPROC counts existing UID tasks, including desktop threads.
        import subprocess
        import os

        tasks = subprocess.check_output(
            ["ps", "-u", str(os.getuid()), "-L", "--no-headers"],
            text=True,
        )
        process_limit = max(32, len(tasks.splitlines()) + 128)

        return {"cpu_seconds": 10, "memory_bytes": 512 * 1024 ** 2,
                "process_limit": process_limit,
                "output_bytes": 1024 ** 2, "timeout_seconds": timeout}

    def test_timeout_kills_descendant_process(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); marker = root / "descendant-survived"
            code = "import subprocess,time,sys; subprocess.Popen([sys.executable,'-c',\"import time,pathlib;time.sleep(1);pathlib.Path(r'{}').write_text('bad')\"]); time.sleep(5)".format(marker)
            status, timed_out, cancelled = _run([sys.executable, "-c", code], root, os.environ.copy(), root / "log", self.limits(0.2), threading.Event())
            self.assertTrue(timed_out); self.assertFalse(cancelled); self.assertNotEqual(status, 0)
            time.sleep(1.1)
            self.assertFalse(marker.exists())

    def test_cancellation_terminates_process(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); event = threading.Event()
            threading.Timer(0.15, event.set).start()
            status, timed_out, cancelled = _run([sys.executable, "-c", "import time; time.sleep(5)"], root, os.environ.copy(), root / "log", self.limits(5), event)
            self.assertTrue(cancelled); self.assertFalse(timed_out); self.assertNotEqual(status, 0)

    def test_cgroup_attach_failure_never_releases_launcher_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); marker = root / "escaped"
            launcher = root / "fake-bwrap"
            launcher.write_text(
                "#!/usr/bin/python3\nimport os,sys\nargs=sys.argv[1:]\n"
                "assert args[0]=='--block-fd' and args[2]=='--seccomp'\n"
                "os.read(int(args[1]),1)\nos.execv(args[4],args[4:])\n",
                encoding="utf-8")
            launcher.chmod(0o755)
            code = "import time,pathlib;time.sleep(.2);pathlib.Path(r'{}').write_text('bad')".format(marker)
            with mock.patch.object(CgroupV2, "attach", side_effect=OSError("attach denied")):
                with self.assertRaises(OSError):
                    _run([str(launcher), sys.executable, "-c", code], root,
                         os.environ.copy(), root / "log", self.limits(5), threading.Event(),
                         cgroup_root=root / "job-cgroup", isolation_executable=launcher)
            time.sleep(0.3)
            self.assertFalse(marker.exists())

    def test_unavailable_namespace_fails_closed(self):
        self.assertFalse(bubblewrap_available(Path("/definitely/missing/bwrap")))

    def test_seccomp_filter_is_well_formed_and_arch_guarded(self):
        program = _seccomp_filter_bytes()
        self.assertEqual(len(program) % 8, 0)
        self.assertGreater(len(program), 30 * 8)
        self.assertIn(__import__("struct").pack("=I", 0xC000003E), program)

    def test_service_cgroup_capacity_must_cover_declared_ceiling(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "memory.max").write_text(str(1024))
            (root / "pids.max").write_text("8")
            group = CgroupV2(root)
            self.assertTrue(group.capacity_satisfies(1024, 8))
            self.assertFalse(group.capacity_satisfies(1025, 8))
            (root / "memory.max").write_text("max")
            self.assertFalse(group.capacity_satisfies(1, 1))

    def test_cgroup_initialization_moves_api_before_enabling_controllers(self):
        import assetlab.worker_executor as executor
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, value in (("cgroup.controllers", "memory pids cpu"),
                                ("cgroup.subtree_control", ""),
                                ("memory.max", "4096"), ("pids.max", "16")):
                (root / name).write_text(value)
            with mock.patch.object(CgroupV2, "current", return_value=root), \
                 mock.patch.object(CgroupV2, "probe", return_value=True):
                result = initialize_cgroup_v2(2048, 8)
            self.assertTrue(result["available"])
            self.assertEqual((root / "api" / "cgroup.procs").read_text(), str(os.getpid()))
            self.assertEqual((root / "cgroup.subtree_control").read_text(), "+memory +pids")
        executor._CGROUP_ROOT = None
        executor._CGROUP_DIAGNOSTIC = {"available": False, "error": "not initialized"}

    def test_cgroup_evidence_parses_memory_and_pid_events(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "memory.events").write_text("low 0\nhigh 1\noom 2\noom_kill 1\n")
            (root / "pids.events").write_text("max 3\n")
            (root / "memory.max").write_text("805306368\n")
            evidence = CgroupV2.evidence(root)
            self.assertEqual(evidence["memory.events"]["oom_kill"], 1)
            self.assertEqual(evidence["pids.events"]["max"], 3)
            self.assertEqual(evidence["memory.max"], "805306368")

    def test_uid_process_rlimit_uses_admin_service_ceiling_not_job_ceiling(self):
        limits = self.limits(5)
        limits["process_limit"] = 64
        limits["uid_process_limit"] = 512
        with mock.patch("assetlab.worker_executor.resource.setrlimit") as setrlimit, \
             mock.patch("assetlab.worker_executor.os.umask"):
            _limits(limits)()
        nproc = [call.args[1] for call in setrlimit.call_args_list
                 if call.args[0] == __import__("resource").RLIMIT_NPROC]
        self.assertEqual(nproc, [(512, 512)])
        self.assertNotEqual(nproc[0], (limits["process_limit"],) * 2)

    def test_bubblewrap_command_uses_outer_bounded_tmpfs_without_cgroup_namespace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            document = config_document(root); document["execution_backend"] = "bubblewrap"
            config = WorkerConfig(**{key: Path(value) if key in {
                "state_dir", "toolkit_root", "blender", "token_file", "bubblewrap"} else value
                for key, value in document.items()})
            for name in ("input", "tmp"): (root / name).mkdir()
            with mock.patch("assetlab.worker_executor.bubblewrap_readiness",
                            return_value={"available": True, "exit_status": 0, "stderr": ""}):
                command = bubblewrap_command(config, root, root, "script.py", 2 * 1024 * 1024)
            self.assertEqual(command[:4], ["/usr/bin/unshare", "--user", "--map-root-user", "--mount"])
            self.assertIn("bal_sandbox_bootstrap.py", " ".join(command))
            self.assertIn("--size-bytes", command)
            self.assertNotIn("--size", command)
            self.assertNotIn("--unshare-cgroup", command)

    def test_trusted_command_replaces_executed_runner_not_bind_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); document = config_document(root)
            document["execution_backend"] = "bubblewrap"
            config = WorkerConfig(**{key: Path(value) if key in {
                "state_dir", "toolkit_root", "blender", "token_file", "bubblewrap"} else value
                for key, value in document.items()})
            for name in ("input", "tmp"): (root / name).mkdir()
            with mock.patch("assetlab.worker_executor.bubblewrap_readiness",
                            return_value={"available": True, "exit_status": 0, "stderr": ""}):
                command = bubblewrap_trusted_command(
                    config, root, root, ["/usr/bin/python3", "/toolkit/tests/suite.py"], 1024)
            self.assertEqual(command[-4:], ["/sandbox-runner.py", "--command",
                                            "/usr/bin/python3", "/toolkit/tests/suite.py"])
            bind_destination = command.index("/sandbox-runner.py")
            self.assertTrue(command[bind_destination - 1].endswith("bal_sandbox_runner.py"))

    def test_runner_rejection_is_reported_specifically_with_log_tail(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); output = root / "output"; output.mkdir()
            code = ("import sys;print('BAL_ARTIFACT_REJECTED symlink output file: /job/output/bad',"
                    "file=sys.stderr,flush=True);raise SystemExit(125)")
            with self.assertRaises(ExecutionError) as caught:
                _run([sys.executable, "-c", code], root, os.environ.copy(), root / "log",
                     self.limits(5), threading.Event(), artifact_destination=output)
            self.assertEqual(caught.exception.code, "artifact_validation")
            self.assertIn("symlink output file", str(caught.exception))

    def test_file_size_resource_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); limits = self.limits(5); limits["output_bytes"] = 1024
            status, timed_out, cancelled = _run(
                [sys.executable, "-c", "import os; f=os.open('large.bin',os.O_WRONLY|os.O_CREAT,0o600); n=os.write(f,b'x'*4096); os.close(f); raise SystemExit(0 if n==4096 else 7)"],
                root, os.environ.copy(), root / "log", limits, threading.Event())
            self.assertNotEqual(status, 0); self.assertFalse(timed_out); self.assertFalse(cancelled)
            self.assertLessEqual((root / "large.bin").stat().st_size, 1024)

    def test_persistent_storage_reserve_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); destination = root / "output"; destination.mkdir()
            stream = io.BytesIO()
            with tarfile.open(fileobj=stream, mode="w") as archive:
                data = b"x" * 4096; info = tarfile.TarInfo("artifact.bin"); info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
            stream.seek(0); errors = []
            free = __import__("shutil").disk_usage(str(root)).free
            _receive_tar(stream, destination, 8192, free, errors)
            self.assertTrue(errors)
            self.assertFalse((destination / "artifact.bin").exists())


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        document = config_document(root)
        self.config = WorkerConfig(**{
            key: Path(value) if key in {"state_dir", "toolkit_root", "blender", "token_file", "bubblewrap"} else value
            for key, value in document.items()
        })
        self.runtime = WorkerRuntime(self.config, "t" * 32)
        self.server = WorkerHTTPServer(("127.0.0.1", 0), self.runtime)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.runtime.stop(); self.thread.join(); self.temporary.cleanup()

    def request(self, method, path, body=None, token=True, content_type="application/json"):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Content-Type": content_type}
        if token: headers["Authorization"] = "Bearer " + "t" * 32
        data = json.dumps(body).encode() if body is not None else None
        connection.request(method, path, body=data, headers=headers)
        response = connection.getresponse(); payload = response.read(); connection.close()
        return response.status, response.getheaders(), payload

    def test_health_and_authentication(self):
        self.assertEqual(self.request("GET", "/healthz", token=False)[0], 200)
        self.assertEqual(self.request("GET", "/api/v1/status", token=False)[0], 401)
        self.assertEqual(self.request("GET", "/api/v1/status")[0], 200)

    def test_submit_list_get_cancel(self):
        status, headers, payload = self.request("POST", "/api/v1/jobs", {"job_type": "reference_suite", "toolkit_version": "1.0.0"})
        self.assertEqual(status, 202)
        job = json.loads(payload); job_id = job["id"]
        self.assertEqual(self.request("GET", "/api/v1/jobs/" + job_id)[0], 200)
        self.assertEqual(self.request("GET", "/api/v1/jobs")[0], 200)
        status, _, payload = self.request("POST", "/api/v1/jobs/{}/cancel".format(job_id), {})
        self.assertEqual(status, 202); self.assertTrue(json.loads(payload)["accepted"])

    def test_artifact_download_requires_auth_and_matches_inventory(self):
        status, _, payload = self.request("POST", "/api/v1/jobs", {"job_type": "reference_suite", "toolkit_version": "1.0.0"})
        job_id = json.loads(payload)["id"]
        output = self.config.jobs_dir / job_id / "output"; (output / "report.json").write_bytes(b"{}")
        from assetlab.worker_artifacts import inventory
        self.runtime.store._connect().execute("UPDATE jobs SET artifacts_json=? WHERE id=?", (json.dumps(inventory(output, 100)), job_id))
        path = "/api/v1/jobs/{}/artifacts/report.json".format(job_id)
        self.assertEqual(self.request("GET", path, token=False)[0], 401)
        status, _, payload = self.request("GET", path)
        self.assertEqual(status, 200); self.assertEqual(payload, b"{}")

    def test_asset_inputs_are_staged_and_traversal_rejected(self):
        request = {"job_type": "asset_script", "toolkit_version": "1.0.0", "script": "print('ok')",
                   "inputs": [{"name": "data/value.txt", "content_base64": "dmFsdWU="}]}
        status, _, payload = self.request("POST", "/api/v1/jobs", request)
        self.assertEqual(status, 202)
        root = self.config.jobs_dir / json.loads(payload)["id"] / "input"
        self.assertEqual((root / "data" / "value.txt").read_text(), "value")
        request["inputs"][0]["name"] = "../secret"
        self.assertEqual(self.request("POST", "/api/v1/jobs", request)[0], 400)

    def test_client_may_only_reduce_resource_limits(self):
        body = {"job_type":"asset_script", "toolkit_version":"1.0.0", "script":"pass",
                "cpu_seconds":2, "memory_bytes":128*1024**2, "process_limit":4,
                "output_bytes":1024**2, "timeout_seconds":3}
        status, _, payload = self.request("POST", "/api/v1/jobs", body)
        self.assertEqual(status, 202)
        limits = json.loads(payload)["limits"]
        self.assertEqual(limits["process_limit"], 4)
        body["memory_bytes"] = self.config.memory_bytes + 1
        self.assertEqual(self.request("POST", "/api/v1/jobs", body)[0], 400)

    def test_malformed_unknown_and_wrong_media(self):
        self.assertEqual(self.request("POST", "/api/v1/jobs", {"job_type": "bad", "toolkit_version": "1.0.0"})[0], 400)
        self.assertEqual(self.request("POST", "/api/v1/jobs", {}, content_type="text/plain")[0], 415)
        self.assertEqual(self.request("GET", "/api/v1/nope")[0], 404)
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request("POST", "/api/v1/jobs", body=b"{", headers={"Authorization": "Bearer " + "t" * 32, "Content-Type": "application/json"})
        response = connection.getresponse(); response.read(); self.assertEqual(response.status, 400); connection.close()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request("POST", "/api/v1/jobs", body=b"x", headers={"Authorization": "Bearer " + "t" * 32, "Content-Type": "application/json", "Content-Length": str(self.config.max_request_bytes + 1)})
        response = connection.getresponse(); response.read(); self.assertEqual(response.status, 413); connection.close()


def git(root, *args):
    environment = os.environ.copy()
    environment.update(GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid", GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid")
    return subprocess.run(["git", "-C", str(root)] + list(args), check=True, env=environment, stdout=subprocess.PIPE)


class RealExecutorTests(unittest.TestCase):
    def test_trusted_suite_runs_real_subprocess_and_records_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); repo = root / "repo"; repo.mkdir(); git(repo, "init", "-q")
            (repo / "VERSION").write_text("9.8.1\n", encoding="utf-8")
            (repo / "tests").mkdir()
            (repo / "tests" / "run_reference_suite.py").write_text(
                "import argparse,pathlib; p=argparse.ArgumentParser(); p.add_argument('--blender'); p.add_argument('--output-dir'); a=p.parse_args(); pathlib.Path(a.output_dir).mkdir(parents=True,exist_ok=True); pathlib.Path(a.output_dir,'result.json').write_text('{\\\"status\\\":\\\"PASS\\\"}')\n",
                encoding="utf-8",
            )
            (repo / "tests" / "blender_acceptance.py").write_text("print('fixture')\n", encoding="utf-8")
            (repo / "assetlab").mkdir(); (repo / "assetlab" / "__init__.py").write_text("\n", encoding="utf-8")
            git(repo, "add", "."); git(repo, "commit", "-q", "-m", "fixture")
            built = release.build_release(repo, "HEAD", output_dir=root / "release")
            deployment.install_release(built["archive"], built["manifest"], prefix=root / "prefix", require_root=False)
            blender = root / "blender"
            blender.write_text("#!/bin/sh\necho 'Blender 4.5.17 LTS'\n", encoding="utf-8"); blender.chmod(0o755)
            config = WorkerConfig(
                worker_id="fixture", bind_host="127.0.0.1", port=1, state_dir=root / "state",
                toolkit_root=root / "prefix", blender=blender, token_file=root / "token", concurrency=1,
                max_request_bytes=65536, max_input_bytes=65536, max_output_bytes=1048576,
                default_timeout_seconds=10, max_timeout_seconds=30, cpu_seconds=30,
                memory_bytes=512 * 1024 ** 2, process_limit=32, execution_backend="disabled",
                bubblewrap=Path("/missing"), trusted_runner_enabled=True, retention_days=30,
            )
            job_root = root / "job"
            for name in ("input", "output", "logs", "tmp"): (job_root / name).mkdir(parents=True)
            job = {"job_type": "reference_suite", "requested_version": "9.8.1", "request": {},
                   "limits": {"timeout_seconds": 10, "cpu_seconds": 20, "memory_bytes": 512 * 1024 ** 2,
                              "process_limit": 32, "output_bytes": 1048576}}
            result = WorkerExecutor(config).execute(job, job_root, threading.Event())
            self.assertEqual(result["state"], "succeeded")
            self.assertEqual(result["artifacts"][0]["name"], "result.json")
            self.assertEqual(result["verified_toolkit"]["version"], "9.8.1")

    def test_asset_script_refuses_missing_isolation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = config_document(root); config["bubblewrap"] = "/missing/bwrap"
            config = WorkerConfig(**{key: Path(value) if key in {"state_dir", "toolkit_root", "blender", "token_file", "bubblewrap"} else value for key, value in config.items()})
            with self.assertRaises(ExecutionError):
                from assetlab.worker_executor import bubblewrap_command
                bubblewrap_command(config, root, root, "script.py")

    def test_missing_exact_toolkit_version_fails_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); document = config_document(root)
            config = WorkerConfig(**{key: Path(value) if key in {"state_dir", "toolkit_root", "blender", "token_file", "bubblewrap"} else value for key, value in document.items()})
            job_root = root / "job"
            for name in ("input", "output", "logs", "tmp"): (job_root / name).mkdir(parents=True)
            job = {"job_type": "reference_suite", "requested_version": "9.9.9", "request": {},
                   "limits": {"timeout_seconds": 1, "cpu_seconds": 2, "memory_bytes": 512 * 1024 ** 2,
                              "process_limit": 8, "output_bytes": 1024}}
            with self.assertRaises(ExecutionError) as caught:
                WorkerExecutor(config).execute(job, job_root, threading.Event())
            self.assertEqual(caught.exception.code, "toolkit_integrity")


if __name__ == "__main__": unittest.main()
