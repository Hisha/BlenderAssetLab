"""UV layer creation, explicit coordinates, projections and automatic unwrap.

UV data lives on mesh loops, not vertices: a vertex shared by several faces can
have a different UV per face. The helpers here iterate ``mesh.loops`` and write
one coordinate per loop.

Planar and cylindrical projections are simple analytic mappings. They do not cut
seams, so a cylindrical projection has a visible discontinuity where the angle
wraps from +pi to -pi. Use ``auto_unwrap`` (which splits the mesh into
projection islands automatically) when a continuous, low-distortion layout is
needed.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/uv_mapping.py
"""

import math
from pathlib import Path
import sys

import bpy


def _require_mesh(obj):
    if not hasattr(obj, "type") or obj.type != "MESH":
        raise TypeError("UV operations require a mesh object")
    return obj


def _require_finite_uv(u, v):
    if not (math.isfinite(float(u)) and math.isfinite(float(v))):
        raise ValueError("UV coordinates must be finite")


def create_uv_layer(obj, name="UVMap"):
    """Create (or return an existing) UV layer and make it active.

    Every mesh can hold multiple UV maps. New layers start with zeroed UVs; use
    ``set_uv_coordinates``, a projection helper or ``auto_unwrap`` to fill them.
    """
    _require_mesh(obj)
    if not name:
        raise ValueError("UV layer name must not be empty")
    layer = obj.data.uv_layers.get(name)
    if layer is None:
        layer = obj.data.uv_layers.new(name=name)
    layer.active = True
    obj.data.update()
    return layer


def get_uv_layer(obj, name=None):
    """Return a UV layer by name, or the active layer when ``name`` is None."""
    _require_mesh(obj)
    mesh = obj.data
    if name is None:
        layer = mesh.uv_layers.active
        if layer is None:
            raise ValueError("mesh {!r} has no active UV layer".format(obj.name))
        return layer
    layer = mesh.uv_layers.get(name)
    if layer is None:
        raise ValueError("mesh {!r} has no UV layer {!r}".format(obj.name, name))
    return layer


def set_uv_coordinates(obj, uvs, layer_name=None):
    """Assign explicit UVs, one ``(u, v)`` pair per mesh loop.

    A flat sequence of ``2 * len(mesh.loops)`` numbers is also accepted. The
    operation is atomic: all coordinates are validated before any are written.
    """
    _require_mesh(obj)
    layer = get_uv_layer(obj, layer_name)
    mesh = obj.data
    loop_count = len(mesh.loops)
    if len(uvs) == loop_count * 2 and all(not hasattr(item, "__len__") for item in uvs):
        pairs = [(uvs[index], uvs[index + 1]) for index in range(0, len(uvs), 2)]
    else:
        pairs = []
        for index, item in enumerate(uvs):
            try:
                u, v = item
            except (TypeError, ValueError):
                raise ValueError("uvs[{}] must be a (u, v) pair".format(index))
            pairs.append((u, v))
    if len(pairs) != loop_count:
        raise ValueError(
            "expected {} UV pairs (one per loop), got {}".format(loop_count, len(pairs))
        )
    flat = []
    for index, (u, v) in enumerate(pairs):
        u = float(u)
        v = float(v)
        try:
            _require_finite_uv(u, v)
        except ValueError:
            raise ValueError("uvs[{}] contains a non-finite coordinate".format(index))
        flat.extend((u, v))
    layer.data.foreach_set("uv", flat)
    mesh.update()
    return layer


def _projected_extent(values):
    minimum = min(values)
    maximum = max(values)
    span = maximum - minimum
    if not math.isfinite(span):
        raise ValueError("projected coordinates are not finite")
    if span <= 1e-12:
        span = 1.0
    return minimum, span


