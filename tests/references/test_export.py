"""Independent Blender tests for references/export.py."""

import copy
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import REPORT_DIR, reset_scene, run

import bpy

import export
import materials
import primitives

EXPORT_DIR = REPORT_DIR / "exports"


def make_assets():
    cube = primitives.create_cube("ExportCube", size=2.0, location=(0.0, 0.0, 1.0))
    cylinder = primitives.create_cylinder(
        "ExportCylinder", radius=0.6, depth=2.0, vertices=24, location=(2.2, 0.0, 1.0)
    )
    material = materials.create_principled_material(
        "ExportMaterial", base_color=(0.2, 0.55, 0.9, 1.0), roughness=0.35
    )
    materials.assign_material(cube, material)
    return cube, cylinder, material


def test(checker):
    # Unit conversion ------------------------------------------------------
    checker.close("unreal_zero", export.meters_to_unreal_centimeters(0.0), 0.0)
    checker.close("unreal_one_meter", export.meters_to_unreal_centimeters(1.0), 100.0)
    checker.close("unreal_two_meters", export.meters_to_unreal_centimeters(2.0), 200.0)
    checker.close("unreal_fraction", export.meters_to_unreal_centimeters(0.25), 25.0)
    checker.close("unreal_constant", export.UNREAL_CENTIMETERS_PER_METER, 100.0)
    checker.raises("reject_negative_meters", ValueError, lambda: export.meters_to_unreal_centimeters(-1.0))
    checker.raises("reject_nonfinite_meters", ValueError, lambda: export.meters_to_unreal_centimeters(float("nan")))

    # Source snapshot ------------------------------------------------------
    reset_scene()
    cube, cylinder, material = make_assets()
    source = export.mesh_snapshot([cube, cylinder])
    checker.equal("source_object_count", source["object_count"], 2)
    checker.equal("source_triangles", source["triangles"], 12 + 92)
    checker.equal("source_names", sorted(entry["name"] for entry in source["objects"]), ["ExportCube", "ExportCylinder"])
    checker.equal("source_dimensions", tuple(round(value, 5) for value in source["dimensions"]), (3.8, 2.0, 2.0))
    checker.close("source_cube_volume", source["objects"][0]["signed_volume"], 8.0)
    checker.close(
        "source_cylinder_volume",
        source["objects"][1]["signed_volume"],
        0.5 * 24 * 0.6 ** 2 * math.sin(2.0 * math.pi / 24.0) * 2.0,
        abs_tol=1e-4,
    )
    checker.check("source_has_material", "ExportMaterial" in source["material_colors"], measured=sorted(source["material_colors"]), expected=["ExportMaterial"])
    base_color = source["material_colors"]["ExportMaterial"]
    checker.close("source_base_color_r", base_color[0], 0.2)
    checker.close("source_base_color_g", base_color[1], 0.55)
    checker.close("source_base_color_b", base_color[2], 0.9)

    # Editable blend -------------------------------------------------------
    blend_path = export.save_blend(EXPORT_DIR / "test_scene.blend")
    checker.check("blend_exists", blend_path.is_file(), measured=str(blend_path), expected="existing file")
    checker.check("blend_nonempty", blend_path.stat().st_size > 0, measured=blend_path.stat().st_size, expected="> 0")
    blend = export.blend_report(blend_path)
    checker.equal("blend_status", blend["status"], "PASS")
    checker.equal("blend_header", blend["header"], "BLENDER")
    checker.check("blend_has_cube", "ExportCube" in blend["objects"], measured=blend["objects"], expected="contains ExportCube")
    checker.check("blend_has_cylinder", "ExportCylinder" in blend["objects"], measured=blend["objects"], expected="contains ExportCylinder")
    checker.check("blend_has_material", "ExportMaterial" in blend["materials"], measured=blend["materials"], expected="contains ExportMaterial")
    checker.check("blend_bytes_match", blend["bytes"] == blend_path.stat().st_size, measured=blend["bytes"], expected=blend_path.stat().st_size)

    # FBX export -----------------------------------------------------------
    fbx_path = EXPORT_DIR / "test_export.fbx"
    fbx = export.export_fbx([cube, cylinder], fbx_path)
    checker.equal("fbx_format", fbx["format"], "FBX")
    checker.equal("fbx_settings_scale", fbx["settings"]["apply_scale_options"], "FBX_SCALE_ALL")
    checker.close("fbx_settings_global_scale", fbx["settings"]["global_scale"], 1.0)
    checker.equal("fbx_settings_axis_forward", fbx["settings"]["axis_forward"], "-Z")
    checker.equal("fbx_settings_axis_up", fbx["settings"]["axis_up"], "Y")
    checker.equal("fbx_settings_units", fbx["settings"]["units"], "meters")
    checker.check("fbx_exists", Path(fbx["path"]).is_file(), measured=fbx["path"], expected="existing file")
    checker.check("fbx_nonempty", fbx["bytes"] > 0, measured=fbx["bytes"], expected="> 0")
    checker.equal("fbx_snapshot_triangles", fbx["snapshot"]["triangles"], source["triangles"])
    checker.equal("fbx_snapshot_dimensions", tuple(round(value, 6) for value in fbx["snapshot"]["dimensions"]), tuple(round(value, 6) for value in source["dimensions"]))

    # GLB export -----------------------------------------------------------
    glb_path = EXPORT_DIR / "test_export.glb"
    glb = export.export_glb([cube, cylinder], glb_path)
    checker.equal("glb_format", glb["format"], "GLB")
    checker.equal("glb_settings_format", glb["settings"]["export_format"], "GLB")
    checker.check("glb_settings_yup", glb["settings"]["export_yup"], measured=glb["settings"]["export_yup"], expected=True)
    checker.equal("glb_settings_units", glb["settings"]["units"], "meters")
    checker.check("glb_exists", Path(glb["path"]).is_file(), measured=glb["path"], expected="existing file")
    checker.check("glb_nonempty", glb["bytes"] > 0, measured=glb["bytes"], expected="> 0")

    # FBX reimport into a clean scene --------------------------------------
    fbx_import = export.import_asset(fbx["path"], clear_scene=True)
    checker.equal("fbx_import_format", fbx_import["format"], "FBX")
    checker.equal("fbx_import_mesh_count", fbx_import["mesh_count"], 2)
    checker.equal("fbx_import_scene_objects", len(bpy.context.scene.objects), 2)
    fbx_check = export.verify_reimport(source, fbx_import["objects"])
    checker.equal("fbx_reimport_status", fbx_check["status"], "PASS")
    checker.equal("fbx_reimport_failed", fbx_check["failed"], 0)
    checker.equal("fbx_reimport_imported_objects", fbx_check["imported_snapshot"]["object_count"], 2)
    checker.equal("fbx_reimport_triangles", fbx_check["imported_snapshot"]["triangles"], source["triangles"])
    checker.check("fbx_reimport_dimension_tolerance", all(
        abs(a - b) <= 1e-4
        for a, b in zip(fbx_check["imported_snapshot"]["dimensions"], source["dimensions"])
    ), measured=fbx_check["imported_snapshot"]["dimensions"], expected=source["dimensions"])
    checker.check("fbx_reimport_volume", abs(fbx_check["imported_snapshot"]["signed_volume"] - source["signed_volume"]) / source["signed_volume"] <= 0.01, measured=fbx_check["imported_snapshot"]["signed_volume"], expected=source["signed_volume"])
    checker.check("fbx_reimport_material", "ExportMaterial" in fbx_check["imported_snapshot"]["material_colors"], measured=sorted(fbx_check["imported_snapshot"]["material_colors"]), expected=["ExportMaterial"])
    imported_color = fbx_check["imported_snapshot"]["material_colors"]["ExportMaterial"]
    checker.check("fbx_reimport_material_color", max(abs(base_color[i] - imported_color[i]) for i in range(3)) <= 0.05, measured=imported_color, expected=base_color)
    checker.equal("fbx_reimport_names", sorted(entry["name"] for entry in fbx_check["imported_snapshot"]["objects"]), ["ExportCube", "ExportCylinder"])

    # GLB reimport into a clean scene --------------------------------------
    glb_import = export.import_asset(glb["path"], clear_scene=True)
    checker.equal("glb_import_format", glb_import["format"], "GLB")
    checker.equal("glb_import_mesh_count", glb_import["mesh_count"], 2)
    glb_check = export.verify_reimport(source, glb_import["objects"])
    checker.equal("glb_reimport_status", glb_check["status"], "PASS")
    checker.equal("glb_reimport_failed", glb_check["failed"], 0)
    checker.equal("glb_reimport_triangles", glb_check["imported_snapshot"]["triangles"], source["triangles"])
    checker.check("glb_reimport_dimension_tolerance", all(
        abs(a - b) <= 1e-4
        for a, b in zip(glb_check["imported_snapshot"]["dimensions"], source["dimensions"])
    ), measured=glb_check["imported_snapshot"]["dimensions"], expected=source["dimensions"])
    checker.check("glb_reimport_volume", abs(glb_check["imported_snapshot"]["signed_volume"] - source["signed_volume"]) / source["signed_volume"] <= 0.01, measured=glb_check["imported_snapshot"]["signed_volume"], expected=source["signed_volume"])
    checker.check("glb_reimport_material", "ExportMaterial" in glb_check["imported_snapshot"]["material_colors"], measured=sorted(glb_check["imported_snapshot"]["material_colors"]), expected=["ExportMaterial"])

    # Negative comparison: a wrong source dimension must fail --------------
    wrong = copy.deepcopy(source)
    wrong["dimensions"] = tuple(value + 1.0 for value in wrong["dimensions"])
    wrong_check = export.verify_reimport(wrong, glb_import["objects"])
    checker.equal("wrong_source_status", wrong_check["status"], "FAIL")
    dimension_checks = [check for check in wrong_check["checks"] if check["name"].startswith("dimension_")]
    checker.check("wrong_source_dimension_failed", all(check["status"] == "FAIL" for check in dimension_checks), measured=[check["status"] for check in dimension_checks], expected="all FAIL")
    no_names = export.verify_reimport(source, glb_import["objects"], require_names=False)
    checker.equal("names_optional", no_names["status"], "PASS")
    checker.check("names_optional_check_absent", all(check["name"] != "object_names" for check in no_names["checks"]), measured=[check["name"] for check in no_names["checks"]], expected="no object_names check")

    # Invalid input --------------------------------------------------------
    checker.raises("reject_empty_assets", ValueError, lambda: export.export_fbx([], EXPORT_DIR / "bad.fbx"))
    live_object = glb_import["objects"][0]
    checker.raises("reject_fbx_suffix", ValueError, lambda: export.export_fbx([live_object], EXPORT_DIR / "bad.glb"))
    checker.raises("reject_glb_suffix", ValueError, lambda: export.export_glb([live_object], EXPORT_DIR / "bad.fbx"))
    checker.raises("reject_blend_suffix", ValueError, lambda: export.save_blend(EXPORT_DIR / "bad.fbx"))
    checker.raises("reject_fbx_scale", ValueError, lambda: export.export_fbx([live_object], EXPORT_DIR / "bad.fbx", global_scale=0.0))
    checker.raises("reject_fbx_forward", ValueError, lambda: export.export_fbx([live_object], EXPORT_DIR / "bad.fbx", axis_forward="W"))
    checker.raises("reject_fbx_same_axis", ValueError, lambda: export.export_fbx([live_object], EXPORT_DIR / "bad.fbx", axis_forward="Z", axis_up="Z"))
    checker.raises("reject_missing_blend", export.ExportValidationError, lambda: export.blend_report(EXPORT_DIR / "does_not_exist.blend"))
    checker.raises("reject_missing_import", export.ExportValidationError, lambda: export.import_asset(EXPORT_DIR / "does_not_exist.fbx"))
    dummy = EXPORT_DIR / "dummy.obj"
    dummy.parent.mkdir(parents=True, exist_ok=True)
    dummy.write_bytes(b"dummy")
    checker.raises("reject_import_format", ValueError, lambda: export.import_asset(dummy, file_format="obj"))
    checker.raises("reject_snapshot_empty", ValueError, lambda: export.mesh_snapshot([]))
    checker.raises("reject_snapshot_non_mesh", ValueError, lambda: export.mesh_snapshot([bpy.context.scene.camera]) if bpy.context.scene.camera else export.mesh_snapshot([]))
    checker.raises("reject_verify_snapshot_type", TypeError, lambda: export.verify_reimport([], glb_import["objects"]))
    checker.raises("reject_verify_imported_empty", ValueError, lambda: export.verify_reimport(source, []))
    checker.raises("reject_verify_dimension_tolerance", ValueError, lambda: export.verify_reimport(source, glb_import["objects"], dimension_tolerance=-1.0))
    checker.raises("reject_verify_volume_tolerance", ValueError, lambda: export.verify_reimport(source, glb_import["objects"], volume_relative_tolerance=-1.0))
    checker.raises("reject_verify_color_tolerance", ValueError, lambda: export.verify_reimport(source, glb_import["objects"], material_color_tolerance=-1.0))
    checker.raises("reject_report_type", TypeError, lambda: export.write_report([], EXPORT_DIR / "bad.json"))
    checker.raises("reject_report_suffix", ValueError, lambda: export.write_report({"a": 1}, EXPORT_DIR / "bad.txt"))

    # Full demo and JSON report -------------------------------------------
    demo = export.export_demo(output_dir=EXPORT_DIR / "demo_test", basename="demo_test")
    checker.equal("demo_status", demo["status"], "PASS")
    checker.equal("demo_fbx_status", demo["fbx"]["reimport"]["status"], "PASS")
    checker.equal("demo_glb_status", demo["glb"]["reimport"]["status"], "PASS")
    checker.equal("demo_geometry_status", demo["source_geometry_validation"]["status"], "PASS")
    checker.check("demo_blend_exists", Path(demo["blend"]["path"]).is_file(), measured=demo["blend"]["path"], expected="existing file")
    checker.check("demo_fbx_exists", Path(demo["fbx"]["export"]["path"]).is_file(), measured=demo["fbx"]["export"]["path"], expected="existing file")
    checker.check("demo_glb_exists", Path(demo["glb"]["export"]["path"]).is_file(), measured=demo["glb"]["export"]["path"], expected="existing file")
    checker.check("demo_report_exists", Path(demo["report_path"]).is_file(), measured=demo["report_path"], expected="existing file")
    demo_data = json.loads(Path(demo["report_path"]).read_text())
    checker.equal("demo_report_status", demo_data["status"], "PASS")
    checker.equal("demo_report_unreal_scale", demo_data["units"]["unreal_centimeters_per_meter"], 100.0)
    checker.check("demo_report_has_snapshots", "source_snapshot" in demo_data and "imported_snapshot" in demo_data["fbx"]["reimport"], measured=sorted(demo_data["fbx"]["reimport"].keys()), expected="contains snapshots")
    checker.check("demo_report_actual_volume", abs(demo_data["source_snapshot"]["signed_volume"] - demo["source_snapshot"]["signed_volume"]) < 1e-9, measured=demo_data["source_snapshot"]["signed_volume"], expected=demo["source_snapshot"]["signed_volume"])


run("export", test)
