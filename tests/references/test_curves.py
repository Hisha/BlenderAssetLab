"""Independent Blender tests for references/curves.py."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import run

import bmesh
import bpy
import curves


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
    # Polyline -------------------------------------------------------------
    square = [(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2.0, 2.0, 0.0), (0.0, 2.0, 0.0)]
    polyline = curves.create_poly_curve("Polyline", points=square)
    checker.equal("polyline_type", polyline.type, "CURVE")
    checker.equal("polyline_spline_type", polyline.data.splines[0].type, "POLY")
    checker.equal("polyline_point_count", len(polyline.data.splines[0].points), 4)
    checker.check("polyline_open", not polyline.data.splines[0].use_cyclic_u, measured=polyline.data.splines[0].use_cyclic_u, expected=False)
    checker.close("polyline_bevel_depth", polyline.data.bevel_depth, 0.0)
    checker.check(
        "polyline_point_w",
        all(math.isclose(point.co.w, 1.0) for point in polyline.data.splines[0].points),
        measured=[point.co.w for point in polyline.data.splines[0].points],
        expected=1.0,
    )

    # Pipe conversion with caps -------------------------------------------
    pipe = curves.create_pipe(
        "Pipe", points=[(0.0, 0.0, 0.0), (0.0, 0.0, 2.0)], radius=0.1, resolution=4
    )
    checker.equal("pipe_bevel_mode", pipe.data.bevel_mode, "ROUND")
    checker.close("pipe_bevel_depth", pipe.data.bevel_depth, 0.1)
    checker.check("pipe_fill_caps", pipe.data.use_fill_caps, measured=pipe.data.use_fill_caps, expected=True)
    mesh_pipe = curves.curve_to_mesh(pipe, keep_original=True)
    info = mesh_info(mesh_pipe)
    checker.equal("converted_pipe_type", mesh_pipe.type, "MESH")
    checker.check("original_curve_retained", pipe.type == "CURVE", measured=pipe.type, expected="CURVE")
    checker.check("pipe_has_faces", info["faces"] > 0, measured=info["faces"], expected="> 0")
    checker.equal("pipe_boundary_edges", info["boundary"], 0)
    checker.equal("pipe_non_manifold", info["non_manifold"], 0)
    checker.check("pipe_positive_volume", info["volume"] > 0.0, measured=info["volume"], expected="> 0")
    checker.close("pipe_volume", info["volume"], math.pi * 0.1 ** 2 * 2.0, rel_tol=0.05)
    checker.close("pipe_height", mesh_pipe.dimensions.z, 2.0, abs_tol=1e-3)

    # In-place conversion --------------------------------------------------
    in_place = curves.create_pipe("InPlace", points=[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)], radius=0.05)
    converted = curves.curve_to_mesh(in_place, keep_original=False)
    checker.equal("in_place_type", converted.type, "MESH")
    checker.check("in_place_name_suffix", converted.name.endswith("Mesh"), measured=converted.name, expected="*Mesh")
    checker.check("in_place_has_geometry", len(converted.data.polygons) > 0, measured=len(converted.data.polygons), expected="> 0")

    # Open pipe without caps ----------------------------------------------
    open_pipe = curves.create_pipe(
        "OpenPipe", points=[(0.0, 0.0, 0.0), (0.0, 0.0, 2.0)], radius=0.1, fill_caps=False
    )
    open_mesh = curves.curve_to_mesh(open_pipe, keep_original=True)
    checker.check("open_pipe_boundary", mesh_info(open_mesh)["boundary"] > 0, measured=mesh_info(open_mesh)["boundary"], expected="> 0")

    # Closed cyclic pipe ---------------------------------------------------
    cyclic = curves.create_pipe("CyclicPipe", points=square, radius=0.08, cyclic=True)
    checker.check("cyclic_flag", cyclic.data.splines[0].use_cyclic_u, measured=cyclic.data.splines[0].use_cyclic_u, expected=True)
    cyclic_mesh = curves.curve_to_mesh(cyclic, keep_original=True)
    info = mesh_info(cyclic_mesh)
    checker.equal("cyclic_boundary", info["boundary"], 0)
    checker.equal("cyclic_non_manifold", info["non_manifold"], 0)
    checker.check("cyclic_positive_volume", info["volume"] > 0.0, measured=info["volume"], expected="> 0")
    checker.check(
        "cyclic_footprint_x",
        2.0 < cyclic_mesh.dimensions.x < 2.2,
        measured=cyclic_mesh.dimensions.x,
        expected="2.0 < x < 2.2",
    )

    # Bezier and cable -----------------------------------------------------
    cable_points = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.8), (2.0, 0.5, 0.2), (3.0, 1.0, 1.0)]
    bezier = curves.create_bezier_curve("Bezier", points=cable_points, bevel_depth=0.04)
    checker.equal("bezier_spline_type", bezier.data.splines[0].type, "BEZIER")
    checker.equal("bezier_point_count", len(bezier.data.splines[0].bezier_points), 4)
    checker.equal("bezier_handle_type", bezier.data.splines[0].bezier_points[0].handle_left_type, "AUTO")
    bezier_mesh = curves.curve_to_mesh(bezier, keep_original=True)
    checker.check("bezier_converted_volume", mesh_info(bezier_mesh)["volume"] > 0.0, measured=mesh_info(bezier_mesh)["volume"], expected="> 0")
    checker.equal("bezier_boundary", mesh_info(bezier_mesh)["boundary"], 0)

    cable = curves.create_cable("Cable", points=cable_points, radius=0.03)
    checker.equal("cable_spline_type", cable.data.splines[0].type, "BEZIER")
    checker.close("cable_bevel_depth", cable.data.bevel_depth, 0.03)

    handles = [((-0.2, 0.0, 0.0), (0.2, 0.0, 0.0)), ((-0.2, 0.0, 0.0), (0.2, 0.0, 0.0))]
    explicit = curves.create_bezier_curve(
        "Explicit", points=[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)], handles=handles
    )
    checker.equal("explicit_handle_type", explicit.data.splines[0].bezier_points[0].handle_left_type, "FREE")
    checker.check(
        "explicit_handle_value",
        tuple(round(v, 5) for v in explicit.data.splines[0].bezier_points[0].handle_right) == (0.2, 0.0, 0.0),
        measured=tuple(explicit.data.splines[0].bezier_points[0].handle_right),
        expected=(0.2, 0.0, 0.0),
    )

    # Custom bevel profile -------------------------------------------------
    profile = curves.create_profile_curve(
        "Profile", [(-0.05, -0.05), (0.05, -0.05), (0.05, 0.05), (-0.05, 0.05)]
    )
    checker.equal("profile_spline_type", profile.data.splines[0].type, "POLY")
    checker.check("profile_cyclic", profile.data.splines[0].use_cyclic_u, measured=profile.data.splines[0].use_cyclic_u, expected=True)
    custom_pipe = curves.create_pipe(
        "CustomPipe", points=[(0.0, 0.0, 0.0), (0.0, 0.0, 1.0)], radius=0.1
    )
    curves.set_bevel_object(custom_pipe, profile)
    checker.equal("custom_bevel_mode", custom_pipe.data.bevel_mode, "OBJECT")
    checker.check("custom_bevel_object_assigned", custom_pipe.data.bevel_object == profile, measured=custom_pipe.data.bevel_object.name if custom_pipe.data.bevel_object else None, expected="Profile")
    custom_mesh = curves.curve_to_mesh(custom_pipe, keep_original=True)
    info = mesh_info(custom_mesh)
    checker.check("custom_pipe_faces", info["faces"] > 0, measured=info["faces"], expected="> 0")
    checker.equal("custom_pipe_boundary", info["boundary"], 0)
    checker.equal("custom_pipe_non_manifold", info["non_manifold"], 0)
    checker.check("custom_pipe_positive_volume", info["volume"] > 0.0, measured=info["volume"], expected="> 0")

    # Bevel configuration --------------------------------------------------
    configured = curves.create_poly_curve("Configured", points=[(0, 0, 0), (1, 0, 0)])
    curves.configure_curve_bevel(configured, depth=0.2, resolution=3, fill_caps=False, bevel_mode="PROFILE", profile=0.25)
    checker.equal("configured_bevel_mode", configured.data.bevel_mode, "PROFILE")
    checker.close("configured_depth", configured.data.bevel_depth, 0.2)
    checker.equal("configured_resolution", configured.data.bevel_resolution, 3)
    checker.check("configured_fill_caps", not configured.data.use_fill_caps, measured=configured.data.use_fill_caps, expected=False)

    # Invalid input --------------------------------------------------------
    checker.raises("reject_single_point", ValueError, lambda: curves.create_poly_curve("Bad", points=[(0, 0, 0)]))
    checker.raises("reject_nonfinite_point", ValueError, lambda: curves.create_poly_curve("Bad", points=[(0, 0, 0), (float("inf"), 0, 0)]))
    checker.raises("reject_zero_pipe_radius", ValueError, lambda: curves.create_pipe("Bad", points=[(0, 0, 0), (1, 0, 0)], radius=0.0))
    checker.raises("reject_short_profile", ValueError, lambda: curves.create_profile_curve("Bad", [(-1, -1), (1, -1)]))
    checker.raises("reject_handle_count", ValueError, lambda: curves.create_bezier_curve("Bad", points=[(0, 0, 0), (1, 0, 0)], handles=[((0, 0, 0), (0, 0, 0))]))
    checker.raises("reject_object_bevel_without_profile", ValueError, lambda: curves.configure_curve_bevel(configured, bevel_mode="OBJECT"))
    checker.raises("reject_non_curve_profile", TypeError, lambda: curves.set_bevel_object(configured, bpy.data.meshes.new("MeshData")))
    checker.raises("reject_non_curve_conversion", TypeError, lambda: curves.curve_to_mesh(bpy.data.meshes.new("MeshData2")))

    # Demo -----------------------------------------------------------------
    demo = curves.create_curves_demo()
    checker.equal("demo_object_count", len(demo), 6)
    checker.check("demo_all_curves", all(obj.type == "CURVE" for obj in demo.values()), measured={obj.name: obj.type for obj in demo.values()}, expected="all CURVE")


run("curves", test)
