"""Independent Blender tests for references/primitives.py."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import run

import bpy
import primitives


def test(checker):
    # Cube -----------------------------------------------------------------
    cube = primitives.create_cube("CubeA", size=2.0, location=(1.0, 2.0, 3.0))
    checker.equal("cube_name", cube.name, "CubeA")
    checker.equal("cube_vertex_count", len(cube.data.vertices), 8)
    checker.equal("cube_face_count", len(cube.data.polygons), 6)
    checker.close("cube_dimension_x", cube.dimensions.x, 2.0)
    checker.close("cube_dimension_y", cube.dimensions.y, 2.0)
    checker.close("cube_dimension_z", cube.dimensions.z, 2.0)
    checker.check(
        "cube_location",
        tuple(round(v, 6) for v in cube.location) == (1.0, 2.0, 3.0),
        measured=tuple(cube.location),
        expected=(1.0, 2.0, 3.0),
    )

    # Box with applied non-uniform scale ------------------------------------
    box = primitives.create_box("BoxA", dimensions=(3.0, 2.0, 1.0), location=(-1.0, 0.0, 0.0))
    checker.close("box_dimension_x", box.dimensions.x, 3.0)
    checker.close("box_dimension_y", box.dimensions.y, 2.0)
    checker.close("box_dimension_z", box.dimensions.z, 1.0)
    checker.check(
        "box_scale_applied",
        all(math.isclose(v, 1.0, abs_tol=1e-6) for v in box.scale),
        measured=tuple(box.scale),
        expected=(1.0, 1.0, 1.0),
    )
    checker.equal("box_vertex_count", len(box.data.vertices), 8)

    # Cylinder -------------------------------------------------------------
    cylinder = primitives.create_cylinder("CylinderA", radius=0.5, depth=2.0, vertices=24)
    checker.equal("cylinder_vertex_count", len(cylinder.data.vertices), 48)
    checker.equal("cylinder_face_count", len(cylinder.data.polygons), 26)
    checker.close("cylinder_diameter_x", cylinder.dimensions.x, 1.0)
    checker.close("cylinder_depth", cylinder.dimensions.z, 2.0)

    # Cone and truncated cone ----------------------------------------------
    cone = primitives.create_cone("ConeA", radius1=0.75, radius2=0.0, depth=1.5, vertices=24)
    checker.equal("cone_vertex_count", len(cone.data.vertices), 25)
    checker.close("cone_bottom_diameter", cone.dimensions.x, 1.5)
    checker.close("cone_height", cone.dimensions.z, 1.5)

    frustum = primitives.create_cone("FrustumA", radius1=1.0, radius2=0.4, depth=2.0, vertices=24)
    checker.equal("frustum_vertex_count", len(frustum.data.vertices), 48)
    checker.close("frustum_bottom_diameter", frustum.dimensions.x, 2.0)
    # Top radius is 0.4, so narrower than the bottom ring.
    top_z = max(v.co.z for v in frustum.data.vertices)
    top_ring = [v for v in frustum.data.vertices if abs(v.co.z - top_z) < 1e-5]
    top_radius = max(math.hypot(v.co.x, v.co.y) for v in top_ring)
    checker.close("frustum_top_radius", top_radius, 0.4)

    # UV sphere ------------------------------------------------------------
    uv_sphere = primitives.create_uv_sphere("UVSphereA", radius=0.5, segments=16, ring_count=8)
    checker.equal("uv_sphere_vertex_count", len(uv_sphere.data.vertices), 16 * (8 - 1) + 2)
    checker.close("uv_sphere_diameter", uv_sphere.dimensions.x, 1.0, abs_tol=1e-5)

    # Icosphere ------------------------------------------------------------
    icosphere = primitives.create_icosphere("IcoA", radius=0.5, subdivisions=2)
    checker.equal("icosphere_vertex_count", len(icosphere.data.vertices), 42)
    checker.equal("icosphere_face_count", len(icosphere.data.polygons), 80)
    # An icosphere's extent is not axis-aligned, so validate the actual radius.
    max_radius = max(math.sqrt(sum(c * c for c in v.co)) for v in icosphere.data.vertices)
    checker.close("icosphere_radius", max_radius, 0.5, abs_tol=1e-5)

    # Torus ----------------------------------------------------------------
    torus = primitives.create_torus(
        "TorusA", major_radius=1.0, minor_radius=0.25, major_segments=24, minor_segments=8
    )
    checker.equal("torus_vertex_count", len(torus.data.vertices), 24 * 8)
    checker.close("torus_outer_diameter_x", torus.dimensions.x, 2.5, abs_tol=1e-4)
    checker.close("torus_height", torus.dimensions.z, 0.5, abs_tol=1e-4)

    # Plane ----------------------------------------------------------------
    plane = primitives.create_plane("PlaneA", size=3.0)
    checker.equal("plane_vertex_count", len(plane.data.vertices), 4)
    checker.close("plane_size_x", plane.dimensions.x, 3.0)
    checker.close("plane_size_y", plane.dimensions.y, 3.0)
    checker.close("plane_size_z", plane.dimensions.z, 0.0)

    # Rotation and naming --------------------------------------------------
    rotated = primitives.create_cube("RotatedA", size=1.0, rotation=(0.0, 0.0, math.pi / 2))
    checker.close("rotation_z", rotated.rotation_euler.z, math.pi / 2)
    checker.equal("data_block_named", rotated.data.name, "RotatedAMesh")

    # Invalid input --------------------------------------------------------
    checker.raises("reject_cube_size_zero", ValueError, lambda: primitives.create_cube(size=0))
    checker.raises(
        "reject_cylinder_segments",
        ValueError,
        lambda: primitives.create_cylinder(vertices=2),
    )
    checker.raises(
        "reject_cone_both_radii_zero",
        ValueError,
        lambda: primitives.create_cone(radius1=0.0, radius2=0.0),
    )
    checker.raises(
        "reject_torus_minor_ge_major",
        ValueError,
        lambda: primitives.create_torus(major_radius=0.2, minor_radius=0.2),
    )

    # Demo construction ----------------------------------------------------
    created = primitives.create_primitives_demo()
    checker.equal("demo_object_count", len(created), 9)
    checker.check(
        "demo_names_unique",
        len({obj.name for obj in created.values()}) == 9,
        measured=len({obj.name for obj in created.values()}),
        expected=9,
    )
    checker.check(
        "demo_all_in_scene",
        all(obj.name in bpy.data.objects for obj in created.values()),
        measured=len([o for o in created.values() if o.name in bpy.data.objects]),
        expected=9,
    )


run("primitives", test)
