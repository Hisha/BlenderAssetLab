"""Saved-state acceptance tests for corrupted BAL-008 blends.

Each negative fixture is saved, reopened in the same Blender process, and
validated without first applying a pose. The validator is deliberately imported
independently from the assembly builder's runtime state.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy
from mathutils import Matrix, Vector

from assetlab.modeling import assembly_validation as av
from bal008_fixture import build_fixture

started = time.perf_counter()
checks = []
output = Path(os.environ.get("BAL_OUTPUT_DIR", str(ROOT / "output"))) / "BAL-008A"
fixture_dir = output / "saved-state-fixtures"


def check(name, passed, measured=None, expected=True):
    item = {
        "name": name,
        "status": "PASS" if passed else "FAIL",
        "measured": measured,
        "expected": expected,
    }
    checks.append(item)
    if not passed:
        raise AssertionError(f"{name}: measured={measured!r}, expected={expected!r}")


def _matrix_values(matrix):
    return tuple(float(value) for row in matrix for value in row)


def _scene_snapshot(manifest):
    bpy.context.view_layer.update()
    objects = {}
    mesh_data = {}
    for obj in bpy.data.objects:
        objects[obj.name] = {
            "matrix": _matrix_values(obj.matrix_world),
            "parent": obj.parent.name if obj.parent else None,
            "data": obj.data.name if obj.data else None,
        }
        if obj.type == "MESH":
            mesh_data[obj.data.name] = (
                tuple(tuple(float(v) for v in vertex.co) for vertex in obj.data.vertices),
                tuple(tuple(int(i) for i in polygon.vertices) for polygon in obj.data.polygons),
            )
    text = bpy.data.texts.get(av.MANIFEST_TEXT)
    return {
        "objects": objects,
        "mesh_data": mesh_data,
        "manifest_text": text.as_string() if text else None,
    }


def _same_snapshot(first, second, tolerance=1e-6):
    if set(first["objects"]) != set(second["objects"]):
        return False
    if first["mesh_data"] != second["mesh_data"]:
        return False
    if first["manifest_text"] != second["manifest_text"]:
        return False
    for name, old in first["objects"].items():
        new = second["objects"][name]
        if old["parent"] != new["parent"] or old["data"] != new["data"]:
            return False
        if any(abs(a - b) > tolerance for a, b in zip(old["matrix"], new["matrix"])):
            return False
    return True


def _move(obj, translation):
    obj.matrix_world = Matrix.Translation(Vector(translation)) @ obj.matrix_world.copy()
    bpy.context.view_layer.update()


def _write_manifest_text(manifest):
    text = bpy.data.texts.get(av.MANIFEST_TEXT)
    if text is None:
        text = bpy.data.texts.new(av.MANIFEST_TEXT)
    text.clear()
    text.write(json.dumps(manifest, indent=2) + "\n")


def _make_corrupt_blend(case_name):
    assembly = build_fixture(f"BAL008A_{case_name}")
    assembly.apply_pose("default")
    manifest = assembly.save()

    if case_name == "displaced_articulated_child":
        _move(assembly.components["link1"].root, (0.25, 0.0, 0.0))
    elif case_name == "detached_hydraulic_barrel":
        _move(assembly.actuators["lift1"].barrel, (0.0, 0.15, 0.0))
    elif case_name == "displaced_hydraulic_rod":
        _move(assembly.actuators["lift1"].rod, (0.0, -0.14, 0.0))
    elif case_name == "rotated_hydraulic_rod":
        rod = assembly.actuators["lift1"].rod
        rod.matrix_world = rod.matrix_world @ Matrix.Rotation(
            12.0 * 3.141592653589793 / 180.0, 4, "Y"
        )
        bpy.context.view_layer.update()
    elif case_name == "incorrect_joint_position":
        # A second articulated root is displaced so the hinge origin is wrong.
        _move(assembly.components["link2"].root, (0.0, 0.22, 0.0))
    elif case_name == "metadata_claims_connected":
        _move(assembly.actuators["lift1"].barrel, (0.0, 0.18, 0.0))
        manifest["actuators"][0]["metadata"] = {
            "connection_status": "PASS",
            "base_mount_error_m": 0.0,
            "rod_mount_error_m": 0.0,
        }
        manifest["metadata"]["acceptance_claim"] = "all connections pass"
        _write_manifest_text(manifest)
    else:
        raise AssertionError(f"unknown corruption fixture: {case_name}")

    fixture_path = fixture_dir / f"{case_name}.blend"
    fixture_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(fixture_path))
    bpy.ops.wm.open_mainfile(filepath=str(fixture_path))
    return av.read_manifest(), fixture_path


def _expect_reason(case_name, report):
    fragments = {
        "displaced_articulated_child": ("joint:hinge1:origin_consistent",),
        "detached_hydraulic_barrel": ("actuator:lift1:base_mount",),
        "displaced_hydraulic_rod": ("actuator:lift1:rod_mount",),
        "rotated_hydraulic_rod": ("actuator:lift1:rod_axis",),
        "incorrect_joint_position": ("joint:hinge2:origin_consistent",),
        "metadata_claims_connected": ("actuator:lift1:base_mount",),
    }[case_name]
    failures = [item["id"] for item in report["failures"]]
    check(
        f"{case_name}:expected_geometry_failure",
        report["status"] == "FAIL" and any(
            fragment in failure for fragment in fragments for failure in failures
        ),
        {"status": report["status"], "failures": failures},
        "FAIL with a measured saved-state connection error",
    )


try:
    # Pure read-only checks: neither a successful nor a failed inspection may
    # change transforms, parents, mesh coordinates, or the manifest text.
    cases = (
        "displaced_articulated_child",
        "detached_hydraulic_barrel",
        "displaced_hydraulic_rod",
        "rotated_hydraulic_rod",
        "incorrect_joint_position",
        "metadata_claims_connected",
    )
    case_evidence = {}

    valid_assembly = build_fixture("BAL008A_ReadOnlySuccess")
    valid_assembly.apply_pose("default")
    valid_manifest = valid_assembly.save()
    valid_path = fixture_dir / "valid_saved_state.blend"
    valid_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(valid_path))
    bpy.ops.wm.open_mainfile(filepath=str(valid_path))
    valid_manifest = av.read_manifest()
    before = _scene_snapshot(valid_manifest)
    manifest_before = json.dumps(valid_manifest, sort_keys=True)
    valid_report = av.validate_saved_assembly(valid_manifest)
    after = _scene_snapshot(valid_manifest)
    check(
        "valid_saved_state_passes_read_only",
        valid_report["status"] == "PASS",
        {"status": valid_report["status"], "failures": valid_report["failures"]},
        "PASS",
    )
    check(
        "successful_read_only_validation_changes_nothing",
        _same_snapshot(before, after)
        and manifest_before == json.dumps(valid_manifest, sort_keys=True),
        "scene and manifest snapshot comparison",
        "no transform, hierarchy, mesh or manifest mutation",
    )

    for case_name in cases:
        manifest, blend_path = _make_corrupt_blend(case_name)
        before = _scene_snapshot(manifest)
        manifest_before = json.dumps(manifest, sort_keys=True)
        saved_report = av.validate_saved_assembly(manifest)
        after = _scene_snapshot(manifest)
        _expect_reason(case_name, saved_report)
        check(
            f"{case_name}:saved_state_is_read_only",
            _same_snapshot(before, after),
            {"before_object_count": len(before["objects"]), "after_object_count": len(after["objects"])},
            "identical transforms, hierarchy, mesh geometry and manifest",
        )
        check(
            f"{case_name}:read_only_does_not_mutate_manifest",
            manifest_before == json.dumps(manifest, sort_keys=True),
            "manifest JSON comparison",
            "unchanged manifest data",
        )

        # The legacy named-pose entry point remains available. The saved-state
        # report must keep the overall result failed even where applying default
        # would repair the corrupted child/barrel/rod transforms.
        before_pose = _scene_snapshot(manifest)
        combined = av.validate_assembly(manifest, "default")
        after_pose = _scene_snapshot(manifest)
        check(
            f"{case_name}:named_pose_keeps_saved_failure",
            combined["status"] == "FAIL"
            and combined["saved_state"]["status"] == "FAIL",
            {
                "status": combined["status"],
                "saved_state": combined["saved_state"]["status"],
                "transition": combined["pose_transition"]["status"],
            },
            "aggregate and saved-state acceptance both FAIL",
        )
        check(
            f"{case_name}:default_pose_would_repair_corruption",
            combined["pose_transition"]["status"] == "PASS",
            {
                "transition": combined["pose_transition"]["status"],
                "failures": combined["pose_transition"]["failures"],
            },
            "PASS after generated default pose",
        )
        check(
            f"{case_name}:named_pose_restores_corruption",
            _same_snapshot(before_pose, after_pose),
            "scene snapshot comparison",
            "incoming corrupted scene restored exactly",
        )
        case_evidence[case_name] = {
            "blend": str(blend_path),
            "saved_state": saved_report,
            "named_pose_status": combined["status"],
            "named_pose_saved_state_status": combined["saved_state"]["status"],
            "named_pose_transition_status": combined["pose_transition"]["status"],
            "restored_after_named_pose": _same_snapshot(before_pose, after_pose),
        }

    # A partial application followed by an invalid later joint must still restore
    # every incoming object transform, including actuator groups.
    assembly = build_fixture("BAL008A_RestoreFailure")
    assembly.apply_pose("default")
    manifest = assembly.save()
    before = _scene_snapshot(manifest)
    try:
        av.validate_pose_transition(
            manifest, {"hinge1": 10.0, "hinge2": 100.0}, restore=True
        )
    except ValueError as error:
        check("failed_pose_transition_raises", True, type(error).__name__, "ValueError")
    else:
        check("failed_pose_transition_raises", False, "no exception", "ValueError")
    check(
        "failed_pose_transition_restores_all_state",
        _same_snapshot(before, _scene_snapshot(manifest)),
        "scene snapshot comparison",
        "transforms, parents, mesh geometry and manifest restored",
    )

    # Successful named-pose validation also restores its incoming state.
    before = _scene_snapshot(manifest)
    transition = av.validate_pose_transition(manifest, "alternate", restore=True)
    check(
        "successful_pose_transition_passes",
        transition["status"] == "PASS",
        {"status": transition["status"], "failures": transition["failures"]},
        "PASS",
    )
    check(
        "successful_pose_transition_restores_all_state",
        _same_snapshot(before, _scene_snapshot(manifest)),
        "scene snapshot comparison",
        "transforms, parents, mesh geometry and manifest restored",
    )

    # New scene tags let acceptance detect complete records removed from a
    # manifest, rather than only validating whatever records remain.
    missing_actuator = json.loads(json.dumps(manifest))
    missing_actuator["actuators"] = [
        item for item in missing_actuator["actuators"] if item["name"] != "lift2"
    ]
    report = av.validate_saved_assembly(missing_actuator, check_geometry=False)
    failures = [item["id"] for item in report["failures"]]
    check(
        "missing_tagged_actuator_record_rejected",
        "inventory:actuators" in failures,
        failures,
        "inventory:actuators failure",
    )
    missing_component = json.loads(json.dumps(manifest))
    missing_component["components"] = [
        item for item in missing_component["components"] if item["name"] != "link2"
    ]
    report = av.validate_saved_assembly(missing_component, check_geometry=False)
    check(
        "missing_tagged_component_record_rejected",
        any(item["id"] == "inventory:component_roots" for item in report["failures"]),
        [item["id"] for item in report["failures"]],
        "inventory:component_roots failure",
    )
    missing_joint = json.loads(json.dumps(manifest))
    missing_joint["joints"] = [
        item for item in missing_joint["joints"] if item["name"] != "hinge2"
    ]
    report = av.validate_saved_assembly(missing_joint, check_geometry=False)
    check(
        "missing_tagged_joint_record_rejected",
        any(item["id"] == "inventory:joints" for item in report["failures"]),
        [item["id"] for item in report["failures"]],
        "inventory:joints failure",
    )
    missing_mate = json.loads(json.dumps(manifest))
    missing_mate["mates"] = [
        item for item in missing_mate["mates"] if item["name"] != "link2.root->link1.end"
    ]
    report = av.validate_saved_assembly(missing_mate, check_geometry=False)
    check(
        "missing_tagged_mate_record_rejected",
        any(item["id"] == "inventory:mates" for item in report["failures"]),
        [item["id"] for item in report["failures"]],
        "inventory:mates failure",
    )

    status = "PASS"
except Exception as error:
    status = "FAIL"
    checks.append(
        {"name": "uncaught_exception", "status": "FAIL", "measured": repr(error), "expected": "none"}
    )
    raise
finally:
    report = {
        "module": "saved_assembly_acceptance",
        "status": status,
        "assertions": len(checks),
        "failures": sum(item["status"] == "FAIL" for item in checks),
        "duration_seconds": round(time.perf_counter() - started, 6),
        "cases": locals().get("case_evidence", {}),
        "checks": checks,
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "saved_assembly_acceptance.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(
        "BAL008A_RESULT "
        + json.dumps(
            {
                key: report[key]
                for key in ("module", "status", "assertions", "failures", "duration_seconds")
            }
        )
    )
