"""Executed inside Blender: independent BAL-008 assembly validation tests."""
import copy, json, math, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy
from mathutils import Matrix, Vector
from assetlab.modeling import assembly_validation as av
from assetlab.modeling import mechanical_assembly as ma
from bal008_fixture import build_fixture

started = time.perf_counter()
checks = []


def _json_default(value):
    if hasattr(value, "to_list"):
        return value.to_list()
    if hasattr(value, "__iter__"):
        return list(value)
    return repr(value)


def check(name, condition, measured=None, expected=True):
    passed = bool(condition)
    checks.append({"name": name, "status": "PASS" if passed else "FAIL", "measured": measured, "expected": expected})
    if not passed:
        raise AssertionError(f"{name}: measured={measured!r}, expected={expected!r}")


def raises(name, error, function):
    try:
        function()
    except error as exc:
        checks.append({"name": name, "status": "PASS", "measured": type(exc).__name__, "expected": error.__name__})
        return
    raise AssertionError(f"{name}: did not raise {error.__name__}")


def failure_ids(report):
    return [item["id"] for item in report["failures"]]


def expect_failure(name, report, fragment):
    ids = failure_ids(report)
    matches = [item for item in ids if fragment in item]
    check(name, report["status"] == "FAIL" and bool(matches), {"status": report["status"], "failures": ids}, f"FAIL containing {fragment!r}")


def scene_roots(assembly):
    return {name: comp.root.matrix_world.copy() for name, comp in assembly.components.items()}


def scene_actuators(assembly):
    result = {}
    for actuator in assembly.actuators.values():
        for obj in actuator.barrel_group + actuator.rod_group:
            result[obj.name] = obj.matrix_world.copy()
    return result


def matrices_equal(before, after, tol=1e-6):
    return set(before) == set(after) and all(
        abs(float(before[key][r][c]) - float(after[key][r][c])) <= tol
        for key in before
        for r in range(4)
        for c in range(4)
    )


def rename_missing(obj):
    old = obj.name
    obj.name = old + "_BAL008_MISSING"
    return old


def restore_name(obj, old):
    obj.name = old


