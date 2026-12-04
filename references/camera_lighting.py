"""Cameras, lights, world background and automatic object framing.

Camera and light aiming uses ``Vector.to_track_quat('-Z', 'Y')``: Blender cameras
and lights point along their local -Z axis. This is more reliable than guessing
Euler angles, and it works for any viewing direction.

``frame_objects`` uses world-space bounds (not ``object.dimensions``) so rotated,
scaled and nested objects are framed correctly. Perspective framing fits a
bounding sphere into the smaller field of view; orthographic framing accounts for
the render aspect ratio.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/camera_lighting.py
"""

import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def _require_object(obj, label="object"):
    if not hasattr(obj, "type"):
        raise TypeError("{} must be a Blender object".format(label))
    return obj


def _require_color(color):
    values = [float(value) for value in color]
    if len(values) == 3:
        values.append(1.0)
    if len(values) != 4:
        raise ValueError("color must have three or four components")
    if not all(math.isfinite(value) for value in values):
        raise ValueError("color contains a non-finite component")
    if not all(0.0 <= value <= 1.0 for value in values):
        raise ValueError("color components must be between 0 and 1")
    return tuple(values)


def _finite_vector(value, label):
    vector = Vector(tuple(float(component) for component in value))
    if not all(math.isfinite(component) for component in vector):
        raise ValueError("{} contains a non-finite component".format(label))
    return vector


def look_at(obj, target):
    """Rotate ``obj`` so its local -Z axis points at ``target``.

    Works for cameras and lights. ``obj.location`` is unchanged. The object's
    local Y axis becomes its up direction.
    """
    _require_object(obj)
    target = _finite_vector(target, "target")
    # A just-created or just-moved object may not have an updated matrix_world
    # yet; update before reading its translation.
    bpy.context.view_layer.update()
    direction = target - obj.matrix_world.translation
    if direction.length < 1e-9:
        raise ValueError("target must differ from the object location")
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = direction.normalized().to_track_quat("-Z", "Y")
    bpy.context.view_layer.update()
    return obj


def world_space_bounds(objects):
    """Return the combined world-space bounds of mesh objects.

    Returns ``{"min", "max", "center", "size", "radius"}``. ``radius`` is the
    bounding-sphere radius (half the box diagonal). Every ``bound_box`` corner is
    transformed by ``matrix_world``, so object rotation and scale are included.
    """
    objects = list(objects or [])
    if not objects:
        raise ValueError("objects must contain at least one object")
    corners = []
    for obj in objects:
        _require_object(obj)
        if obj.type != "MESH":
            raise TypeError("world_space_bounds requires mesh objects")
        if len(obj.bound_box) == 0:
            raise ValueError("object {!r} has no bounding box".format(obj.name))
        corners.extend(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)
    minimum = Vector(
        min(corner[axis] for corner in corners) for axis in range(3)
    )
    maximum = Vector(
        max(corner[axis] for corner in corners) for axis in range(3)
    )
    center = (minimum + maximum) * 0.5
    size = maximum - minimum
    return {
        "min": tuple(minimum),
        "max": tuple(maximum),
        "center": tuple(center),
        "size": tuple(size),
        "radius": size.length * 0.5,
    }


