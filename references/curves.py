"""Polyline curves, Bezier curves, pipes, cables and curve-to-mesh conversion.

Curves are ideal for pipes and cables because their shape stays editable while
the bevel cross-section is generated automatically. Two bevel approaches are
demonstrated:

* ``bevel_mode='ROUND'`` with ``bevel_depth`` for circular pipes.
* ``bevel_mode='OBJECT'`` with a profile curve for custom cross-sections.

``use_fill_caps=True`` closes the ends of open beveled curves. A cyclic curve has
no ends, so no caps are needed.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/curves.py
"""

import math
import sys
from pathlib import Path

import bmesh
import bpy


def _validate_points(points, minimum=2):
    points = [tuple(float(value) for value in point) for point in (points or [])]
    if len(points) < minimum:
        raise ValueError("at least {} points are required".format(minimum))
    for index, point in enumerate(points):
        if len(point) != 3:
            raise ValueError("points[{}] must have three coordinates".format(index))
        if not all(math.isfinite(value) for value in point):
            raise ValueError("points[{}] contains a non-finite coordinate".format(index))
    return points


def _new_curve_object(name, curve, location=(0.0, 0.0, 0.0)):
    obj = bpy.data.objects.new(name, curve)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    return obj


def _require_curve(obj):
    if not hasattr(obj, "type") or obj.type != "CURVE":
        raise TypeError("expected a curve object")
    return obj


def configure_curve_bevel(
    curve_obj,
    depth=0.05,
    resolution=2,
    fill_caps=True,
    bevel_mode="ROUND",
    profile=0.5,
    resolution_u=12,
):
    """Configure the bevel cross-section of a curve object.

    ``depth`` is the cross-section radius in meters for ``ROUND`` mode.
    ``resolution`` controls roundness (0 gives a square-ish bevel; 2-4 is smooth).
    ``profile`` is only assigned when the Blender version exposes a writable
    ``bevel_profile``; Blender 4.5 marks it read-only. Use ``set_bevel_object``
    with a profile curve for custom cross-sections.
    """
    _require_curve(curve_obj)
    depth = float(depth)
    resolution = int(resolution)
    if not math.isfinite(depth) or depth < 0.0:
        raise ValueError("depth must be finite and non-negative")
    if resolution < 0:
        raise ValueError("resolution must be non-negative")
    if bevel_mode not in {"ROUND", "OBJECT", "PROFILE"}:
        raise ValueError("bevel_mode must be ROUND, OBJECT or PROFILE")
    if bevel_mode == "OBJECT" and curve_obj.data.bevel_object is None:
        raise ValueError("OBJECT bevel mode requires a bevel profile object")
    curve = curve_obj.data
    curve.dimensions = "3D"
    curve.resolution_u = int(resolution_u)
    curve.bevel_depth = depth
    curve.bevel_resolution = resolution
    curve.bevel_mode = bevel_mode
    if bevel_mode == "PROFILE":
        # Blender 4.5 exposes bevel_profile as read-only; custom cross-sections
        # are created with set_bevel_object() instead. Assign when writable so
        # this helper also works on versions that allow it.
        if not curve.bl_rna.properties["bevel_profile"].is_readonly:
            curve.bevel_profile = float(profile)
    curve.use_fill_caps = bool(fill_caps)
    curve.fill_mode = "FULL"
    bpy.context.view_layer.update()
    return curve_obj


def create_poly_curve(
    name="PolyCurve",
    points=None,
    bevel_depth=0.0,
    bevel_resolution=2,
    cyclic=False,
    fill_caps=True,
    location=(0.0, 0.0, 0.0),
):
    """Create a polyline curve through ``points``.

    Poly splines are straight-segment curves and are the cheapest way to build
    pipes with angular runs, cables approximated by segments, or guides. With
    ``cyclic=True`` the last point connects back to the first.
    """
    points = _validate_points(points)
    curve = bpy.data.curves.new("{}Data".format(name), "CURVE")
    curve.dimensions = "3D"
    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for point, coordinate in zip(spline.points, points):
        point.co = (coordinate[0], coordinate[1], coordinate[2], 1.0)
    spline.use_cyclic_u = bool(cyclic)
    obj = _new_curve_object(name, curve, location=location)
    configure_curve_bevel(
        obj,
        depth=bevel_depth,
        resolution=bevel_resolution,
        fill_caps=fill_caps,
    )
    return obj


