"""Laptop-side unit tests for the remote runner and version metadata."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from assetlab import __version__
from assetlab import remote


class VersionTests(unittest.TestCase):
    def test_version_matches_single_source(self):
        self.assertEqual((REPOSITORY_ROOT / "VERSION").read_text(encoding="utf-8").strip(), __version__)
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")


class ConfigTests(unittest.TestCase):
    def make_config(self, directory):
        path = Path(directory) / "workers.json"
        path.write_text(
            json.dumps(
                {
                    "defaults": {"port": 22, "connect_timeout": 5},
                    "workers": {
                        "alpha": {
                            "host": "10.0.0.10",
                            "user": "tester",
                            "blender": "$HOME/.local/bin/blender",
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        return path

    def test_resolve_and_override(self):
        with tempfile.TemporaryDirectory() as directory:
            config = remote.load_config(self.make_config(directory))
            worker = remote.resolve_worker(config, "alpha", host="127.0.0.1", port=2222)
            self.assertEqual(worker.host, "127.0.0.1")
            self.assertEqual(worker.port, 2222)
            self.assertEqual(worker.user, "tester")
            self.assertEqual(worker.connect_timeout, 5.0)

    def test_unknown_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            config = remote.load_config(self.make_config(directory))
            with self.assertRaises(remote.ConfigError):
                remote.resolve_worker(config, "missing")

    def test_invalid_port_and_path(self):
        with tempfile.TemporaryDirectory() as directory:
            config = remote.load_config(self.make_config(directory))
            with self.assertRaises(remote.ConfigError):
                remote.resolve_worker(config, "alpha", port=0)
            with self.assertRaises(remote.ConfigError):
                remote.resolve_worker(config, "alpha", blender="bad path;rm -rf /")
            with self.assertRaises(remote.ConfigError):
                remote.resolve_worker(config, "alpha", connect_timeout=float("nan"))

    def test_reject_invalid_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(remote.ConfigError):
                remote.load_config(path)

    def test_run_ids_are_safe_and_unique(self):
        first = remote.new_run_id()
        second = remote.new_run_id()
        self.assertNotEqual(first, second)
        self.assertRegex(first, r"^[A-Za-z0-9T_-]+$")


class SnapshotTests(unittest.TestCase):
    def test_stage_source_is_allowlisted_and_excludes_caches(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "repo"
            (source / "references").mkdir(parents=True)
            (source / "assetlab").mkdir()
            (source / "assetlab" / "version.py").write_text("VERSION = 'x'\n", encoding="utf-8")
            (source / "references" / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
            (source / "references" / "__pycache__").mkdir()
            (source / "references" / "__pycache__" / "junk.pyc").write_bytes(b"junk")
            (source / "tests").mkdir()
            (source / "tests" / "probe.py").write_text("print('probe')\n", encoding="utf-8")
            (source / "output").mkdir()
            (source / "output" / "secret.txt").write_text("not source", encoding="utf-8")
            (source / "VERSION").write_text("9.9.9\n", encoding="utf-8")

            first = remote.stage_source(source, Path(directory) / "stage1")
            second = remote.stage_source(source, Path(directory) / "stage2")
            files = set(first["files"])
            self.assertIn("assetlab/version.py", files)
            self.assertIn("references/module.py", files)
            self.assertIn("tests/probe.py", files)
            self.assertNotIn("output/secret.txt", files)
            self.assertFalse(any("__pycache__" in item for item in files))
            self.assertEqual(first["digest_sha256"], second["digest_sha256"])
            self.assertTrue(re.fullmatch(r"[0-9a-f]{64}", first["digest_sha256"]))

    def test_stage_source_rejects_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(remote.ConfigError):
                remote.stage_source(directory, Path(directory) / "stage", source_paths=("../etc/passwd",))


class RemotePathTests(unittest.TestCase):
    def test_home_expansion(self):
        self.assertEqual(remote.remote_path("~/runs/x", "/home/tester"), "/home/tester/runs/x")
        self.assertEqual(remote.remote_path("$HOME/runs/x", "/home/tester"), "/home/tester/runs/x")
        self.assertEqual(remote.remote_path("/tmp/x", "/home/tester"), "/tmp/x")

    def test_traversal_rejected(self):
        with self.assertRaises(remote.ConfigError):
            remote.remote_path("~/runs/../../etc", "/home/tester")
        with self.assertRaises(remote.ConfigError):
            remote.remote_path("relative/path", "/home/tester")


class CommandTests(unittest.TestCase):
    def test_job_commands(self):
        self.assertIn("run_reference_suite.py", remote.build_job_command("suite"))
        self.assertIn(
            "blender_acceptance.py",
            remote.build_job_command("acceptance"),
        )
        self.assertEqual(
            remote.build_job_command("command", "python3 tests/remote_job_probe.py --exit-code 7"),
            "python3 tests/remote_job_probe.py --exit-code 7",
        )
        with self.assertRaises(remote.ConfigError):
            remote.build_job_command("command", "")

    def test_remote_run_exports_environment_before_expansion(self):
        command = remote.compose_remote_run(
            "/remote/source",
            "/remote/output",
            "/opt/blender",
            '"$BLENDER" --background --python tests/blender_acceptance.py',
            600,
        )
        self.assertIn("export BLENDER=/opt/blender", command)
        self.assertIn("export BAL_OUTPUT_DIR=/remote/output", command)
        self.assertLess(command.index("export BLENDER"), command.index("timeout"))
        self.assertIn('"$BLENDER"', command)

    def test_timeout_process_is_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            result = remote._run_to_log(
                [sys.executable, "-c", "import time; time.sleep(5)"],
                Path(directory) / "timeout.log",
                0.2,
            )
            self.assertTrue(result["timed_out"])
            self.assertNotEqual(result["exit_code"], 0)


if __name__ == "__main__":
    unittest.main()
