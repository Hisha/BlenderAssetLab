"""Reusable geometry, topology, material and UV validation with JSON reports.

The functions here answer two different questions:

* ``mesh_statistics`` measures a mesh and never raises for bad geometry.
* ``validate_mesh`` measures the same properties and records explicit pass/fail
  checks against caller-supplied requirements.

Intentionally open surfaces (a plane, an unclosed shell) are valid when
``closed_solid=False``: boundary edges are reported but not rejected. A closed
solid (``closed_solid=True``) must have no boundary edges, no wire or
non-manifold edges, no zero-area faces, no degenerate edges and a finite,
positive signed volume. Signed volume is checked directly so wrongly wound
(inverted) meshes fail instead of being hidden by ``abs(volume)``.

All measurements are in meters and object transforms are evaluated in world
space where noted.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/validation.py
"""

import json
import math
import os
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix

DEFAULT_AREA_TOLERANCE = 1e-12
DEFAULT_EDGE_TOLERANCE = 1e-6
DEFAULT_VOLUME_TOLERANCE = 1e-9


def _require_mesh(obj, label="object"):
    if not hasattr(obj, "type"):
        raise TypeError("{} must be a Blender object".format(label))
    if obj.type != "MESH":
        raise TypeError("{} must be a mesh object".format(label))
    return obj


def _finite_vector(vector):
    return all(math.isfinite(float(component)) for component in vector)


def _positive_tolerance(value, label):
    value = float(value)
    if not math.isfinite(value) or value < 0.0:
        raise ValueError("{} must be finite and non-negative".format(label))
    return value


def _dimension_limits(value, label):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        values = (float(value),) * 3
    else:
        values = tuple(float(item) for item in value)
        if len(values) != 3:
            raise ValueError("{} must be a number or three numbers".format(label))
    if not all(math.isfinite(item) for item in values):
        raise ValueError("{} contains a non-finite value".format(label))
    if any(item < 0.0 for item in values):
        raise ValueError("{} must be non-negative".format(label))
    return values


def mesh_counts(obj):
    """Return vertex, edge, face, loop and triangle counts.

    ``triangles`` counts the base mesh and ``evaluated_triangles`` counts the
    mesh after modifiers, so subdivision and bevel costs are visible.
    """
    _require_mesh(obj)
    mesh = obj.data
    mesh.calc_loop_triangles()
    evaluated = evaluated_triangle_count(obj)
    return {
        "vertices": len(mesh.vertices),
        "edges": len(mesh.edges),
        "faces": len(mesh.polygons),
        "loops": len(mesh.loops),
        "triangles": len(mesh.loop_triangles),
        "evaluated_triangles": evaluated,
    }


def evaluated_triangle_count(obj):
    """Return the triangle count after modifiers are evaluated."""
    _require_mesh(obj)
    if obj.name not in bpy.context.view_layer.objects:
        raise ValueError("object must be linked into the current view layer")
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        mesh.calc_loop_triangles()
        return len(mesh.loop_triangles)
    finally:
        evaluated.to_mesh_clear()


def finite_coordinates(obj):
    """Return ``(finite, total, non_finite_indices)`` for local vertex positions."""
    _require_mesh(obj)
    indices = [
        index
        for index, vertex in enumerate(obj.data.vertices)
        if not _finite_vector(vertex.co)
    ]
    return (not indices, len(obj.data.vertices), indices)


