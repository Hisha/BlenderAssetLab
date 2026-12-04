"""Object transformations, parenting, origins and world-space bounds.

Key ideas demonstrated here:

* Blender stores object location/rotation/scale separately from mesh vertices.
* ``obj.matrix_world`` is the final object-to-world transform and includes
  parenting. ``obj.matrix_local`` is relative to the parent.
* Applying transforms bakes location/rotation/scale into the mesh and resets the
  object transform; this is usually desirable before export or Boolean work.
* Bounding boxes are returned in world space, so parents and rotations are taken
  into account.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/transformations.py
"""

import math

import bpy
from mathutils import Euler, Matrix, Vector


def _vector(value, label):
    vector = Vector(value)
    if not all(math.isfinite(component) for component in vector):
        raise ValueError("{} must contain finite values".format(label))
    return vector


def translate_object(obj, offset, relative=True):
    """Translate an object by ``offset`` in its parent space.

    With ``relative=False`` the location is set exactly. For world-space moves of
    parented objects use ``set_world_location`` or adjust ``matrix_world``.
    """
    offset = _vector(offset, "offset")
    obj.location = obj.location + offset if relative else offset
    bpy.context.view_layer.update()
    return obj


def rotate_object(obj, euler, mode="XYZ", relative=True):
    """Rotate an object by Euler angles in radians.

    ``relative=True`` composes the delta onto the current object rotation (using
    the current rotation order). ``relative=False`` replaces the rotation and
    sets ``rotation_mode`` to ``mode``.
    """
    angles = _vector(euler, "euler")
    delta = Euler(angles, mode)
    if relative:
        current = obj.rotation_euler.copy()
        combined = current.to_matrix() @ delta.to_matrix()
        obj.rotation_euler = combined.to_euler(current.order)
    else:
        obj.rotation_mode = mode
        obj.rotation_euler = delta
    bpy.context.view_layer.update()
    return obj


def scale_object(obj, factor, relative=True):
    """Scale an object. ``factor`` may be a scalar or a three-component vector."""
    if isinstance(factor, (int, float)):
        factor = (float(factor),) * 3
    factor = _vector(factor, "factor")
    if any(component == 0.0 for component in factor):
        raise ValueError("scale factors must be non-zero")
    obj.scale = Vector(
        (obj.scale[i] * factor[i] for i in range(3))
    ) if relative else factor
    bpy.context.view_layer.update()
    return obj


def set_world_location(obj, location):
    """Set the world-space translation of an object, preserving rotation/scale."""
    location = _vector(location, "location")
    matrix = obj.matrix_world.copy()
    matrix.translation = location
    obj.matrix_world = matrix
    bpy.context.view_layer.update()
    return obj


def apply_transforms(obj, location=True, rotation=True, scale=True):
    """Bake object transforms into mesh/curve data via ``transform_apply``.

    The object must be selectable and active. Applying location moves the mesh
    so the object origin returns to the world origin; applying rotation/scale
    bakes those values into the geometry. Modifier results are not applied.
    """
    if obj.type not in {"MESH", "CURVE", "SURFACE", "META", "FONT"}:
        raise TypeError("apply_transforms supports editable geometry objects")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(
        location=bool(location), rotation=bool(rotation), scale=bool(scale)
    )
    bpy.context.view_layer.update()
    return obj


def set_origin(obj, point=None, center="BOUNDS"):
    """Move an object's origin without moving its geometry in world space.

    If ``point`` is given the origin is placed at that world-space point using the
    3D cursor. Otherwise ``center`` selects the geometry center type accepted by
    ``bpy.ops.object.origin_set`` (``BOUNDS``, ``MEDIAN`` or ``CENTER``).
    """
    scene = bpy.context.scene
    saved_cursor = scene.cursor.location.copy()
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    try:
        if point is not None:
            scene.cursor.location = _vector(point, "point")
            bpy.ops.object.origin_set(type="ORIGIN_CURSOR", center=center)
        else:
            bpy.ops.object.origin_set(type="ORIGIN_GEOMETRY", center=center)
    finally:
        scene.cursor.location = saved_cursor
    bpy.context.view_layer.update()
    return obj


