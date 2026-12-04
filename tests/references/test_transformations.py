"""Independent Blender tests for references/transformations.py."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import run

import bpy
from mathutils import Matrix, Vector

import primitives
import transformations


def approx_vector(checker, name, measured, expected, abs_tol=1e-5):
    measured = Vector(measured)
    expected = Vector(expected)
    checker.check(
        name,
        all(math.isclose(measured[i], expected[i], abs_tol=abs_tol) for i in range(3)),
        measured=tuple(round(v, 6) for v in measured),
        expected=tuple(round(v, 6) for v in expected),
    )


def test(checker):
    # Translation ----------------------------------------------------------
    cube = primitives.create_cube("MoveCube", size=2.0)
    transformations.translate_object(cube, (1.0, 2.0, 3.0))
    approx_vector(checker, "translation", cube.location, (1.0, 2.0, 3.0))
    transformations.translate_object(cube, (1.0, 0.0, 0.0), relative=False)
    approx_vector(checker, "absolute_translation", cube.location, (1.0, 0.0, 0.0))

    # Rotation -------------------------------------------------------------
    rotate = primitives.create_cube("RotateCube", size=1.0)
    transformations.rotate_object(rotate, (0.0, 0.0, math.pi / 2))
    transformations.rotate_object(rotate, (0.0, 0.0, math.pi / 2))
    # Euler values are not unique: +pi and -pi represent the same rotation.
    rotated_x = rotate.matrix_world.to_3x3() @ Vector((1.0, 0.0, 0.0))
    approx_vector(checker, "relative_rotation_maps_x", rotated_x, (-1.0, 0.0, 0.0), abs_tol=1e-5)
    checker.close("relative_rotation_magnitude", abs(rotate.rotation_euler.z), math.pi, abs_tol=1e-5)
    transformations.rotate_object(rotate, (math.pi / 2, 0.0, 0.0), relative=False)
    checker.close("absolute_rotation_x", rotate.rotation_euler.x, math.pi / 2, abs_tol=1e-5)
    checker.close("absolute_rotation_z_reset", rotate.rotation_euler.z, 0.0, abs_tol=1e-5)

    # Scaling --------------------------------------------------------------
    scale = primitives.create_cube("ScaleCube", size=1.0)
    transformations.scale_object(scale, 2.0)
    approx_vector(checker, "relative_scalar_scale", scale.scale, (2.0, 2.0, 2.0))
    checker.close("scaled_dimension_x", scale.dimensions.x, 2.0, abs_tol=1e-5)
    transformations.scale_object(scale, (1.0, 0.5, 2.0))
    approx_vector(checker, "relative_vector_scale", scale.scale, (2.0, 1.0, 4.0))
    transformations.scale_object(scale, (1.0, 1.0, 1.0), relative=False)
    approx_vector(checker, "absolute_scale", scale.scale, (1.0, 1.0, 1.0))

    # Apply transforms -----------------------------------------------------
    apply_box = primitives.create_box("ApplyBox", dimensions=(2.0, 4.0, 6.0), location=(1.0, 2.0, 3.0))
    transformations.rotate_object(apply_box, (0.0, 0.0, math.radians(30.0)))
    transformations.scale_object(apply_box, (1.0, 2.0, 0.5))
    before_min, before_max = transformations.world_bounds(apply_box)
    transformations.apply_transforms(apply_box)
    approx_vector(checker, "applied_location", apply_box.location, (0.0, 0.0, 0.0))
    approx_vector(checker, "applied_rotation", apply_box.rotation_euler, (0.0, 0.0, 0.0))
    approx_vector(checker, "applied_scale", apply_box.scale, (1.0, 1.0, 1.0))
    after_min, after_max = transformations.world_bounds(apply_box)
    approx_vector(checker, "apply_world_min", after_min, before_min, abs_tol=1e-4)
    approx_vector(checker, "apply_world_max", after_max, before_max, abs_tol=1e-4)

    # Origins --------------------------------------------------------------
    origin_box = primitives.create_cube("OriginCube", size=2.0)
    origin_box.data.transform(Matrix.Translation((1.0, 0.0, 0.0)))
    origin_box.data.update()
    center_before = transformations.bounding_box_center(origin_box)
    approx_vector(checker, "origin_center_before", center_before, (1.0, 0.0, 0.0))
    transformations.set_origin(origin_box)
    approx_vector(checker, "origin_geometry_location", origin_box.location, (1.0, 0.0, 0.0))
    approx_vector(checker, "origin_geometry_world_center", transformations.bounding_box_center(origin_box), center_before)
    transformations.set_origin(origin_box, point=(0.0, 0.0, 0.0))
    approx_vector(checker, "origin_cursor_location", origin_box.location, (0.0, 0.0, 0.0))
    approx_vector(checker, "origin_cursor_world_center", transformations.bounding_box_center(origin_box), center_before)

    # Parenting ------------------------------------------------------------
    parent = primitives.create_cube("Parent", size=0.5)
    child = primitives.create_cube("Child", size=1.0, location=(2.0, 0.0, 0.0))
    transformations.parent_objects([child], parent, keep_transform=True)
    checker.check("child_has_parent", child.parent == parent, measured=child.parent.name if child.parent else None, expected=parent.name)
    approx_vector(checker, "parent_keep_world_location", child.matrix_world.translation, (2.0, 0.0, 0.0), abs_tol=1e-4)
    transformations.translate_object(parent, (1.0, 0.0, 0.0))
    approx_vector(checker, "child_follows_parent", child.matrix_world.translation, (3.0, 0.0, 0.0), abs_tol=1e-4)
    transformations.clear_parent(child, keep_transform=True)
    checker.check("child_parent_cleared", child.parent is None, measured=child.parent, expected=None)
    approx_vector(checker, "clear_parent_keeps_world", child.matrix_world.translation, (3.0, 0.0, 0.0), abs_tol=1e-4)

    # Bounds ---------------------------------------------------------------
    bounds = primitives.create_box("BoundsBox", dimensions=(2.0, 4.0, 6.0), location=(1.0, 2.0, 3.0))
    minimum, maximum = transformations.world_bounds(bounds)
    approx_vector(checker, "bounds_min", minimum, (0.0, 0.0, 0.0), abs_tol=1e-4)
    approx_vector(checker, "bounds_max", maximum, (2.0, 4.0, 6.0), abs_tol=1e-4)
    approx_vector(checker, "bounds_dimensions", transformations.bounding_box_dimensions(bounds), (2.0, 4.0, 6.0), abs_tol=1e-4)
    approx_vector(checker, "bounds_center", transformations.bounding_box_center(bounds), (1.0, 2.0, 3.0), abs_tol=1e-4)

    other = primitives.create_box("OtherBox", dimensions=(1.0, 1.0, 1.0), location=(-2.0, 0.0, 0.0))
    combined_min, combined_max = transformations.world_bounds_multiple([bounds, other])
    approx_vector(checker, "combined_bounds_min", combined_min, (-2.5, -0.5, -0.5), abs_tol=1e-4)
    approx_vector(checker, "combined_bounds_max", combined_max, (2.0, 4.0, 6.0), abs_tol=1e-4)

    # Alignment ------------------------------------------------------------
    aligned = primitives.create_cube("Aligned", size=1.0)
    direction = Vector((1.0, 1.0, 0.0)).normalized()
    transformations.align_object_to_vector(aligned, direction, track_axis="Z", up_axis="Y")
    local_z = aligned.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))
    checker.close("aligned_local_z_dot", local_z.normalized().dot(direction), 1.0, abs_tol=1e-5)
    checker.close("aligned_local_z_length", local_z.length, 1.0, abs_tol=1e-5)

    # Local/world conversion ----------------------------------------------
    conversion = primitives.create_cube("Conversion", size=1.0, location=(2.0, 3.0, 4.0))
    approx_vector(checker, "local_to_world", transformations.local_to_world(conversion, (1.0, 0.0, 0.0)), (3.0, 3.0, 4.0))
    approx_vector(checker, "world_to_local", transformations.world_to_local(conversion, (3.0, 3.0, 4.0)), (1.0, 0.0, 0.0))

    # Invalid input --------------------------------------------------------
    checker.raises("reject_zero_direction", ValueError, lambda: transformations.align_object_to_vector(aligned, (0.0, 0.0, 0.0)))
    checker.raises("reject_zero_scale", ValueError, lambda: transformations.scale_object(aligned, 0.0))
    checker.raises("reject_nonfinite_translation", ValueError, lambda: transformations.translate_object(aligned, (float("inf"), 0.0, 0.0)))
    checker.raises("reject_self_parent", ValueError, lambda: transformations.parent_objects([aligned], aligned))
    checker.raises("reject_empty_bounds", ValueError, lambda: transformations.world_bounds_multiple([]))

    # Demo -----------------------------------------------------------------
    demo = transformations.create_transformations_demo()
    checker.equal("demo_object_count", len(demo), 2)
    checker.check("demo_child_parented", demo["child"].parent == demo["parent"], measured=demo["child"].parent.name if demo["child"].parent else None, expected=demo["parent"].name)


run("transformations", test)
