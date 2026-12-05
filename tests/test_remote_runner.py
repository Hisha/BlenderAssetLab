"""Laptop-side unit tests for the remote runner and version metadata."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from assetlab import __version__
from assetlab import deployment, release, remote
from assetlab.environment import BlenderVersionError, parse_blender_version, require_blender_version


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

    def test_stage_source_rejects_symlink_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "repo"
            (source / "references").mkdir(parents=True)
            (source / "VERSION").write_text("1.0.0\n", encoding="utf-8")
            outside = Path(directory) / "outside.txt"
            outside.write_text("outside repository\n", encoding="utf-8")
            os.symlink(str(outside), str(source / "references" / "escape.py"))
            with self.assertRaises(remote.ConfigError):
                remote.stage_source(source, Path(directory) / "stage")

    def test_stage_source_rejects_symlink_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "repo"
            source.mkdir()
            (source / "VERSION").write_text("1.0.0\n", encoding="utf-8")
            outside = Path(directory) / "outside"
            outside.mkdir()
            (outside / "secret.txt").write_text("secret\n", encoding="utf-8")
            os.symlink(str(outside), str(source / "references"))
            with self.assertRaises(remote.ConfigError):
                remote.stage_source(source, Path(directory) / "stage")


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

    def test_stage_transfer_failure_is_recorded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "workers.json"
            config.write_text(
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
            arguments = remote.build_parser().parse_args(
                [
                    "--config",
                    str(config),
                    "--worker",
                    "alpha",
                    "--job",
                    "command",
                    "--command",
                    "python3 probe.py",
                    "--output-dir",
                    str(root / "results"),
                ]
            )
            failure = {
                "exit_code": 23,
                "timed_out": False,
                "duration_seconds": 0.01,
                "log": str(root / "stage.log"),
            }
            success = {
                "exit_code": 0,
                "timed_out": False,
                "duration_seconds": 0.01,
                "log": str(root / "mkdir.log"),
                "output": "",
            }
            with mock.patch.object(remote, "remote_home", return_value="/home/tester"):
                with mock.patch.object(remote, "_run_capture", return_value=success):
                    with mock.patch.object(remote, "_run_to_log", return_value=failure):
                        code = remote.execute_job(arguments)
            self.assertEqual(code, 23)
            manifests = list((root / "results").rglob("run_manifest.json"))
            self.assertEqual(len(manifests), 1)
            document = json.loads(manifests[0].read_text(encoding="utf-8"))
            self.assertEqual(document["status"], "ERROR")
            self.assertIn("source snapshot transfer", document["error"])
            self.assertFalse(document["timed_out"])


class BlenderVersionTests(unittest.TestCase):
    def test_parse_and_require(self):
        self.assertEqual(parse_blender_version("Blender 4.5.17 LTS"), (4, 5, 17))
        self.assertEqual(parse_blender_version("Blender 4.5.17"), (4, 5, 17))
        self.assertEqual(require_blender_version("Blender 4.5.17 LTS"), (4, 5, 17))
        for line in ("Blender 5.2.1", "Blender 4.5.16 LTS", "not Blender", ""):
            with self.assertRaises(BlenderVersionError):
                require_blender_version(line)
        with self.assertRaises(BlenderVersionError):
            require_blender_version("Blender 4.5.17 LTS", "4.5.16")


class InstalledJobTests(unittest.TestCase):
    def worker(self):
        return remote.Worker(
            name="fixture",
            host="127.0.0.1",
            user="tester",
            port=2222,
            blender="/opt/blender",
            remote_root="~/.cache/runs",
            connect_timeout=5,
            transfer_timeout=30,
        )

    def test_rsync_uses_the_same_ssh_options(self):
        worker = self.worker()
        ssh = remote._rsync_ssh(worker)
        self.assertIn("BatchMode=yes", ssh)
        self.assertIn("-p 2222", ssh)
        self.assertIn("-o ConnectTimeout=5", ssh)

    def test_installed_commands(self):
        self.assertIn("tests/run_reference_suite.py", remote.build_installed_job_command("suite-installed"))
        self.assertIn("tests/blender_acceptance.py", remote.build_installed_job_command("acceptance-installed"))
        self.assertEqual(
            remote.build_installed_job_command("command-installed", "python3 probe.py"),
            "python3 probe.py",
        )
        with self.assertRaises(remote.ConfigError):
            remote.build_installed_job_command("suite")
        with self.assertRaises(remote.ConfigError):
            remote.build_installed_job_command("command-installed", "")

    def test_installed_run_exports_release_context_and_no_bytecode(self):
        command = remote.compose_remote_run(
            "/opt/blenderassetlab/versions/1.0.0",
            "/tmp/output",
            "/opt/blender",
            "python3 -B tests/run_reference_suite.py",
            600,
            release={
                "version": "1.0.0",
                "commit": "a" * 40,
                "manifest_sha256": "b" * 64,
                "content_digest_sha256": "c" * 64,
                "path": "/opt/blenderassetlab/versions/1.0.0",
            },
            installed=True,
        )
        self.assertIn("export PYTHONDONTWRITEBYTECODE=1", command)
        self.assertIn("export PYTHONPYCACHEPREFIX=/tmp/output/pycache", command)
        self.assertIn("export BAL_RELEASE_VERSION=1.0.0", command)
        self.assertIn("export BAL_INSTALLED_RELEASE=1", command)
        self.assertIn("cd /opt/blenderassetlab/versions/1.0.0", command)


class RemoteDigestTests(unittest.TestCase):
    def test_remote_script_matches_local_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "tree"
            (root / "a").mkdir(parents=True)
            (root / "a" / "b.txt").write_text("alpha\n", encoding="utf-8")
            (root / "a.txt").write_text("beta\n", encoding="utf-8")
            (root / "z").mkdir()
            (root / "z" / "c.txt").write_text("gamma\n", encoding="utf-8")
            expected, files = remote.sha256_tree(root)
            process = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    remote.REMOTE_DIGEST_SCRIPT,
                    str(root),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=30,
            )
            self.assertEqual(process.returncode, 0, process.stdout)
            document = json.loads(process.stdout.strip().splitlines()[-1])
            self.assertTrue(document["ok"])
            self.assertEqual(document["digest_sha256"], expected)
            self.assertEqual(document["files"], files)

    def test_remote_script_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "tree"
            root.mkdir()
            outside = Path(directory) / "outside.txt"
            outside.write_text("outside\n", encoding="utf-8")
            os.symlink(str(outside), str(root / "escape.txt"))
            process = subprocess.run(
                [sys.executable, "-c", remote.REMOTE_DIGEST_SCRIPT, str(root)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=30,
            )
            self.assertNotEqual(process.returncode, 0)
            self.assertFalse(json.loads(process.stdout.strip().splitlines()[-1])["ok"])


class RemoteVerifyScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="bal-verify-")
        cls.root = Path(cls.temporary.name)
        built = release.build_release(
            REPOSITORY_ROOT, "v1.0.0", output_dir=cls.root / "artifacts", tag="v1.0.0"
        )
        cls.built = built
        cls.prefix = cls.root / "prefix"
        deployment.install_release(
            built["archive"],
            built["manifest"],
            prefix=cls.prefix,
            require_root=False,
        )
        deployment.activate_release(cls.prefix, "1.0.0", require_root=False)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def run_verifier(self, root=None):
        command = [
            sys.executable,
            "-c",
            release.REMOTE_VERIFY_SCRIPT,
            str(root or (self.prefix / "versions" / "1.0.0")),
            "--prefix",
            str(self.prefix),
        ]
        process = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=120,
        )
        document = json.loads(process.stdout.strip().splitlines()[-1])
        return process.returncode, document

    def test_verifier_accepts_matching_release(self):
        code, document = self.run_verifier()
        self.assertEqual(code, 0, document)
        self.assertTrue(document["ok"])
        self.assertEqual(document["version"], "1.0.0")
        self.assertEqual(document["content_digest_sha256"], release.load_manifest(Path(self.built["manifest"]))["content_digest_sha256"])
        self.assertEqual(document["prefix"]["current"], "versions/1.0.0")

    def test_verifier_rejects_tampered_release(self):
        target = self.prefix / "versions" / "1.0.0" / "references" / "primitives.py"
        original = target.read_bytes()
        try:
            target.write_bytes(original + b"\n# tampered\n")
            code, document = self.run_verifier()
            self.assertNotEqual(code, 0)
            self.assertFalse(document["ok"])
            self.assertTrue(any("hash mismatch" in error for error in document["errors"]))
        finally:
            target.write_bytes(original)

    def test_verifier_rejects_bad_current_link(self):
        current = self.prefix / "current"
        original = os.readlink(str(current))
        try:
            current.unlink()
            os.symlink("versions/9.9.9", str(current))
            code, document = self.run_verifier()
            self.assertNotEqual(code, 0)
            self.assertTrue(any("current" in error for error in document["errors"]))
        finally:
            current.unlink()
            os.symlink(original, str(current))


class RemoteVerifyManifestDigestTests(unittest.TestCase):
    """Regression test: the remote verifier must return the manifest digest."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="bal-verify-digest-")
        cls.root = Path(cls.temporary.name)
        built = release.build_release(
            REPOSITORY_ROOT, "v1.0.0", output_dir=cls.root / "artifacts", tag="v1.0.0"
        )
        cls.built = built
        cls.prefix = cls.root / "prefix"
        deployment.install_release(
            built["archive"],
            built["manifest"],
            prefix=cls.prefix,
            require_root=False,
        )
        deployment.activate_release(cls.prefix, "1.0.0", require_root=False)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def run_verifier(self, root=None):
        command = [
            sys.executable,
            "-c",
            release.REMOTE_VERIFY_SCRIPT,
            str(root or (self.prefix / "versions" / "1.0.0")),
            "--prefix",
            str(self.prefix),
        ]
        process = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=120,
        )
        document = json.loads(process.stdout.strip().splitlines()[-1])
        return process.returncode, document

    def test_verifier_returns_manifest_sha256_matching_local_manifest(self):
        code, document = self.run_verifier()
        self.assertEqual(code, 0, document)
        self.assertTrue(document["ok"])
        self.assertIn("manifest_sha256", document)
        self.assertRegex(document["manifest_sha256"], r"^[0-9a-f]{64}$")
        local_manifest = release.load_manifest(Path(self.built["manifest"]))
        self.assertEqual(
            document["manifest_sha256"],
            release.sha256_file(Path(self.built["manifest"])),
        )
        self.assertEqual(document["version"], local_manifest["toolkit_version"])
        self.assertEqual(document["commit"], local_manifest["commit"])

    def test_verifier_manifest_digest_changes_when_manifest_changes(self):
        code, document = self.run_verifier()
        self.assertEqual(code, 0, document)
        original = document["manifest_sha256"]
        manifest_path = self.prefix / "versions" / "1.0.0" / "RELEASE_MANIFEST.json"
        original_bytes = manifest_path.read_bytes()
        try:
            manifest_path.write_bytes(original_bytes + b"\n")
            code, document = self.run_verifier()
            self.assertIn("manifest_sha256", document)
            self.assertNotEqual(document["manifest_sha256"], original)
        finally:
            manifest_path.write_bytes(original_bytes)

    def test_validate_verify_document_rejects_missing_manifest_sha256(self):
        with self.assertRaises(remote.RemoteError):
            remote._validate_verify_document(
                {
                    "ok": True,
                    "version": "1.0.0",
                    "commit": "a" * 40,
                    "file_count": 1,
                    "content_digest_sha256": "b" * 64,
                    "archive_sha256": "c" * 64,
                },
                None,
            )

    def test_validate_verify_document_rejects_malformed_manifest_sha256(self):
        with self.assertRaises(remote.RemoteError):
            remote._validate_verify_document(
                {
                    "ok": True,
                    "version": "1.0.0",
                    "commit": "a" * 40,
                    "file_count": 1,
                    "content_digest_sha256": "b" * 64,
                    "archive_sha256": "c" * 64,
                    "manifest_sha256": "not-a-hex-digest",
                },
                None,
            )


if __name__ == "__main__":
    unittest.main()
