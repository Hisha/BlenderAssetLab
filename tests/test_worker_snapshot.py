"""Service-code snapshot allowlist and integrity tests."""

import json
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))

from scripts.worker_service_snapshot import ALLOWLIST, build, verify


class WorkerSnapshotTests(unittest.TestCase):
    def test_build_is_byte_deterministic(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = build(ROOT, root / "one", "deterministic")
            second = build(ROOT, root / "two", "deterministic")
            self.assertEqual(Path(first["archive"]).read_bytes(), Path(second["archive"]).read_bytes())
            self.assertEqual(Path(first["inventory"]).read_bytes(), Path(second["inventory"]).read_bytes())

    def test_build_verify_extract_and_refuse_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); destination = root / "snapshot"
            result = build(ROOT, destination, "test1")
            extracted = root / "extracted"
            report = verify(Path(result["archive"]), Path(result["inventory"]), extracted)
            self.assertEqual(report["file_count"], len(ALLOWLIST))
            self.assertEqual({p for p in ALLOWLIST}, {
                p.relative_to(extracted).as_posix() for p in extracted.rglob("*") if p.is_file()})
            with self.assertRaises(ValueError):
                verify(Path(result["archive"]), Path(result["inventory"]), extracted)
            with self.assertRaises(ValueError): build(ROOT, destination, "test1")

    def test_tampered_archive_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "snapshot"
            result = build(ROOT, destination, "test2")
            archive = Path(result["archive"]); archive.write_bytes(archive.read_bytes() + b"tamper")
            with self.assertRaises(ValueError): verify(archive, Path(result["inventory"]))

    def test_inventory_with_extra_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "snapshot"
            result = build(ROOT, destination, "test3")
            inventory = Path(result["inventory"])
            document = json.loads(inventory.read_text())
            document["files"].append({"path":".git/config","size":0,"sha256":"0"*64,"mode":"0644"})
            inventory.write_text(json.dumps(document))
            with self.assertRaises(ValueError): verify(Path(result["archive"]), inventory)


if __name__ == "__main__": unittest.main()
