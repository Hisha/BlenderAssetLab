"""Unit and fixture tests for deterministic packaging and deployment."""

import io
import json
import os
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from assetlab import deployment, release


def git(repository, *arguments):
    environment = os.environ.copy()
    environment.update(
        {
            "GIT_AUTHOR_NAME": "Fixture",
            "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_NAME": "Fixture",
            "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
        }
    )
    return subprocess.run(
        ["git", "-C", str(repository)] + list(arguments),
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=environment,
    )


def make_fixture_repository(root):
    root = Path(root)
    root.mkdir(parents=True)
    git(root, "init", "-q")
    git(root, "config", "user.email", "fixture@example.invalid")
    git(root, "config", "user.name", "Fixture")
    (root / "VERSION").write_text("9.8.1\n", encoding="utf-8")
    (root / "assetlab").mkdir()
    (root / "assetlab" / "__init__.py").write_text('VALUE = "one"\n', encoding="utf-8")
    (root / "references").mkdir()
    (root / "references" / "fixture.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_fixture.py").write_text("VALUE = 1\n", encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "fixture one")
    first = git(root, "rev-parse", "HEAD").stdout.decode().strip()
    (root / "VERSION").write_text("9.8.2\n", encoding="utf-8")
    (root / "references" / "fixture.py").write_text("VALUE = 2\n", encoding="utf-8")
    (root / "references" / "second.py").write_text("VALUE = 2\n", encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "fixture two")
    second = git(root, "rev-parse", "HEAD").stdout.decode().strip()
    return first, second


def read_archive_members(path):
    members = []
    with tarfile.open(str(path), mode="r:gz") as archive:
        for member in archive.getmembers():
            data = None
            if member.isreg():
                data = archive.extractfile(member).read()
            members.append((member, data))
    return members


def write_archive(path, members):
    with tarfile.open(str(path), mode="w:gz") as archive:
        for member, data in members:
            if data is not None:
                archive.addfile(member, io.BytesIO(data))
            else:
                archive.addfile(member)


def copy_member(member):
    duplicate = tarfile.TarInfo(member.name)
    for attribute in (
        "mode",
        "uid",
        "gid",
        "mtime",
        "type",
        "linkname",
        "uname",
        "gname",
        "size",
    ):
        setattr(duplicate, attribute, getattr(member, attribute))
    return duplicate


class ReleaseBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="bal-release-tests-")
        cls.root = Path(cls.temporary.name)
        cls.first = release.build_release(
            REPOSITORY_ROOT, "v1.0.0", output_dir=cls.root / "one", tag="v1.0.0"
        )
        cls.second = release.build_release(
            REPOSITORY_ROOT, "v1.0.0", output_dir=cls.root / "two", tag="v1.0.0"
        )
        cls.archive = Path(cls.first["archive"])
        cls.manifest_path = Path(cls.first["manifest"])
        cls.manifest = release.load_manifest(cls.manifest_path)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_build_is_byte_deterministic(self):
        self.assertEqual(
            Path(self.first["archive"]).read_bytes(),
            Path(self.second["archive"]).read_bytes(),
        )
        self.assertEqual(
            Path(self.first["manifest"]).read_bytes(),
            Path(self.second["manifest"]).read_bytes(),
        )
        self.assertEqual(self.first["archive_sha256"], self.second["archive_sha256"])
        self.assertEqual(self.first["manifest_sha256"], self.second["manifest_sha256"])

    def test_manifest_matches_approved_tag(self):
        self.assertEqual(
            self.manifest["commit"], "254e1e5859570ebec1c48be3711a76ae45fae308"
        )
        self.assertEqual(self.manifest["toolkit_version"], "1.0.0")
        self.assertEqual(self.manifest["tag"], "v1.0.0")
        self.assertEqual(self.manifest["blender_required"], "4.5.17")
        paths = {item["path"] for item in self.manifest["files"]}
        self.assertIn("VERSION", paths)
        self.assertIn("assetlab/version.py", paths)
        self.assertIn("references/primitives.py", paths)
        self.assertIn("tests/references/test_validation.py", paths)
        self.assertIn("documentation/TESTING.md", paths)
        self.assertFalse(any(path.startswith((".git", "output/", "config/", "assignments/")) for path in paths))
        self.assertFalse(any(path.startswith("scripts/") for path in paths))
        self.assertNotIn(release.MANIFEST_NAME, paths)

    def test_archive_inventory_matches_manifest(self):
        report = release.verify_archive(self.archive, self.manifest, manifest_path=self.manifest_path)
        self.assertEqual(report["sha256"], self.manifest["archive"]["sha256"])
        self.assertEqual(report["file_count"], self.manifest["file_count"])
        self.assertEqual(report["content_digest_sha256"], self.manifest["content_digest_sha256"])

    def test_symlink_in_committed_tree_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="bal-symlink-") as directory:
            repository = Path(directory) / "repo"
            repository.mkdir()
            git(repository, "init", "-q")
            git(repository, "config", "user.email", "fixture@example.invalid")
            git(repository, "config", "user.name", "Fixture")
            (repository / "VERSION").write_text("9.7.1\n", encoding="utf-8")
            (repository / "references").mkdir()
            (repository / "outside.txt").write_text("outside\n", encoding="utf-8")
            os.symlink("../outside.txt", str(repository / "references" / "escape.py"))
            git(repository, "add", ".")
            git(repository, "commit", "-q", "-m", "symlink")
            with self.assertRaises(release.ReleaseError):
                release.build_release(repository, "HEAD", output_dir=Path(directory) / "out")

    def test_manifest_tampering_is_rejected(self):
        document = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        document["files"][0]["sha256"] = "0" * 64
        tampered = self.root / "tampered-manifest.json"
        tampered.write_text(json.dumps(document), encoding="utf-8")
        with self.assertRaises(release.ReleaseError):
            release.load_manifest(tampered)

        duplicate = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        duplicate["files"].append(dict(duplicate["files"][0]))
        path = self.root / "duplicate-manifest.json"
        path.write_text(json.dumps(duplicate), encoding="utf-8")
        with self.assertRaises(release.ReleaseError):
            release.load_manifest(path)

        traversal = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        traversal["files"][0]["path"] = "../outside"
        path = self.root / "traversal-manifest.json"
        path.write_text(json.dumps(traversal), encoding="utf-8")
        with self.assertRaises(release.ReleaseError):
            release.load_manifest(path)

    def test_trust_anchor_mismatch_is_rejected(self):
        with self.assertRaises(release.ReleaseError):
            release.verify_archive(
                self.archive,
                self.manifest,
                expected_manifest_sha256="0" * 64,
                manifest_path=self.manifest_path,
            )
        with self.assertRaises(release.ReleaseError):
            release.verify_archive(
                self.archive,
                self.manifest,
                expected_archive_sha256="0" * 64,
            )


class MaliciousArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="bal-malicious-")
        cls.root = Path(cls.temporary.name)
        cls.built = release.build_release(
            REPOSITORY_ROOT, "v1.0.0", output_dir=cls.root / "release", tag="v1.0.0"
        )
        cls.archive = Path(cls.built["archive"])
        cls.manifest = release.load_manifest(Path(cls.built["manifest"]))

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def rewrite(self, name, changer):
        members = read_archive_members(self.archive)
        members = changer(members)
        target = self.root / "{}.tar.gz".format(name)
        write_archive(target, members)
        return target

    def matching_manifest(self, archive):
        """Describe one rewritten archive so structural checks are exercised.

        The original manifest still supplies the trusted file inventory. Only
        the archive digest and size are updated, which models an attacker who
        can rewrite both the archive and its untrusted sidecar manifest.
        """
        document = json.loads(
            Path(self.built["manifest"]).read_text(encoding="utf-8")
        )
        document["archive"]["sha256"] = release.sha256_file(archive)
        document["archive"]["size"] = Path(archive).stat().st_size
        manifest_path = self.root / "{}.manifest.json".format(Path(archive).name)
        manifest_path.write_text(json.dumps(document), encoding="utf-8")
        return release.load_manifest(manifest_path)

    def assert_rejected(self, archive, fragment=None):
        manifest = self.matching_manifest(archive)
        with self.assertRaises(release.ReleaseError) as caught:
            release.verify_archive(archive, manifest)
        if fragment:
            self.assertIn(fragment, str(caught.exception))

    def test_extra_file(self):
        def change(members):
            info = tarfile.TarInfo("extra.txt")
            info.size = 6
            info.mode = 0o644
            return members + [(info, b"extra\n")]

        self.assert_rejected(self.rewrite("extra", change), "unexpected archive file")

    def test_missing_file(self):
        self.assert_rejected(
            self.rewrite(
                "missing",
                lambda members: [item for item in members if item[0].name != "VERSION"],
            ),
            "missing files",
        )

    def test_tampered_file(self):
        def change(members):
            output = []
            for member, data in members:
                if member.name == "VERSION":
                    data = b"9.9.9\n"
                    member.size = len(data)
                output.append((member, data))
            return output

        self.assert_rejected(self.rewrite("tampered", change), "hash mismatch")

    def test_path_traversal(self):
        def change(members):
            info, data = members[-1]
            info = copy_member(info)
            info.name = "../escape.txt"
            return members + [(info, data)]

        self.assert_rejected(self.rewrite("traversal", change), "unsafe archive path")

    def test_absolute_path(self):
        def change(members):
            info, data = members[-1]
            info = copy_member(info)
            info.name = "/tmp/escape.txt"
            return members + [(info, data)]

        self.assert_rejected(self.rewrite("absolute", change), "absolute archive path")

    def test_symlink_entry(self):
        def change(members):
            info = tarfile.TarInfo("link")
            info.type = tarfile.SYMTYPE
            info.linkname = "../../etc/passwd"
            info.mode = 0o777
            return members + [(info, None)]

        self.assert_rejected(self.rewrite("symlink", change), "link entry")

    def test_special_entry(self):
        def change(members):
            info = tarfile.TarInfo("device")
            info.type = tarfile.CHRTYPE
            info.devmajor = 1
            info.devminor = 3
            return members + [(info, None)]

        self.assert_rejected(self.rewrite("special", change), "special entry")

    def test_duplicate_entry(self):
        def change(members):
            info, data = members[-1]
            return members + [(copy_member(info), data)]

        self.assert_rejected(self.rewrite("duplicate", change), "duplicate archive entry")

    def test_version_mismatch(self):
        document = json.loads(Path(self.built["manifest"]).read_text(encoding="utf-8"))
        document["toolkit_version"] = "9.9.9"
        manifest_path = self.root / "version-mismatch.json"
        manifest_path.write_text(json.dumps(document), encoding="utf-8")
        manifest = release.load_manifest(manifest_path)
        with self.assertRaises(release.ReleaseError) as caught:
            release.verify_archive(self.archive, manifest)
        self.assertIn("does not match manifest", str(caught.exception))


class DeploymentFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="bal-deploy-tests-")
        cls.root = Path(cls.temporary.name)
        cls.repository = cls.root / "repo"
        cls.first_commit, cls.second_commit = make_fixture_repository(cls.repository)
        cls.one = release.build_release(
            cls.repository, cls.first_commit, output_dir=cls.root / "artifacts"
        )
        cls.two = release.build_release(
            cls.repository, cls.second_commit, output_dir=cls.root / "artifacts"
        )

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def install(self, built, prefix):
        return deployment.install_release(
            built["archive"],
            built["manifest"],
            prefix=prefix,
            require_root=False,
        )

    def test_install_activate_pin_list_and_duplicate(self):
        prefix = self.root / "prefix-basic"
        installed = self.install(self.one, prefix)
        self.assertEqual(installed["version"], "9.8.1")
        self.assertIsNone(deployment.current_version(prefix))
        with self.assertRaises(release.ReleaseError):
            self.install(self.one, prefix)
        activated = deployment.activate_release(
            prefix, "9.8.1", require_root=False
        )
        self.assertEqual(activated["current"], "9.8.1")
        self.assertEqual(deployment.current_version(prefix), "9.8.1")
        pinned = deployment.resolve_version(prefix, "9.8.1")
        self.assertEqual(pinned, prefix / "versions" / "9.8.1")
        with self.assertRaises(release.ReleaseError):
            deployment.resolve_version(prefix, "current")
        with self.assertRaises(release.ReleaseError):
            deployment.resolve_version(prefix, "9.8.1/../../etc")
        listing = deployment.list_installed(prefix)
        self.assertEqual(listing["current"], "9.8.1")
        self.assertEqual(listing["releases"][0]["status"], "PASS")

    def test_failed_activation_preserves_current(self):
        prefix = self.root / "prefix-failure"
        self.install(self.one, prefix)
        self.install(self.two, prefix)
        deployment.activate_release(prefix, "9.8.1", require_root=False)
        target = prefix / "versions" / "9.8.2" / "references" / "fixture.py"
        target.write_text("tampered\n", encoding="utf-8")
        with self.assertRaises(release.ReleaseError):
            deployment.activate_release(prefix, "9.8.2", require_root=False)
        self.assertEqual(deployment.current_version(prefix), "9.8.1")
        listing = deployment.list_installed(prefix)
        statuses = {item["version"]: item["status"] for item in listing["releases"]}
        self.assertEqual(statuses["9.8.1"], "PASS")
        self.assertEqual(statuses["9.8.2"], "FAIL")

    def test_atomic_replace_failure_preserves_current(self):
        prefix = self.root / "prefix-atomic"
        self.install(self.one, prefix)
        self.install(self.two, prefix)
        deployment.activate_release(prefix, "9.8.1", require_root=False)
        with mock.patch(
            "assetlab.deployment.os.replace", side_effect=OSError("simulated failure")
        ):
            with self.assertRaises(OSError):
                deployment.activate_release(prefix, "9.8.2", require_root=False)
        self.assertEqual(deployment.current_version(prefix), "9.8.1")
        self.assertEqual(list(prefix.glob(".current-*")), [])

    def test_rollback_and_explicit_selection(self):
        prefix = self.root / "prefix-rollback"
        self.install(self.one, prefix)
        self.install(self.two, prefix)
        deployment.activate_release(prefix, "9.8.1", require_root=False)
        deployment.activate_release(prefix, "9.8.2", require_root=False)
        result = deployment.rollback_release(prefix, require_root=False)
        self.assertEqual(result["rolled_back_to"], "9.8.1")
        self.assertEqual(deployment.current_version(prefix), "9.8.1")
        deployment.rollback_release(prefix, to="9.8.2", require_root=False)
        self.assertEqual(deployment.current_version(prefix), "9.8.2")
        with self.assertRaises(release.ReleaseError):
            deployment.rollback_release(prefix, to="9.8.2", require_root=False)

    def test_tampered_archive_and_trusted_manifest_are_rejected(self):
        prefix = self.root / "prefix-tamper"
        members = read_archive_members(Path(self.one["archive"]))
        info = tarfile.TarInfo("extra.txt")
        info.size = 6
        archive = self.root / "one-extra.tar.gz"
        write_archive(archive, members + [(info, b"extra\n")])
        with self.assertRaises(release.ReleaseError):
            deployment.install_release(
                archive,
                self.one["manifest"],
                prefix=prefix,
                require_root=False,
            )
        self.assertFalse((prefix / "versions" / "9.8.1").exists())
        with self.assertRaises(release.ReleaseError):
            deployment.install_release(
                self.one["archive"],
                self.one["manifest"],
                prefix=prefix,
                trusted_manifest_sha256="0" * 64,
                require_root=False,
            )
        self.assertFalse((prefix / "versions" / "9.8.1").exists())

    def test_missing_and_extra_installed_files_are_detected(self):
        prefix = self.root / "prefix-integrity"
        self.install(self.one, prefix)
        version_root = prefix / "versions" / "9.8.1"
        extra = version_root / "unexpected.py"
        extra.write_text("unexpected\n", encoding="utf-8")
        with self.assertRaises(release.ReleaseError):
            release.verify_installed(version_root)
        extra.unlink()
        target = version_root / "references" / "fixture.py"
        target.unlink()
        with self.assertRaises(release.ReleaseError):
            release.verify_installed(version_root)

    def test_fixture_permission_modes(self):
        prefix = self.root / "prefix-modes"
        self.install(self.one, prefix)
        deployment.activate_release(prefix, "9.8.1", require_root=False)
        for path in [prefix, prefix / "versions", prefix / "versions" / "9.8.1"]:
            mode = stat.S_IMODE(os.lstat(str(path)).st_mode)
            self.assertEqual(mode & (stat.S_IWGRP | stat.S_IWOTH), 0)
        for path in (prefix / "versions" / "9.8.1").rglob("*"):
            if path.is_file():
                mode = stat.S_IMODE(os.lstat(str(path)).st_mode)
                self.assertEqual(mode, 0o644, str(path))
                self.assertEqual(mode & (stat.S_IWGRP | stat.S_IWOTH), 0)
        self.assertEqual(
            os.readlink(str(prefix / "current")), "versions/9.8.1"
        )

    def test_production_operations_require_root(self):
        if os.geteuid() == 0:
            self.skipTest("running as root; the non-root guard cannot be exercised")
        with self.assertRaises(PermissionError):
            deployment.install_release(
                self.one["archive"],
                self.one["manifest"],
                prefix=deployment.DEFAULT_PREFIX,
                require_root=True,
            )
        with self.assertRaises(PermissionError):
            deployment.activate_release(
                deployment.DEFAULT_PREFIX, "9.8.1", require_root=True
            )
        with self.assertRaises(PermissionError):
            deployment.rollback_release(deployment.DEFAULT_PREFIX, require_root=True)


