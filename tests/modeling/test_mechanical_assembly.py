"""Executed inside Blender: BAL-008 assembly, mating, pose and actuator tests."""
import json, math, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy
from mathutils import Matrix, Vector
from references import primitives, validation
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
    before_objects = len(bpy.data.objects)
    try:
        function()
    except error as exc:
        checks.append({"name": name, "status": "PASS", "measured": type(exc).__name__, "expected": error.__name__})
        return
    raise AssertionError(f"{name}: did not raise {error.__name__} ({before_objects} objects)")


def near(a, b, tol=1e-5):
    return (Vector(a) - Vector(b)).length <= tol


def matrix_near(a, b, tol=1e-5):
    return all(abs(float(a[r][c]) - float(b[r][c])) <= tol for r in range(4) for c in range(4))


def solid(name, obj):
    report = validation.validate_mesh(obj, closed_solid=True)
    volume = report["statistics"]["volume"]["world_signed_volume"]
    check(name + "_solid", report["status"] == "PASS", report["status"], "PASS")
    check(name + "_volume", volume is not None and volume > 0.0, volume, "> 0")


def world_axis_length(obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        zs = [float(vertex.co.z) for vertex in mesh.vertices]
        return max(zs) - min(zs)
    finally:
        evaluated.to_mesh_clear()


def scene_matrices(assembly):
    result = {name: comp.root.matrix_world.copy() for name, comp in assembly.components.items()}
    for actuator in assembly.actuators.values():
        for obj in actuator.barrel_group + actuator.rod_group:
            result[obj.name] = obj.matrix_world.copy()
    return result


def matrices_unchanged(before, after, tol=1e-6):
    return set(before) == set(after) and all(matrix_near(before[key], after[key], tol) for key in before)


try:
    bpy.ops.wm.read_factory_settings(use_empty=True)

    # -- component registration, compound parts and object-local attachments ----
    asm_reg = ma.MechanicalAssembly("Registration")
    part_a = primitives.create_box("CompoundA", (0.4, 0.3, 0.2), location=(1.0, 2.0, 3.0))
    part_b = primitives.create_box("CompoundB", (0.2, 0.2, 0.2), location=(1.4, 2.1, 3.0))
    before_a, before_b = part_a.matrix_world.copy(), part_b.matrix_world.copy()
    compound = asm_reg.add_component("compound", [part_a, part_b], location=(1.0, 2.0, 3.0), rotation=Matrix.Rotation(math.radians(30), 4, "Z"))
    check("compound_parts", len(compound.parts) == 2, len(compound.parts), 2)
    check("compound_world_preserved", matrix_near(part_a.matrix_world, before_a) and matrix_near(part_b.matrix_world, before_b))
    check("compound_parent", part_a.parent == compound.root and part_b.parent == compound.root)
    top = asm_reg.add_attachment("compound", "top", (0.0, 0.0, 0.5), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    world_top = asm_reg.attachment_world("compound", "top")
    check("attachment_origin", near(world_top.origin, compound.root.matrix_world @ Vector((0.0, 0.0, 0.5))), world_top.origin, "root local")
    check("attachment_normal", near(world_top.normal, (compound.root.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()), world_top.normal, "rotated normal")
    part_local = asm_reg.add_attachment("compound", "part_mark", (0.1, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0), part=part_a)
    expected_part = part_a.matrix_world @ ma.frame_matrix((0.1, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    check("part_attachment_world", near(asm_reg.attachment_world("compound", "part_mark").origin, expected_part.translation), tuple(expected_part.translation), "part local")
    raises("duplicate_attachment", ValueError, lambda: asm_reg.add_attachment("compound", "top"))
    raises("missing_attachment_component", KeyError, lambda: asm_reg.add_attachment("missing", "x"))

    scaled = primitives.create_cube("ScaledPart", size=1.0)
    scaled.scale = (2.0, 2.0, 2.0)
    bpy.context.view_layer.update()
    object_count = len(bpy.data.objects)
    raises("non_unit_scale", ValueError, lambda: asm_reg.add_component("scaled", [scaled]))
    check("scale_failure_no_new_objects", len(bpy.data.objects) == object_count, len(bpy.data.objects), object_count)
    bpy.data.objects.remove(scaled, do_unlink=True)
    raises("duplicate_component", ValueError, lambda: asm_reg.add_component("compound"))

    # -- nested rotated parent, non-axis-aligned mating and fixed joint ---------
    bpy.ops.wm.read_factory_settings(use_empty=True)
    asm_nested = ma.MechanicalAssembly("Nested")
    parent = bpy.data.objects.new("NestedSupport", None)
    bpy.context.scene.collection.objects.link(parent)
    parent.matrix_world = (
        Matrix.Translation((1.0, -2.0, 0.5))
        @ Matrix.Rotation(math.radians(35), 4, "Z")
        @ Matrix.Rotation(math.radians(20), 4, "Y")
    )
    nested_body = primitives.create_box("NestedBody", (0.8, 0.5, 0.3), location=(3.0, -1.0, 1.2))
    nested_root = bpy.data.objects.new("NestedRoot", None)
    bpy.context.scene.collection.objects.link(nested_root)
    nested_root.parent = parent
    nested_root.matrix_world = parent.matrix_world @ Matrix.Translation((0.0, 0.0, 0.4)) @ Matrix.Rotation(math.radians(15), 4, "X")
    nested = asm_nested.add_component("nested", [nested_body], root=nested_root)
    asm_nested.add_attachment("nested", "socket", (0.0, 0.0, 0.3), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    target_world = asm_nested.attachment_world("nested", "socket")
    check("nested_attachment_origin", near(target_world.origin, nested_root.matrix_world @ Vector((0.0, 0.0, 0.3))), target_world.origin, "nested root local")
    child_body = primitives.create_box("NestedChildBody", (0.6, 0.4, 0.2), location=(5.0, 2.0, 1.0))
    child = asm_nested.add_component("child", [child_body], location=(5.0, 2.0, 1.0))
    asm_nested.add_attachment("child", "plug", (-0.3, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    asm_nested.mate("child", "plug", "nested", "socket", offset=0.08, twist_degrees=27.0)
    child_world = asm_nested.attachment_world("child", "plug")
    expected = target_world.matrix @ Matrix.Translation((0.0, 0.0, 0.08)) @ Matrix.Rotation(math.radians(27), 4, "Z")
    check("nested_mate_origin", near(child_world.origin, expected.translation), child_world.origin, expected.translation)
    check("nested_mate_normal", near(child_world.normal, target_world.normal), child_world.normal, target_world.normal)
    first_world = child.root.matrix_world.copy()
    asm_nested.mate("child", "plug", "nested", "socket", offset=0.08, twist_degrees=27.0)
    check("repeat_mate_no_drift", matrix_near(child.root.matrix_world, first_world, 1e-6))
    fixed = asm_nested.add_joint("fixed", "nested", "child", kind="FIXED")
    check("fixed_joint_parent", child.root.parent == nested.root)
    check("fixed_joint_kind", fixed.kind == "FIXED" and fixed.marker is not None)
    fixed_before = scene_matrices(asm_nested)
    raises("fixed_joint_rotation", ValueError, lambda: asm_nested.apply_pose({"fixed": 5.0}))
    check("fixed_rotation_no_side_effect", matrices_unchanged(fixed_before, scene_matrices(asm_nested)))
    moved_parent = parent.matrix_world.copy()
    parent.matrix_world = Matrix.Translation((0.5, 0.0, 0.0)) @ moved_parent
    bpy.context.view_layer.update()
    check("nested_parent_moves_child", near(child.root.matrix_world.translation, first_world.translation + Vector((0.5, 0.0, 0.0))), child.root.matrix_world.translation, "translated descendant")
    for index, obj in enumerate([nested_body, child_body]):
        solid(f"nested_{index}", obj)

    # -- main two-link fixture: articulation, actuators and limits --------------
    asm = build_fixture("Assembly")
    check("fixture_components", set(asm.components) == {"base", "link1", "link2"}, sorted(asm.components), ["base", "link1", "link2"])
    check("fixture_joints", set(asm.joints) == {"hinge1", "hinge2"}, sorted(asm.joints), ["hinge1", "hinge2"])
    check("fixture_actuators", set(asm.actuators) == {"lift1", "lift2"}, sorted(asm.actuators), ["lift1", "lift2"])
    check("fixture_stationary", asm.components["base"].stationary)
    check("fixture_mates", len(asm.mates) == 2, len(asm.mates), 2)
    asm.apply_pose("default")
    object_count = len(bpy.data.objects)
    base_world = asm.components["base"].root.matrix_world.copy()
    link1_default = asm.components["link1"].root.matrix_world.copy()
    link2_default = asm.components["link2"].root.matrix_world.copy()
    lift1_default = asm.measure_actuator("lift1")
    lift2_default = asm.measure_actuator("lift2")
    barrel_length = world_axis_length(asm.actuators["lift1"].barrel)
    rod_length = world_axis_length(asm.actuators["lift1"].rod)
    asm.apply_pose("alternate")
    check("object_count_stable", len(bpy.data.objects) == object_count, len(bpy.data.objects), object_count)
    check("base_stationary", matrix_near(asm.components["base"].root.matrix_world, base_world))
    link1_alternate = asm.components["link1"].root.matrix_world.copy()
    link2_alternate = asm.components["link2"].root.matrix_world.copy()
    relative_before = link1_default.inverted() @ link2_default
    relative_after = link1_alternate.inverted() @ link2_alternate
    angle1 = math.degrees((link1_default.to_3x3().transposed() @ link1_alternate.to_3x3()).to_quaternion().angle)
    angle2 = math.degrees((relative_before.to_3x3().transposed() @ relative_after.to_3x3()).to_quaternion().angle)
    angle2 = min(angle2, 360.0 - angle2)
    check("independent_joint_motion", angle1 >= 10.0 and angle2 >= 10.0, {"link1_deg": angle1, "link2_deg": angle2}, "both >= 10 deg")
    lift1_alt = asm.measure_actuator("lift1")
    lift2_alt = asm.measure_actuator("lift2")
    check("actuator_extension_changed", abs(lift1_alt["mount_distance_m"] - lift1_default["mount_distance_m"]) > 0.01, {"default": lift1_default, "alternate": lift1_alt}, "> 0.01 m")
    check("actuator2_extension_changed", abs(lift2_alt["mount_distance_m"] - lift2_default["mount_distance_m"]) > 0.01, {"default": lift2_default, "alternate": lift2_alt}, "> 0.01 m")
    check("actuator1_barrel_fixed", math.isclose(world_axis_length(asm.actuators["lift1"].barrel), barrel_length, abs_tol=1e-6), world_axis_length(asm.actuators["lift1"].barrel), barrel_length)
    check("actuator1_rod_fixed", math.isclose(world_axis_length(asm.actuators["lift1"].rod), rod_length, abs_tol=1e-6), world_axis_length(asm.actuators["lift1"].rod), rod_length)
    check("actuator1_engagement_positive", lift1_alt["engagement_m"] > 0.0, lift1_alt["engagement_m"], "> 0")
    check("actuator2_engagement_positive", lift2_alt["engagement_m"] > 0.0, lift2_alt["engagement_m"], "> 0")
    for index, obj in enumerate([part for comp in asm.components.values() for part in comp.parts] + [obj for act in asm.actuators.values() for obj in act.barrel_group + act.rod_group]):
        solid(f"fixture_solid_{index}", obj)

    alternate_snapshot = scene_matrices(asm)
    for _ in range(3):
        asm.apply_pose("default")
        asm.apply_pose("alternate")
    check("repeat_pose_no_drift", matrices_unchanged(alternate_snapshot, scene_matrices(asm), 1e-6))
    asm.apply_pose({"hinge1": 30.0, "hinge2": -35.0})
    check("joint_limits_inclusive", math.isclose(asm.joints["hinge1"].angle, 30.0) and math.isclose(asm.joints["hinge2"].angle, -35.0))
    limit_snapshot = scene_matrices(asm)
    raises("pose_above_limit", ValueError, lambda: asm.apply_pose({"hinge1": 30.5}))
    raises("pose_below_limit", ValueError, lambda: asm.apply_pose({"hinge2": -35.5}))
    check("invalid_pose_no_side_effect", matrices_unchanged(limit_snapshot, scene_matrices(asm)))
    asm.apply_pose("default")

    # -- builder negatives before mutation --------------------------------------
    raises("mating_cycle", ValueError, lambda: asm.mate("base", "hinge", "link2", "root"))
    raises("joint_cycle", ValueError, lambda: asm.add_joint("bad", "link2", "base", origin=(0.0, 0.0, 0.0)))
    raises("duplicate_joint", ValueError, lambda: asm.add_joint("hinge1", "base", "link1"))
    raises("duplicate_actuator", ValueError, lambda: asm.connect_actuator("lift1", "base", "lift", "link1", "lift", barrel_length=0.8, stroke=0.5))
    raises("missing_component", KeyError, lambda: asm.mate("missing", "x", "base", "hinge"))
    raises("missing_actuator_attachment", KeyError, lambda: asm.connect_actuator("bad", "base", "missing", "link1", "lift", barrel_length=0.8, stroke=0.5))
    asm.add_attachment("link1", "base_lift_coincident", (0.2, 0.0, -0.35), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    raises("coincident_actuator_mounts", ValueError, lambda: asm.connect_actuator("coincident", "base", "lift", "link1", "base_lift_coincident", barrel_length=0.8, stroke=0.5))
    raises("impossible_stroke", ValueError, lambda: asm.connect_actuator("short", "base", "lift", "link1", "lift", barrel_length=0.2, stroke=0.1))
    raises("rod_longer_than_barrel", ValueError, lambda: asm.connect_actuator("rod", "base", "lift", "link1", "lift", barrel_length=0.8, stroke=0.7, min_engagement=0.2))

    # -- explicit stroke boundaries and retraction ------------------------------
    bpy.ops.wm.read_factory_settings(use_empty=True)
    asm_stroke = ma.MechanicalAssembly("Stroke")
    slider_body = primitives.create_box("SliderBody", (0.2, 0.2, 0.2), location=(1.0, 0.0, 0.0))
    base_body = primitives.create_box("StrokeBase", (0.3, 0.3, 0.3), location=(0.0, 0.0, 0.0))
    asm_stroke.add_component("base", [base_body], stationary=True)
    slider = asm_stroke.add_component("slider", [slider_body], location=(1.0, 0.0, 0.0))
    asm_stroke.add_attachment("base", "mount", (0.0, 0.0, 0.0))
    asm_stroke.add_attachment("slider", "mount", (0.0, 0.0, 0.0))
    asm_stroke.connect_actuator("drive", "base", "mount", "slider", "mount", barrel_length=0.8, stroke=0.4, min_engagement=0.1, barrel_radius=0.06, rod_radius=0.02, pin_radius=0.015)
    asm_stroke.set_component_world("slider", Matrix.Translation((0.8, 0.0, 0.0)))
    closed = asm_stroke.measure_actuator("drive")
    check("stroke_closed", math.isclose(closed["extension_m"], 0.0, abs_tol=1e-6), closed, "0 m")
    asm_stroke.set_component_world("slider", Matrix.Translation((1.2, 0.0, 0.0)))
    extended = asm_stroke.measure_actuator("drive")
    check("stroke_full", math.isclose(extended["extension_m"], 0.4, abs_tol=1e-6), extended, "0.4 m")
    check("stroke_min_engagement", extended["engagement_m"] >= 0.1 - 1e-6, extended["engagement_m"], ">= 0.1 m")
    stroke_snapshot = scene_matrices(asm_stroke)
    raises("stroke_beyond_limit", ValueError, lambda: asm_stroke.set_component_world("slider", Matrix.Translation((1.3, 0.0, 0.0))))
    check("stroke_failure_no_side_effect", matrices_unchanged(stroke_snapshot, scene_matrices(asm_stroke)))
    raises("retract_below_closed", ValueError, lambda: asm_stroke.set_component_world("slider", Matrix.Translation((0.7, 0.0, 0.0))))

    # -- fixed joint uses the same safe path -----------------------------------
    bpy.ops.wm.read_factory_settings(use_empty=True)
    asm_fixed = ma.MechanicalAssembly("Fixed")
    fixed_base_body = primitives.create_box("FixedBase", (0.4, 0.3, 0.2), location=(0.0, 0.0, 0.0))
    fixed_child_body = primitives.create_box("FixedChild", (0.3, 0.2, 0.2), location=(0.8, 0.0, 0.0))
    asm_fixed.add_component("base", [fixed_base_body], stationary=True)
    asm_fixed.add_component("child", [fixed_child_body], location=(0.8, 0.0, 0.0))
    asm_fixed.add_joint("fixed", "base", "child", kind="FIXED")
    fixed_state = scene_matrices(asm_fixed)
    raises("fixed_pose_rejected", ValueError, lambda: asm_fixed.apply_pose({"fixed": 1.0}))
    check("fixed_pose_no_side_effect", matrices_unchanged(fixed_state, scene_matrices(asm_fixed)))

    # -- persistence and reopen ------------------------------------------------
    asm = build_fixture("Persistence")
    asm.apply_pose("default")
    out_dir = Path(os.environ.get("BAL_OUTPUT_DIR", str(ROOT / "output"))) / "bal008"
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "mechanical_assembly_manifest.json"
    blend_path = out_dir / "mechanical_assembly_fixture.blend"
    saved = asm.save(manifest_path)
    check("manifest_schema", saved["schema"] == ma.MANIFEST_SCHEMA, saved["schema"], ma.MANIFEST_SCHEMA)
    check("manifest_local_definitions", all(len(item["barrel_locals"]) == len(item["barrel_group"]) and len(item["rod_locals"]) == len(item["rod_group"]) for item in saved["actuators"]))
    check("manifest_text_datablock", bpy.data.texts.get(ma.MANIFEST_TEXT) is not None and ma.MANIFEST_TEXT in [text.name for text in bpy.data.texts])
    default_snapshot = scene_matrices(asm)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    bpy.ops.wm.open_mainfile(filepath=str(blend_path))
    loaded = ma.load_assembly()
    check("reopen_components", set(loaded.components) == {"base", "link1", "link2"}, sorted(loaded.components), ["base", "link1", "link2"])
    check("reopen_actuators", set(loaded.actuators) == {"lift1", "lift2"}, sorted(loaded.actuators), ["lift1", "lift2"])
    check("reopen_default", loaded.default_pose == "default", loaded.default_pose, "default")
    reopened_snapshot = scene_matrices(loaded)
    check("reopen_transforms_match", matrices_unchanged(default_snapshot, reopened_snapshot, 1e-5))
    loaded.apply_pose("alternate")
    reopened_alt = loaded.measure_actuator("lift1")
    loaded.apply_pose("default")
    check("reopen_alternate_update", reopened_alt["engagement_m"] > 0.0, reopened_alt, "positive engagement")
    check("reopen_restore_default", matrices_unchanged(default_snapshot, scene_matrices(loaded), 1e-5))
    for index, obj in enumerate([part for comp in loaded.components.values() for part in comp.parts] + [obj for act in loaded.actuators.values() for obj in act.barrel_group + act.rod_group]):
        solid(f"reopen_solid_{index}", obj)

    status = "PASS"
except Exception as exc:
    status = "FAIL"
    checks.append({"name": "uncaught_exception", "status": "FAIL", "measured": repr(exc), "expected": "none"})
    raise
finally:
    report = {
        "module": "mechanical_assembly",
        "status": status,
        "assertions": len(checks),
        "failures": sum(item["status"] == "FAIL" for item in checks),
        "duration_seconds": round(time.perf_counter() - started, 6),
        "checks": checks,
    }
    out = Path(os.environ.get("BAL_OUTPUT_DIR", str(ROOT / "output"))) / "bal008"
    out.mkdir(parents=True, exist_ok=True)
    (out / "mechanical_assembly.json").write_text(json.dumps(report, indent=2, default=_json_default) + "\n")
    print("BAL008_RESULT " + json.dumps({key: report[key] for key in ("module", "status", "assertions", "failures", "duration_seconds")}))