def parent_objects(children, parent, keep_transform=True):
    """Parent one or more objects to ``parent``.

    ``keep_transform=True`` preserves each child's world matrix by setting the
    parent inverse. The parent itself is never modified.
    """
    if isinstance(children, bpy.types.Object):
        children = [children]
    children = list(children)
    world_matrices = {child.name: child.matrix_world.copy() for child in children}
    for child in children:
        if child == parent:
            raise ValueError("an object cannot be parented to itself")
        child.parent = parent
        if keep_transform:
            child.matrix_world = world_matrices[child.name]
        else:
            child.matrix_parent_inverse = Matrix.Identity(4)
    bpy.context.view_layer.update()
    return children


def clear_parent(obj, keep_transform=True):
    """Remove ``obj`` from its parent, optionally preserving its world matrix."""
    world = obj.matrix_world.copy()
    obj.parent = None
    if keep_transform:
        obj.matrix_world = world
    else:
        obj.matrix_parent_inverse = Matrix.Identity(4)
    bpy.context.view_layer.update()
    return obj


def world_bounds(obj):
    """Return ``(minimum, maximum)`` world-space corners of an object's bounds.

    Evaluated objects are used so modifier results are included when available.
    """
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    corners = [evaluated.matrix_world @ Vector(corner) for corner in evaluated.bound_box]
    minimum = Vector((min(c[i] for c in corners) for i in range(3)))
    maximum = Vector((max(c[i] for c in corners) for i in range(3)))
    return minimum, maximum


def world_bounds_multiple(objects):
    """Return combined world-space bounds for an iterable of objects."""
    objects = list(objects)
    if not objects:
        raise ValueError("objects must not be empty")
    bounds = [world_bounds(obj) for obj in objects]
    minimum = Vector((min(b[0][i] for b in bounds) for i in range(3)))
    maximum = Vector((max(b[1][i] for b in bounds) for i in range(3)))
    return minimum, maximum


def bounding_box_dimensions(obj):
    """Return the world-space bounding-box size as a ``Vector``."""
    minimum, maximum = world_bounds(obj)
    return maximum - minimum


def bounding_box_center(obj):
    """Return the world-space bounding-box center as a ``Vector``."""
    minimum, maximum = world_bounds(obj)
    return (minimum + maximum) * 0.5


def align_object_to_vector(obj, direction, track_axis="Z", up_axis="Y"):
    """Orient an object so its local ``track_axis`` points along ``direction``.

    This is the standard reliable aiming method: ``Vector.to_track_quat`` maps the
    requested local axis to the supplied world direction and keeps ``up_axis`` as
    the roll reference. It is used for cameras, lights, pipes and structural
    beams. The direction must be non-zero.
    """
    direction = _vector(direction, "direction")
    if direction.length < 1e-9:
        raise ValueError("direction must be non-zero")
    direction.normalize()
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = direction.to_track_quat(track_axis, up_axis)
    bpy.context.view_layer.update()
    return obj


def local_to_world(obj, point):
    """Convert a local-space point to world space."""
    return obj.matrix_world @ _vector(point, "point")


def world_to_local(obj, point):
    """Convert a world-space point to object-local space."""
    return obj.matrix_world.inverted() @ _vector(point, "point")


def create_transformations_demo():
    """Create a parented pair and return the objects for inspection."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from primitives import create_box

    parent = create_box("DemoParent", dimensions=(0.5, 0.5, 0.5), location=(0.0, 0.0, 0.0))
    child = create_box("DemoChild", dimensions=(1.0, 1.0, 1.0), location=(2.0, 0.0, 0.0))
    parent_objects([child], parent, keep_transform=True)
    translate_object(parent, (0.0, 1.0, 0.0))
    align_object_to_vector(child, (1.0, 1.0, 0.0))
    return {"parent": parent, "child": child}


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from primitives import create_box

    demo = create_transformations_demo()
    box = create_box("DemoApply", dimensions=(1.0, 2.0, 0.5), location=(1.0, 2.0, 3.0))
    translate_object(box, (1.0, 0.0, 0.0))
    rotate_object(box, (0.0, 0.0, math.radians(45.0)))
    scale_object(box, (1.0, 1.5, 1.0))
    minimum, maximum = world_bounds(box)
    print("Transformations demonstration:")
    print("  parent world location:", tuple(round(v, 3) for v in demo["parent"].matrix_world.translation))
    print("  child world location: ", tuple(round(v, 3) for v in demo["child"].matrix_world.translation))
    print("  transformed box min:  ", tuple(round(v, 3) for v in minimum))
    print("  transformed box max:  ", tuple(round(v, 3) for v in maximum))
    apply_transforms(box)
    print("  after apply location: ", tuple(round(v, 3) for v in box.location))