def create_camera(
    name="Camera",
    location=(7.0, -7.0, 5.0),
    target=None,
    lens=50.0,
    camera_type="PERSP",
    ortho_scale=10.0,
    clip_start=0.1,
    clip_end=1000.0,
):
    """Create a camera object.

    ``lens`` is the focal length in millimetres for perspective cameras.
    ``ortho_scale`` is the visible width in metres for orthographic cameras.
    ``target`` aims the camera when provided. Clipping values must be positive
    and ``clip_start`` smaller than ``clip_end``.
    """
    if camera_type not in {"PERSP", "ORTHO"}:
        raise ValueError("camera_type must be PERSP or ORTHO")
    lens = float(lens)
    ortho_scale = float(ortho_scale)
    clip_start = float(clip_start)
    clip_end = float(clip_end)
    if not math.isfinite(lens) or lens <= 0.0:
        raise ValueError("lens must be finite and positive")
    if not math.isfinite(ortho_scale) or ortho_scale <= 0.0:
        raise ValueError("ortho_scale must be finite and positive")
    if not math.isfinite(clip_start) or not math.isfinite(clip_end):
        raise ValueError("clip distances must be finite")
    if clip_start <= 0.0 or clip_end <= clip_start:
        raise ValueError("clip_start must be positive and smaller than clip_end")
    data = bpy.data.cameras.new("{}Data".format(name))
    data.type = camera_type
    data.lens = lens
    data.ortho_scale = ortho_scale
    data.clip_start = clip_start
    data.clip_end = clip_end
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = _finite_vector(location, "location")
    if target is not None:
        look_at(obj, target)
    bpy.context.view_layer.update()
    return obj


def frame_objects(camera, objects, margin=1.2, direction=(1.0, -1.0, 0.6), aspect=None):
    """Place ``camera`` so all ``objects`` are visible.

    The camera is positioned along ``direction`` from the bounds center. For
    perspective cameras the distance fits a bounding sphere into the smaller
    field of view. For orthographic cameras ``ortho_scale`` is enlarged until the
    sphere fits both axes. ``margin`` greater than 1 adds padding. ``aspect`` is
    width/height; it defaults to the scene render aspect.
    """
    _require_object(camera, "camera")
    if camera.type != "CAMERA":
        raise TypeError("camera must be a camera object")
    margin = float(margin)
    if not math.isfinite(margin) or margin < 1.0:
        raise ValueError("margin must be finite and at least 1.0")
    if aspect is None:
        render = bpy.context.scene.render
        aspect = render.resolution_x / render.resolution_y
    aspect = float(aspect)
    if not math.isfinite(aspect) or aspect <= 0.0:
        raise ValueError("aspect must be finite and positive")

    bounds = world_space_bounds(objects)
    center = Vector(bounds["center"])
    radius = max(bounds["radius"], 1e-6)
    direction = _finite_vector(direction, "direction")
    if direction.length < 1e-9:
        raise ValueError("direction must be non-zero")
    direction.normalize()

    if camera.data.type == "ORTHO":
        # ortho_scale covers the horizontal axis. The vertical axis is
        # ortho_scale / aspect, so the wider requirement wins.
        camera.data.ortho_scale = 2.0 * radius * margin * max(1.0, aspect)
        distance = radius * margin + max(camera.data.clip_start * 2.0, radius * 2.0)
    else:
        half_horizontal = camera.data.angle * 0.5
        half_vertical = math.atan(math.tan(half_horizontal) / aspect)
        half_fov = min(half_horizontal, half_vertical)
        distance = radius * margin / math.sin(half_fov)
        # Keep the whole sphere inside the clip range.
        camera.data.clip_start = min(camera.data.clip_start, max(distance - radius * 1.5, 1e-3))
        camera.data.clip_end = max(camera.data.clip_end, distance + radius * 2.0)

    camera.location = center + direction * distance
    look_at(camera, center)
    bpy.context.view_layer.update()
    return camera


def set_scene_camera(camera):
    """Make ``camera`` the active scene camera."""
    _require_object(camera, "camera")
    if camera.type != "CAMERA":
        raise TypeError("set_scene_camera requires a camera object")
    bpy.context.scene.camera = camera
    return camera


