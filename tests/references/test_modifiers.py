"""Independent Blender tests for references/modifiers.py."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import run

import bmesh
from mathutils import Matrix

import modifiers
import primitives


def mesh_info(obj):
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        return {
            "volume": bm.calc_volume(signed=True),
            "non_manifold": sum(len(edge.link_faces) > 2 or len(edge.link_faces) == 0 for edge in bm.edges),
            "boundary": sum(len(edge.link_faces) == 1 for edge in bm.edges),
            "verts": len(bm.verts),
            "faces": len(bm.faces),
        }
    finally:
        bm.free()


def test(checker):
    # Array ----------------------------------------------------------------
    array_obj = primitives.create_cube("ArrayCube", size=1.0)
    array_modifier = modifiers.add_array_modifier(array_obj, count=4, relative_offset=(1.0, 0.0, 0.0))
    checker.equal("array_type", array_modifier.type, "ARRAY")
    checker.equal("array_count", array_modifier.count, 4)
    evaluated = modifiers.evaluated_mesh_info(array_obj)
    checker.equal("array_evaluated_vertices", evaluated["vertices"], 32)
    modifiers.apply_modifier(array_obj, "Array")
    info = mesh_info(array_obj)
    checker.equal("array_vertex_count", info["verts"], 32)
    checker.close("array_dimension_x", array_obj.dimensions.x, 4.0, abs_tol=1e-5)
    checker.equal("array_non_manifold", info["non_manifold"], 0)
    checker.close("array_volume", info["volume"], 4.0, abs_tol=1e-5)
    checker.equal("array_modifier_consumed", len(array_obj.modifiers), 0)

    # Mirror ---------------------------------------------------------------
    mirror_obj = primitives.create_cube("MirrorCube", size=1.0)
    mirror_obj.data.transform(Matrix.Translation((1.0, 0.0, 0.0)))
    mirror_obj.data.update()
    mirror = modifiers.add_mirror_modifier(mirror_obj, axis="X")
    checker.equal("mirror_type", mirror.type, "MIRROR")
    checker.check("mirror_axis_x", tuple(mirror.use_axis) == (True, False, False), measured=tuple(mirror.use_axis), expected=(True, False, False))
    modifiers.apply_all_modifiers(mirror_obj)
    info = mesh_info(mirror_obj)
    checker.equal("mirror_vertex_count", info["verts"], 16)
    checker.close("mirror_dimension_x", mirror_obj.dimensions.x, 3.0, abs_tol=1e-5)
    checker.close("mirror_volume", info["volume"], 2.0, abs_tol=1e-5)
    checker.equal("mirror_non_manifold", info["non_manifold"], 0)

    # Solidify -------------------------------------------------------------
    plane = primitives.create_plane("SolidifyPlane", size=2.0)
    checker.equal("plane_initial_boundary", mesh_info(plane)["boundary"], 4)
    solidify = modifiers.add_solidify_modifier(plane, thickness=0.1, offset=-1.0)
    checker.equal("solidify_type", solidify.type, "SOLIDIFY")
    checker.close("solidify_thickness", solidify.thickness, 0.1)
    modifiers.apply_all_modifiers(plane)
    info = mesh_info(plane)
    checker.equal("solidify_vertex_count", info["verts"], 8)
    checker.equal("solidify_face_count", info["faces"], 6)
    checker.equal("solidify_boundary", info["boundary"], 0)
    checker.equal("solidify_non_manifold", info["non_manifold"], 0)
    checker.close("solidify_volume", info["volume"], 0.4, abs_tol=1e-5)
    checker.close("solidify_thickness_dimension", plane.dimensions.z, 0.1, abs_tol=1e-5)

    # Bevel (delegated) ----------------------------------------------------
    bevel_obj = primitives.create_cube("BevelCube", size=2.0)
    bevel = modifiers.add_bevel_modifier(bevel_obj, width=0.1, segments=2)
    checker.equal("bevel_type", bevel.type, "BEVEL")
    modifiers.apply_all_modifiers(bevel_obj)
    info = mesh_info(bevel_obj)
    checker.check("bevel_adds_geometry", info["verts"] > 8, measured=info["verts"], expected="> 8")
    checker.equal("bevel_non_manifold", info["non_manifold"], 0)
    checker.check("bevel_volume_reduced", 0.0 < info["volume"] < 8.0, measured=info["volume"], expected="0 < v < 8")

    # Subdivision Surface --------------------------------------------------
    subsurf_obj = primitives.create_cube("SubdivCube", size=2.0)
    evaluated = modifiers.evaluated_mesh_info(subsurf_obj)
    checker.equal("subsurf_base_vertices", evaluated["vertices"], 8)
    subsurf = modifiers.add_subsurf_modifier(subsurf_obj, levels=1, render_levels=2)
    checker.equal("subsurf_type", subsurf.type, "SUBSURF")
    checker.equal("subsurf_levels", subsurf.levels, 1)
    evaluated = modifiers.evaluated_mesh_info(subsurf_obj)
    checker.equal("subsurf_evaluated_vertices", evaluated["vertices"], 26)
    checker.equal("subsurf_evaluated_faces", evaluated["faces"], 24)
    checker.check("subsurf_evaluated_volume", 0.0 < evaluated["signed_volume"] < 8.0, measured=evaluated["signed_volume"], expected="0 < v < 8")
    modifiers.apply_all_modifiers(subsurf_obj)
    info = mesh_info(subsurf_obj)
    checker.equal("subsurf_applied_vertices", info["verts"], 26)
    checker.equal("subsurf_applied_faces", info["faces"], 24)
    checker.equal("subsurf_non_manifold", info["non_manifold"], 0)

    # Decimate -------------------------------------------------------------
    sphere = primitives.create_uv_sphere("DecimateSphere", radius=1.0, segments=16, ring_count=8)
    faces_before = len(sphere.data.polygons)
    volume_before = mesh_info(sphere)["volume"]
    decimate = modifiers.add_decimate_modifier(sphere, ratio=0.5)
    checker.equal("decimate_type", decimate.type, "DECIMATE")
    checker.close("decimate_ratio", decimate.ratio, 0.5)
    modifiers.apply_all_modifiers(sphere)
    info = mesh_info(sphere)
    checker.check("decimate_reduces_faces", info["faces"] < faces_before, measured={"before": faces_before, "after": info["faces"]}, expected="after < before")
    checker.check("decimate_keeps_faces", info["faces"] > 0, measured=info["faces"], expected="> 0")
    checker.equal("decimate_non_manifold", info["non_manifold"], 0)
    checker.equal("decimate_boundary", info["boundary"], 0)
    checker.check("decimate_positive_volume", info["volume"] > 0.0, measured=info["volume"], expected="> 0")
    checker.check("decimate_preserves_most_volume", info["volume"] > volume_before * 0.8, measured={"before": volume_before, "after": info["volume"]}, expected="> 80%")

    # Modifier ordering ----------------------------------------------------
    ordered = primitives.create_cube("OrderedCube", size=1.0)
    modifiers.add_array_modifier(ordered, count=2, relative_offset=(1.5, 0.0, 0.0))
    modifiers.add_bevel_modifier(ordered, width=0.05, segments=1)
    checker.equal("stack_initial_order", [item["type"] for item in modifiers.modifier_stack(ordered)], ["ARRAY", "BEVEL"])
    modifiers.move_modifier(ordered, "Bevel", 0)
    checker.equal("stack_moved_order", [item["type"] for item in modifiers.modifier_stack(ordered)], ["BEVEL", "ARRAY"])
    checker.equal("stack_moved_name", modifiers.modifier_stack(ordered)[0]["name"], "Bevel")
    modifiers.apply_all_modifiers(ordered)
    info = mesh_info(ordered)
    checker.equal("ordered_modifiers_consumed", len(ordered.modifiers), 0)
    checker.check("ordered_result_geometry", info["verts"] > 16, measured=info["verts"], expected="> 16")
    checker.equal("ordered_result_non_manifold", info["non_manifold"], 0)

    # Safe application -----------------------------------------------------
    empty = primitives.create_cube("EmptyStack", size=1.0)
    checker.check("apply_all_empty", modifiers.apply_all_modifiers(empty) == empty, measured=True, expected=True)
    checker.equal("apply_all_empty_modifiers", len(empty.modifiers), 0)
    checker.raises("reject_missing_modifier", ValueError, lambda: modifiers.apply_modifier(empty, "Missing"))
    checker.raises("reject_missing_move", ValueError, lambda: modifiers.move_modifier(empty, "Missing", 0))
    ordered_mod = primitives.create_cube("MoveRange", size=1.0)
    modifiers.add_array_modifier(ordered_mod)
    checker.raises("reject_move_index", ValueError, lambda: modifiers.move_modifier(ordered_mod, "Array", 5))

    # Invalid input --------------------------------------------------------
    probe = primitives.create_cube("ProbeCube", size=1.0)
    checker.raises("reject_array_count", ValueError, lambda: modifiers.add_array_modifier(probe, count=0))
    checker.raises("reject_mirror_axis", ValueError, lambda: modifiers.add_mirror_modifier(probe, axis="W"))
    checker.raises("reject_solidify_thickness", ValueError, lambda: modifiers.add_solidify_modifier(probe, thickness=0.0))
    checker.raises("reject_solidify_offset", ValueError, lambda: modifiers.add_solidify_modifier(probe, offset=2.0))
    checker.raises("reject_subsurf_levels", ValueError, lambda: modifiers.add_subsurf_modifier(probe, levels=-1))
    checker.raises("reject_subsurf_type", ValueError, lambda: modifiers.add_subsurf_modifier(probe, subdivision_type="BOGUS"))
    checker.raises("reject_decimate_ratio_zero", ValueError, lambda: modifiers.add_decimate_modifier(probe, ratio=0.0))
    checker.raises("reject_decimate_ratio_high", ValueError, lambda: modifiers.add_decimate_modifier(probe, ratio=1.5))
    checker.raises("reject_decimate_type", ValueError, lambda: modifiers.add_decimate_modifier(probe, decimate_type="BOGUS"))

    # Demo -----------------------------------------------------------------
    demo = modifiers.create_modifiers_demo()
    checker.equal("demo_object_count", len(demo), 4)
    for label, obj in demo.items():
        checker.equal("demo_{}_modifiers_applied".format(label), len(obj.modifiers), 0)
        checker.equal("demo_{}_non_manifold".format(label), mesh_info(obj)["non_manifold"], 0)
        checker.check("demo_{}_geometry".format(label), len(obj.data.polygons) > 0, measured=len(obj.data.polygons), expected="> 0")


run("modifiers", test)