def create_bezier_curve(
    name="BezierCurve",
    points=None,
    handles=None,
    bevel_depth=0.0,
    bevel_resolution=3,
    cyclic=False,
    fill_caps=True,
    location=(0.0, 0.0, 0.0),
):
    """Create a smooth Bezier curve through ``points``.

    By default automatic handles produce a smooth cable-like path. Pass
    ``handles`` as a list of ``(left, right)`` 3D vectors to control tangents
    explicitly; those points are switched to ``FREE`` handles.
    """
    points = _validate_points(points)
    if handles is not None and len(handles) != len(points):
        raise ValueError("handles must have the same length as points")
    curve = bpy.data.curves.new("{}Data".format(name), "CURVE")
    curve.dimensions = "3D"
    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    for index, (bezier_point, coordinate) in enumerate(zip(spline.bezier_points, points)):
        bezier_point.co = coordinate
        if handles is None:
            bezier_point.handle_left_type = "AUTO"
            bezier_point.handle_right_type = "AUTO"
        else:
            left, right = handles[index]
            left = tuple(float(value) for value in left)
            right = tuple(float(value) for value in right)
            if len(left) != 3 or len(right) != 3:
                raise ValueError("handles must contain 3D points")
            if not all(math.isfinite(value) for value in left + right):
                raise ValueError("handles contain non-finite coordinates")
            bezier_point.handle_left_type = "FREE"
            bezier_point.handle_right_type = "FREE"
            bezier_point.handle_left = left
            bezier_point.handle_right = right
    spline.use_cyclic_u = bool(cyclic)
    obj = _new_curve_object(name, curve, location=location)
    configure_curve_bevel(
        obj,
        depth=bevel_depth,
        resolution=bevel_resolution,
        fill_caps=fill_caps,
    )
    return obj


def create_profile_curve(name="BevelProfile", profile=None, location=(0.0, 0.0, 0.0)):
    """Create a flat cyclic polyline used as a custom bevel cross-section.

    The profile is specified in the curve's local XY plane. It does not need to be
    centered, but a centered profile keeps the generated pipe around the path.
    """
    profile = [tuple(float(value) for value in point) for point in (profile or [])]
    if len(profile) < 3:
        raise ValueError("bevel profile needs at least three points")
    points = [(x, y, 0.0) for x, y in profile]
    obj = create_poly_curve(name, points=points, bevel_depth=0.0, cyclic=True, location=location)
    return obj


def set_bevel_object(curve_obj, profile_obj):
    """Use ``profile_obj`` (a curve) as the custom cross-section of ``curve_obj``."""
    _require_curve(curve_obj)
    _require_curve(profile_obj)
    curve_obj.data.bevel_mode = "OBJECT"
    curve_obj.data.bevel_object = profile_obj
    curve_obj.data.use_fill_caps = True
    bpy.context.view_layer.update()
    return curve_obj


def create_pipe(
    name="Pipe",
    points=None,
    radius=0.05,
    resolution=3,
    cyclic=False,
    fill_caps=True,
    location=(0.0, 0.0, 0.0),
):
    """Create a circular pipe along a polyline path."""
    radius = float(radius)
    if not math.isfinite(radius) or radius <= 0.0:
        raise ValueError("radius must be finite and positive")
    return create_poly_curve(
        name,
        points=points,
        bevel_depth=radius,
        bevel_resolution=resolution,
        cyclic=cyclic,
        fill_caps=fill_caps,
        location=location,
    )