def create_area_light(
    name="AreaLight",
    location=(3.0, -3.0, 4.0),
    target=(0.0, 0.0, 0.0),
    energy=500.0,
    size=2.0,
    color=(1.0, 1.0, 1.0),
    shape="SQUARE",
):
    """Create an area light aimed at ``target``.

    ``energy`` is radiant power in watts. ``size`` is the emitting square edge in
    metres (or the rectangle width when ``shape='RECTANGLE'``, in which case a
    ``size_y`` is required). Larger lights give softer shadows.
    """
    energy = float(energy)
    size = float(size)
    if not math.isfinite(energy) or energy < 0.0:
        raise ValueError("energy must be finite and non-negative")
    if not math.isfinite(size) or size <= 0.0:
        raise ValueError("size must be finite and positive")
    if shape not in {"SQUARE", "RECTANGLE", "DISK", "ELLIPSE"}:
        raise ValueError("shape must be SQUARE, RECTANGLE, DISK or ELLIPSE")
    color = _require_color(color)
    data = bpy.data.lights.new("{}Data".format(name), "AREA")
    data.energy = energy
    data.shape = shape
    data.size = size
    data.color = color[:3]
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = _finite_vector(location, "location")
    look_at(obj, target)
    return obj


def create_point_light(
    name="PointLight",
    location=(2.0, 2.0, 3.0),
    energy=100.0,
    radius=0.1,
    color=(1.0, 1.0, 1.0),
):
    """Create a point light. ``radius`` softens shadows (``shadow_soft_size``)."""
    energy = float(energy)
    radius = float(radius)
    if not math.isfinite(energy) or energy < 0.0:
        raise ValueError("energy must be finite and non-negative")
    if not math.isfinite(radius) or radius < 0.0:
        raise ValueError("radius must be finite and non-negative")
    color = _require_color(color)
    data = bpy.data.lights.new("{}Data".format(name), "POINT")
    data.energy = energy
    data.shadow_soft_size = radius
    data.color = color[:3]
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = _finite_vector(location, "location")
    bpy.context.view_layer.update()
    return obj


def create_sun_light(
    name="SunLight",
    location=(0.0, 0.0, 10.0),
    target=(0.0, 0.0, 0.0),
    energy=3.0,
    angle=math.radians(2.0),
    color=(1.0, 1.0, 1.0),
):
    """Create a sun light aimed at ``target``.

    ``energy`` is irradiance in W/m² (not watts; sun strength is independent of
    distance). ``angle`` is the angular diameter in radians: 0 gives hard shadows,
    larger values soften them.
    """
    energy = float(energy)
    angle = float(angle)
    if not math.isfinite(energy) or energy < 0.0:
        raise ValueError("energy must be finite and non-negative")
    if not math.isfinite(angle) or angle < 0.0:
        raise ValueError("angle must be finite and non-negative")
    color = _require_color(color)
    data = bpy.data.lights.new("{}Data".format(name), "SUN")
    data.energy = energy
    data.angle = angle
    data.color = color[:3]
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = _finite_vector(location, "location")
    look_at(obj, target)
    return obj


def configure_world(color=(0.05, 0.05, 0.06), strength=0.5):
    """Configure the scene world background and return the world.

    ``color`` is the background tint and ``strength`` its radiance multiplier.
    A small non-zero strength provides ambient fill light; strength 0 is a black
    background with no world illumination.
    """
    color = _require_color(color)
    strength = float(strength)
    if not math.isfinite(strength) or strength < 0.0:
        raise ValueError("strength must be finite and non-negative")
    world = bpy.context.scene.world
    if world is None:
        world = bpy.data.worlds.new("World")
        bpy.context.scene.world = world
    world.use_nodes = True
    background = next((node for node in world.node_tree.nodes if node.type == "BACKGROUND"), None)
    if background is None:
        background = world.node_tree.nodes.new("ShaderNodeBackground")
        output = next((node for node in world.node_tree.nodes if node.type == "OUTPUT_WORLD"), None)
        if output is None:
            output = world.node_tree.nodes.new("ShaderNodeOutputWorld")
        world.node_tree.links.new(background.outputs["Background"], output.inputs["Surface"])
    background.inputs["Color"].default_value = color
    background.inputs["Strength"].default_value = strength
    return world


