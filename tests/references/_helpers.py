"""Shared helpers for the BlenderAssetLab reference-module tests.

These helpers are intentionally small. They:
  * make the ``references`` directory importable,
  * reset the Blender scene between tests,
  * collect machine-readable pass/fail checks,
  * write a JSON report and exit non-zero when any check fails.

Output defaults to ``<repo>/output/reference_suite`` and can be redirected with
``BAL_OUTPUT_DIR``. They do not wrap or mock Blender APIs: tests call the real
reference code inside the installed Blender executable.
"""

import json
import math
import os
import sys
import time
import traceback
from pathlib import Path

import bpy

WORKSPACE = Path(__file__).resolve().parents[2]
REFERENCES = WORKSPACE / "references"
OUTPUT_ROOT = Path(os.environ.get("BAL_OUTPUT_DIR") or (WORKSPACE / "output"))
REPORT_DIR = OUTPUT_ROOT / "reference_suite"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

if str(REFERENCES) not in sys.path:
    sys.path.insert(0, str(REFERENCES))


def reset_scene():
    """Remove every object and orphaned datablock from the current file."""
    if bpy.context.object is not None and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    # Purge orphaned data so repeated tests stay deterministic.
    for collection in (
        bpy.data.meshes,
        bpy.data.curves,
        bpy.data.materials,
        bpy.data.cameras,
        bpy.data.lights,
        bpy.data.images,
        bpy.data.node_groups,
    ):
        for datablock in list(collection):
            if datablock.users == 0:
                try:
                    collection.remove(datablock)
                except RuntimeError:
                    pass

    bpy.context.view_layer.update()


def activate(obj):
    """Select ``obj`` and make it the active object."""
    if bpy.context.object is not None and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()


def select_only(objects):
    """Select exactly ``objects`` (last one active)."""
    objects = list(objects)
    if not objects:
        raise ValueError("select_only requires at least one object")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[-1]
    bpy.context.view_layer.update()


def _jsonable(value, depth=0):
    if depth > 8:
        return repr(value)
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, dict):
        return {str(k): _jsonable(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v, depth + 1) for v in value]
    if hasattr(value, "to_list"):
        return _jsonable(value.to_list(), depth + 1)
    if hasattr(value, "__iter__"):
        try:
            return [_jsonable(v, depth + 1) for v in value]
        except TypeError:
            pass
    return repr(value)


class Checker:
    """Collects checks and writes a JSON test report."""

    def __init__(self, module):
        self.module = module
        self.checks = []

    def check(self, name, condition, measured=None, expected=None, details=None):
        passed = bool(condition)
        record = {
            "name": name,
            "status": "PASS" if passed else "FAIL",
            "expected": _jsonable(expected),
            "measured": _jsonable(measured),
        }
        if details is not None:
            record["details"] = str(details)
        self.checks.append(record)
        print(
            "{} {}: {}".format(
                record["status"], name, record["measured"]
            ),
            flush=True,
        )
        return passed

    def close(
        self,
        name,
        measured,
        expected,
        abs_tol=1e-6,
        rel_tol=1e-6,
        details=None,
    ):
        ok = math.isclose(
            float(measured),
            float(expected),
            abs_tol=abs_tol,
            rel_tol=rel_tol,
        )
        return self.check(
            name,
            ok,
            measured=measured,
            expected={"value": expected, "abs_tol": abs_tol, "rel_tol": rel_tol},
            details=details,
        )

    def equal(self, name, measured, expected, details=None):
        return self.check(
            name,
            measured == expected,
            measured=measured,
            expected=expected,
            details=details,
        )

    def raises(self, name, exc_type, function, details=None):
        try:
            function()
        except exc_type as exc:
            return self.check(
                name, True, measured=type(exc).__name__, expected=exc_type.__name__,
                details=details,
            )
        except Exception as exc:  # wrong exception type
            return self.check(
                name,
                False,
                measured=type(exc).__name__,
                expected=exc_type.__name__,
                details=details,
            )
        return self.check(
            name, False, measured="no exception", expected=exc_type.__name__,
            details=details,
        )

    @property
    def failed(self):
        return sum(record["status"] == "FAIL" for record in self.checks)

    @property
    def passed(self):
        return sum(record["status"] == "PASS" for record in self.checks)

    def finish(self, duration_seconds):
        report = {
            "module": self.module,
            "blender_version": bpy.app.version_string,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "duration_seconds": round(duration_seconds, 4),
            "passed": self.passed,
            "failed": self.failed,
            "total": len(self.checks),
            "status": "PASS" if self.failed == 0 else "FAIL",
            "checks": self.checks,
        }
        path = REPORT_DIR / "test_{}.json".format(self.module)
        path.write_text(json.dumps(report, indent=2) + "\n")
        print(
            "\n{}: {} passed, {} failed; report: {}".format(
                self.module, self.passed, self.failed, path
            ),
            flush=True,
        )
        if self.failed:
            raise RuntimeError(
                "{}: {} checks failed".format(self.module, self.failed)
            )


def run(module, test_function):
    """Run ``test_function(checker)``, always writing a report."""
    reset_scene()
    checker = Checker(module)
    started = time.perf_counter()
    try:
        test_function(checker)
    except Exception:
        checker.check(
            "unexpected_exception",
            False,
            measured="exception",
            expected="no exception",
            details=traceback.format_exc(),
        )
    checker.finish(time.perf_counter() - started)
