"""Independent Blender tests for references/mesh_creation.py."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import run

import bmesh
import mesh_creation


def signed_volume(obj):
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        return bm.calc_volume(signed=True)
    finally:
        bm.free()


def non_manifold_edges(obj):
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        return sum(len(edge.link_faces) != 2 for edge in bm.edges)
    finally:
        bm.free()


def test(checker):
    # Custom open mesh -----------------------------------------------------
    quad = mesh_creation.mesh_from_pydata(
        "Quad",
        [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)],
        faces=[(0, 1, 2), (0, 2, 3)],
    )
    checker.equal("quad_vertex_count", len(quad.data.vertices), 4)
    checker.equal("quad_edge_count", len(quad.data.edges), 5)
    checker.equal("quad_face_count", len(quad.data.polygons), 2)
    checker.check(
        "quad_finite",
        all(math.isfinite(c) for v in quad.data.vertices for c in v.co),
        measured="all finite",
        expected="all finite",
    )

    # Explicit box topology and winding ------------------------------------
    box = mesh_creation.create_box_pydata("Box", dimensions=(2.0, 1.0, 0.5), location=(3.0, 0.0, 0.0))
    checker.equal("box_vertex_count", len(box.data.vertices), 8)
    checker.equal("box_edge_count", len(box.data.edges), 12)
    checker.equal("box_face_count", len(box.data.polygons), 6)
    checker.close("box_dimension_x", box.dimensions.x, 2.0)
    checker.close("box_dimension_y", box.dimensions.y, 1.0)
    checker.close("box_dimension_z", box.dimensions.z, 0.5)
    checker.equal("box_location", tuple(box.location), (3.0, 0.0, 0.0))
    checker.equal("box_non_manifold_edges", non_manifold_edges(box), 0)
    checker.close("box_signed_volume", signed_volume(box), 1.0, abs_tol=1e-6)

    # Custom closed polyhedron ---------------------------------------------
    tetra = mesh_creation.create_tetrahedron("Tetra", radius=0.8)
    checker.equal("tetra_vertex_count", len(tetra.data.vertices), 4)
    checker.equal("tetra_edge_count", len(tetra.data.edges), 6)
    checker.equal("tetra_face_count", len(tetra.data.polygons), 4)
    checker.equal("tetra_non_manifold_edges", non_manifold_edges(tetra), 0)
    volume = signed_volume(tetra)
    checker.check("tetra_positive_signed_volume", volume > 0.0, measured=volume, expected="> 0")
    max_radius = max(math.sqrt(sum(c * c for c in v.co)) for v in tetra.data.vertices)
    checker.close("tetra_circumradius", max_radius, 0.8, abs_tol=1e-5)

    # bmesh construction ---------------------------------------------------
    bmesh_box = mesh_creation.create_bmesh_box("BmeshBox", dimensions=(1.0, 1.5, 0.75))
    checker.equal("bmesh_box_vertex_count", len(bmesh_box.data.vertices), 8)
    checker.equal("bmesh_box_face_count", len(bmesh_box.data.polygons), 6)
    checker.close("bmesh_box_dimension_y", bmesh_box.dimensions.y, 1.5)
    checker.close(
        "bmesh_box_signed_volume",
        signed_volume(bmesh_box),
        1.0 * 1.5 * 0.75,
        abs_tol=1e-6,
    )

    # Winding correction ---------------------------------------------------
    flipped = mesh_creation.create_box_pydata("Flipped", dimensions=(1.0, 1.0, 1.0))
    mesh_creation.flip_normals(flipped)
    flipped_volume = signed_volume(flipped)
    checker.check(
        "flipped_signed_volume_negative",
        flipped_volume < 0.0,
        measured=flipped_volume,
        expected="< 0",
    )
    mesh_creation.recalculate_normals(flipped)
    checker.check(
        "recalculated_signed_volume_positive",
        signed_volume(flipped) > 0.0,
        measured=signed_volume(flipped),
        expected="> 0",
    )

    # Merge by distance ----------------------------------------------------
    duplicated = mesh_creation.mesh_from_pydata(
        "Duplicated",
        [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 0), (1, 0, 0), (0, 1, 0)],
        faces=[(0, 1, 2), (3, 4, 5)],
    )
    before = len(duplicated.data.vertices)
    removed = mesh_creation.merge_by_distance(duplicated, distance=1e-4)
    checker.equal("merge_removed_vertices", removed, 3)
    checker.equal("merge_vertex_count", len(duplicated.data.vertices), 3)
    checker.check("merge_reduced_count", len(duplicated.data.vertices) < before, measured=len(duplicated.data.vertices), expected="< 6")

    # Cleanup of loose geometry -------------------------------------------
    loose = mesh_creation.mesh_from_pydata(
        "Loose",
        [(0, 0, 0), (1, 0, 0), (0, 1, 0), (5, 5, 5)],
        faces=[(0, 1, 2)],
    )
    checker.equal("loose_before_cleanup", len(loose.data.vertices), 4)
    mesh_creation.cleanup_mesh(loose)
    checker.equal("loose_after_cleanup", len(loose.data.vertices), 3)

    # Mesh data update -----------------------------------------------------
    update = mesh_creation.create_box_pydata("Update", dimensions=(1.0, 1.0, 1.0))
    original_centers = [tuple(v.co) for v in update.data.vertices]
    moved = [(x + 2.0, y, z) for (x, y, z), _ in zip(original_centers, update.data.vertices)]
    mesh_creation.update_mesh_vertices(update, moved)
    checker.close("update_center_x", sum(v.co.x for v in update.data.vertices) / 8.0, 2.0)
    checker.close("update_dimension_x", update.dimensions.x, 1.0)

    # Invalid input --------------------------------------------------------
    checker.raises(
        "reject_nonfinite_vertex",
        ValueError,
        lambda: mesh_creation.mesh_from_pydata("Bad", [(0, 0, 0), (1, 0, 0), (float("nan"), 0, 0)], faces=[(0, 1, 2)]),
    )
    checker.raises(
        "reject_face_index",
        ValueError,
        lambda: mesh_creation.mesh_from_pydata("Bad", [(0, 0, 0), (1, 0, 0), (0, 1, 0)], faces=[(0, 1, 7)]),
    )
    checker.raises(
        "reject_two_vertex_face",
        ValueError,
        lambda: mesh_creation.mesh_from_pydata("Bad", [(0, 0, 0), (1, 0, 0), (0, 1, 0)], faces=[(0, 1)]),
    )
    checker.raises(
        "reject_merge_zero_distance",
        ValueError,
        lambda: mesh_creation.merge_by_distance(tetra, distance=0.0),
    )
    checker.raises(
        "reject_update_count_mismatch",
        ValueError,
        lambda: mesh_creation.update_mesh_vertices(tetra, [(0, 0, 0)]),
    )
    checker.raises(
        "reject_negative_dimensions",
        ValueError,
        lambda: mesh_creation.create_box_pydata("Bad", dimensions=(1.0, -1.0, 1.0)),
    )
    checker.raises(
        "reject_bmesh_zero_dimension",
        ValueError,
        lambda: mesh_creation.create_bmesh_box("Bad", dimensions=(1.0, 0.0, 1.0)),
    )

    # Demo -----------------------------------------------------------------
    demo = mesh_creation.create_mesh_creation_demo()
    checker.equal("demo_object_count", len(demo), 3)
    checker.check(
        "demo_objects_linked",
        all(obj.name in mesh_creation.bpy.data.objects for obj in demo.values()),
        measured=len(demo),
        expected=3,
    )


run("mesh_creation", test)
