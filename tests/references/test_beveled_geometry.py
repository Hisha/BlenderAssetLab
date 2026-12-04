"""Independent Blender tests for references/beveled_geometry.py."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import run

import bmesh
import bpy
import beveled_geometry
import primitives


def mesh_info(obj):
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        return {
            "volume": bm.calc_volume(signed=True),
            "non_manifold": sum(len(edge.link_faces) != 2 for edge in bm.edges),
            "verts": len(bm.verts),
            "faces": len(bm.faces),
        }
    finally:
        bm.free()


def test(checker):
    # Modifier configuration ----------------------------------------------
    cube = primitives.create_cube("ModifierCube", size=2.0)
    modifier = beveled_geometry.add_bevel_modifier(
        cube, width=0.1, segments=3, angle_limit=math.radians(20.0)
    )
    checker.equal("modifier_type", modifier.type, "BEVEL")
    checker.close("modifier_width", modifier.width, 0.1)
    checker.equal("modifier_segments", modifier.segments, 3)
    checker.equal("modifier_limit_method", modifier.limit_method, "ANGLE")
    checker.check("modifier_clamp_overlap", modifier.use_clamp_overlap, measured=modifier.use_clamp_overlap, expected=True)

    # Applied bevel on a box ----------------------------------------------
    beveled = beveled_geometry.create_beveled_box(
        "BeveledBox", dimensions=(2.0, 1.0, 1.0), bevel_width=0.08, segments=3
    )
    info = mesh_info(beveled)
    checker.check("bevel_increases_vertices", info["verts"] > 8, measured=info["verts"], expected="> 8")
    checker.check("bevel_increases_faces", info["faces"] > 6, measured=info["faces"], expected="> 6")
    checker.equal("bevel_non_manifold", info["non_manifold"], 0)
    checker.close("bevel_dimension_x", beveled.dimensions.x, 2.0, abs_tol=1e-4)
    checker.close("bevel_dimension_y", beveled.dimensions.y, 1.0, abs_tol=1e-4)
    checker.close("bevel_dimension_z", beveled.dimensions.z, 1.0, abs_tol=1e-4)
    checker.check("bevel_positive_volume", info["volume"] > 0.0, measured=info["volume"], expected="> 0")
    checker.check("bevel_reduces_volume", info["volume"] < 2.0, measured=info["volume"], expected="< 2.0")
    checker.check("bevel_retains_most_volume", info["volume"] > 1.8, measured=info["volume"], expected="> 1.8")
    checker.equal("bevel_modifier_consumed", len(beveled.modifiers), 0)

    # Segment count changes roundness -------------------------------------
    chamfer = beveled_geometry.create_beveled_box(
        "ChamferBox", dimensions=(1.0, 1.0, 1.0), bevel_width=0.1, segments=1
    )
    rounded = beveled_geometry.create_beveled_box(
        "RoundedBox", dimensions=(1.0, 1.0, 1.0), bevel_width=0.1, segments=4
    )
    checker.check(
        "more_segments_add_geometry",
        len(rounded.data.vertices) > len(chamfer.data.vertices),
        measured={"chamfer": len(chamfer.data.vertices), "rounded": len(rounded.data.vertices)},
        expected="rounded > chamfer",
    )
    checker.equal("chamfer_non_manifold", mesh_info(chamfer)["non_manifold"], 0)
    checker.equal("rounded_non_manifold", mesh_info(rounded)["non_manifold"], 0)

    # Custom mesh bevel ----------------------------------------------------
    cylinder = primitives.create_cylinder("CustomCylinder", radius=0.5, depth=1.0, vertices=24)
    faces_before = len(cylinder.data.polygons)
    beveled_geometry.bevel_custom_mesh(cylinder, width=0.02, segments=2)
    info = mesh_info(cylinder)
    checker.check("custom_bevel_faces_increase", len(cylinder.data.polygons) > faces_before, measured={"before": faces_before, "after": len(cylinder.data.polygons)}, expected="after > before")
    checker.equal("custom_bevel_non_manifold", info["non_manifold"], 0)
    checker.close("custom_bevel_volume", info["volume"], math.pi * 0.25 * 1.0, rel_tol=0.02)
    checker.check("custom_bevel_positive_volume", info["volume"] > 0.0, measured=info["volume"], expected="> 0")

    # Smooth / sharp normals ----------------------------------------------
    smooth_box = beveled_geometry.create_beveled_box(
        "SmoothBox", dimensions=(1.0, 1.0, 1.0), bevel_width=0.1, segments=3
    )
    beveled_geometry.shade_smooth_by_angle(smooth_box, angle=math.radians(10.0))
    checker.check(
        "all_faces_smooth",
        all(polygon.use_smooth for polygon in smooth_box.data.polygons),
        measured=sum(p.use_smooth for p in smooth_box.data.polygons),
        expected=len(smooth_box.data.polygons),
    )
    sharp = beveled_geometry.count_sharp_edges(smooth_box)
    checker.check("sharp_edges_preserved", sharp > 0, measured=sharp, expected="> 0")
    beveled_geometry.set_flat_shading(smooth_box)
    checker.equal("flat_shading", sum(p.use_smooth for p in smooth_box.data.polygons), 0)

    # Invalid input --------------------------------------------------------
    checker.raises("reject_zero_width", ValueError, lambda: beveled_geometry.add_bevel_modifier(cube, width=0.0))
    checker.raises("reject_zero_segments", ValueError, lambda: beveled_geometry.add_bevel_modifier(cube, segments=0))
    checker.raises("reject_bad_limit_method", ValueError, lambda: beveled_geometry.add_bevel_modifier(cube, limit_method="BOGUS"))
    checker.raises("reject_negative_angle", ValueError, lambda: beveled_geometry.add_bevel_modifier(cube, angle_limit=-1.0))
    checker.raises("reject_non_mesh_bevel", TypeError, lambda: beveled_geometry.add_bevel_modifier(bpy.data.objects.new("CameraProbe", bpy.data.cameras.new("CameraProbeData"))))
    checker.raises("reject_missing_modifier", ValueError, lambda: beveled_geometry.apply_modifier(cube, "DoesNotExist"))

    # Demo -----------------------------------------------------------------
    demo = beveled_geometry.create_beveled_geometry_demo()
    checker.equal("demo_object_count", len(demo), 2)
    checker.check("demo_box_beveled", len(demo["box"].data.vertices) > 8, measured=len(demo["box"].data.vertices), expected="> 8")
    checker.equal("demo_cylinder_non_manifold", mesh_info(demo["cylinder"])["non_manifold"], 0)


run("beveled_geometry", test)
