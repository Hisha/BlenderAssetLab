"""Bevel modifiers, beveled boxes and hard-surface normal handling.

Bevels replace sharp edges with small faces. They are essential for hard-surface
assets because real edges catch specular highlights and are not perfectly sharp.
Two controls matter most:

* ``width`` sets the bevel size in meters.
* ``segments`` controls roundness. One segment produces a chamfer; three or more
  segments produce a visibly rounded edge.

``limit_method='ANGLE'`` only bevels edges whose face angle exceeds
``angle_limit``. ``clamp_overlap=True`` prevents adjacent bevels from overlapping
and corrupting the mesh. Both are sensible defaults for game assets.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/beveled_geometry.py
"""

import math
import sys
from pathlib import Path

import bmesh
import bpy


def _validate_bevel(width, segments, angle_limit):
    width = float(width)
    if not math.isfinite(width) or width <= 0.0:
        raise ValueError("bevel width must be a finite positive number")
    segments = int(segments)
    if segments < 1:
        raise ValueError("bevel segments must be >= 1")
    angle_limit = float(angle_limit)
    if not math.isfinite(angle_limit) or angle_limit < 0.0:
        raise ValueError("angle_limit must be finite and non-negative")
    return width, segments, angle_limit


def _require_mesh(obj):
    if obj.type != "MESH":
        raise TypeError("bevel operations require a mesh object")
    return obj


def add_bevel_modifier(
    obj,
    width=0.02,
    segments=2,
    limit_method="ANGLE",
    angle_limit=math.radians(30.0),
    affect="EDGES",
    clamp_overlap=True,
    harden_normals=False,
    profile=0.5,
    name="Bevel",
):
    """Add (but do not apply) a bevel modifier and return it.

    ``limit_method`` is one of ``NONE``, ``ANGLE``, ``WEIGHT`` or ``VGROUP``.
    ``affect`` is ``EDGES`` or ``VERTICES``. ``profile`` 0.5 is circular; values
    toward 0 or 1 make a concave or convex chamfer.
    """
    _require_mesh(obj)
    width, segments, angle_limit = _validate_bevel(width, segments, angle_limit)
    if limit_method not in {"NONE", "ANGLE", "WEIGHT", "VGROUP"}:
        raise ValueError("unsupported limit_method: {}".format(limit_method))
    if affect not in {"EDGES", "VERTICES"}:
        raise ValueError("affect must be EDGES or VERTICES")
    modifier = obj.modifiers.new(name=name, type="BEVEL")
    modifier.width = width
    modifier.segments = segments
    modifier.limit_method = limit_method
    modifier.angle_limit = angle_limit
    modifier.affect = affect
    modifier.use_clamp_overlap = bool(clamp_overlap)
    modifier.harden_normals = bool(harden_normals)
    modifier.profile = float(profile)
    return modifier


def apply_modifier(obj, modifier_name):
    """Apply a modifier by name using a valid active-object context."""
    if obj.type != "MESH":
        raise TypeError("apply_modifier requires a mesh object")
    modifier = obj.modifiers.get(modifier_name)
    if modifier is None:
        raise ValueError("modifier {!r} not found on {}".format(modifier_name, obj.name))
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    result = bpy.ops.object.modifier_apply(modifier=modifier_name)
    if "FINISHED" not in result:
        raise RuntimeError("modifier apply failed: {}".format(result))
    bpy.context.view_layer.update()
    return obj


def apply_bevel(obj, **kwargs):
    """Add and immediately apply a bevel modifier. Returns the object."""
    modifier = add_bevel_modifier(obj, **kwargs)
    return apply_modifier(obj, modifier.name)


def create_beveled_box(
    name="BeveledBox",
    dimensions=(1.0, 1.0, 1.0),
    bevel_width=0.02,
    segments=2,
    location=(0.0, 0.0, 0.0),
    apply=True,
    smooth=False,
    smooth_angle=math.radians(30.0),
):
    """Create a rectangular box with beveled edges.

    The source box has applied scale, so ``bevel_width`` is a true world-space
    distance rather than being multiplied by an object scale.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from primitives import create_box

    obj = create_box(name, dimensions=dimensions, location=location)
    add_bevel_modifier(
        obj,
        width=bevel_width,
        segments=segments,
        limit_method="ANGLE",
        angle_limit=math.radians(30.0),
        clamp_overlap=True,
    )
    if apply:
        apply_modifier(obj, "Bevel")
    if smooth:
        shade_smooth_by_angle(obj, smooth_angle)
    return obj


def bevel_custom_mesh(obj, width=0.01, segments=2, angle_limit=math.radians(30.0), apply=True):
    """Bevel an arbitrary closed mesh, e.g. a custom polyhedron or cylinder."""
    modifier = add_bevel_modifier(
        obj,
        width=width,
        segments=segments,
        limit_method="ANGLE",
        angle_limit=angle_limit,
        clamp_overlap=True,
    )
    return apply_modifier(obj, modifier.name) if apply else obj


def set_flat_shading(obj):
    """Set every face to flat shading (hard-surface faceted look)."""
    _require_mesh(obj)
    for polygon in obj.data.polygons:
        polygon.use_smooth = False
    obj.data.update()
    return obj


def shade_smooth_by_angle(obj, angle=math.radians(30.0)):
    """Smooth-shade a mesh while keeping edges sharper than ``angle`` split.

    Blender 4.1+ removed the old mesh auto-smooth flag. The reliable data-API
    approach is: mark all faces smooth, then mark sharp edges whose adjacent-face
    angle exceeds the threshold. Sharp edges split normals during rendering and
    export, which gives beveled hard-surface assets clean highlights without
    smoothing the large flat faces into rounded blobs.
    """
    _require_mesh(obj)
    angle = float(angle)
    if not math.isfinite(angle) or angle < 0.0:
        raise ValueError("angle must be finite and non-negative")
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        for face in bm.faces:
            face.smooth = True
        for edge in bm.edges:
            if len(edge.link_faces) == 2:
                try:
                    edge.smooth = edge.calc_face_angle() <= angle
                except ValueError:
                    edge.smooth = False
            else:
                edge.smooth = False
        bm.normal_update()
        bm.to_mesh(obj.data)
    finally:
        bm.free()
    obj.data.update()
    bpy.context.view_layer.update()
    return obj


def count_sharp_edges(obj):
    """Return the number of edges marked sharp (useful in tests/reports)."""
    _require_mesh(obj)
    return sum(1 for edge in obj.data.edges if edge.use_edge_sharp)


def create_beveled_geometry_demo():
    """Create a beveled box and a beveled cylinder for inspection."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from primitives import create_cylinder

    box = create_beveled_box(
        "DemoBeveledBox",
        dimensions=(2.0, 1.2, 0.8),
        bevel_width=0.06,
        segments=3,
        location=(-1.5, 0.0, 0.0),
        smooth=True,
    )
    cylinder = create_cylinder("DemoBeveledCylinder", radius=0.5, depth=1.2, vertices=32, location=(1.5, 0.0, 0.0))
    bevel_custom_mesh(cylinder, width=0.03, segments=2)
    shade_smooth_by_angle(cylinder)
    return {"box": box, "cylinder": cylinder}


if __name__ == "__main__":
    created = create_beveled_geometry_demo()
    print("Beveled geometry demonstration:")
    for label, obj in created.items():
        print(
            "  {:10s} name={:24s} verts={:4d} faces={:4d} sharp_edges={:4d}".format(
                label,
                obj.name,
                len(obj.data.vertices),
                len(obj.data.polygons),
                count_sharp_edges(obj),
            )
        )
