"""Independent Blender tests for references/extrusion.py."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import run

import bmesh
import extrusion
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


def top_face_index(obj):
    return max(range(len(obj.data.polygons)), key=lambda index: obj.data.polygons[index].center.z)


def test(checker):
    # Face extrusion -------------------------------------------------------
    cube = primitives.create_cube("ExtrudeCube", size=2.0)
    volume_before = mesh_info(cube)["volume"]
    extrusion.extrude_face(cube, face_index=top_face_index(cube), offset=(0.0, 0.0, 1.0))
    info = mesh_info(cube)
    checker.equal("extrude_vertex_count", info["verts"], 12)
    checker.equal("extrude_face_count", info["faces"], 10)
    checker.equal("extrude_non_manifold", info["non_manifold"], 0)
    checker.close("extrude_dimension_z", cube.dimensions.z, 3.0, abs_tol=1e-5)
    checker.close("extrude_volume_increase", info["volume"], volume_before + 4.0, abs_tol=1e-5)
    checker.check("extrude_positive_volume", info["volume"] > 0.0, measured=info["volume"], expected="> 0")

    # Inset ----------------------------------------------------------------
    inset_cube = primitives.create_cube("InsetCube", size=2.0)
    extrusion.inset_face(inset_cube, face_index=top_face_index(inset_cube), thickness=0.2, depth=0.0)
    info = mesh_info(inset_cube)
    checker.equal("inset_vertex_count", info["verts"], 12)
    checker.equal("inset_face_count", info["faces"], 10)
    checker.equal("inset_non_manifold", info["non_manifold"], 0)
    checker.close("inset_volume_unchanged", info["volume"], 8.0, abs_tol=1e-4)

    # Profile extrusion ----------------------------------------------------
    l_profile = [(0.0, 0.0), (2.0, 0.0), (2.0, 1.0), (1.0, 1.0), (1.0, 2.0), (0.0, 2.0)]
    checker.close("l_profile_area", extrusion.profile_area(l_profile), 3.0, abs_tol=1e-9)
    prism = extrusion.extrude_profile("LPrism", l_profile, depth=2.0)
    info = mesh_info(prism)
    checker.equal("prism_vertex_count", info["verts"], 12)
    checker.equal("prism_face_count", info["faces"], 8)
    checker.equal("prism_non_manifold", info["non_manifold"], 0)
    checker.equal("prism_boundary", info["boundary"], 0)
    checker.close("prism_volume", info["volume"], 6.0, abs_tol=1e-5)
    checker.close("prism_dimension_x", prism.dimensions.x, 2.0, abs_tol=1e-5)
    checker.close("prism_dimension_z", prism.dimensions.z, 2.0, abs_tol=1e-5)

    clockwise = extrusion.extrude_profile("CWPrism", list(reversed(l_profile)), depth=2.0)
    checker.close("clockwise_profile_volume", mesh_info(clockwise)["volume"], 6.0, abs_tol=1e-5)

    # Capping open extrusions ---------------------------------------------
    open_prism = extrusion.extrude_profile("OpenPrism", l_profile, depth=2.0, cap=False)
    open_info = mesh_info(open_prism)
    checker.check("open_prism_has_boundary", open_info["boundary"] > 0, measured=open_info["boundary"], expected="> 0")
    filled = extrusion.cap_boundary(open_prism)
    closed_info = mesh_info(open_prism)
    checker.equal("cap_boundary_edges_filled", filled, open_info["boundary"])
    checker.equal("capped_boundary", closed_info["boundary"], 0)
    checker.equal("capped_non_manifold", closed_info["non_manifold"], 0)
    checker.close("capped_volume", closed_info["volume"], 6.0, abs_tol=1e-5)

    # Tapered extrusion ----------------------------------------------------
    square = [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)]
    tapered = extrusion.tapered_extrusion("Taper", square, depth=2.0, top_scale=0.5)
    info = mesh_info(tapered)
    expected_volume = 2.0 / 3.0 * (4.0 + 1.0 + math.sqrt(4.0 * 1.0))
    checker.close("tapered_volume", info["volume"], expected_volume, abs_tol=1e-5)
    checker.equal("tapered_non_manifold", info["non_manifold"], 0)
    checker.close("tapered_bottom_dimension", tapered.dimensions.x, 2.0, abs_tol=1e-5)
    top_z = max(v.co.z for v in tapered.data.vertices)
    top_ring = [v for v in tapered.data.vertices if abs(v.co.z - top_z) < 1e-5]
    checker.close("tapered_top_extent", max(abs(v.co.x) for v in top_ring), 0.5, abs_tol=1e-5)

    # Lofting --------------------------------------------------------------
    ring_a = [(-1.0, -1.0, 0.0), (1.0, -1.0, 0.0), (1.0, 1.0, 0.0), (-1.0, 1.0, 0.0)]
    ring_b = [(-0.5, -0.5, 2.0), (0.5, -0.5, 2.0), (0.5, 0.5, 2.0), (-0.5, 0.5, 2.0)]
    loft = extrusion.loft_cross_sections("Loft", [ring_a, ring_b])
    info = mesh_info(loft)
    checker.equal("loft_vertex_count", info["verts"], 8)
    checker.equal("loft_face_count", info["faces"], 6)
    checker.equal("loft_non_manifold", info["non_manifold"], 0)
    checker.close("loft_volume", info["volume"], expected_volume, abs_tol=1e-5)

    open_loft = extrusion.loft_cross_sections("OpenLoft", [ring_a, ring_b], cap_start=False, cap_end=False)
    checker.check("open_loft_boundary", mesh_info(open_loft)["boundary"] > 0, measured=mesh_info(open_loft)["boundary"], expected="> 0")
    extrusion.cap_boundary(open_loft)
    checker.equal("capped_loft_boundary", mesh_info(open_loft)["boundary"], 0)
    checker.close("capped_loft_volume", mesh_info(open_loft)["volume"], expected_volume, abs_tol=1e-5)

    # Hollow sections ------------------------------------------------------
    outer = [(math.cos(math.tau * i / 16) * 0.8, math.sin(math.tau * i / 16) * 0.8) for i in range(16)]
    inner = [(math.cos(math.tau * i / 16) * 0.4, math.sin(math.tau * i / 16) * 0.4) for i in range(16)]
    hollow = extrusion.hollow_section("Hollow", outer, inner, depth=1.0)
    info = mesh_info(hollow)
    checker.equal("hollow_vertex_count", info["verts"], 64)
    checker.equal("hollow_non_manifold", info["non_manifold"], 0)
    checker.equal("hollow_boundary", info["boundary"], 0)
    checker.check("hollow_positive_volume", info["volume"] > 0.0, measured=info["volume"], expected="> 0")
    checker.close("hollow_volume", info["volume"], math.pi * (0.8 ** 2 - 0.4 ** 2), rel_tol=0.05)

    # Invalid input --------------------------------------------------------
    checker.raises("reject_short_profile", ValueError, lambda: extrusion.extrude_profile("Bad", [(0, 0), (1, 0)]))
    checker.raises("reject_zero_area_profile", ValueError, lambda: extrusion.extrude_profile("Bad", [(0, 0), (1, 0), (2, 0)]))
    checker.raises("reject_nonfinite_profile", ValueError, lambda: extrusion.extrude_profile("Bad", [(0, 0), (1, 0), (float("nan"), 1)]))
    checker.raises("reject_zero_depth", ValueError, lambda: extrusion.extrude_profile("Bad", l_profile, depth=0.0))
    checker.raises("reject_bad_face_index", ValueError, lambda: extrusion.extrude_face(prism, face_index=999))
    checker.raises("reject_zero_inset", ValueError, lambda: extrusion.inset_face(prism, thickness=0.0))
    checker.raises("reject_single_ring", ValueError, lambda: extrusion.loft_cross_sections("Bad", [ring_a]))
    checker.raises("reject_unequal_rings", ValueError, lambda: extrusion.loft_cross_sections("Bad", [ring_a, ring_b[:3]]))
    checker.raises("reject_hollow_short_inner", ValueError, lambda: extrusion.hollow_section("Bad", outer, inner[:8]))
    checker.raises("reject_hollow_inner_too_large", ValueError, lambda: extrusion.hollow_section("Bad", inner, outer))
    checker.raises("reject_non_mesh", TypeError, lambda: extrusion.extrude_face(object()))

    # Demo -----------------------------------------------------------------
    demo = extrusion.create_extrusion_demo()
    checker.equal("demo_object_count", len(demo), 4)
    for label, obj in demo.items():
        checker.equal("demo_{}_non_manifold".format(label), mesh_info(obj)["non_manifold"], 0)
        checker.check("demo_{}_positive_volume".format(label), mesh_info(obj)["volume"] > 0.0, measured=mesh_info(obj)["volume"], expected="> 0")


run("extrusion", test)
