"""Face extrusion, insets, profile prisms, tapering, lofting and hollowing.

The functions operate on real mesh data and recalculate face normals after every
topology change. For closed results this yields outward winding and a positive
signed volume. Profiles are 2D ``(x, y)`` polygons ordered counter-clockwise;
clockwise inputs are reversed so that side and cap winding stays predictable.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/extrusion.py
"""

import math

import bmesh
import bpy
from mathutils import Vector


def _finite_point(point, dimensions=3):
    if len(point) != dimensions:
        raise ValueError("expected a {}-component point, got {!r}".format(dimensions, point))
    values = tuple(float(value) for value in point)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("point contains a non-finite coordinate: {!r}".format(point))
    return values


def profile_area(profile):
    """Return the signed area of a 2D polygon (positive means CCW)."""
    points = [_finite_point(point, 2) for point in profile]
    if len(points) < 3:
        raise ValueError("profile must contain at least three points")
    area = 0.0
    for index, (x0, y0) in enumerate(points):
        x1, y1 = points[(index + 1) % len(points)]
        area += x0 * y1 - x1 * y0
    return area * 0.5


def validate_profile(profile, ensure_ccw=True):
    """Validate a profile and return a CCW list of 2D tuples.

    Only finite, non-degenerate polygons are accepted. Self-intersection is not
    detected; keep profiles simple. ``ensure_ccw`` reverses clockwise profiles so
    callers do not have to worry about winding.
    """
    points = [_finite_point(point, 2) for point in profile]
    if len(points) < 3:
        raise ValueError("profile must contain at least three points")
    for index, point in enumerate(points):
        if point == points[(index + 1) % len(points)]:
            raise ValueError("profile contains duplicate consecutive points")
    area = profile_area(points)
    if abs(area) < 1e-12:
        raise ValueError("profile has zero area")
    if ensure_ccw and area < 0.0:
        points.reverse()
    return points


def _new_mesh_object(name, vertices, faces, location=(0.0, 0.0, 0.0), recalc=True):
    mesh = bpy.data.meshes.new("{}Mesh".format(name))
    mesh.from_pydata(vertices, [], faces)
    mesh.validate(verbose=False)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    if recalc:
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.normal_update()
            bm.to_mesh(mesh)
        finally:
            bm.free()
        mesh.update()
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    return obj


def _bmesh_object(obj):
    if not hasattr(obj, "type") or obj.type != "MESH":
        raise TypeError("extrusion operations require a mesh object")
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    return bm


def _write_bmesh(obj, bm):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    bm.to_mesh(obj.data)
    obj.data.update()
    bm.free()
    bpy.context.view_layer.update()
    return obj


def extrude_face(obj, face_index=0, offset=(0.0, 0.0, 1.0)):
    """Extrude one face of a mesh by ``offset`` and return the object.

    The original face is replaced by side walls plus a translated copy, so a
    closed input remains a valid closed manifold as long as the extrusion does
    not self-intersect.
    """
    offset = Vector(_finite_point(offset, 3))
    bm = _bmesh_object(obj)
    try:
        if face_index < 0 or face_index >= len(bm.faces):
            raise ValueError("face_index out of range")
        face = bm.faces[face_index]
        # extrude_discrete_faces removes the original face; extrude_face_region
        # keeps it and would leave an internal face (non-manifold edges).
        result = bmesh.ops.extrude_discrete_faces(bm, faces=[face])
        new_face = result["faces"][0]
        bmesh.ops.translate(bm, verts=list(new_face.verts), vec=offset)
    except Exception:
        bm.free()
        raise
    return _write_bmesh(obj, bm)


def inset_face(obj, face_index=0, thickness=0.1, depth=0.0):
    """Inset one face, optionally pushing it in/out by ``depth``.

    ``thickness`` is the width of the new border ring in meters. Positive
    ``depth`` pushes the inset face outward along its normal.
    """
    thickness = float(thickness)
    depth = float(depth)
    if not math.isfinite(thickness) or thickness <= 0.0:
        raise ValueError("thickness must be finite and positive")
    if not math.isfinite(depth):
        raise ValueError("depth must be finite")
    bm = _bmesh_object(obj)
    try:
        if face_index < 0 or face_index >= len(bm.faces):
            raise ValueError("face_index out of range")
        bmesh.ops.inset_individual(
            bm,
            faces=[bm.faces[face_index]],
            thickness=thickness,
            depth=depth,
            use_even_offset=True,
        )
    except Exception:
        bm.free()
        raise
    return _write_bmesh(obj, bm)