def planar_project(obj, axis="Z", layer_name=None, scale=1.0, offset=(0.0, 0.0)):
    """Project mesh coordinates onto a plane and normalize to the UV square.

    ``axis='Z'`` maps (x, y), ``'Y'`` maps (x, z), and ``'X'`` maps (y, z). The
    result uses the mesh's local coordinates and is normalized to [0, 1] before
    ``scale`` and ``offset`` are applied. This is useful for flat panels and
    quick procedural layouts, not for arbitrary curved surfaces.
    """
    _require_mesh(obj)
    axis = axis.upper()
    if axis not in {"X", "Y", "Z"}:
        raise ValueError("axis must be X, Y or Z")
    scale = float(scale)
    if not math.isfinite(scale) or scale <= 0.0:
        raise ValueError("scale must be finite and positive")
    if len(offset) != 2:
        raise ValueError("offset must contain two values")
    offset = (float(offset[0]), float(offset[1]))
    _require_finite_uv(*offset)
    layer = get_uv_layer(obj, layer_name)
    mesh = obj.data
    axis_index = {"X": 0, "Y": 1, "Z": 2}[axis]
    remaining = [index for index in range(3) if index != axis_index]
    coordinates = [tuple(vertex.co) for vertex in mesh.vertices]
    us = [coordinate[remaining[0]] for coordinate in coordinates]
    vs = [coordinate[remaining[1]] for coordinate in coordinates]
    u_min, u_span = _projected_extent(us)
    v_min, v_span = _projected_extent(vs)
    flat = []
    for loop in mesh.loops:
        coordinate = coordinates[loop.vertex_index]
        u = ((coordinate[remaining[0]] - u_min) / u_span) * scale + offset[0]
        v = ((coordinate[remaining[1]] - v_min) / v_span) * scale + offset[1]
        flat.extend((u, v))
    layer.data.foreach_set("uv", flat)
    mesh.update()
    return layer


def _cylindrical_coordinates(coordinate, axis_index):
    if axis_index == 2:
        radial = (coordinate[0], coordinate[1])
        height = coordinate[2]
    elif axis_index == 1:
        radial = (coordinate[0], coordinate[2])
        height = coordinate[1]
    else:
        radial = (coordinate[1], coordinate[2])
        height = coordinate[0]
    return math.atan2(radial[1], radial[0]), height


def cylindrical_project(obj, axis="Z", layer_name=None, scale=1.0, offset=(0.0, 0.0)):
    """Wrap mesh coordinates around ``axis`` into UV space.

    ``u`` is the normalized angle around the axis and ``v`` is the normalized
    position along it. ``scale`` and ``offset`` are applied after normalization.
    The angle wraps at one seam; this function does not split the seam, so
    triangles crossing it may stretch across the UV square.
    """
    _require_mesh(obj)
    axis = axis.upper()
    if axis not in {"X", "Y", "Z"}:
        raise ValueError("axis must be X, Y or Z")
    scale = float(scale)
    if not math.isfinite(scale) or scale <= 0.0:
        raise ValueError("scale must be finite and positive")
    if len(offset) != 2:
        raise ValueError("offset must contain two values")
    offset = (float(offset[0]), float(offset[1]))
    _require_finite_uv(*offset)
    layer = get_uv_layer(obj, layer_name)
    mesh = obj.data
    axis_index = {"X": 0, "Y": 1, "Z": 2}[axis]
    coordinates = [tuple(vertex.co) for vertex in mesh.vertices]
    pairs = [_cylindrical_coordinates(coordinate, axis_index) for coordinate in coordinates]
    heights = [height for _, height in pairs]
    v_min, v_span = _projected_extent(heights)
    flat = []
    for loop in mesh.loops:
        angle, height = pairs[loop.vertex_index]
        u = (angle / (2.0 * math.pi) + 0.5) * scale + offset[0]
        v = ((height - v_min) / v_span) * scale + offset[1]
        flat.extend((u, v))
    layer.data.foreach_set("uv", flat)
    mesh.update()
    return layer


def auto_unwrap(obj, layer_name=None, angle_limit=math.radians(66.0), margin=0.001, correct_aspect=True):
    """Automatically unwrap a mesh with Blender's Smart UV Project operator.

    This enters edit mode, selects every face, runs ``bpy.ops.uv.smart_project``
    and returns to object mode. Smart UV Project splits the mesh into islands and
    projects each group of faces along its best-fitting axis, so it works on
    closed curved meshes without hand-marked seams. ``angle_limit`` is the
    maximum angle (radians) between faces that stay in one island. ``margin`` is
    the gap between islands in UV units. Returns the UV statistics dictionary.
    """
    _require_mesh(obj)
    angle_limit = float(angle_limit)
    if not math.isfinite(angle_limit) or not 0.0 < angle_limit < math.pi:
        raise ValueError("angle_limit must be finite and between 0 and pi")
    margin = float(margin)
    if not math.isfinite(margin) or margin < 0.0:
        raise ValueError("margin must be finite and non-negative")
    layer = get_uv_layer(obj, layer_name) if layer_name else get_uv_layer(obj)
    layer.active = True
    if obj.name not in bpy.context.view_layer.objects:
        raise ValueError("object must be linked into the current view layer")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(
            angle_limit=angle_limit,
            island_margin=margin,
            correct_aspect=bool(correct_aspect),
        )
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    obj.data.update()
    report = uv_report(obj, layer.name)
    if report["non_finite"]:
        raise ValueError("automatic unwrap produced non-finite UV coordinates")
    return report