def create_studio_lighting(target=(0.0, 0.0, 0.0), radius=4.0, energy_scale=1.0):
    """Create a general-purpose four-light studio setup.

    Returns ``{"key", "fill", "rim", "sun"}``. The key area light is brightest and
    off to one side; the fill softens shadows from the opposite side; the rim
    separates the subject from the background; the sun adds a consistent
    directional component. A dark grey world supplies minimal ambient fill.
    """
    target = _finite_vector(target, "target")
    radius = float(radius)
    energy_scale = float(energy_scale)
    if not math.isfinite(radius) or radius <= 0.0:
        raise ValueError("radius must be finite and positive")
    if not math.isfinite(energy_scale) or energy_scale < 0.0:
        raise ValueError("energy_scale must be finite and non-negative")
    configure_world(color=(0.04, 0.045, 0.055), strength=0.35)
    key = create_area_light(
        "StudioKey",
        location=target + Vector((radius * 1.2, -radius * 1.1, radius * 1.4)),
        target=target,
        energy=700.0 * energy_scale,
        size=radius * 0.8,
        color=(1.0, 0.96, 0.9),
    )
    fill = create_area_light(
        "StudioFill",
        location=target + Vector((-radius * 1.4, -radius * 0.8, radius * 0.6)),
        target=target,
        energy=220.0 * energy_scale,
        size=radius * 1.1,
        color=(0.85, 0.92, 1.0),
    )
    rim = create_area_light(
        "StudioRim",
        location=target + Vector((0.0, radius * 1.5, radius * 0.9)),
        target=target,
        energy=500.0 * energy_scale,
        size=radius * 0.5,
        color=(1.0, 0.9, 0.8),
    )
    sun = create_sun_light(
        "StudioSun",
        location=target + Vector((0.0, 0.0, radius * 2.0)),
        target=target + Vector((-radius * 0.5, radius * 0.5, 0.0)),
        energy=1.2 * energy_scale,
        angle=math.radians(3.0),
        color=(1.0, 0.97, 0.92),
    )
    return {"key": key, "fill": fill, "rim": rim, "sun": sun}


def create_camera_lighting_demo():
    """Create a framed camera, studio lights and a simple display scene.

    Returns ``{"camera", "objects", "lights", "world"}``. The scene camera is set,
    so this doubles as the presentation scene for ``rendering.py``.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from primitives import create_cube, create_plane, create_uv_sphere

    ground = create_plane("DemoGround", size=12.0, location=(0.0, 0.0, 0.0))
    cube = create_cube("DemoCube", size=2.0, location=(-1.6, 0.0, 1.0))
    sphere = create_uv_sphere("DemoSphere", radius=1.2, segments=32, ring_count=16, location=(1.7, 0.6, 1.2))
    subjects = [cube, sphere]
    bounds = world_space_bounds(subjects)
    camera = create_camera("DemoCamera", lens=45.0)
    frame_objects(camera, [ground] + subjects, margin=1.25, direction=(1.0, -1.2, 0.75))
    set_scene_camera(camera)
    lights = create_studio_lighting(target=bounds["center"], radius=5.0)
    return {
        "camera": camera,
        "objects": [ground, cube, sphere],
        "lights": lights,
        "world": bpy.context.scene.world,
    }


if __name__ == "__main__":
    demo = create_camera_lighting_demo()
    data = demo["camera"].data
    print("Camera and lighting demonstration:")
    print(
        "  camera: {} type={} lens={:.1f}mm clip=({:.2f}, {:.1f})".format(
            demo["camera"].name, data.type, data.lens, data.clip_start, data.clip_end
        )
    )
    for label, light in demo["lights"].items():
        print(
            "  light {:5s} name={:12s} type={:5s} energy={:7.1f} location={}".format(
                label,
                light.name,
                light.data.type,
                light.data.energy,
                tuple(round(value, 2) for value in light.location),
            )
        )
    print("  world strength:", demo["world"].node_tree.nodes["Background"].inputs["Strength"].default_value)