def transform_report(obj):
    """Measure the object's local and world matrices for finite values.

    Returns ``{"finite", "local_finite", "world_finite", "non_finite"}`` where
    ``non_finite`` lists the paths that contain NaN or infinity.
    """
    if not hasattr(obj, "matrix_world"):
        raise TypeError("object must be a Blender object")
    matrix_world = obj.matrix_world
    matrix_local = obj.matrix_local
    problems = []
    for row in range(4):
        for column in range(4):
            if not math.isfinite(float(matrix_world[row][column])):
                problems.append("matrix_world[{}][{}]".format(row, column))
            if not math.isfinite(float(matrix_local[row][column])):
                problems.append("matrix_local[{}][{}]".format(row, column))
    for attribute in ("location", "scale"):
        if hasattr(obj, attribute) and not _finite_vector(getattr(obj, attribute)):
            problems.append(attribute)
    rotation_mode = getattr(obj, "rotation_mode", None)
    if rotation_mode == "QUATERNION":
        if not _finite_vector(obj.rotation_quaternion):
            problems.append("rotation_quaternion")
    elif rotation_mode == "AXIS_ANGLE":
        if not _finite_vector(obj.rotation_axis_angle):
            problems.append("rotation_axis_angle")
    elif rotation_mode is not None:
        if not _finite_vector(obj.rotation_euler):
            problems.append("rotation_euler")
    return {
        "finite": not problems,
        "world_finite": all(
            math.isfinite(float(matrix_world[row][column]))
            for row in range(4)
            for column in range(4)
        ),
        "local_finite": all(
            math.isfinite(float(matrix_local[row][column]))
            for row in range(4)
            for column in range(4)
        ),
        "non_finite": problems,
    }


def mesh_bounds(obj, space="WORLD"):
    """Return min/max/center/size of the mesh vertices in local or world space."""
    _require_mesh(obj)
    space = space.upper()
    if space not in {"LOCAL", "WORLD"}:
        raise ValueError("space must be LOCAL or WORLD")
    matrix = obj.matrix_world if space == "WORLD" else Matrix.Identity(4)
    points = [matrix @ vertex.co for vertex in obj.data.vertices]
    if not points:
        raise ValueError("mesh has no vertices")
    minimum = [min(point[axis] for point in points) for axis in range(3)]
    maximum = [max(point[axis] for point in points) for axis in range(3)]
    center = [(minimum[axis] + maximum[axis]) * 0.5 for axis in range(3)]
    size = [maximum[axis] - minimum[axis] for axis in range(3)]
    return {
        "space": space,
        "finite": all(_finite_vector(point) for point in points),
        "min": tuple(minimum),
        "max": tuple(maximum),
        "center": tuple(center),
        "size": tuple(size),
        "diagonal": math.sqrt(sum(value * value for value in size)),
    }


def topology_report(obj, edge_tolerance=DEFAULT_EDGE_TOLERANCE, area_tolerance=DEFAULT_AREA_TOLERANCE):
    """Measure edges and faces that indicate invalid or degenerate topology."""
    _require_mesh(obj)
    edge_tolerance = _positive_tolerance(edge_tolerance, "edge_tolerance")
    area_tolerance = _positive_tolerance(area_tolerance, "area_tolerance")
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        boundary_edges = sum(1 for edge in bm.edges if len(edge.link_faces) == 1)
        non_manifold_edges = sum(1 for edge in bm.edges if len(edge.link_faces) > 2)
        wire_edges = sum(1 for edge in bm.edges if len(edge.link_faces) == 0)
        degenerate_edges = sum(1 for edge in bm.edges if edge.calc_length() <= edge_tolerance)
        zero_area_faces = sum(1 for face in bm.faces if face.calc_area() <= area_tolerance)
        return {
            "boundary_edges": boundary_edges,
            "non_manifold_edges": non_manifold_edges,
            "wire_edges": wire_edges,
            "degenerate_edges": degenerate_edges,
            "zero_area_faces": zero_area_faces,
            "edge_tolerance": edge_tolerance,
            "area_tolerance": area_tolerance,
            "is_closed": boundary_edges == 0 and wire_edges == 0,
            "is_manifold": non_manifold_edges == 0 and wire_edges == 0,
        }
    finally:
        bm.free()