class RuntimeProbeFixtureTests(unittest.TestCase):
    """Exercise the probe under read-only modes, not as the production identity."""

    def restore_modes(self, root):
        for current, dirnames, filenames in os.walk(str(root), topdown=False):
            for name in filenames:
                path = os.path.join(current, name)
                if not os.path.islink(path):
                    os.chmod(path, 0o644)
            for name in dirnames:
                path = os.path.join(current, name)
                if not os.path.islink(path):
                    os.chmod(path, 0o755)
            os.chmod(current, 0o755)

    def test_probe_denies_writes_and_allows_job_output(self):
        if os.geteuid() == 0:
            self.skipTest("root bypasses permission-mode denial checks")
        with tempfile.TemporaryDirectory(prefix="bal-runtime-probe-") as directory:
            root = Path(directory)
            built = release.build_release(
                REPOSITORY_ROOT,
                "v1.0.0",
                output_dir=root / "artifacts",
                tag="v1.0.0",
            )
            prefix = root / "prefix"
            deployment.install_release(
                built["archive"],
                built["manifest"],
                prefix=prefix,
                require_root=False,
            )
            deployment.activate_release(prefix, "1.0.0", require_root=False)
            release_root = prefix / "versions" / "1.0.0"
            probe_root = root / "probe"
            probe_root.mkdir()
            (probe_root / "probe-file").write_text("probe\n", encoding="utf-8")
            (probe_root / "probe-dir").mkdir()
            os.symlink("probe-file", str(probe_root / "current"))
            output = root / "output"
            output.mkdir()

            for path in [prefix, release_root, probe_root]:
                for current, dirnames, filenames in os.walk(str(path)):
                    for name in filenames:
                        candidate = os.path.join(current, name)
                        if not os.path.islink(candidate):
                            os.chmod(candidate, 0o444)
                    for name in dirnames:
                        candidate = os.path.join(current, name)
                        if not os.path.islink(candidate):
                            os.chmod(candidate, 0o555)
                    os.chmod(current, 0o555)

            try:
                process = subprocess.run(
                    [
                        sys.executable,
                        str(REPOSITORY_ROOT / "tests" / "runtime_probe.py"),
                        "--release",
                        str(release_root),
                        "--output",
                        str(output),
                        "--probe-root",
                        str(probe_root),
                        "--prefix",
                        str(prefix),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    timeout=120,
                )
            finally:
                self.restore_modes(root)

            self.assertEqual(process.returncode, 0, process.stdout)
            report = json.loads(
                (output / "runtime_probe_report.json").read_text(encoding="utf-8")
            )
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["uid"], os.getuid())
            self.assertTrue(all(item["passed"] for item in report["checks"]))
            self.assertEqual(report["probe_state"]["current_target"], "probe-file")
            self.assertTrue(report["job_output"]["passed"])
            self.assertTrue(
                (output / "runtime_write_probe.json").is_file()
            )


class PathTests(unittest.TestCase):
    def test_safe_paths(self):
        for value in ("a", "a/b", "references/module.py"):
            self.assertEqual(release.safe_relative_path(value), value)
        for value in ("", "/abs", "../x", "a/../x", "a\\b", "a//b", "a/./b", "a\nb"):
            with self.assertRaises(release.ReleaseError):
                release.safe_relative_path(value)

    def test_version_validation(self):
        self.assertEqual(release.validate_version("1.2.3"), "1.2.3")
        for value in ("1.2", "v1.2.3", "1.2.3-rc1", "../1.2.3", ""):
            with self.assertRaises(release.ReleaseError):
                release.validate_version(value)


if __name__ == "__main__":
    unittest.main()