def extrude_profile(name="ProfilePrism", profile=None, depth=1.0, location=(0.0, 0.0, 0.0), cap=True):
    """Extrude a closed 2D profile along Z into a prism.

    With ``cap=False`` the ends remain open, which is useful for demonstrating
    boundary detection and the ``cap_boundary`` helper.
    """
    points = validate_profile(profile or [])
    depth = float(depth)
    if not math.isfinite(depth) or depth <= 0.0:
        raise ValueError("depth must be finite and positive")
    count = len(points)
    half = depth * 0.5
    vertices = [(x, y, -half) for x, y in points] + [(x, y, half) for x, y in points]
    faces = [(index, (index + 1) % count, count + (index + 1) % count, count + index) for index in range(count)]
    if cap:
        faces.append(tuple(reversed(range(count))))
        faces.append(tuple(count + index for index in range(count)))
    return _new_mesh_object(name, vertices, faces, location=location)


def tapered_extrusion(
    name="TaperedPrism",
    profile=None,
    depth=1.0,
    top_scale=0.5,
    top_offset=(0.0, 0.0),
    location=(0.0, 0.0, 0.0),
):
    """Extrude a profile while scaling and offsetting the top cross-section.

    ``top_scale`` is applied about the profile centroid. The result is a closed
    frustum-like solid with correct caps.
    """
    points = validate_profile(profile or [])
    depth = float(depth)
    top_scale = float(top_scale)
    if not math.isfinite(depth) or depth <= 0.0:
        raise ValueError("depth must be finite and positive")
    if not math.isfinite(top_scale) or top_scale <= 0.0:
        raise ValueError("top_scale must be finite and positive")
    offset = _finite_point(top_offset, 2)
    centroid_x = sum(point[0] for point in points) / len(points)
    centroid_y = sum(point[1] for point in points) / len(points)
    half = depth * 0.5
    bottom = [(x, y, -half) for x, y in points]
    top = [
        (
            centroid_x + (x - centroid_x) * top_scale + offset[0],
            centroid_y + (y - centroid_y) * top_scale + offset[1],
            half,
        )
        for x, y in points
    ]
    count = len(points)
    vertices = bottom + top
    faces = [(index, (index + 1) % count, count + (index + 1) % count, count + index) for index in range(count)]
    faces.append(tuple(reversed(range(count))))
    faces.append(tuple(count + index for index in range(count)))
    return _new_mesh_object(name, vertices, faces, location=location)


def loft_cross_sections(name="Loft", rings=None, cap_start=True, cap_end=True, location=(0.0, 0.0, 0.0)):
    """Connect a sequence of cross-section rings with quad side faces.

    Each ring is a list of 3D points with the same point count and a consistent
    order. Rings can differ in size and position, producing tubes, transitions and
    tapered structures. End caps are optional; without them the result is an open
    surface with boundary edges.
    """
    rings = [list(ring) for ring in (rings or [])]
    if len(rings) < 2:
        raise ValueError("loft requires at least two cross sections")
    count = len(rings[0])
    if count < 3:
        raise ValueError("each cross section must have at least three points")
    vertices = []
    for ring_index, ring in enumerate(rings):
        if len(ring) != count:
            raise ValueError("cross section {} has a different point count".format(ring_index))
        vertices.extend(_finite_point(point, 3) for point in ring)

    faces = []
    for ring_index in range(len(rings) - 1):
        start = ring_index * count
        following = (ring_index + 1) * count
        for index in range(count):
            next_index = (index + 1) % count
            faces.append(
                (start + index, start + next_index, following + next_index, following + index)
            )
    if cap_start:
        faces.append(tuple(reversed(range(count))))
    if cap_end:
        last = (len(rings) - 1) * count
        faces.append(tuple(last + index for index in range(count)))
    return _new_mesh_object(name, vertices, faces, location=location)