def signed_volume(obj):
    """Return local and world signed volumes plus the world determinant.

    ``local_signed_volume`` is positive for outward-facing normals. The world
    volume multiplies by the transform determinant, so a mirrored object reports
    the correspondingly flipped world volume. ``absolute_volume`` is provided for
    measurement only; validation checks the signed value.
    """
    _require_mesh(obj)
    if not finite_coordinates(obj)[0]:
        raise ValueError("cannot compute volume with non-finite coordinates")
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        local = float(bm.calc_volume(signed=True))
    finally:
        bm.free()
    determinant = float(obj.matrix_world.determinant())
    world = local * determinant
    return {
        "local_signed_volume": local,
        "world_signed_volume": world,
        "absolute_volume": abs(local),
        "world_determinant": determinant,
        "finite": math.isfinite(local) and math.isfinite(world),
    }


def material_report(obj):
    """Measure material slots and face assignments.

    ``unassigned_faces`` counts faces whose ``material_index`` is outside the
    slot range. ``empty_slots`` counts slots with no material datablock.
    """
    _require_mesh(obj)
    slots = [slot.material.name if slot.material else None for slot in obj.material_slots]
    indices = [polygon.material_index for polygon in obj.data.polygons]
    invalid_indices = sum(1 for index in indices if index < 0 or index >= len(slots))
    valid_indices = [index for index in indices if 0 <= index < len(slots)]
    per_slot = {}
    for index in valid_indices:
        key = str(index)
        per_slot[key] = per_slot.get(key, 0) + 1
    return {
        "slots": slots,
        "slot_count": len(slots),
        "empty_slots": sum(1 for material in slots if material is None),
        "faces": len(indices),
        "unassigned_faces": invalid_indices,
        "assigned_faces": len(indices) - invalid_indices,
        "per_slot": per_slot,
        "all_faces_assigned": bool(indices) and invalid_indices == 0 and all(material is not None for material in slots),
    }


def uv_layer_report(obj):
    """Measure UV layers, loop counts and finite coordinates."""
    _require_mesh(obj)
    layers = []
    for layer in obj.data.uv_layers:
        non_finite = sum(
            1
            for item in layer.data
            if not (math.isfinite(float(item.uv[0])) and math.isfinite(float(item.uv[1])))
        )
        layers.append(
            {
                "name": layer.name,
                "loops": len(layer.data),
                "non_finite": non_finite,
                "active": layer == obj.data.uv_layers.active,
                "loop_count_matches": len(layer.data) == len(obj.data.loops),
            }
        )
    return {
        "layers": layers,
        "count": len(layers),
        "has_uv": bool(layers),
        "active": obj.data.uv_layers.active.name if obj.data.uv_layers.active else None,
        "all_finite": all(layer["non_finite"] == 0 for layer in layers),
        "all_loop_counts_match": all(layer["loop_count_matches"] for layer in layers),
    }


def mesh_statistics(
    obj,
    edge_tolerance=DEFAULT_EDGE_TOLERANCE,
    area_tolerance=DEFAULT_AREA_TOLERANCE,
):
    """Return all measured mesh statistics without judging validity."""
    _require_mesh(obj)
    finite, vertex_count, non_finite_indices = finite_coordinates(obj)
    report = {
        "object": obj.name,
        "mesh": obj.data.name,
        "counts": mesh_counts(obj),
        "finite_coordinates": finite,
        "vertex_count": vertex_count,
        "non_finite_vertices": non_finite_indices,
        "transform": transform_report(obj),
        "local_bounds": mesh_bounds(obj, "LOCAL"),
        "world_bounds": mesh_bounds(obj, "WORLD"),
        "topology": topology_report(obj, edge_tolerance, area_tolerance),
        "materials": material_report(obj),
        "uv": uv_layer_report(obj),
    }
    if finite:
        report["volume"] = signed_volume(obj)
    else:
        report["volume"] = {
            "local_signed_volume": None,
            "world_signed_volume": None,
            "absolute_volume": None,
            "world_determinant": None,
            "finite": False,
        }
    return report


