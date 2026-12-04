"""Mesh creation from explicit topology and from bmesh.

This module demonstrates the two most reusable ways to build custom geometry:

* ``bpy.types.Mesh.from_pydata`` for deterministic vertex/edge/face lists.
* ``bmesh`` for procedural construction and cleanup operations.

Every builder validates its inputs before touching Blender data. Face winding is
made consistent and outward for closed meshes by ``recalculate_normals``; the
signed volume produced by ``bmesh.calc_volume(signed=True)`` is positive when a
closed mesh is wound outward.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/mesh_creation.py
"""

import math

import bmesh
import bpy
from mathutils import Vector


def _validate_points(points, label="vertices"):
    if len(points) < 3:
        raise ValueError("{} must contain at least three points".format(label))
    validated = []
    for index, point in enumerate(points):
        if len(point) != 3:
            raise ValueError("{}[{}] must have three coordinates".format(label, index))
        values = tuple(float(value) for value in point)
        if not all(math.isfinite(value) for value in values):
            raise ValueError("{}[{}] contains a non-finite coordinate".format(label, index))
        validated.append(values)
    return validated


def create_mesh_object(name, mesh, collection=None):
    """Create an object from an existing ``Mesh`` datablock and link it."""
    obj = bpy.data.objects.new(name, mesh)
    target = collection or bpy.context.scene.collection
    target.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    return obj


def mesh_from_pydata(name, vertices, edges=None, faces=None, recalc=True):
    """Create a mesh object from explicit vertices, edges and faces.

    ``faces`` are sequences of vertex indices. Indices are bounds-checked so
    malformed topology raises ``ValueError`` instead of silently disappearing
    during Blender's mesh validation. Edges may be omitted; Blender derives them
    from the faces. For a closed polyhedron the caller is responsible for faces
    forming a watertight shell; ``recalc=True`` then makes the winding
    consistently outward.
    """
    vertices = _validate_points(vertices, "vertices")
    edges = list(edges or [])
    faces = [list(face) for face in (faces or [])]


    for edge_index, edge in enumerate(edges):
        if len(edge) != 2:
            raise ValueError("edges[{}] must have two indices".format(edge_index))
        if any(int(i) < 0 or int(i) >= len(vertices) for i in edge):
            raise ValueError("edges[{}] references an out-of-range vertex".format(edge_index))

    for face_index, face in enumerate(faces):
        if len(face) < 3:
            raise ValueError("faces[{}] must have at least three indices".format(face_index))
        if any(int(i) < 0 or int(i) >= len(vertices) for i in face):
            raise ValueError("faces[{}] references an out-of-range vertex".format(face_index))

    mesh = bpy.data.meshes.new("{}Mesh".format(name))
    mesh.from_pydata(vertices, edges, faces)
    mesh.validate(verbose=False)
    mesh.update()
    obj = create_mesh_object(name, mesh)
    if recalc:
        recalculate_normals(obj)
    return obj


def create_box_pydata(name="PydataBox", dimensions=(1.0, 1.0, 1.0), location=(0.0, 0.0, 0.0)):
    """Create a rectangular box from explicit vertices and quads.

    The face order below is deliberately outward-facing (counter-clockwise when
    viewed from outside). This makes the example useful when learning winding;
    ``recalculate_normals`` can repair a mesh when winding is unknown.
    """
    if len(dimensions) != 3:
        raise ValueError("dimensions must contain three values")
    dims = []
    for index, value in enumerate(dimensions):
        value = float(value)
        if not math.isfinite(value) or value <= 0.0:
            raise ValueError("dimensions[{}] must be positive".format(index))
        dims.append(value)
    x, y, z = (d / 2.0 for d in dims)
    vertices = [
        (-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z),
        (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z),
    ]
    faces = [
        (0, 3, 2, 1),  # bottom (-Z)
        (4, 5, 6, 7),  # top (+Z)
        (0, 1, 5, 4),  # front (-Y)
        (1, 2, 6, 5),  # right (+X)
        (2, 3, 7, 6),  # back (+Y)
        (3, 0, 4, 7),  # left (-X)
    ]
    obj = mesh_from_pydata(name, vertices, faces=faces, recalc=False)
    obj.location = location
    return obj


def create_tetrahedron(name="Tetrahedron", radius=1.0, location=(0.0, 0.0, 0.0)):
    """Create a closed regular tetrahedron from a custom polyhedron.

    ``radius`` is the circumsphere radius. Face winding is recalculated so the
    signed volume is positive.
    """
    radius = float(radius)
    if not math.isfinite(radius) or radius <= 0.0:
        raise ValueError("radius must be positive")
    scale = radius / math.sqrt(3.0)
    vertices = [
        (scale, scale, scale),
        (scale, -scale, -scale),
        (-scale, scale, -scale),
        (-scale, -scale, scale),
    ]
    faces = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
    obj = mesh_from_pydata(name, vertices, faces=faces)
    obj.location = location
    return obj


