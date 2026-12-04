"""Common modifiers, modifier ordering and safe modifier application.

Modifiers are non-destructive until applied. This module provides validated
constructors for the modifiers most useful in hard-surface asset work:

* Array — repeat geometry with relative or constant offsets.
* Mirror — mirror across local axes, optionally clipping at the mirror plane.
* Solidify — give an open surface thickness and rim walls.
* Bevel — chamfer/round hard edges (delegates to ``beveled_geometry``).
* Subdivision Surface — smooth subdivision (Catmull-Clark or simple).
* Decimate — reduce triangle count.

``apply_modifier`` and ``apply_all_modifiers`` use the correct active-object
context, and ``move_modifier`` changes evaluation order explicitly.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/modifiers.py
"""

import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix


def _require_object(obj):
    if not hasattr(obj, "type"):
        raise TypeError("expected a Blender object")
    return obj


def add_array_modifier(
    obj,
    count=2,
    relative_offset=(1.0, 0.0, 0.0),
    constant_offset=(0.0, 0.0, 0.0),
    use_relative=True,
    merge_vertices=False,
    merge_threshold=0.001,
    name="Array",
):
    """Add an Array modifier and return it.

    ``relative_offset`` is measured in object-size units; one copy along X is
    ``(1, 0, 0)``. ``constant_offset`` is a fixed displacement in meters and is
    added on top of the relative offset. ``merge_vertices`` welds coincident
    boundary vertices of adjacent copies when the offset makes them touch.
    """
    _require_object(obj)
    count = int(count)
    if count < 1:
        raise ValueError("count must be >= 1")
    modifier = obj.modifiers.new(name=name, type="ARRAY")
    modifier.count = count
    modifier.use_relative_offset = bool(use_relative)
    modifier.use_constant_offset = True
    modifier.relative_offset_displace = tuple(float(v) for v in relative_offset)
    modifier.constant_offset_displace = tuple(float(v) for v in constant_offset)
    modifier.use_merge_vertices = bool(merge_vertices)
    modifier.merge_threshold = float(merge_threshold)
    return modifier


def add_mirror_modifier(
    obj,
    axis="X",
    mirror_object=None,
    use_clip=True,
    merge_vertices=True,
    merge_threshold=0.001,
    name="Mirror",
):
    """Add a Mirror modifier across local ``axis`` (``X``, ``Y`` or ``Z``)."""
    _require_object(obj)
    axis = axis.upper()
    if axis not in {"X", "Y", "Z"}:
        raise ValueError("axis must be X, Y or Z")
    modifier = obj.modifiers.new(name=name, type="MIRROR")
    modifier.use_axis = (axis == "X", axis == "Y", axis == "Z")
    modifier.use_clip = bool(use_clip)
    modifier.use_mirror_merge = bool(merge_vertices)
    modifier.merge_threshold = float(merge_threshold)
    if mirror_object is not None:
        modifier.mirror_object = mirror_object
    return modifier


def add_solidify_modifier(
    obj,
    thickness=0.05,
    offset=-1.0,
    use_even_offset=True,
    use_rim=True,
    name="Solidify",
):
    """Add a Solidify modifier.

    ``offset`` -1 pushes thickness to one side of the original surface, 0 splits
    it evenly, +1 pushes it to the other side. ``use_rim`` creates the boundary
    walls that close the resulting shell.
    """
    _require_object(obj)
    thickness = float(thickness)
    offset = float(offset)
    if not math.isfinite(thickness) or thickness <= 0.0:
        raise ValueError("thickness must be finite and positive")
    if not math.isfinite(offset) or not (-1.0 <= offset <= 1.0):
        raise ValueError("offset must be between -1 and 1")
    modifier = obj.modifiers.new(name=name, type="SOLIDIFY")
    modifier.thickness = thickness
    modifier.offset = offset
    modifier.use_even_offset = bool(use_even_offset)
    modifier.use_rim = bool(use_rim)
    return modifier


