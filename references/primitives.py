"""Reliable primitive-object creation for Blender 4.5.

All functions return the created ``bpy.types.Object`` and leave it selected and
active. Dimensions are expressed in meters. Operators are used because they
provide correct default topology for the built-in primitives; the surrounding
validation makes invalid parameters fail early and explicitly.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/primitives.py
"""

import math

import bpy


def _require_positive(name, value):
    value = float(value)
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError("{} must be a finite positive number, got {!r}".format(name, value))
    return value


def _require_vertices(vertices, minimum=3):
    vertices = int(vertices)
    if vertices < minimum:
        raise ValueError("vertices must be >= {}, got {}".format(minimum, vertices))
    return vertices


def _finish(obj, name):
    obj.name = name
    obj.data.name = "{}Mesh".format(name)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    return obj


def create_cube(name="Cube", size=1.0, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0)):
    """Create a cube with equal edge length ``size`` (default 1 m)."""
    size = _require_positive("size", size)
    bpy.ops.mesh.primitive_cube_add(size=size, location=location, rotation=rotation)
    return _finish(bpy.context.object, name)


def create_box(name="Box", dimensions=(1.0, 1.0, 1.0), location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0)):
    """Create a rectangular box with explicit ``dimensions`` (X, Y, Z) in meters.

    The scale is applied to the mesh so ``obj.dimensions`` equals ``dimensions``
    while ``obj.scale`` remains (1, 1, 1). This avoids hidden, non-uniform object
    scale in later modifiers and exports.
    """
    if len(dimensions) != 3:
        raise ValueError("dimensions must contain three values")
    dims = tuple(_require_positive("dimensions[{}]".format(i), v) for i, v in enumerate(dimensions))
    obj = create_cube(name=name, size=1.0, location=location, rotation=rotation)
    obj.dimensions = dims
    bpy.context.view_layer.update()
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bpy.context.view_layer.update()
    return obj


def create_cylinder(
    name="Cylinder",
    radius=0.5,
    depth=1.0,
    vertices=32,
    location=(0.0, 0.0, 0.0),
    rotation=(0.0, 0.0, 0.0),
    cap_ends=True,
):
    """Create a capped cylinder aligned to local Z.

    ``vertices`` controls the radial segment count. A value below 3 is invalid.
    """
    radius = _require_positive("radius", radius)
    depth = _require_positive("depth", depth)
    vertices = _require_vertices(vertices)
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices,
        radius=radius,
        depth=depth,
        end_fill_type="NGON" if cap_ends else "NOTHING",
        location=location,
        rotation=rotation,
    )
    return _finish(bpy.context.object, name)


def create_cone(
    name="Cone",
    radius1=0.5,
    radius2=0.0,
    depth=1.0,
    vertices=32,
    location=(0.0, 0.0, 0.0),
    rotation=(0.0, 0.0, 0.0),
):
    """Create a cone or truncated cone aligned to local Z.

    ``radius1`` is the bottom radius, ``radius2`` the top radius. ``radius2=0``
    produces a pointed cone; a positive value produces a frustum. At least one
    radius must be positive.
    """
    radius1 = float(radius1)
    radius2 = float(radius2)
    depth = _require_positive("depth", depth)
    vertices = _require_vertices(vertices)
    if radius1 < 0.0 or radius2 < 0.0:
        raise ValueError("cone radii must be non-negative")
    if radius1 == 0.0 and radius2 == 0.0:
        raise ValueError("at least one cone radius must be positive")
    bpy.ops.mesh.primitive_cone_add(
        vertices=vertices,
        radius1=radius1,
        radius2=radius2,
        depth=depth,
        location=location,
        rotation=rotation,
    )
    return _finish(bpy.context.object, name)


def create_uv_sphere(name="UVSphere", radius=0.5, segments=32, ring_count=16, location=(0.0, 0.0, 0.0)):
    """Create a UV sphere.

    ``segments`` is the longitude count (>= 3) and ``ring_count`` the latitude
    ring count (>= 2). Triangle/vertex cost is roughly proportional to their
    product, so keep both modest for game assets.
    """
    radius = _require_positive("radius", radius)
    segments = _require_vertices(segments)
    ring_count = int(ring_count)
    if ring_count < 2:
        raise ValueError("ring_count must be >= 2")
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=segments, ring_count=ring_count, radius=radius, location=location
    )
    return _finish(bpy.context.object, name)


