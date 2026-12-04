"""Independent Blender tests for references/uv_mapping.py."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import run

import bpy

import primitives
import uv_mapping


def uv_set(obj, layer_name):
    layer = obj.data.uv_layers.get(layer_name)
    return [tuple(round(value, 5) for value in item.uv) for item in layer.data]


def test(checker):
    # UV layer creation ----------------------------------------------------
    cube = primitives.create_cube("UVCube", size=2.0)
    initial_layers = list(cube.data.uv_layers.keys())
    layer = uv_mapping.create_uv_layer(cube, "ExplicitUV")
    checker.equal("layer_name", layer.name, "ExplicitUV")
    checker.check("layer_active", cube.data.uv_layers.active == layer, measured=cube.data.uv_layers.active.name, expected=layer.name)
    checker.check("layer_appended", layer.name in cube.data.uv_layers, measured=list(cube.data.uv_layers.keys()), expected="contains ExplicitUV")
    same = uv_mapping.create_uv_layer(cube, "ExplicitUV")
    checker.check("layer_reused", same == layer, measured=same.name, expected=layer.name)
    checker.equal("layer_loop_count", len(layer.data), len(cube.data.loops))
    checker.check("initial_layers_preserved", all(name in cube.data.uv_layers for name in initial_layers), measured=list(cube.data.uv_layers.keys()), expected=initial_layers)
    checker.equal("get_layer_by_name", uv_mapping.get_uv_layer(cube, "ExplicitUV").name, "ExplicitUV")
    checker.equal("get_active_layer", uv_mapping.get_uv_layer(cube).name, "ExplicitUV")

    # Explicit assignment --------------------------------------------------
    plane = primitives.create_plane("UVPlane", size=2.0)
    plane_layer = uv_mapping.create_uv_layer(plane, "ExplicitPlane")
    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    checker.equal("plane_loop_count", len(plane.data.loops), 4)
    written = uv_mapping.set_uv_coordinates(plane, uvs, layer_name="ExplicitPlane")
    checker.equal("explicit_written_layer", written.name, "ExplicitPlane")
    checker.equal("explicit_uv_values", uv_set(plane, "ExplicitPlane"), uvs)
    flat = [value for pair in uvs for value in pair]
    uv_mapping.set_uv_coordinates(plane, flat, layer_name="ExplicitPlane")
    checker.equal("explicit_flat_values", uv_set(plane, "ExplicitPlane"), uvs)
    report = uv_mapping.uv_report(plane, "ExplicitPlane")
    checker.equal("explicit_report_loops", report["loops"], 4)
    checker.equal("explicit_report_vertices", report["vertices"], 4)
    checker.equal("explicit_report_polygons", report["polygons"], 1)
    checker.equal("explicit_report_non_finite", report["non_finite"], 0)
    checker.equal("explicit_report_outside", report["outside_unit_square"], 0)
    checker.close("explicit_bounds_u_min", report["bounds"]["u_min"], 0.0)
    checker.close("explicit_bounds_u_max", report["bounds"]["u_max"], 1.0)
    checker.close("explicit_bounds_v_min", report["bounds"]["v_min"], 0.0)
    checker.close("explicit_bounds_v_max", report["bounds"]["v_max"], 1.0)
    checked = uv_mapping.validate_uvs(plane, "ExplicitPlane", require_unit_square=True)
    checker.equal("validate_returns_report", checked["layer"], "ExplicitPlane")

    # Planar projection ----------------------------------------------------
    planar = primitives.create_plane("PlanarPlane", size=2.0)
    uv_mapping.create_uv_layer(planar, "PlanarUV")
    uv_mapping.planar_project(planar, axis="Z", layer_name="PlanarUV")
    planar_uvs = uv_set(planar, "PlanarUV")
    checker.equal("planar_corner_set", set(planar_uvs), {(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)})
    checker.check("planar_all_finite", all(math.isfinite(u) and math.isfinite(v) for u, v in planar_uvs), measured=planar_uvs, expected="all finite")
    planar_report = uv_mapping.validate_uvs(planar, "PlanarUV", require_unit_square=True)
    checker.close("planar_bounds_min", planar_report["bounds"]["u_min"], 0.0)
    checker.close("planar_bounds_max", planar_report["bounds"]["u_max"], 1.0)
    uv_mapping.planar_project(planar, axis="Z", layer_name="PlanarUV", scale=2.0, offset=(-0.5, 0.25))
    scaled = uv_set(planar, "PlanarUV")
    checker.close("planar_scaled_max_u", max(u for u, _ in scaled), 1.5)
    checker.close("planar_offset_min_v", min(v for _, v in scaled), 0.25)

    uv_mapping.planar_project(planar, axis="X", layer_name="PlanarUV")
    axis_x = uv_mapping.uv_report(planar, "PlanarUV")
    checker.equal("planar_axis_x_finite", axis_x["non_finite"], 0)
    uv_mapping.planar_project(planar, axis="Y", layer_name="PlanarUV")
    axis_y = uv_mapping.uv_report(planar, "PlanarUV")
    checker.equal("planar_axis_y_finite", axis_y["non_finite"], 0)

    # Cylindrical projection -----------------------------------------------
    cylinder = primitives.create_cylinder("UVCylinder", radius=1.0, depth=2.0, vertices=24)
    uv_mapping.create_uv_layer(cylinder, "CylindricalUV")
    uv_mapping.cylindrical_project(cylinder, axis="Z", layer_name="CylindricalUV")
    cylinder_report = uv_mapping.validate_uvs(cylinder, "CylindricalUV")
    checker.equal("cylinder_non_finite", cylinder_report["non_finite"], 0)
    checker.equal("cylinder_loop_count", cylinder_report["loops"], len(cylinder.data.loops))
    checker.check("cylinder_u_range", 0.0 <= cylinder_report["bounds"]["u_min"] <= 1.0 and 0.0 <= cylinder_report["bounds"]["u_max"] <= 1.0, measured=cylinder_report["bounds"], expected="u in [0, 1]")
    checker.check("cylinder_v_range", 0.0 <= cylinder_report["bounds"]["v_min"] <= 1.0 and 0.0 <= cylinder_report["bounds"]["v_max"] <= 1.0, measured=cylinder_report["bounds"], expected="v in [0, 1]")
    cylinder_uvs = uv_set(cylinder, "CylindricalUV")
    checker.check("cylinder_u_distinct", len({round(u, 4) for u, _ in cylinder_uvs}) >= 12, measured=len({round(u, 4) for u, _ in cylinder_uvs}), expected=">= 12")
    checker.check("cylinder_uv_in_unit", all(0.0 <= u <= 1.0 and 0.0 <= v <= 1.0 for u, v in cylinder_uvs), measured={"min_u": min(u for u, _ in cylinder_uvs), "max_u": max(u for u, _ in cylinder_uvs)}, expected="all in [0, 1]")

    # Automatic unwrap -----------------------------------------------------
    sphere = primitives.create_uv_sphere("UVSphere", radius=1.0, segments=16, ring_count=8)
    uv_mapping.create_uv_layer(sphere, "AutoUnwrap")
    unwrap_report = uv_mapping.auto_unwrap(sphere, layer_name="AutoUnwrap", angle_limit=math.radians(66.0), margin=0.002)
    checker.equal("unwrap_layer", unwrap_report["layer"], "AutoUnwrap")
    checker.equal("unwrap_non_finite", unwrap_report["non_finite"], 0)
    checker.equal("unwrap_loop_count", unwrap_report["loops"], len(sphere.data.loops))
    checker.check("unwrap_u_bounds", unwrap_report["bounds"]["u_min"] >= -0.001 and unwrap_report["bounds"]["u_max"] <= 1.001, measured=unwrap_report["bounds"], expected="u within [0, 1]")
    checker.check("unwrap_v_bounds", unwrap_report["bounds"]["v_min"] >= -0.001 and unwrap_report["bounds"]["v_max"] <= 1.001, measured=unwrap_report["bounds"], expected="v within [0, 1]")
    checker.check("unwrap_has_variation", unwrap_report["bounds"]["u_max"] - unwrap_report["bounds"]["u_min"] > 0.1, measured=unwrap_report["bounds"], expected="u span > 0.1")
    checker.check("mode_returned_to_object", sphere.mode == "OBJECT", measured=sphere.mode, expected="OBJECT")
    uv_mapping.validate_uvs(sphere, "AutoUnwrap", require_unit_square=True)

    # Finite validation ----------------------------------------------------
    broken = primitives.create_plane("BrokenUV", size=1.0)
    broken_layer = uv_mapping.create_uv_layer(broken, "Broken")
    uv_mapping.set_uv_coordinates(broken, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], layer_name="Broken")
    broken_layer.data[0].uv = (float("nan"), 0.5)
    broken_report = uv_mapping.uv_report(broken, "Broken")
    checker.equal("non_finite_detected", broken_report["non_finite"], 1)
    checker.raises("reject_non_finite_uv", ValueError, lambda: uv_mapping.validate_uvs(broken, "Broken"))
    uv_mapping.set_uv_coordinates(broken, [(1.2, 0.0), (0.0, 0.0), (0.0, 0.0), (0.0, 0.0)], layer_name="Broken")
    checker.raises("reject_outside_unit", ValueError, lambda: uv_mapping.validate_uvs(broken, "Broken", require_unit_square=True))
    checker.equal("outside_unit_counted", uv_mapping.uv_report(broken, "Broken")["outside_unit_square"], 1)

    # Invalid input --------------------------------------------------------
    checker.raises("reject_empty_layer_name", ValueError, lambda: uv_mapping.create_uv_layer(cube, ""))
    checker.raises("reject_missing_layer", ValueError, lambda: uv_mapping.get_uv_layer(cube, "DoesNotExist"))
    checker.raises("reject_missing_report", ValueError, lambda: uv_mapping.uv_report(cube, "DoesNotExist"))
    checker.raises("reject_short_uvs", ValueError, lambda: uv_mapping.set_uv_coordinates(plane, [(0.0, 0.0)], layer_name="ExplicitPlane"))
    checker.raises("reject_long_uvs", ValueError, lambda: uv_mapping.set_uv_coordinates(plane, [(0.0, 0.0)] * 5, layer_name="ExplicitPlane"))
    checker.raises("reject_malformed_uv", ValueError, lambda: uv_mapping.set_uv_coordinates(plane, [(0.0, 0.0), (1.0,), (1.0, 1.0), (0.0, 1.0)], layer_name="ExplicitPlane"))
    checker.raises("reject_nonfinite_uv", ValueError, lambda: uv_mapping.set_uv_coordinates(plane, [(0.0, 0.0), (float("inf"), 0.0), (1.0, 1.0), (0.0, 1.0)], layer_name="ExplicitPlane"))
    checker.raises("reject_bad_axis", ValueError, lambda: uv_mapping.planar_project(plane, axis="W", layer_name="ExplicitPlane"))
    checker.raises("reject_planar_scale", ValueError, lambda: uv_mapping.planar_project(plane, axis="Z", layer_name="ExplicitPlane", scale=0.0))
    checker.raises("reject_planar_offset", ValueError, lambda: uv_mapping.planar_project(plane, axis="Z", layer_name="ExplicitPlane", offset=(0.0,)))
    checker.raises("reject_planar_nonfinite_offset", ValueError, lambda: uv_mapping.planar_project(plane, axis="Z", layer_name="ExplicitPlane", offset=(float("nan"), 0.0)))
    checker.raises("reject_cylinder_axis", ValueError, lambda: uv_mapping.cylindrical_project(plane, axis="W", layer_name="ExplicitPlane"))
    checker.raises("reject_cylinder_scale", ValueError, lambda: uv_mapping.cylindrical_project(plane, axis="Z", layer_name="ExplicitPlane", scale=-1.0))
    checker.raises("reject_unwrap_angle_zero", ValueError, lambda: uv_mapping.auto_unwrap(sphere, layer_name="AutoUnwrap", angle_limit=0.0))
    checker.raises("reject_unwrap_angle_high", ValueError, lambda: uv_mapping.auto_unwrap(sphere, layer_name="AutoUnwrap", angle_limit=math.pi))
    checker.raises("reject_unwrap_margin", ValueError, lambda: uv_mapping.auto_unwrap(sphere, layer_name="AutoUnwrap", margin=-0.1))
    checker.raises("reject_non_mesh_layer", TypeError, lambda: uv_mapping.create_uv_layer(bpy.data.cameras.new("CameraData")))
    checker.raises("reject_non_mesh_get", TypeError, lambda: uv_mapping.get_uv_layer(bpy.data.cameras.new("CameraData2")))
    checker.raises("reject_non_mesh_report", TypeError, lambda: uv_mapping.uv_report(bpy.data.cameras.new("CameraData3")))
    checker.raises("reject_non_mesh_unwrap", TypeError, lambda: uv_mapping.auto_unwrap(bpy.data.cameras.new("CameraData4")))

    # Demo -----------------------------------------------------------------
    demo = uv_mapping.create_uv_demo()
    checker.equal("demo_object_count", len(demo), 3)
    for label, obj in demo.items():
        checker.check("demo_{}_has_uvs".format(label), len(obj.data.uv_layers) > 0, measured=len(obj.data.uv_layers), expected="> 0")
        for layer in obj.data.uv_layers:
            report = uv_mapping.uv_report(obj, layer.name)
            checker.equal("demo_{}_{}_finite".format(label, layer.name), report["non_finite"], 0)
    checker.check("demo_cube_planar", demo["cube"].data.uv_layers.get("PlanarUV") is not None, measured=list(demo["cube"].data.uv_layers.keys()), expected="PlanarUV")
    checker.check("demo_cylinder_cylindrical", demo["cylinder"].data.uv_layers.get("CylindricalUV") is not None, measured=list(demo["cylinder"].data.uv_layers.keys()), expected="CylindricalUV")
    checker.check("demo_sphere_unwrap", demo["sphere"].data.uv_layers.get("UnwrapUV") is not None, measured=list(demo["sphere"].data.uv_layers.keys()), expected="UnwrapUV")


run("uv_mapping", test)