def add_bevel_modifier(obj, width=0.02, segments=2, angle_limit=math.radians(30.0), name="Bevel"):
    """Add a Bevel modifier by delegating to ``beveled_geometry``."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from beveled_geometry import add_bevel_modifier as _add_bevel

    return _add_bevel(
        obj,
        width=width,
        segments=segments,
        limit_method="ANGLE",
        angle_limit=angle_limit,
        name=name,
    )


def add_subsurf_modifier(obj, levels=1, render_levels=2, subdivision_type="CATMULL_CLARK", name="Subdivision"):
    """Add a Subdivision Surface modifier.

    Catmull-Clark shrinks and rounds the surface; ``SIMPLE`` only subdivides
    without changing the shape. Keep ``levels`` low for game meshes.
    """
    _require_object(obj)
    levels = int(levels)
    render_levels = int(render_levels)
    if levels < 0 or levels > 6:
        raise ValueError("levels must be between 0 and 6")
    if render_levels < 0 or render_levels > 6:
        raise ValueError("render_levels must be between 0 and 6")
    if subdivision_type not in {"CATMULL_CLARK", "SIMPLE"}:
        raise ValueError("subdivision_type must be CATMULL_CLARK or SIMPLE")
    modifier = obj.modifiers.new(name=name, type="SUBSURF")
    modifier.levels = levels
    modifier.render_levels = render_levels
    modifier.subdivision_type = subdivision_type
    return modifier


def add_decimate_modifier(obj, ratio=0.5, decimate_type="COLLAPSE", name="Decimate"):
    """Add a Decimate modifier.

    ``COLLAPSE`` uses ``ratio`` (0-1) of the original face count. ``UNSUBDIV``
    and ``DISSOLVE`` are also available; their controls differ, so this helper
    focuses on the commonly used collapse mode.
    """
    _require_object(obj)
    ratio = float(ratio)
    if not math.isfinite(ratio) or not (0.0 < ratio <= 1.0):
        raise ValueError("ratio must be greater than 0 and at most 1")
    if decimate_type not in {"COLLAPSE", "UNSUBDIV", "DISSOLVE"}:
        raise ValueError("decimate_type must be COLLAPSE, UNSUBDIV or DISSOLVE")
    modifier = obj.modifiers.new(name=name, type="DECIMATE")
    modifier.decimate_type = decimate_type
    modifier.ratio = ratio
    return modifier


def modifier_stack(obj):
    """Return the modifier stack as a list of ``{name, type, index}`` dicts."""
    _require_object(obj)
    return [
        {"index": index, "name": modifier.name, "type": modifier.type}
        for index, modifier in enumerate(obj.modifiers)
    ]


def move_modifier(obj, modifier_name, index):
    """Move a modifier to ``index`` in the evaluation stack."""
    _require_object(obj)
    modifier = obj.modifiers.get(modifier_name)
    if modifier is None:
        raise ValueError("modifier {!r} not found on {}".format(modifier_name, obj.name))
    index = int(index)
    if index < 0 or index >= len(obj.modifiers):
        raise ValueError("index must be between 0 and {}".format(len(obj.modifiers) - 1))
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    result = bpy.ops.object.modifier_move_to_index(modifier=modifier_name, index=index)
    if "FINISHED" not in result:
        raise RuntimeError("modifier move failed: {}".format(result))
    bpy.context.view_layer.update()
    return obj


def apply_modifier(obj, modifier_name):
    """Safely apply one modifier and return the object.

    Ensures object mode, selection and an active object before invoking the
    operator. Raises ``ValueError`` if the modifier does not exist.
    """
    _require_object(obj)
    modifier = obj.modifiers.get(modifier_name)
    if modifier is None:
        raise ValueError("modifier {!r} not found on {}".format(modifier_name, obj.name))
    if bpy.context.object is not None and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    result = bpy.ops.object.modifier_apply(modifier=modifier_name)
    if "FINISHED" not in result:
        raise RuntimeError("modifier apply failed: {}".format(result))
    bpy.context.view_layer.update()
    return obj


def apply_all_modifiers(obj):
    """Apply the whole modifier stack in its current evaluation order."""
    _require_object(obj)
    for name in [modifier.name for modifier in obj.modifiers]:
        apply_modifier(obj, name)
    return obj


def evaluated_mesh_info(obj):
    """Measure the evaluated (modifier-applied) mesh without applying it.

    Returns vertex/face counts and signed volume. The temporary mesh datablock is
    removed before returning.
    """
    _require_object(obj)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = bpy.data.meshes.new_from_object(evaluated, depsgraph=depsgraph)
    try:
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            return {
                "vertices": len(bm.verts),
                "edges": len(bm.edges),
                "faces": len(bm.faces),
                "signed_volume": bm.calc_volume(signed=True),
            }
        finally:
            bm.free()
    finally:
        bpy.data.meshes.remove(mesh)


def create_modifiers_demo():
    """Create examples that use array, mirror, solidify and subdivision."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from primitives import create_cube, create_plane

    array_obj = create_cube("DemoArray", size=0.5, location=(-3.0, 0.0, 0.0))
    add_array_modifier(array_obj, count=4, relative_offset=(1.5, 0.0, 0.0))
    apply_all_modifiers(array_obj)

    mirror_obj = create_cube("DemoMirror", size=0.5, location=(0.0, 0.0, 0.0))
    mirror_obj.data.transform(Matrix.Translation((0.75, 0.0, 0.0)))
    add_mirror_modifier(mirror_obj, axis="X")
    apply_all_modifiers(mirror_obj)

    solidify_obj = create_plane("DemoSolidify", size=1.0, location=(2.0, 0.0, 0.0))
    add_solidify_modifier(solidify_obj, thickness=0.08)
    apply_all_modifiers(solidify_obj)

    subsurf_obj = create_cube("DemoSubdiv", size=1.0, location=(3.5, 0.0, 0.0))
    add_subsurf_modifier(subsurf_obj, levels=1, render_levels=2)
    apply_all_modifiers(subsurf_obj)

    return {
        "array": array_obj,
        "mirror": mirror_obj,
        "solidify": solidify_obj,
        "subdivision": subsurf_obj,
    }


if __name__ == "__main__":
    created = create_modifiers_demo()
    print("Modifiers demonstration:")
    for label, obj in created.items():
        info = evaluated_mesh_info(obj)
        print(
            "  {:12s} name={:18s} verts={:4d} faces={:4d} modifiers={}".format(
                label, obj.name, info["vertices"], info["faces"], len(obj.modifiers)
            )
        )