def uv_report(obj, layer_name=None):
    """Return measured UV statistics for a layer.

    Includes loop count, finite/non-finite counts, coordinate ranges and the
    number of coordinates outside [0, 1]. Raises ``ValueError`` if the layer is
    missing or its loop count does not match the mesh.
    """
    _require_mesh(obj)
    layer = get_uv_layer(obj, layer_name)
    points = [tuple(item.uv) for item in layer.data]
    if len(points) != len(obj.data.loops):
        raise ValueError(
            "UV layer has {} loops but mesh has {}".format(len(points), len(obj.data.loops))
        )
    non_finite = sum(
        1 for u, v in points if not (math.isfinite(u) and math.isfinite(v))
    )
    finite_points = [(u, v) for u, v in points if math.isfinite(u) and math.isfinite(v)]
    if finite_points:
        us = [u for u, _ in finite_points]
        vs = [v for _, v in finite_points]
        bounds = {
            "u_min": min(us),
            "u_max": max(us),
            "v_min": min(vs),
            "v_max": max(vs),
        }
    else:
        bounds = {"u_min": None, "u_max": None, "v_min": None, "v_max": None}
    outside_unit = sum(
        1 for u, v in finite_points if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0)
    )
    return {
        "layer": layer.name,
        "loops": len(points),
        "vertices": len(obj.data.vertices),
        "polygons": len(obj.data.polygons),
        "non_finite": non_finite,
        "outside_unit_square": outside_unit,
        "bounds": bounds,
    }


def validate_uvs(obj, layer_name=None, require_unit_square=False):
    """Validate UV coordinates and raise ``ValueError`` on failure.

    By default only finite coordinates and a matching loop count are required.
    With ``require_unit_square=True`` every UV must also lie in [0, 1]. Returns
    the report from ``uv_report``.
    """
    report = uv_report(obj, layer_name)
    if report["non_finite"]:
        raise ValueError(
            "UV layer {!r} has {} non-finite coordinates".format(
                report["layer"], report["non_finite"]
            )
        )
    if require_unit_square and report["outside_unit_square"]:
        raise ValueError(
            "UV layer {!r} has {} coordinates outside [0, 1]".format(
                report["layer"], report["outside_unit_square"]
            )
        )
    return report


def create_uv_demo():
    """Create a cube, cylinder and sphere showing each UV workflow."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from primitives import create_cube, create_cylinder, create_uv_sphere

    cube = create_cube("DemoUVCube", size=2.0, location=(-3.0, 0.0, 1.0))
    planar_layer = create_uv_layer(cube, "PlanarUV")
    planar_project(cube, axis="Z", layer_name=planar_layer.name)

    cylinder = create_cylinder(
        "DemoUVCylinder", radius=1.0, depth=2.0, vertices=24, location=(0.0, 0.0, 1.0)
    )
    cylindrical_layer = create_uv_layer(cylinder, "CylindricalUV")
    cylindrical_project(cylinder, axis="Z", layer_name=cylindrical_layer.name)

    sphere = create_uv_sphere(
        "DemoUVSphere", radius=1.0, segments=32, ring_count=16, location=(3.0, 0.0, 1.0)
    )
    unwrap_layer = create_uv_layer(sphere, "UnwrapUV")
    auto_unwrap(sphere, layer_name=unwrap_layer.name)
    return {"cube": cube, "cylinder": cylinder, "sphere": sphere}


if __name__ == "__main__":
    demo = create_uv_demo()
    print("UV mapping demonstration:")
    for label, obj in demo.items():
        for layer in obj.data.uv_layers:
            report = uv_report(obj, layer.name)
            bounds = report["bounds"]
            print(
                "  {:8s} name={:16s} layer={:14s} loops={:4d} finite={} u=[{:.2f},{:.2f}] v=[{:.2f},{:.2f}]".format(
                    label,
                    obj.name,
                    layer.name,
                    report["loops"],
                    report["non_finite"] == 0,
                    bounds["u_min"],
                    bounds["u_max"],
                    bounds["v_min"],
                    bounds["v_max"],
                )
            )