def create_bmesh_box(name="BmeshBox", dimensions=(1.0, 1.0, 1.0), location=(0.0, 0.0, 0.0)):
    """Create a box with ``bmesh.ops.create_cube`` and scale the vertices.

    Building directly in bmesh avoids operators and is a good starting point for
    procedural meshes where edges/faces are manipulated before the mesh datablock
    is created.
    """
    if len(dimensions) != 3:
        raise ValueError("dimensions must contain three values")
    dims = tuple(float(value) for value in dimensions)
    if any(not math.isfinite(value) or value <= 0.0 for value in dims):
        raise ValueError("dimensions must be finite and positive")
    bm = bmesh.new()
    try:
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=Vector(dims), verts=bm.verts)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        mesh = bpy.data.meshes.new("{}Mesh".format(name))
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    obj = create_mesh_object(name, mesh)
    obj.location = location
    return obj


def _bmesh_from_object(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.normal_update()
    return bm


def _write_bmesh(obj, bm, recalculate=True):
    if recalculate:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    bm.to_mesh(obj.data)
    obj.data.update()
    bpy.context.view_layer.update()


def recalculate_normals(obj):
    """Recalculate consistent outward face normals on a mesh object."""
    if obj.type != "MESH":
        raise TypeError("recalculate_normals requires a mesh object")
    bm = _bmesh_from_object(obj)
    try:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.normal_update()
        bm.to_mesh(obj.data)
    finally:
        bm.free()
    obj.data.update()
    bpy.context.view_layer.update()
    return obj


def flip_normals(obj):
    """Reverse every face winding (useful for demonstrating signed volume)."""
    if obj.type != "MESH":
        raise TypeError("flip_normals requires a mesh object")
    bm = _bmesh_from_object(obj)
    try:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.normal_update()
        bm.to_mesh(obj.data)
    finally:
        bm.free()
    obj.data.update()
    return obj


def merge_by_distance(obj, distance=1e-4):
    """Merge mesh vertices that are within ``distance`` of each other.

    This is the data-API equivalent of Edit Mode "Merge by Distance" and is
    commonly needed after importing or combining geometry. Returns the number of
    removed vertices.
    """
    distance = float(distance)
    if not math.isfinite(distance) or distance <= 0.0:
        raise ValueError("distance must be finite and positive")
    before = len(obj.data.vertices)
    bm = _bmesh_from_object(obj)
    try:
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=distance)
        bm.normal_update()
        bm.to_mesh(obj.data)
    finally:
        bm.free()
    obj.data.update()
    bpy.context.view_layer.update()
    return before - len(obj.data.vertices)


def cleanup_mesh(obj, merge_distance=1e-4, recalculate=True, remove_loose=True):
    """Merge duplicates, dissolve degenerate edges, remove loose geometry.

    Intended for imported or procedurally combined meshes. It does not fill holes
    or repair non-manifold junctions; use ``validation`` to detect those.
    """
    merge_distance = float(merge_distance)
    if not math.isfinite(merge_distance) or merge_distance <= 0.0:
        raise ValueError("merge_distance must be finite and positive")
    bm = _bmesh_from_object(obj)
    try:
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=merge_distance)
        if bm.edges:
            bmesh.ops.dissolve_degenerate(bm, dist=merge_distance, edges=list(bm.edges))
        if remove_loose:
            loose_verts = [vert for vert in bm.verts if not vert.link_faces]
            if loose_verts:
                bmesh.ops.delete(bm, geom=loose_verts, context="VERTS")
            loose_edges = [edge for edge in bm.edges if not edge.link_faces]
            if loose_edges:
                bmesh.ops.delete(bm, geom=loose_edges, context="EDGES")
        if recalculate:
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.normal_update()
        bm.to_mesh(obj.data)
    finally:
        bm.free()
    obj.data.update()
    bpy.context.view_layer.update()
    return obj


def update_mesh_vertices(obj, vertices):
    """Replace all vertex coordinates of a mesh object.

    The number of vertices must match the existing mesh. This update path is
    faster than recreating an object and preserves materials, UV layers and
    modifiers.
    """
    vertices = _validate_points(vertices, "vertices")
    if len(vertices) != len(obj.data.vertices):
        raise ValueError(
            "vertex count mismatch: object has {}, update has {}".format(
                len(obj.data.vertices), len(vertices)
            )
        )
    flat = [coordinate for point in vertices for coordinate in point]
    obj.data.vertices.foreach_set("co", flat)
    obj.data.update()
    bpy.context.view_layer.update()
    return obj


def create_mesh_creation_demo():
    """Build a small set of custom meshes and return them by label."""
    objects = {
        "box": create_box_pydata("DemoPydataBox", dimensions=(2.0, 1.0, 0.5), location=(-1.5, 0.0, 0.0)),
        "tetrahedron": create_tetrahedron("DemoTetrahedron", radius=0.8, location=(0.0, 0.0, 0.0)),
        "bmesh_box": create_bmesh_box("DemoBmeshBox", dimensions=(1.0, 1.5, 0.75), location=(1.5, 0.0, 0.0)),
    }
    return objects


if __name__ == "__main__":
    created = create_mesh_creation_demo()
    print("Mesh creation demonstration objects:")
    for label, obj in created.items():
        print(
            "  {:12s} name={:20s} verts={:3d} edges={:3d} faces={:3d}".format(
                label,
                obj.name,
                len(obj.data.vertices),
                len(obj.data.edges),
                len(obj.data.polygons),
            )
        )
