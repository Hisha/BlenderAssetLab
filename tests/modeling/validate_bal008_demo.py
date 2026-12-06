"""Independently validate a saved BAL-008 demo blend in a fresh Blender process.

The builder is never imported.  The script opens the editable blend, reads the
manifest text datablock, validates default and alternate poses plus motion, and
confirms the scene is restored to its saved default state.

Usage::

    blender --background --factory-startup --python-exit-code 1 \
        --python tests/modeling/validate_bal008_demo.py -- <blend> <report.json>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import bpy

from assetlab.modeling import assembly_validation as av


def _json_default(value):
    if hasattr(value, "to_list"):
        return value.to_list()
    if hasattr(value, "__iter__"):
        return list(value)
    return repr(value)


def _scene_matrices(manifest):
    result = {}
    for comp in manifest.get("components", []):
        obj = bpy.data.objects.get(comp["root"])
        if obj is not None:
            result[comp["root"]] = [float(value) for row in obj.matrix_world for value in row]
    for actuator in manifest.get("actuators", []):
        for key in ("barrel_group", "rod_group"):
            for name in actuator.get(key, []):
                obj = bpy.data.objects.get(name)
                if obj is not None:
                    result[name] = [float(value) for row in obj.matrix_world for value in row]
    return result


def _same(before, after, tolerance=1e-5):
    if set(before) != set(after):
        return False
    return all(abs(a - b) <= tolerance for name in before for a, b in zip(before[name], after[name]))


def main(argv):
    if len(argv) != 2:
        raise SystemExit("usage: validate_bal008_demo.py -- <blend> <report.json>")
    blend_path = Path(argv[0]).resolve()
    report_path = Path(argv[1]).resolve()
    bpy.ops.wm.open_mainfile(filepath=str(blend_path))
    manifest = av.read_manifest()
    initial = _scene_matrices(manifest)

    default_report = av.validate_assembly(manifest, "default")
    after_default = _scene_matrices(manifest)
    alternate_report = av.validate_assembly(manifest, "alternate")
    after_alternate = _scene_matrices(manifest)
    motion_report = av.validate_motion(manifest, "default", "alternate")
    after_motion = _scene_matrices(manifest)

    restore_checks = {
        "after_default": _same(initial, after_default),
        "after_alternate": _same(initial, after_alternate),
        "after_motion": _same(initial, after_motion),
    }
    passed = (
        default_report["status"] == "PASS"
        and alternate_report["status"] == "PASS"
        and motion_report["status"] == "PASS"
        and all(restore_checks.values())
    )
    report = {
        "schema": "blenderassetlab.bal008-reopened-validation.v1",
        "status": "PASS" if passed else "FAIL",
        "blend": str(blend_path),
        "manifest_schema": manifest["schema"],
        "assembly": manifest["assembly"],
        "default_pose": manifest["default_pose"],
        "default": default_report,
        "alternate": alternate_report,
        "motion": motion_report,
        "restore": restore_checks,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, default=_json_default) + "\n")
    print(
        "BAL008_REOPEN "
        + json.dumps(
            {
                "assembly": manifest["assembly"],
                "status": report["status"],
                "default": default_report["status"],
                "alternate": alternate_report["status"],
                "motion": motion_report["status"],
                "restore": restore_checks,
                "report": str(report_path),
            }
        )
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []))