def create_icosphere(name="Icosphere", radius=0.5, subdivisions=2, location=(0.0, 0.0, 0.0)):
    """Create an evenly distributed icosphere.

    ``subdivisions`` of 1-3 is a practical range; higher values multiply the
    triangle count by four per level. ``subdivisions=0`` gives the base 20-face
    icosahedron.
    """
    radius = _require_positive("radius", radius)
    subdivisions = int(subdivisions)
    if subdivisions < 0 or subdivisions > 5:
        raise ValueError("subdivisions must be between 0 and 5")
    bpy.ops.mesh.primitive_ico_sphere_add(
        subdivisions=subdivisions, radius=radius, location=location
    )
    return _finish(bpy.context.object, name)


def create_torus(
    name="Torus",
    major_radius=1.0,
    minor_radius=0.25,
    major_segments=48,
    minor_segments=12,
    location=(0.0, 0.0, 0.0),
    rotation=(0.0, 0.0, 0.0),
):
    """Create a torus in the local XY plane.

    ``major_segments`` is the ring count around the hole (>= 3) and
    ``minor_segments`` the tube count (>= 3). Overall X/Y size is
    ``2 * (major_radius + minor_radius)``; overall Z size is
    ``2 * minor_radius``.
    """
    major_radius = _require_positive("major_radius", major_radius)
    minor_radius = _require_positive("minor_radius", minor_radius)
    if minor_radius >= major_radius:
        raise ValueError("minor_radius must be smaller than major_radius")
    major_segments = _require_vertices(major_segments)
    minor_segments = _require_vertices(minor_segments)
    bpy.ops.mesh.primitive_torus_add(
        major_radius=major_radius,
        minor_radius=minor_radius,
        major_segments=major_segments,
        minor_segments=minor_segments,
        location=location,
        rotation=rotation,
    )
    return _finish(bpy.context.object, name)


def create_plane(name="Plane", size=1.0, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0)):
    """Create a single-quad plane in the local XY plane."""
    size = _require_positive("size", size)
    bpy.ops.mesh.primitive_plane_add(size=size, location=location, rotation=rotation)
    return _finish(bpy.context.object, name)


def create_primitives_demo():
    """Create one of every primitive and return them in a name->object dict."""
    objects = {
        "cube": create_cube("DemoCube", size=1.0, location=(-4.0, 0.0, 0.0)),
        "box": create_box("DemoBox", dimensions=(2.0, 1.0, 0.5), location=(-2.0, 0.0, 0.0)),
        "cylinder": create_cylinder("DemoCylinder", radius=0.4, depth=1.2, vertices=24, location=(0.0, 0.0, 0.0)),
        "frustum": create_cone("DemoFrustum", radius1=0.5, radius2=0.25, depth=1.0, vertices=24, location=(2.0, 0.0, 0.0)),
        "cone": create_cone("DemoCone", radius1=0.5, radius2=0.0, depth=1.0, vertices=24, location=(4.0, 0.0, 0.0)),
        "uv_sphere": create_uv_sphere("DemoUVSphere", radius=0.5, segments=16, ring_count=8, location=(-4.0, 2.0, 0.0)),
        "icosphere": create_icosphere("DemoIcoSphere", radius=0.5, subdivisions=2, location=(-2.0, 2.0, 0.0)),
        "torus": create_torus("DemoTorus", major_radius=0.6, minor_radius=0.15, major_segments=24, minor_segments=8, location=(0.0, 2.0, 0.0)),
        "plane": create_plane("DemoPlane", size=1.5, location=(2.0, 2.0, 0.0)),
    }
    return objects


if __name__ == "__main__":
    created = create_primitives_demo()
    print("Primitive demonstration objects:")
    for label, obj in created.items():
        print(
            "  {:10s} name={:18s} verts={:5d} dims=({:.3f}, {:.3f}, {:.3f})".format(
                label,
                obj.name,
                len(obj.data.vertices),
                obj.dimensions.x,
                obj.dimensions.y,
                obj.dimensions.z,
            )
        )
