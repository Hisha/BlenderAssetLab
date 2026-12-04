"""Independent Blender tests for references/validation.py."""

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import REPORT_DIR, run

import bmesh
import bpy

import materials
import primitives
import validation


def link_mesh(name, vertices, faces, location=(0.0, 0.0, 0.0)):
    mesh = bpy.data.meshes.new("{}Mesh".format(name))
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    bpy.context.view_layer.update()
    return obj


def check_by_name(report, name):
    matches = [check for check in report["checks"] if check["name"] == name]
    if not matches:
        raise AssertionError("check {!r} not present".format(name))
    return matches[0]


def inverted_cube(name="InvertedCube"):
    obj = primitives.create_cube(name, size=2.0)
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
        bm.to_mesh(obj.data)
        obj.data.update()
    finally:
        bm.free()
    return obj


def test(checker):
    # Valid closed solid ---------------------------------------------------
    cube = primitives.create_cube("ValidCube", size=2.0, location=(1.0, 2.0, 3.0))
    report = validation.validate_mesh(cube, closed_solid=True)
    counts = report["statistics"]["counts"]
    checker.equal("cube_status", report["status"], "PASS")
    checker.equal("cube_failed", report["failed"], 0)
    checker.equal("cube_vertices", counts["vertices"], 8)
    checker.equal("cube_edges", counts["edges"], 12)
    checker.equal("cube_faces", counts["faces"], 6)
    checker.equal("cube_loops", counts["loops"], 24)
    checker.equal("cube_triangles", counts["triangles"], 12)
    checker.equal("cube_evaluated_triangles", counts["evaluated_triangles"], 12)
    checker.close("cube_local_volume", report["statistics"]["volume"]["local_signed_volume"], 8.0)
    checker.close("cube_world_volume", report["statistics"]["volume"]["world_signed_volume"], 8.0)
    checker.close("cube_determinant", report["statistics"]["volume"]["world_determinant"], 1.0)
    checker.check("cube_volume_positive", report["statistics"]["volume"]["local_signed_volume"] > 0.0, measured=report["statistics"]["volume"]["local_signed_volume"], expected="> 0")

    local = report["statistics"]["local_bounds"]
    world = report["statistics"]["world_bounds"]
    checker.equal("cube_local_min", tuple(round(v, 5) for v in local["min"]), (-1.0, -1.0, -1.0))
    checker.equal("cube_local_max", tuple(round(v, 5) for v in local["max"]), (1.0, 1.0, 1.0))
    checker.equal("cube_local_size", tuple(round(v, 5) for v in local["size"]), (2.0, 2.0, 2.0))
    checker.equal("cube_world_min", tuple(round(v, 5) for v in world["min"]), (0.0, 1.0, 2.0))
    checker.equal("cube_world_max", tuple(round(v, 5) for v in world["max"]), (2.0, 3.0, 4.0))
    checker.equal("cube_world_center", tuple(round(v, 5) for v in world["center"]), (1.0, 2.0, 3.0))
    checker.close("cube_world_diagonal", world["diagonal"], math.sqrt(12.0))

    topology = report["statistics"]["topology"]
    checker.equal("cube_boundary_edges", topology["boundary_edges"], 0)
    checker.equal("cube_non_manifold_edges", topology["non_manifold_edges"], 0)
    checker.equal("cube_wire_edges", topology["wire_edges"], 0)
    checker.equal("cube_degenerate_edges", topology["degenerate_edges"], 0)
    checker.equal("cube_zero_area_faces", topology["zero_area_faces"], 0)
    checker.check("cube_is_closed", topology["is_closed"], measured=topology["is_closed"], expected=True)
    checker.check("cube_is_manifold", topology["is_manifold"], measured=topology["is_manifold"], expected=True)
    checker.check("cube_finite_coordinates", report["statistics"]["finite_coordinates"], measured=report["statistics"]["finite_coordinates"], expected=True)
    checker.check("cube_transform_finite", report["statistics"]["transform"]["finite"], measured=report["statistics"]["transform"]["non_finite"], expected=[])

    # Valid open surface ---------------------------------------------------
    plane = primitives.create_plane("OpenPlane", size=4.0, location=(-3.0, 0.0, 0.0))
    open_report = validation.validate_mesh(plane, closed_solid=False)
    checker.equal("plane_open_status", open_report["status"], "PASS")
    checker.equal("plane_boundary_edges", open_report["statistics"]["topology"]["boundary_edges"], 4)
    checker.equal("plane_non_manifold_edges", open_report["statistics"]["topology"]["non_manifold_edges"], 0)
    closed_plane = validation.validate_mesh(plane, closed_solid=True)
    checker.equal("plane_closed_status", closed_plane["status"], "FAIL")
    checker.equal("plane_closed_check", check_by_name(closed_plane, "closed_surface")["status"], "FAIL")
    checker.equal("plane_closed_measure", check_by_name(closed_plane, "closed_surface")["measured"], 4)

    # Inverted winding -----------------------------------------------------
    inverted = inverted_cube()
    inverted_report = validation.validate_mesh(inverted, closed_solid=True)
    checker.equal("inverted_status", inverted_report["status"], "FAIL")
    checker.equal("inverted_winding_check", check_by_name(inverted_report, "outward_winding")["status"], "FAIL")
    checker.check("inverted_volume_negative", inverted_report["statistics"]["volume"]["local_signed_volume"] < 0.0, measured=inverted_report["statistics"]["volume"]["local_signed_volume"], expected="< 0")
    checker.check("inverted_volume_magnitude", abs(abs(inverted_report["statistics"]["volume"]["local_signed_volume"]) - 8.0) < 1e-6, measured=inverted_report["statistics"]["volume"]["local_signed_volume"], expected="-8")
    checker.check("inverted_volume_not_hidden", check_by_name(inverted_report, "outward_winding")["status"] == "FAIL", measured=inverted_report["status"], expected="FAIL")

    # Non-manifold and degenerate topology ---------------------------------
    non_manifold = link_mesh(
        "NonManifold",
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)],
        [(0, 1, 2), (0, 1, 3), (0, 1, 4)],
    )
    non_manifold_report = validation.validate_mesh(non_manifold, closed_solid=False)
    checker.equal("non_manifold_status", non_manifold_report["status"], "FAIL")
    checker.equal("non_manifold_check", check_by_name(non_manifold_report, "manifold_edges")["status"], "FAIL")
    checker.equal("non_manifold_count", non_manifold_report["statistics"]["topology"]["non_manifold_edges"], 1)

    degenerate = link_mesh(
        "DegenerateEdge",
        [(0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1.0, 0.0, 0.0)],
        [(0, 1, 2)],
    )
    degenerate_report = validation.validate_mesh(degenerate, closed_solid=False, fail_on_degenerate=True)
    checker.equal("degenerate_edge_status", degenerate_report["status"], "FAIL")
    checker.equal("degenerate_edge_check", check_by_name(degenerate_report, "no_degenerate_geometry")["status"], "FAIL")
    checker.check("degenerate_edges_measured", degenerate_report["statistics"]["topology"]["degenerate_edges"] >= 1, measured=degenerate_report["statistics"]["topology"]["degenerate_edges"], expected=">= 1")
    degenerate_open_report = validation.validate_mesh(degenerate, closed_solid=False)
    checker.equal("degenerate_open_default_status", degenerate_open_report["status"], "PASS")
    checker.check("degenerate_open_still_measured", degenerate_open_report["statistics"]["topology"]["degenerate_edges"] >= 1, measured=degenerate_open_report["statistics"]["topology"]["degenerate_edges"], expected=">= 1")

    zero_area = link_mesh(
        "ZeroArea",
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0)],
        [(0, 1, 2)],
    )
    zero_area_report = validation.validate_mesh(zero_area, closed_solid=False, fail_on_degenerate=True)
    checker.equal("zero_area_check", check_by_name(zero_area_report, "no_degenerate_geometry")["status"], "FAIL")
    checker.equal("zero_area_count", zero_area_report["statistics"]["topology"]["zero_area_faces"], 1)

    # Non-finite geometry and transforms -----------------------------------
    broken = primitives.create_plane("BrokenPlane", size=2.0)
    broken.data.vertices[0].co.x = float("nan")
    broken.data.update()
    broken_report = validation.validate_mesh(broken, closed_solid=False)
    checker.equal("non_finite_status", broken_report["status"], "FAIL")
    checker.equal("non_finite_check", check_by_name(broken_report, "finite_coordinates")["status"], "FAIL")
    checker.equal("non_finite_count", len(broken_report["statistics"]["non_finite_vertices"]), 1)
    checker.check("non_finite_volume_skipped", broken_report["statistics"]["volume"]["local_signed_volume"] is None, measured=broken_report["statistics"]["volume"]["local_signed_volume"], expected=None)

    moved = primitives.create_cube("NonFiniteTransform", size=2.0)
    moved.location.x = float("nan")
    bpy.context.view_layer.update()
    moved_report = validation.validate_mesh(moved, closed_solid=False)
    checker.equal("non_finite_transform_status", moved_report["status"], "FAIL")
    checker.equal("non_finite_transform_check", check_by_name(moved_report, "finite_transform")["status"], "FAIL")
    checker.check("non_finite_transform_reported", len(moved_report["statistics"]["transform"]["non_finite"]) > 0, measured=moved_report["statistics"]["transform"]["non_finite"], expected="non-empty")
    checker.check("non_finite_bounds_fail", check_by_name(moved_report, "finite_bounds")["status"] == "FAIL", measured=moved_report["status"], expected="FAIL")

    # Counts, budgets and dimensions ---------------------------------------
    expected_report = validation.validate_mesh(
        cube,
        closed_solid=True,
        expected_counts={"vertices": 8, "edges": 12, "faces": 6, "loops": 24, "triangles": 12},
    )
    checker.equal("expected_counts_status", expected_report["status"], "PASS")
    for key in ("vertices", "edges", "faces", "loops", "triangles"):
        checker.equal("expected_count_{}".format(key), check_by_name(expected_report, "count_{}".format(key))["status"], "PASS")
    wrong_counts = validation.validate_mesh(cube, expected_counts={"faces": 8})
    checker.equal("wrong_counts_status", wrong_counts["status"], "FAIL")
    checker.equal("wrong_counts_measured", check_by_name(wrong_counts, "count_faces")["measured"], 6)
    checker.equal("wrong_counts_expected", check_by_name(wrong_counts, "count_faces")["expected"], 8)

    budget_pass = validation.validate_mesh(cube, max_triangles=12)
    budget_fail = validation.validate_mesh(cube, max_triangles=6)
    checker.equal("triangle_budget_pass", check_by_name(budget_pass, "triangle_budget")["status"], "PASS")
    checker.equal("triangle_budget_fail", check_by_name(budget_fail, "triangle_budget")["status"], "FAIL")
    checker.equal("triangle_budget_measured", check_by_name(budget_fail, "triangle_budget")["measured"], 12)

    subdivided = primitives.create_cube("SubdividedCube", size=2.0)
    modifier = subdivided.modifiers.new("Subdivision", "SUBSURF")
    modifier.levels = 1
    subdivided_report = validation.validate_mesh(subdivided, max_triangles=12)
    subdivided_counts = subdivided_report["statistics"]["counts"]
    checker.equal("subdivision_base_triangles", subdivided_counts["triangles"], 12)
    checker.equal("subdivision_evaluated_triangles", subdivided_counts["evaluated_triangles"], 48)
    checker.equal("subdivision_budget_fail", check_by_name(subdivided_report, "triangle_budget")["status"], "FAIL")

    max_pass = validation.validate_mesh(cube, max_dimensions=2.0)
    max_fail = validation.validate_mesh(cube, max_dimensions=1.5)
    checker.equal("max_dimensions_pass", check_by_name(max_pass, "max_dimensions")["status"], "PASS")
    checker.equal("max_dimensions_fail", check_by_name(max_fail, "max_dimensions")["status"], "FAIL")
    checker.equal("max_dimensions_measured", tuple(round(v, 5) for v in check_by_name(max_fail, "max_dimensions")["measured"]), (2.0, 2.0, 2.0))
    min_fail = validation.validate_mesh(cube, min_dimensions=3.0)
    checker.equal("min_dimensions_fail", check_by_name(min_fail, "min_dimensions")["status"], "FAIL")

    # Materials ------------------------------------------------------------
    no_material = validation.validate_mesh(cube, require_materials=True)
    checker.equal("no_material_status", no_material["status"], "FAIL")
    checker.equal("no_material_slots_check", check_by_name(no_material, "material_slots")["status"], "FAIL")
    checker.equal("no_material_unassigned", no_material["statistics"]["materials"]["unassigned_faces"], 6)
    checker.check("no_material_all_false", not no_material["statistics"]["materials"]["all_faces_assigned"], measured=no_material["statistics"]["materials"]["all_faces_assigned"], expected=False)

    material = materials.create_principled_material("ValidationMaterial", base_color=(0.6, 0.2, 0.1, 1.0), roughness=0.4)
    materials.assign_material(cube, material)
    material_report = validation.validate_mesh(cube, closed_solid=True, require_materials=True, require_uv=True)
    checker.equal("material_status", material_report["status"], "PASS")
    checker.equal("material_slot_count", material_report["statistics"]["materials"]["slot_count"], 1)
    checker.equal("material_assigned_faces", material_report["statistics"]["materials"]["assigned_faces"], 6)
    checker.equal("material_unassigned_faces", material_report["statistics"]["materials"]["unassigned_faces"], 0)
    checker.check("material_all_assigned", material_report["statistics"]["materials"]["all_faces_assigned"], measured=material_report["statistics"]["materials"]["all_faces_assigned"], expected=True)
    checker.check("material_slot_name", material_report["statistics"]["materials"]["slots"][0] == material.name, measured=material_report["statistics"]["materials"]["slots"], expected=[material.name])

    invalid_index = link_mesh(
        "InvalidMaterialIndex",
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)],
        [(0, 1, 2)],
    )
    invalid_index.data.polygons[0].material_index = 5
    invalid_report = validation.validate_mesh(invalid_index, require_materials=True)
    checker.equal("invalid_material_status", invalid_report["status"], "FAIL")
    checker.equal("invalid_material_unassigned", invalid_report["statistics"]["materials"]["unassigned_faces"], 1)
    checker.equal("invalid_material_check", check_by_name(invalid_report, "all_faces_assigned")["status"], "FAIL")

    # UVs ------------------------------------------------------------------
    no_uv = link_mesh(
        "NoUV",
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)],
        [(0, 1, 2)],
    )
    no_uv_report = validation.validate_mesh(no_uv, require_uv=True)
    checker.equal("no_uv_status", no_uv_report["status"], "FAIL")
    checker.equal("no_uv_check", check_by_name(no_uv_report, "uv_layer_available")["status"], "FAIL")
    checker.equal("no_uv_count", no_uv_report["statistics"]["uv"]["count"], 0)

    uv_cube = primitives.create_cube("UVCube", size=2.0)
    uv_report = validation.validate_mesh(uv_cube, require_uv=True)
    checker.equal("uv_status", uv_report["status"], "PASS")
    checker.check("uv_has_layer", uv_report["statistics"]["uv"]["has_uv"], measured=uv_report["statistics"]["uv"]["count"], expected=">= 1")
    checker.check("uv_loop_match", uv_report["statistics"]["uv"]["all_loop_counts_match"], measured=[layer["loops"] for layer in uv_report["statistics"]["uv"]["layers"]], expected="all match")
    uv_layer = uv_cube.data.uv_layers.active
    uv_layer.data[0].uv = (float("nan"), 0.5)
    nan_uv_report = validation.validate_mesh(uv_cube, require_uv=True)
    checker.equal("nan_uv_status", nan_uv_report["status"], "FAIL")
    checker.equal("nan_uv_check", check_by_name(nan_uv_report, "uv_finite")["status"], "FAIL")
    checker.equal("nan_uv_count", nan_uv_report["statistics"]["uv"]["layers"][0]["non_finite"], 1)

    # Scaling and signed volume --------------------------------------------
    scaled = primitives.create_cube("ScaledCube", size=2.0)
    scaled.scale = (2.0, 2.0, 2.0)
    bpy.context.view_layer.update()
    scaled_volume = validation.signed_volume(scaled)
    checker.close("scaled_local_volume", scaled_volume["local_signed_volume"], 8.0)
    checker.close("scaled_determinant", scaled_volume["world_determinant"], 8.0)
    checker.close("scaled_world_volume", scaled_volume["world_signed_volume"], 64.0)
    checker.close("scaled_world_diagonal", validation.mesh_bounds(scaled, "WORLD")["diagonal"], math.sqrt(48.0))
    # A mirrored transform flips world volume but not the local mesh winding.
    mirrored = primitives.create_cube("MirroredCube", size=2.0)
    mirrored.scale = (-1.0, 1.0, 1.0)
    bpy.context.view_layer.update()
    mirrored_volume = validation.signed_volume(mirrored)
    checker.close("mirrored_local_volume", mirrored_volume["local_signed_volume"], 8.0)
    checker.close("mirrored_world_volume", mirrored_volume["world_signed_volume"], -8.0)
    checker.close("mirrored_determinant", mirrored_volume["world_determinant"], -1.0)

    # Report writing -------------------------------------------------------
    combined = validation.validate_objects(
        [cube, plane],
        report_path=REPORT_DIR / "test_validation_combined.json",
        closed_solid=False,
    )
    report_path = REPORT_DIR / "test_validation_combined.json"
    checker.check("combined_report_exists", report_path.is_file(), measured=report_path.is_file(), expected=True)
    data = json.loads(report_path.read_text())
    checker.equal("combined_object_count", data["object_count"], 2)
    checker.equal("combined_object_names", [item["object"] for item in data["objects"]], ["ValidCube", "OpenPlane"])
    checker.equal("combined_cube_vertices", data["objects"][0]["statistics"]["counts"]["vertices"], 8)
    checker.equal("combined_plane_boundary", data["objects"][1]["statistics"]["topology"]["boundary_edges"], 4)
    checker.check("combined_has_checks", len(data["objects"][0]["checks"]) > 0, measured=len(data["objects"][0]["checks"]), expected="> 0")
    checker.check("combined_actual_volume", abs(data["objects"][0]["statistics"]["volume"]["local_signed_volume"] - 8.0) < 1e-6, measured=data["objects"][0]["statistics"]["volume"]["local_signed_volume"], expected=8.0)
    checker.equal("combined_reported_passed", combined["passed"], sum(item["passed"] for item in combined["objects"]))

    # Invalid input --------------------------------------------------------
    camera_data = bpy.data.cameras.new("ValidationCameraData")
    camera = bpy.data.objects.new("ValidationCamera", camera_data)
    checker.raises("reject_non_mesh", TypeError, lambda: validation.validate_mesh(camera))
    checker.raises("reject_non_mesh_statistics", TypeError, lambda: validation.mesh_statistics(camera))
    checker.raises("reject_non_mesh_counts", TypeError, lambda: validation.mesh_counts(camera))
    checker.raises("reject_non_mesh_volume", TypeError, lambda: validation.signed_volume(camera))
    checker.raises("reject_non_object", TypeError, lambda: validation.transform_report(object()))
    checker.raises("reject_empty_objects", ValueError, lambda: validation.validate_objects([]))
    checker.raises("reject_expected_counts_type", TypeError, lambda: validation.validate_mesh(cube, expected_counts=[("faces", 6)]))
    checker.raises("reject_expected_counts_key", ValueError, lambda: validation.validate_mesh(cube, expected_counts={"polygons": 6}))
    checker.raises("reject_negative_budget", ValueError, lambda: validation.validate_mesh(cube, max_triangles=-1))
    checker.raises("reject_dimension_count", ValueError, lambda: validation.validate_mesh(cube, max_dimensions=(1.0, 2.0)))
    checker.raises("reject_negative_dimension", ValueError, lambda: validation.validate_mesh(cube, max_dimensions=-1.0))
    checker.raises("reject_nonfinite_dimension", ValueError, lambda: validation.validate_mesh(cube, min_dimensions=(1.0, float("nan"), 1.0)))
    checker.raises("reject_edge_tolerance", ValueError, lambda: validation.validate_mesh(cube, edge_tolerance=-1.0))
    checker.raises("reject_area_tolerance", ValueError, lambda: validation.validate_mesh(cube, area_tolerance=-1.0))
    checker.raises("reject_volume_tolerance", ValueError, lambda: validation.validate_mesh(cube, volume_tolerance=-1.0))
    checker.raises("reject_bad_space", ValueError, lambda: validation.mesh_bounds(cube, "SCREEN"))
    checker.raises("reject_report_type", TypeError, lambda: validation.write_report([], REPORT_DIR / "bad.json"))
    checker.raises("reject_report_suffix", ValueError, lambda: validation.write_report({"a": 1}, REPORT_DIR / "bad.txt"))
    checker.raises("reject_unlinked_triangles", ValueError, lambda: validation.evaluated_triangle_count(bpy.data.objects.new("Unlinked", bpy.data.meshes.new("UnlinkedMesh"))))

    # Demo -----------------------------------------------------------------
    demo = validation.create_validation_demo(report_path=REPORT_DIR / "test_validation_demo.json")
    checker.equal("demo_solid_status", demo["reports"]["solid"]["status"], "PASS")
    checker.equal("demo_hollow_status", demo["reports"]["hollow_closed"]["status"], "PASS")
    checker.check("demo_hollow_positive", demo["reports"]["hollow_closed"]["statistics"]["volume"]["local_signed_volume"] > 0.0, measured=demo["reports"]["hollow_closed"]["statistics"]["volume"]["local_signed_volume"], expected="> 0")
    checker.equal("demo_open_status", demo["reports"]["open_surface"]["status"], "PASS")
    checker.equal("demo_inverted_status", demo["reports"]["inverted_solid"]["status"], "FAIL")
    checker.check("demo_report_exists", Path(demo["report_path"]).is_file(), measured=demo["report_path"], expected="existing file")
    demo_data = json.loads(Path(demo["report_path"]).read_text())
    checker.equal("demo_report_objects", demo_data["object_count"], 4)
    checker.check("demo_report_has_status", "status" in demo_data and "checks" in demo_data["objects"][0], measured=sorted(demo_data["objects"][0].keys())[:5], expected="status and checks present")


run("validation", test)