def _add_check(checks, name, passed, measured, expected, details=None):
    checks.append(
        {
            "name": name,
            "status": "PASS" if passed else "FAIL",
            "measured": measured,
            "expected": expected,
            "details": details,
        }
    )


def validate_mesh(
    obj,
    closed_solid=False,
    expected_counts=None,
    max_triangles=None,
    max_dimensions=None,
    min_dimensions=None,
    require_materials=False,
    require_uv=False,
    require_positive_volume=True,
    fail_on_degenerate=None,
    edge_tolerance=DEFAULT_EDGE_TOLERANCE,
    area_tolerance=DEFAULT_AREA_TOLERANCE,
    volume_tolerance=DEFAULT_VOLUME_TOLERANCE,
):
    """Validate a mesh and return a machine-readable report.

    ``closed_solid=True`` requires a watertight, manifold, outward-wound mesh.
    ``closed_solid=False`` permits boundary edges for intentionally open
    surfaces but still rejects non-manifold and wire edges. Degenerate edges and
    zero-area faces only fail an open surface when ``fail_on_degenerate=True``;
    they always fail a closed solid.

    ``expected_counts`` accepts any of ``vertices``, ``edges``, ``faces``,
    ``loops`` and ``triangles``. ``max_triangles`` applies to the evaluated mesh,
    so modifiers are included. ``max_dimensions`` and ``min_dimensions`` accept a
    scalar or three values and are measured in world-space meters.
    """
    _require_mesh(obj)
    closed_solid = bool(closed_solid)
    if fail_on_degenerate is None:
        fail_on_degenerate = closed_solid
    fail_on_degenerate = bool(fail_on_degenerate)
    edge_tolerance = _positive_tolerance(edge_tolerance, "edge_tolerance")
    area_tolerance = _positive_tolerance(area_tolerance, "area_tolerance")
    volume_tolerance = _positive_tolerance(volume_tolerance, "volume_tolerance")
    max_dimensions = _dimension_limits(max_dimensions, "max_dimensions")
    min_dimensions = _dimension_limits(min_dimensions, "min_dimensions")
    if max_triangles is not None:
        max_triangles = int(max_triangles)
        if max_triangles < 0:
            raise ValueError("max_triangles must be non-negative")
    if expected_counts is not None:
        if not isinstance(expected_counts, dict):
            raise TypeError("expected_counts must be a dictionary")
        unknown = set(expected_counts) - {"vertices", "edges", "faces", "loops", "triangles"}
        if unknown:
            raise ValueError("unknown expected_counts keys: {}".format(sorted(unknown)))

    statistics = mesh_statistics(obj, edge_tolerance, area_tolerance)
    counts = statistics["counts"]
    topology = statistics["topology"]
    volume = statistics["volume"]
    materials = statistics["materials"]
    uv = statistics["uv"]
    checks = []

    _add_check(
        checks,
        "non_empty_mesh",
        counts["vertices"] > 0 and counts["faces"] > 0,
        {"vertices": counts["vertices"], "faces": counts["faces"]},
        "vertices > 0 and faces > 0",
    )
    _add_check(
        checks,
        "finite_coordinates",
        statistics["finite_coordinates"],
        {
            "non_finite_vertices": len(statistics["non_finite_vertices"]),
            "indices": statistics["non_finite_vertices"][:10],
        },
        "0 non-finite vertices",
    )
    _add_check(
        checks,
        "finite_transform",
        statistics["transform"]["finite"],
        statistics["transform"]["non_finite"],
        "no non-finite transform components",
    )
    _add_check(
        checks,
        "finite_bounds",
        statistics["local_bounds"]["finite"] and statistics["world_bounds"]["finite"],
        {
            "local": statistics["local_bounds"]["finite"],
            "world": statistics["world_bounds"]["finite"],
        },
        "both bounds finite",
    )

    if expected_counts:
        for key, expected in sorted(expected_counts.items()):
            _add_check(
                checks,
                "count_{}".format(key),
                counts[key] == int(expected),
                counts[key],
                int(expected),
            )

    if max_triangles is not None:
        _add_check(
            checks,
            "triangle_budget",
            counts["evaluated_triangles"] <= max_triangles,
            counts["evaluated_triangles"],
            "<= {}".format(max_triangles),
        )

    size = statistics["world_bounds"]["size"]
    if max_dimensions is not None:
        _add_check(
            checks,
            "max_dimensions",
            all(size[axis] <= max_dimensions[axis] for axis in range(3)),
            tuple(size),
            "each axis <= {}".format(max_dimensions),
        )
    if min_dimensions is not None:
        _add_check(
            checks,
            "min_dimensions",
            all(size[axis] >= min_dimensions[axis] for axis in range(3)),
            tuple(size),
            "each axis >= {}".format(min_dimensions),
        )

    _add_check(
        checks,
        "manifold_edges",
        topology["non_manifold_edges"] == 0 and topology["wire_edges"] == 0,
        {
            "non_manifold_edges": topology["non_manifold_edges"],
            "wire_edges": topology["wire_edges"],
        },
        "0 non-manifold and 0 wire edges",
    )

    if closed_solid:
        _add_check(
            checks,
            "closed_surface",
            topology["boundary_edges"] == 0,
            topology["boundary_edges"],
            "0 boundary edges",
        )

    if fail_on_degenerate:
        _add_check(
            checks,
            "no_degenerate_geometry",
            topology["zero_area_faces"] == 0 and topology["degenerate_edges"] == 0,
            {
                "zero_area_faces": topology["zero_area_faces"],
                "degenerate_edges": topology["degenerate_edges"],
            },
            {"zero_area_faces": 0, "degenerate_edges": 0},
        )

    if closed_solid:
        _add_check(
            checks,
            "finite_volume",
            volume["finite"],
            volume["local_signed_volume"],
            "finite signed volume",
        )
        if volume["finite"]:
            _add_check(
                checks,
                "non_zero_volume",
                abs(volume["local_signed_volume"]) > volume_tolerance,
                volume["local_signed_volume"],
                "abs(volume) > {}".format(volume_tolerance),
            )
            if require_positive_volume:
                _add_check(
                    checks,
                    "outward_winding",
                    volume["local_signed_volume"] > 0.0,
                    volume["local_signed_volume"],
                    "> 0 (positive signed volume)",
                    details="Negative signed volume means inverted face winding.",
                )

    if require_materials:
        _add_check(
            checks,
            "material_slots",
            materials["slot_count"] > 0,
            materials["slots"],
            "at least one material slot",
        )
        _add_check(
            checks,
            "no_empty_material_slots",
            materials["empty_slots"] == 0,
            materials["empty_slots"],
            0,
        )
        _add_check(
            checks,
            "all_faces_assigned",
            materials["faces"] > 0 and materials["unassigned_faces"] == 0,
            {
                "assigned": materials["assigned_faces"],
                "unassigned": materials["unassigned_faces"],
            },
            "all faces use a valid material index",
        )

    if require_uv:
        _add_check(
            checks,
            "uv_layer_available",
            uv["has_uv"],
            uv["count"],
            ">= 1 UV layer",
        )
        _add_check(
            checks,
            "uv_loop_counts",
            uv["all_loop_counts_match"],
            [layer["loops"] for layer in uv["layers"]],
            "each layer has one UV per mesh loop",
        )
        _add_check(
            checks,
            "uv_finite",
            uv["all_finite"],
            [layer["non_finite"] for layer in uv["layers"]],
            "0 non-finite UV coordinates",
        )

    passed = sum(1 for check in checks if check["status"] == "PASS")
    failed = len(checks) - passed
    return {
        "object": obj.name,
        "mesh": obj.data.name,
        "closed_solid": closed_solid,
        "require_materials": bool(require_materials),
        "require_uv": bool(require_uv),
        "tolerances": {
            "edge": edge_tolerance,
            "area": area_tolerance,
            "volume": volume_tolerance,
        },
        "statistics": statistics,
        "checks": checks,
        "passed": passed,
        "failed": failed,
        "status": "PASS" if failed == 0 else "FAIL",
    }


