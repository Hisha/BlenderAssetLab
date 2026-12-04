"""Independent Blender tests for references/camera_lighting.py."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import run

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

import camera_lighting
import primitives


def aimed_direction(obj):
    return (obj.matrix_world.to_quaternion() @ Vector((0.0, 0.0, -1.0))).normalized()


def assert_aimed(checker, label, obj, target):
    direction = aimed_direction(obj)
    expected = (Vector(target) - obj.matrix_world.translation).normalized()
    checker.check(
        label,
        (direction - expected).length < 1e-5,
        measured=tuple(round(value, 5) for value in direction),
        expected=tuple(round(value, 5) for value in expected),
    )


def projected_corners(camera, objects):
    scene = bpy.context.scene
    points = []
    for obj in objects:
        for corner in obj.bound_box:
            world = obj.matrix_world @ Vector(corner)
            points.append(world_to_camera_view(scene, camera, world))
    return points


def test(checker):
    # Camera creation ------------------------------------------------------
    camera = camera_lighting.create_camera(
        "MainCamera", location=(5.0, -4.0, 3.0), target=(0.0, 0.0, 0.0), lens=35.0
    )
    checker.equal("camera_type_object", camera.type, "CAMERA")
    checker.equal("camera_type_data", camera.data.type, "PERSP")
    checker.close("camera_lens", camera.data.lens, 35.0)
    checker.close("camera_clip_start", camera.data.clip_start, 0.1)
    checker.close("camera_clip_end", camera.data.clip_end, 1000.0)
    assert_aimed(checker, "camera_aims_at_target", camera, (0.0, 0.0, 0.0))

    ortho = camera_lighting.create_camera(
        "OrthoCamera", location=(0.0, -5.0, 0.0), target=(0.0, 0.0, 0.0), camera_type="ORTHO", ortho_scale=4.0
    )
    checker.equal("ortho_type", ortho.data.type, "ORTHO")
    checker.close("ortho_scale", ortho.data.ortho_scale, 4.0)
    assert_aimed(checker, "ortho_aims_at_target", ortho, (0.0, 0.0, 0.0))

    # World-space bounds ---------------------------------------------------
    left = primitives.create_cube("BoundsLeft", size=2.0, location=(-1.0, 0.0, 0.0))
    right = primitives.create_cube("BoundsRight", size=2.0, location=(3.0, 2.0, 1.0))
    bounds = camera_lighting.world_space_bounds([left, right])
    checker.equal("bounds_min", tuple(round(value, 5) for value in bounds["min"]), (-2.0, -1.0, -1.0))
    checker.equal("bounds_max", tuple(round(value, 5) for value in bounds["max"]), (4.0, 3.0, 2.0))
    checker.equal("bounds_center", tuple(round(value, 5) for value in bounds["center"]), (1.0, 1.0, 0.5))
    checker.equal("bounds_size", tuple(round(value, 5) for value in bounds["size"]), (6.0, 4.0, 3.0))
    checker.close("bounds_radius", bounds["radius"], math.sqrt(6.0 ** 2 + 4.0 ** 2 + 3.0 ** 2) / 2.0)
    rotated = primitives.create_cube("BoundsRotated", size=2.0, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, math.radians(45.0)))
    rotated_bounds = camera_lighting.world_space_bounds([rotated])
    checker.close("rotated_bounds_x", rotated_bounds["size"][0], 2.0 * math.sqrt(2.0), abs_tol=1e-4)
    checker.close("rotated_bounds_y", rotated_bounds["size"][1], 2.0 * math.sqrt(2.0), abs_tol=1e-4)

    # Perspective framing --------------------------------------------------
    subject = primitives.create_cube("FrameSubject", size=2.0, location=(0.0, 0.0, 0.0))
    framed = camera_lighting.create_camera("FrameCamera", lens=50.0)
    camera_lighting.frame_objects(framed, [subject], margin=1.2, direction=(1.0, -1.0, 0.6))
    projections = projected_corners(framed, [subject])
    checker.check(
        "perspective_all_corners_in_frame",
        all(0.0 <= point.x <= 1.0 and 0.0 <= point.y <= 1.0 and point.z > 0.0 for point in projections),
        measured=[(round(point.x, 3), round(point.y, 3), round(point.z, 3)) for point in projections],
        expected="all x/y within [0, 1] and z > 0",
    )
    checker.check(
        "perspective_uses_margin",
        all(0.03 < point.x < 0.97 and 0.03 < point.y < 0.97 for point in projections),
        measured=[(round(point.x, 3), round(point.y, 3)) for point in projections],
        expected="0.03 < x,y < 0.97",
    )
    center_bounds = camera_lighting.world_space_bounds([subject])
    assert_aimed(checker, "framed_camera_aims_at_center", framed, center_bounds["center"])
    checker.check(
        "framing_moves_camera_away",
        (framed.matrix_world.translation - Vector(center_bounds["center"])).length > 2.0,
        measured=(framed.matrix_world.translation - Vector(center_bounds["center"])).length,
        expected="> 2.0",
    )

    # Orthographic framing -------------------------------------------------
    ortho_frame = camera_lighting.create_camera("OrthoFrame", camera_type="ORTHO")
    camera_lighting.frame_objects(ortho_frame, [subject], margin=1.2, direction=(0.0, -1.0, 0.0))
    ortho_projections = projected_corners(ortho_frame, [subject])
    checker.check(
        "ortho_all_corners_in_frame",
        all(0.0 <= point.x <= 1.0 and 0.0 <= point.y <= 1.0 for point in ortho_projections),
        measured=[(round(point.x, 3), round(point.y, 3)) for point in ortho_projections],
        expected="all x/y within [0, 1]",
    )
    checker.check(
        "ortho_scale_expanded",
        ortho_frame.data.ortho_scale > 2.0 * math.sqrt(3.0),
        measured=ortho_frame.data.ortho_scale,
        expected="> 2 * sqrt(3)",
    )
    checker.check("scene_camera_set", camera_lighting.set_scene_camera(framed) == framed, measured=bpy.context.scene.camera.name if bpy.context.scene.camera else None, expected=framed.name)

    # Lights ---------------------------------------------------------------
    area = camera_lighting.create_area_light(
        "TestArea",
        location=(4.0, -3.0, 5.0),
        target=(0.0, 0.0, 1.0),
        energy=450.0,
        size=3.0,
        color=(1.0, 0.8, 0.6),
    )
    checker.equal("area_type", area.type, "LIGHT")
    checker.equal("area_light_type", area.data.type, "AREA")
    checker.close("area_energy", area.data.energy, 450.0)
    checker.close("area_size", area.data.size, 3.0)
    checker.equal("area_shape", area.data.shape, "SQUARE")
    checker.close("area_color_r", area.data.color[0], 1.0)
    checker.close("area_color_g", area.data.color[1], 0.8)
    checker.close("area_color_b", area.data.color[2], 0.6)
    assert_aimed(checker, "area_aims_at_target", area, (0.0, 0.0, 1.0))

    rectangle = camera_lighting.create_area_light(
        "TestRectangle", location=(0.0, 0.0, 3.0), shape="RECTANGLE", size=2.0, energy=10.0
    )
    checker.equal("area_rectangle_shape", rectangle.data.shape, "RECTANGLE")

    point = camera_lighting.create_point_light(
        "TestPoint", location=(1.0, 2.0, 3.0), energy=75.0, radius=0.4, color=(1.0, 0.5, 0.25)
    )
    checker.equal("point_light_type", point.data.type, "POINT")
    checker.close("point_energy", point.data.energy, 75.0)
    checker.close("point_radius", point.data.shadow_soft_size, 0.4)
    checker.close("point_color_g", point.data.color[1], 0.5)
    checker.equal("point_location", tuple(round(value, 5) for value in point.location), (1.0, 2.0, 3.0))

    sun = camera_lighting.create_sun_light(
        "TestSun", location=(0.0, 0.0, 10.0), target=(1.0, -1.0, 0.0), energy=2.5, angle=math.radians(4.0)
    )
    checker.equal("sun_light_type", sun.data.type, "SUN")
    checker.close("sun_energy", sun.data.energy, 2.5)
    checker.close("sun_angle", sun.data.angle, math.radians(4.0))
    assert_aimed(checker, "sun_aims_at_target", sun, (1.0, -1.0, 0.0))

    # World ----------------------------------------------------------------
    world = camera_lighting.configure_world(color=(0.1, 0.2, 0.3), strength=0.75)
    checker.check("world_use_nodes", world.use_nodes, measured=world.use_nodes, expected=True)
    background = next(node for node in world.node_tree.nodes if node.type == "BACKGROUND")
    checker.close("world_color_r", background.inputs["Color"].default_value[0], 0.1)
    checker.close("world_color_g", background.inputs["Color"].default_value[1], 0.2)
    checker.close("world_color_b", background.inputs["Color"].default_value[2], 0.3)
    checker.close("world_strength", background.inputs["Strength"].default_value, 0.75)
    checker.check("world_scene_assigned", bpy.context.scene.world == world, measured=bpy.context.scene.world.name if bpy.context.scene.world else None, expected=world.name)

    # Studio lighting ------------------------------------------------------
    studio = camera_lighting.create_studio_lighting(target=(0.0, 0.0, 1.0), radius=5.0, energy_scale=2.0)
    checker.equal("studio_light_count", len(studio), 4)
    checker.equal("studio_light_types", sorted(light.data.type for light in studio.values()), ["AREA", "AREA", "AREA", "SUN"])
    checker.check("studio_energy_scaled", studio["key"].data.energy > studio["fill"].data.energy, measured={"key": studio["key"].data.energy, "fill": studio["fill"].data.energy}, expected="key > fill")
    for label, light in studio.items():
        assert_aimed(checker, "studio_{}_aimed".format(label), light, (0.0, 0.0, 1.0) if label != "sun" else (-2.5, 2.5, 1.0))
        checker.check("studio_{}_shadow".format(label), light.data.use_shadow, measured=light.data.use_shadow, expected=True)

    # Invalid input --------------------------------------------------------
    checker.raises("reject_bad_camera_type", ValueError, lambda: camera_lighting.create_camera("Bad", camera_type="PANO"))
    checker.raises("reject_zero_lens", ValueError, lambda: camera_lighting.create_camera("Bad", lens=0.0))
    checker.raises("reject_zero_ortho", ValueError, lambda: camera_lighting.create_camera("Bad", ortho_scale=0.0))
    checker.raises("reject_bad_clip", ValueError, lambda: camera_lighting.create_camera("Bad", clip_start=0.0))
    checker.raises("reject_inverted_clip", ValueError, lambda: camera_lighting.create_camera("Bad", clip_start=10.0, clip_end=1.0))
    checker.raises("reject_empty_bounds", ValueError, lambda: camera_lighting.world_space_bounds([]))
    checker.raises("reject_non_mesh_bounds", TypeError, lambda: camera_lighting.world_space_bounds([camera]))
    checker.raises("reject_non_camera_frame", TypeError, lambda: camera_lighting.frame_objects(subject, [subject]))
    checker.raises("reject_tight_margin", ValueError, lambda: camera_lighting.frame_objects(framed, [subject], margin=0.9))
    checker.raises("reject_zero_direction", ValueError, lambda: camera_lighting.frame_objects(framed, [subject], direction=(0.0, 0.0, 0.0)))
    checker.raises("reject_bad_aspect", ValueError, lambda: camera_lighting.frame_objects(framed, [subject], aspect=0.0))
    checker.raises("reject_same_aim", ValueError, lambda: camera_lighting.look_at(camera, tuple(camera.matrix_world.translation)))
    checker.raises("reject_non_object_aim", TypeError, lambda: camera_lighting.look_at(bpy.data.meshes.new("MeshData"), (0.0, 0.0, 0.0)))
    checker.raises("reject_area_energy", ValueError, lambda: camera_lighting.create_area_light("Bad", energy=-1.0))
    checker.raises("reject_area_size", ValueError, lambda: camera_lighting.create_area_light("Bad", size=0.0))
    checker.raises("reject_area_shape", ValueError, lambda: camera_lighting.create_area_light("Bad", shape="BOGUS"))
    checker.raises("reject_area_color", ValueError, lambda: camera_lighting.create_area_light("Bad", color=(2.0, 0.0, 0.0)))
    checker.raises("reject_point_energy", ValueError, lambda: camera_lighting.create_point_light("Bad", energy=-1.0))
    checker.raises("reject_point_radius", ValueError, lambda: camera_lighting.create_point_light("Bad", radius=-1.0))
    checker.raises("reject_sun_energy", ValueError, lambda: camera_lighting.create_sun_light("Bad", energy=-1.0))
    checker.raises("reject_sun_angle", ValueError, lambda: camera_lighting.create_sun_light("Bad", angle=-1.0))
    checker.raises("reject_world_strength", ValueError, lambda: camera_lighting.configure_world(strength=-1.0))
    checker.raises("reject_world_color", ValueError, lambda: camera_lighting.configure_world(color=(1.0, 1.0, 2.0)))
    checker.raises("reject_studio_radius", ValueError, lambda: camera_lighting.create_studio_lighting(radius=0.0))
    checker.raises("reject_studio_energy", ValueError, lambda: camera_lighting.create_studio_lighting(energy_scale=-1.0))
    checker.raises("reject_non_camera_scene", TypeError, lambda: camera_lighting.set_scene_camera(subject))

    # Demo -----------------------------------------------------------------
    demo = camera_lighting.create_camera_lighting_demo()
    checker.equal("demo_object_count", len(demo["objects"]), 3)
    checker.equal("demo_light_count", len(demo["lights"]), 4)
    checker.check("demo_scene_camera", bpy.context.scene.camera == demo["camera"], measured=bpy.context.scene.camera.name if bpy.context.scene.camera else None, expected=demo["camera"].name)
    demo_projections = projected_corners(demo["camera"], demo["objects"])
    checker.check(
        "demo_subjects_in_frame",
        all(0.0 <= point.x <= 1.0 and 0.0 <= point.y <= 1.0 and point.z > 0.0 for point in demo_projections),
        measured=[(round(point.x, 3), round(point.y, 3)) for point in demo_projections],
        expected="all x/y within [0, 1]",
    )
    checker.check("demo_world_nodes", demo["world"].use_nodes, measured=demo["world"].use_nodes, expected=True)


run("camera_lighting", test)