def create_cable(name="Cable", points=None, radius=0.03, resolution=3, location=(0.0, 0.0, 0.0)):
    """Create a smooth Bezier cable along a path."""
    radius = float(radius)
    if not math.isfinite(radius) or radius <= 0.0:
        raise ValueError("radius must be finite and positive")
    return create_bezier_curve(
        name,
        points=points,
        bevel_depth=radius,
        bevel_resolution=resolution,
        fill_caps=True,
        location=location,
    )


def curve_to_mesh(curve_obj, keep_original=False, merge_distance=1e-6, recalc_normals=True):
    """Convert a curve object to a mesh using ``bpy.ops.object.convert``.

    With ``keep_original=True`` a linked copy is converted and the original curve
    remains editable. Returns the mesh object. Materials and transforms are kept.

    Blender's curve conversion can leave cap vertices duplicated, which produces
    boundary edges even when ``use_fill_caps=True``. A small merge-by-distance is
    therefore performed by default, followed by normal recalculation. Both steps
    make beveled pipes watertight. Set ``merge_distance=None`` to disable.
    """
    _require_curve(curve_obj)
    if keep_original:
        mesh_obj = curve_obj.copy()
        mesh_obj.data = curve_obj.data.copy()
        mesh_obj.name = "{}Mesh".format(curve_obj.name)
        bpy.context.scene.collection.objects.link(mesh_obj)
    else:
        mesh_obj = curve_obj
    bpy.ops.object.select_all(action="DESELECT")
    mesh_obj.select_set(True)
    bpy.context.view_layer.objects.active = mesh_obj
    result = bpy.ops.object.convert(target="MESH")
    if "FINISHED" not in result:
        raise RuntimeError("curve conversion failed: {}".format(result))
    mesh_obj.name = "{}Mesh".format(curve_obj.name) if not keep_original else mesh_obj.name

    if merge_distance is not None or recalc_normals:
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh_obj.data)
            if merge_distance is not None:
                distance = float(merge_distance)
                if not math.isfinite(distance) or distance < 0.0:
                    raise ValueError("merge_distance must be finite and non-negative")
                bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=distance)
            if recalc_normals:
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.normal_update()
            bm.to_mesh(mesh_obj.data)
        finally:
            bm.free()
        mesh_obj.data.update()
    bpy.context.view_layer.update()
    return bpy.context.object


def create_curves_demo():
    """Create representative polyline, Bezier, pipe, cable and profile curves."""
    square = [(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2.0, 2.0, 0.0), (0.0, 2.0, 0.0)]
    cable_points = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.8), (2.0, 0.5, 0.2), (3.0, 1.0, 1.0)]
    profile = [(-0.05, -0.05), (0.05, -0.05), (0.05, 0.05), (-0.05, 0.05)]
    custom_profile = create_profile_curve("DemoProfile", profile, location=(0.0, 5.0, 0.0))
    custom_pipe = create_pipe("DemoCustomPipe", points=[(0.0, 0.0, 0.0), (0.0, 0.0, 2.0)], radius=0.05)
    set_bevel_object(custom_pipe, custom_profile)
    return {
        "polyline": create_poly_curve("DemoPolyline", points=square, bevel_depth=0.0),
        "pipe": create_pipe("DemoPipe", points=square, radius=0.08, cyclic=True),
        "bezier": create_bezier_curve("DemoBezier", points=cable_points, bevel_depth=0.04),
        "cable": create_cable("DemoCable", points=cable_points, radius=0.03),
        "custom_profile": custom_profile,
        "custom_pipe": custom_pipe,
    }


if __name__ == "__main__":
    created = create_curves_demo()
    print("Curves demonstration:")
    for label, obj in created.items():
        print(
            "  {:16s} name={:20s} type={:6s} splines={} bevel_mode={} depth={:.3f}".format(
                label,
                obj.name,
                obj.type,
                len(obj.data.splines),
                obj.data.bevel_mode,
                obj.data.bevel_depth,
            )
        )
    mesh = curve_to_mesh(created["pipe"], keep_original=True)
    print(
        "  converted pipe   name={:20s} type={} verts={} faces={}".format(
            mesh.name, mesh.type, len(mesh.data.vertices), len(mesh.data.polygons)
        )
    )