def validate_objects(objects, report_path=None, **kwargs):
    """Validate several meshes and optionally write the combined JSON report."""
    objects = list(objects or [])
    if not objects:
        raise ValueError("objects must contain at least one mesh object")
    reports = [validate_mesh(obj, **kwargs) for obj in objects]
    passed = sum(report["passed"] for report in reports)
    failed = sum(report["failed"] for report in reports)
    combined = {
        "objects": reports,
        "object_count": len(reports),
        "passed": passed,
        "failed": failed,
        "status": "PASS" if failed == 0 else "FAIL",
    }
    if report_path is not None:
        write_report(combined, report_path)
    return combined


def write_report(report, filepath):
    """Write a validation report as indented JSON and return the path."""
    if not isinstance(report, dict):
        raise TypeError("report must be a dictionary")
    path = Path(filepath).expanduser()
    if path.suffix.lower() != ".json":
        raise ValueError("report filepath must end with .json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return path


def create_validation_demo(report_path=None):
    """Validate a valid solid, an open surface and a deliberately inverted solid."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from primitives import create_cube, create_cylinder, create_plane

    cube = create_cube("ValidationCube", size=2.0, location=(0.0, 0.0, 1.0))
    cylinder = create_cylinder(
        "ValidationCylinder", radius=1.0, depth=2.0, vertices=32, location=(3.0, 0.0, 1.0)
    )
    plane = create_plane("ValidationPlane", size=4.0, location=(-3.0, 0.0, 0.0))

    inverted = create_cube("ValidationInvertedCube", size=2.0, location=(0.0, 4.0, 1.0))
    bm = bmesh.new()
    try:
        bm.from_mesh(inverted.data)
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
        bm.to_mesh(inverted.data)
        inverted.data.update()
    finally:
        bm.free()

    solid = validate_mesh(cube, closed_solid=True)
    hollow_closed = validate_mesh(cylinder, closed_solid=True)
    open_surface = validate_mesh(plane, closed_solid=False)
    inverted_solid = validate_mesh(inverted, closed_solid=True)
    if report_path is None:
        report_path = (
            Path(os.environ.get("BAL_OUTPUT_DIR") or (Path(__file__).resolve().parent.parent / "output"))
            / "demos"
            / "validation"
            / "validation_demo.json"
        )
    report = validate_objects(
        [cube, cylinder, plane, inverted], report_path=report_path,
        closed_solid=False,
    )
    return {
        "objects": {
            "cube": cube,
            "cylinder": cylinder,
            "plane": plane,
            "inverted": inverted,
        },
        "reports": {
            "solid": solid,
            "hollow_closed": hollow_closed,
            "open_surface": open_surface,
            "inverted_solid": inverted_solid,
        },
        "combined": report,
        "report_path": str(report_path),
    }


if __name__ == "__main__":
    demo = create_validation_demo()
    print("Validation demonstration:")
    for label, report in demo["reports"].items():
        counts = report["statistics"]["counts"]
        volume = report["statistics"]["volume"]["local_signed_volume"]
        print(
            "  {:14s} status={:4s} passed={:2d} failed={:2d} "
            "verts={:4d} faces={:4d} tris={:4d} boundary={} volume={}".format(
                label,
                report["status"],
                report["passed"],
                report["failed"],
                counts["vertices"],
                counts["faces"],
                counts["triangles"],
                report["statistics"]["topology"]["boundary_edges"],
                "n/a" if volume is None else round(volume, 6),
            )
        )
    print("  JSON report:", demo["report_path"])