def hollow_section(name="HollowSection", outer_profile=None, inner_profile=None, depth=1.0, location=(0.0, 0.0, 0.0)):
    """Create a closed hollow prism from an outer and inner profile.

    Both profiles must have the same point count and the inner polygon must have
    a smaller area. The result is a watertight ring solid with an open center: four
    walls (outer, inner, top rim, bottom rim) and no end caps across the hole.
    """
    outer = validate_profile(outer_profile or [])
    inner = validate_profile(inner_profile or [])
    if len(outer) != len(inner):
        raise ValueError("outer and inner profiles must have the same point count")
    if profile_area(inner) >= profile_area(outer):
        raise ValueError("inner profile must have a smaller area than outer profile")
    depth = float(depth)
    if not math.isfinite(depth) or depth <= 0.0:
        raise ValueError("depth must be finite and positive")
    count = len(outer)
    half = depth * 0.5
    # Vertex blocks: outer bottom, inner bottom, outer top, inner top.
    vertices = (
        [(x, y, -half) for x, y in outer]
        + [(x, y, -half) for x, y in inner]
        + [(x, y, half) for x, y in outer]
        + [(x, y, half) for x, y in inner]
    )
    ob, ib, ot, it = 0, count, 2 * count, 3 * count
    faces = []
    for index in range(count):
        nxt = (index + 1) % count
        faces.append((ob + index, ob + nxt, ot + nxt, ot + index))          # outer wall
        faces.append((ib + nxt, ib + index, it + index, it + nxt))          # inner wall
        faces.append((ob + nxt, ob + index, ib + index, ib + nxt))          # bottom rim
        faces.append((ot + index, ot + nxt, it + nxt, it + index))          # top rim
    return _new_mesh_object(name, vertices, faces, location=location)


def cap_boundary(obj):
    """Fill every boundary loop on a mesh and recalculate normals.

    Returns the number of boundary edges detected before filling. Use this to
    close open extrusions or imported surfaces. It does not repair non-manifold
    junctions; inspect the result with the ``validation`` module.
    """
    bm = _bmesh_object(obj)
    try:
        boundary = [edge for edge in bm.edges if len(edge.link_faces) == 1]
        count = len(boundary)
        if boundary:
            bmesh.ops.holes_fill(bm, edges=boundary, sides=0)
    except Exception:
        bm.free()
        raise
    _write_bmesh(obj, bm)
    return count


def create_extrusion_demo():
    """Build extrusion, lofting and hollowing examples."""
    l_profile = [(0.0, 0.0), (2.0, 0.0), (2.0, 1.0), (1.0, 1.0), (1.0, 2.0), (0.0, 2.0)]
    disk_profile = [(math.cos(math.tau * i / 16) * 0.8, math.sin(math.tau * i / 16) * 0.8) for i in range(16)]
    inner_profile = [(math.cos(math.tau * i / 16) * 0.4, math.sin(math.tau * i / 16) * 0.4) for i in range(16)]
    square_a = [(-1.0, -1.0, 0.0), (1.0, -1.0, 0.0), (1.0, 1.0, 0.0), (-1.0, 1.0, 0.0)]
    square_b = [(-0.5, -0.5, 2.0), (0.5, -0.5, 2.0), (0.5, 0.5, 2.0), (-0.5, 0.5, 2.0)]
    return {
        "prism": extrude_profile("DemoPrism", l_profile, depth=1.0, location=(-3.0, 0.0, 0.0)),
        "tapered": tapered_extrusion("DemoTapered", l_profile, depth=1.0, top_scale=0.5, location=(-1.0, 0.0, 0.0)),
        "loft": loft_cross_sections("DemoLoft", [square_a, square_b], location=(1.0, 0.0, 0.0)),
        "hollow": hollow_section("DemoHollow", disk_profile, inner_profile, depth=1.0, location=(3.0, 0.0, 0.0)),
    }


if __name__ == "__main__":
    created = create_extrusion_demo()
    print("Extrusion demonstration:")
    for label, obj in created.items():
        print(
            "  {:8s} name={:16s} verts={:4d} faces={:4d} dims=({:.2f}, {:.2f}, {:.2f})".format(
                label,
                obj.name,
                len(obj.data.vertices),
                len(obj.data.polygons),
                obj.dimensions.x,
                obj.dimensions.y,
                obj.dimensions.z,
            )
        )