try:
    asm = build_fixture("Validation")
    asm.apply_pose("default")
    manifest = asm.save()
    default_roots = scene_roots(asm)
    default_actuators = scene_actuators(asm)

    # -- positive default, alternate, motion and restore -----------------------
    default_report = av.validate_assembly(manifest, "default")
    check("default_status", default_report["status"] == "PASS", {"status": default_report["status"], "failures": failure_ids(default_report)}, "PASS")
    check("default_checks", len(default_report["checks"]) >= 60, len(default_report["checks"]), ">= 60")
    check("default_pose_name", default_report["pose"] == "default", default_report["pose"], "default")
    check("default_mate_checks", any(item["id"].startswith("mate:link1.root") and item["id"].endswith("separation") and item["status"] == "PASS" for item in default_report["checks"]))
    check("default_joint_checks", all(item["status"] == "PASS" for item in default_report["checks"] if item["id"].startswith("joint:")))
    check("default_hydraulic_checks", all(item["status"] == "PASS" for item in default_report["checks"] if item["id"].startswith("actuator:")))
    check("default_stationary", any(item["id"] == "component:base:stationary_position" and item["status"] == "PASS" for item in default_report["checks"]))
    for actuator in ("lift1", "lift2"):
        base_error = default_report["measurements"][f"actuator:{actuator}:base_mount_error_m"]
        rod_error = default_report["measurements"][f"actuator:{actuator}:rod_mount_error_m"]
        barrel_axis = default_report["measurements"][f"actuator:{actuator}:barrel_axis_error_deg"]
        rod_axis = default_report["measurements"][f"actuator:{actuator}:rod_axis_error_deg"]
        engagement = default_report["measurements"][f"actuator:{actuator}:engagement_m"]
        extension = default_report["measurements"][f"actuator:{actuator}:extension_m"]
        stroke = manifest["actuators"][0 if actuator == "lift1" else 1]["stroke"]
        check(f"default_{actuator}_base_mount", base_error <= 0.02, base_error, "<= 0.02 m")
        check(f"default_{actuator}_rod_mount", rod_error <= 0.02, rod_error, "<= 0.02 m")
        check(f"default_{actuator}_axis", barrel_axis <= 1.0 and rod_axis <= 1.0, {"barrel_deg": barrel_axis, "rod_deg": rod_axis}, "<= 1 deg")
        check(f"default_{actuator}_engagement", engagement > 0.0, engagement, "> 0")
        check(f"default_{actuator}_stroke", -1e-5 <= extension <= stroke + 1e-5, extension, f"[0, {stroke}]")
    check("default_restored", matrices_equal(default_roots, scene_roots(asm)) and matrices_equal(default_actuators, scene_actuators(asm)))

    alternate_report = av.validate_assembly(manifest, "alternate")
    check("alternate_status", alternate_report["status"] == "PASS", {"status": alternate_report["status"], "failures": failure_ids(alternate_report)}, "PASS")
    check("alternate_pose_name", alternate_report["pose"] == "alternate", alternate_report["pose"], "alternate")
    alternate_engagement = alternate_report["measurements"]["actuator:lift1:engagement_m"]
    check("alternate_hydraulic_moved", abs(alternate_engagement - default_report["measurements"]["actuator:lift1:engagement_m"]) > 0.01, alternate_engagement, "changed")
    check("alternate_restored", matrices_equal(default_roots, scene_roots(asm)) and matrices_equal(default_actuators, scene_actuators(asm)))

    motion = av.validate_motion(manifest, "default", "alternate")
    check("motion_status", motion["status"] == "PASS", {"status": motion["status"], "failures": failure_ids(motion)}, "PASS")
    moved_ids = [item["id"] for item in motion["checks"] if item["id"].endswith(":moved") and item["status"] == "PASS"]
    check("motion_descendants", any("hinge1" in item for item in moved_ids) and any("hinge2" in item for item in moved_ids), moved_ids, "descendant movement for both hinges")
    check("motion_stationary", any(item["id"].startswith("motion:base:root_stationary") and item["status"] == "PASS" for item in motion["checks"]))
    check("motion_restored", matrices_equal(default_roots, scene_roots(asm)) and matrices_equal(default_actuators, scene_actuators(asm)))

    # -- save, reopen and validate in a separate scene state -------------------
    out_dir = Path(os.environ.get("BAL_OUTPUT_DIR", str(ROOT / "output"))) / "bal008"
    out_dir.mkdir(parents=True, exist_ok=True)
    blend_path = out_dir / "validation_fixture.blend"
    manifest_path = out_dir / "validation_manifest.json"
    asm.save(manifest_path)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    bpy.ops.wm.open_mainfile(filepath=str(blend_path))
    reopened_manifest = av.read_manifest()
    reopened_report = av.validate_assembly(reopened_manifest, "default")
    check("reopen_manifest_matches", reopened_manifest["schema"] == ma.MANIFEST_SCHEMA and reopened_manifest["assembly"] == "Validation")
    check("reopen_status", reopened_report["status"] == "PASS", {"status": reopened_report["status"], "failures": failure_ids(reopened_report)}, "PASS")
    check("reopen_default", reopened_manifest["default_pose"] == "default")

    # Rebind objects after reopening the file.
    asm = ma.load_assembly()
    asm.apply_pose("default")
    manifest = asm.save()
    default_roots = scene_roots(asm)
    default_actuators = scene_actuators(asm)

    # -- negative: displaced child and wrong orientation -----------------------
    original = scene_roots(asm)
    asm.components["link1"].root.matrix_world = Matrix.Translation((0.25, 0.0, 0.0)) @ original["link1"]
    bpy.context.view_layer.update()
    report = av.validate_assembly(manifest, None)
    expect_failure("negative_displaced_child", report, "joint:hinge1:origin_consistent")
    for name, world in original.items():
        asm.components[name].root.matrix_world = world
    bpy.context.view_layer.update()

    original = scene_roots(asm)
    link1_world = original["link1"].copy()
    asm.components["link1"].root.matrix_world = link1_world @ Matrix.Rotation(math.radians(12), 4, "Y")
    bpy.context.view_layer.update()
    report = av.validate_assembly(manifest, None)
    expect_failure("negative_wrong_orientation", report, "joint:hinge1:orientation_consistent")
    for name, world in original.items():
        asm.components[name].root.matrix_world = world
    bpy.context.view_layer.update()

    # -- negative: missing attachment, missing component and missing part ------
    missing_attachment_manifest = copy.deepcopy(manifest)
    for component in missing_attachment_manifest["components"]:
        if component["name"] == "base":
            component["attachments"] = [item for item in component["attachments"] if item["name"] != "lift"]
    report = av.validate_assembly(missing_attachment_manifest, None)
    expect_failure("negative_missing_attachment", report, "actuator:lift1:attachments")

    missing_part = asm.components["link1"].parts[0]
    old_part_name = rename_missing(missing_part)
    try:
        report = av.validate_assembly(manifest, None)
        expect_failure("negative_missing_part", report, f"component:link1:part_exists:{old_part_name}")
    finally:
        restore_name(missing_part, old_part_name)
        bpy.context.view_layer.update()

    base = asm.components["base"]
    old_base_name = rename_missing(base.root)
    try:
        report = av.validate_assembly(manifest, None)
        expect_failure("negative_missing_component", report, "component:base:root_exists")
    finally:
        restore_name(base.root, old_base_name)
        bpy.context.view_layer.update()

    # -- negative: invalid parent hierarchy ------------------------------------
    link1_root = asm.components["link1"].root
    original_world = link1_root.matrix_world.copy()
    link1_root.parent = None
    link1_root.matrix_world = original_world
    bpy.context.view_layer.update()
    report = av.validate_assembly(manifest, None)
    expect_failure("negative_invalid_parent", report, "joint:hinge1:child_parent")
    link1_root.parent = asm.components["base"].root
    link1_root.matrix_world = original_world
    bpy.context.view_layer.update()

    # -- negative: mating separation and orientation ---------------------------
    mate_separation_manifest = copy.deepcopy(manifest)
    mate_separation_manifest["mates"][0]["offset_m"] = 0.4
    report = av.validate_assembly(mate_separation_manifest, "default")
    expect_failure("negative_mate_separation", report, "mate:link1.root->base.hinge:separation")

    mate_orientation_manifest = copy.deepcopy(manifest)
    mate_orientation_manifest["mates"][0]["twist_degrees"] = 25.0
    report = av.validate_assembly(mate_orientation_manifest, "default")
    expect_failure("negative_mate_orientation", report, "mate:link1.root->base.hinge:orientation")

    # -- negative: disconnected and misaligned actuator geometry ----------------
    barrel = asm.actuators["lift1"].barrel
    original_barrel = barrel.matrix_world.copy()
    barrel.matrix_world = Matrix.Translation((0.0, 0.12, 0.0)) @ original_barrel
    bpy.context.view_layer.update()
    report = av.validate_assembly(manifest, None)
    expect_failure("negative_disconnected_barrel", report, "actuator:lift1:base_mount")
    barrel.matrix_world = original_barrel
    bpy.context.view_layer.update()

    rod = asm.actuators["lift1"].rod
    original_rod = rod.matrix_world.copy()
    rod.matrix_world = original_rod @ Matrix.Rotation(math.radians(12), 4, "Y")
    bpy.context.view_layer.update()
    report = av.validate_assembly(manifest, None)
    expect_failure("negative_misaligned_rod", report, "actuator:lift1:rod_axis")
    rod.matrix_world = original_rod
    bpy.context.view_layer.update()

    # -- negative: missing rod -------------------------------------------------
    old_rod_name = rename_missing(rod)
    try:
        report = av.validate_assembly(manifest, None)
        expect_failure("negative_missing_rod", report, "actuator:lift1:rod_exists")
    finally:
        restore_name(rod, old_rod_name)
        bpy.context.view_layer.update()

    # -- negative: insufficient engagement, stroke and angle --------------------
    engagement_manifest = copy.deepcopy(manifest)
    engagement_manifest["actuators"][0]["min_engagement"] = 5.0
    report = av.validate_assembly(engagement_manifest, None)
    expect_failure("negative_insufficient_engagement", report, "actuator:lift1:engagement")

    stroke_manifest = copy.deepcopy(manifest)
    stroke_manifest["actuators"][0]["stroke"] = 0.01
    report = av.validate_assembly(stroke_manifest, None)
    expect_failure("negative_exceeded_stroke", report, "actuator:lift1:stroke")

    angle_manifest = copy.deepcopy(manifest)
    angle_manifest["joints"][0]["angle_degrees"] = 120.0
    report = av.validate_assembly(angle_manifest, None)
    expect_failure("negative_exceeded_angle", report, "joint:hinge1:angle_within_limits")
    raises("negative_pose_outside_limits", ValueError, lambda: av.validate_assembly(manifest, {"hinge1": 100.0}))

    # -- negative: metadata claims success while geometry is displaced ----------
    claimed_manifest = copy.deepcopy(manifest)
    claimed_manifest["actuators"][0]["status"] = "PASS"
    claimed_manifest["actuators"][0]["base_mount_error_m"] = 0.0
    claimed_manifest["joints"][0]["status"] = "PASS"
    barrel = asm.actuators["lift1"].barrel
    original_barrel = barrel.matrix_world.copy()
    barrel.matrix_world = Matrix.Translation((0.0, 0.15, 0.0)) @ original_barrel
    bpy.context.view_layer.update()
    report = av.validate_assembly(claimed_manifest, None)
    expect_failure("negative_metadata_claim", report, "actuator:lift1:base_mount")
    barrel.matrix_world = original_barrel
    bpy.context.view_layer.update()

    # -- negative: tagged actuator omitted from manifest is detected ------------
    no_actuator_manifest = copy.deepcopy(manifest)
    no_actuator_manifest["actuators"] = [
        item for item in no_actuator_manifest["actuators"] if item["name"] != "lift2"
    ]
    report = av.validate_assembly(no_actuator_manifest, "default")
    check(
        "negative_actuator_manifest_scope",
        report["status"] == "FAIL"
        and any(item["id"] == "inventory:actuators" for item in report["failures"]),
        {"status": report["status"], "failures": failure_ids(report)},
        "FAIL with inventory:actuators",
    )

    status = "PASS"
except Exception as exc:
    status = "FAIL"
    checks.append({"name": "uncaught_exception", "status": "FAIL", "measured": repr(exc), "expected": "none"})
    raise
finally:
    report = {
        "module": "assembly_validation",
        "status": status,
        "assertions": len(checks),
        "failures": sum(item["status"] == "FAIL" for item in checks),
        "duration_seconds": round(time.perf_counter() - started, 6),
        "checks": checks,
    }
    out = Path(os.environ.get("BAL_OUTPUT_DIR", str(ROOT / "output"))) / "bal008"
    out.mkdir(parents=True, exist_ok=True)
    (out / "assembly_validation.json").write_text(json.dumps(report, indent=2, default=_json_default) + "\n")
    print("BAL008_RESULT " + json.dumps({key: report[key] for key in ("module", "status", "assertions", "failures", "duration_seconds")}))
