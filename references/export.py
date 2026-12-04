"""Editable .blend saving, FBX/GLB export, reimport and geometry comparison.

Units and orientation
---------------------
All geometry is authored in **meters** with Blender's Z-up, right-handed axes.
The exported files use conventions that Unreal Engine's importers understand:

* FBX: ``apply_scale_options='FBX_SCALE_ALL'``, ``global_scale=1.0``,
  ``axis_forward='-Z'``, ``axis_up='Y'``. Unreal's FBX importer converts the
  Y-up file to UE's Z-up, left-handed space.
* glTF/GLB: ``export_yup=True`` (the glTF standard). Unreal's glTF importer
  performs the axis conversion.

The intended Unreal conversion is **1 meter = 100 centimeters**. Use
``meters_to_unreal_centimeters`` for explicit values. This module verifies a
Blender export/reimport round trip; it does **not** prove Unreal Engine
compatibility, because no Unreal import test is performed here.

Reimport comparison uses documented tolerances (default: 0.1 mm for bounds,
1% for signed volume). FBX preserves quads, while GLB triangulates, so triangle
counts and combined world bounds are compared rather than raw vertex/face counts.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/export.py
"""

import json
import math
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector

UNREAL_CENTIMETERS_PER_METER = 100.0


class ExportValidationError(ValueError):
    """Raised when an export file is missing, invalid or fails comparison."""


def meters_to_unreal_centimeters(meters):
    """Convert meters to Unreal Engine centimeters (1 m = 100 cm)."""
    meters = float(meters)
    if not math.isfinite(meters) or meters < 0.0:
        raise ValueError("meters must be finite and non-negative")
    return meters * UNREAL_CENTIMETERS_PER_METER


def _require_assets(objects):
    objects = list(objects or [])
    if not objects:
        raise ValueError("objects must contain at least one object")
    for obj in objects:
        if not hasattr(obj, "type"):
            raise TypeError("all objects must be Blender objects")
        if obj.name not in bpy.context.view_layer.objects:
            raise ValueError("object {!r} is not linked into the current view layer".format(obj.name))
    return objects


def _validate_suffix(filepath, suffixes, label):
    path = Path(filepath).expanduser()
    if path.suffix.lower() not in set(suffixes):
        raise ValueError("{} filepath must end with {}".format(label, " or ".join(sorted(suffixes))))
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _select_only(objects):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.context.view_layer.update()


def _evaluated_triangles(obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        mesh.calc_loop_triangles()
        return len(mesh.loop_triangles)
    finally:
        evaluated.to_mesh_clear()


def _object_bounds(obj):
    points = [obj.matrix_world @ vertex.co for vertex in obj.data.vertices]
    if not points:
        raise ValueError("object {!r} has no vertices".format(obj.name))
    minimum = Vector(min(point[axis] for point in points) for axis in range(3))
    maximum = Vector(max(point[axis] for point in points) for axis in range(3))
    return minimum, maximum


def material_base_color(material):
    """Return the Principled BSDF base color, or ``None`` when unavailable."""
    if material is None or not material.use_nodes or material.node_tree is None:
        return None
    principled = next(
        (node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED"),
        None,
    )
    if principled is None or "Base Color" not in principled.inputs:
        return None
    return tuple(float(value) for value in principled.inputs["Base Color"].default_value)


def mesh_snapshot(objects):
    """Measure exported geometry for later reimport comparison.

    The snapshot contains per-object triangles, material slots, local/world
    signed volume and bounds, plus combined world bounds, total triangles and
    total world signed volume.
    """
    objects = [obj for obj in (objects or []) if getattr(obj, "type", None) == "MESH"]
    if not objects:
        raise ValueError("objects must contain at least one mesh object")
    from validation import signed_volume

    entries = []
    minimum = [math.inf] * 3
    maximum = [-math.inf] * 3
    total_triangles = 0
    total_volume = 0.0
    material_colors = {}
    for obj in objects:
        obj.data.calc_loop_triangles()
        triangles = _evaluated_triangles(obj)
        object_min, object_max = _object_bounds(obj)
        for axis in range(3):
            minimum[axis] = min(minimum[axis], object_min[axis])
            maximum[axis] = max(maximum[axis], object_max[axis])
        volume = signed_volume(obj)["world_signed_volume"]
        slots = []
        for slot in obj.material_slots:
            name = slot.material.name if slot.material else None
            slots.append(name)
            if slot.material is not None:
                material_colors[name] = material_base_color(slot.material)
        total_triangles += triangles
        total_volume += volume
        entries.append(
            {
                "name": obj.name,
                "triangles": triangles,
                "signed_volume": volume,
                "material_slots": slots,
                "bounds_min": tuple(object_min),
                "bounds_max": tuple(object_max),
            }
        )
    return {
        "object_count": len(objects),
        "objects": entries,
        "bounds_min": tuple(minimum),
        "bounds_max": tuple(maximum),
        "dimensions": tuple(maximum[axis] - minimum[axis] for axis in range(3)),
        "triangles": total_triangles,
        "signed_volume": total_volume,
        "material_colors": material_colors,
    }


def save_blend(filepath):
    """Save a full editable .blend copy and return its path.

    ``copy=True`` writes the file without changing the current session's file
    path, so callers can continue working and inspect the saved copy.
    """
    path = _validate_suffix(filepath, {".blend"}, "blend")
    if bpy.context.object is not None and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    result = bpy.ops.wm.save_as_mainfile(filepath=str(path), check_existing=False, copy=True)
    if "FINISHED" not in result:
        raise ExportValidationError("blend save did not finish: {}".format(result))
    if not path.is_file() or path.stat().st_size <= 0:
        raise ExportValidationError("blend file was not written: {}".format(path))
    return path


def blend_report(filepath):
    """Verify a saved .blend file and list its objects and materials."""
    path = Path(filepath).expanduser()
    if not path.is_file():
        raise ExportValidationError("blend file does not exist: {}".format(path))
    with path.open("rb") as handle:
        header = handle.read(7)
    if header != b"BLENDER":
        raise ExportValidationError("file is not a Blender file: {}".format(path))
    try:
        with bpy.data.libraries.load(str(path)) as (source, _destination):
            object_names = list(source.objects)
            material_names = list(source.materials)
            mesh_names = list(source.meshes)
    except (RuntimeError, ValueError) as error:
        raise ExportValidationError("cannot read blend file {}: {}".format(path, error))
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "header": header.decode("ascii"),
        "objects": object_names,
        "meshes": mesh_names,
        "materials": material_names,
        "status": "PASS" if object_names else "FAIL",
    }


def export_fbx(
    objects,
    filepath,
    global_scale=1.0,
    axis_forward="-Z",
    axis_up="Y",
    apply_modifiers=False,
    embed_textures=False,
):
    """Export selected mesh assets to FBX with explicit Unreal-oriented axes.

    ``global_scale`` is a multiplier applied on top of the internal meter unit.
    The default 1.0 keeps meters; Unreal's importer converts to centimeters at
    import time and should be configured with a 100x unit scale / "Convert
    Scene". ``apply_modifiers`` bakes mesh modifiers into the export.
    """
    objects = _require_assets(objects)
    path = _validate_suffix(filepath, {".fbx"}, "FBX")
    global_scale = float(global_scale)
    if not math.isfinite(global_scale) or global_scale <= 0.0:
        raise ValueError("global_scale must be finite and positive")
    if axis_forward not in {"X", "Y", "Z", "-X", "-Y", "-Z"}:
        raise ValueError("axis_forward must be X, Y, Z, -X, -Y or -Z")
    if axis_up not in {"X", "Y", "Z", "-X", "-Y", "-Z"}:
        raise ValueError("axis_up must be X, Y, Z, -X, -Y or -Z")
    if axis_forward.lstrip("-") == axis_up.lstrip("-"):
        raise ValueError("axis_forward and axis_up must use different axes")
    _select_only(objects)
    result = bpy.ops.export_scene.fbx(
        filepath=str(path),
        use_selection=True,
        apply_scale_options="FBX_SCALE_ALL",
        global_scale=global_scale,
        axis_forward=axis_forward,
        axis_up=axis_up,
        use_mesh_modifiers=bool(apply_modifiers),
        object_types={"MESH"},
        add_leaf_bones=False,
        path_mode="AUTO",
        embed_textures=bool(embed_textures),
    )
    if "FINISHED" not in result:
        raise ExportValidationError("FBX export did not finish: {}".format(result))
    if not path.is_file() or path.stat().st_size <= 0:
        raise ExportValidationError("FBX file was not written: {}".format(path))
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "format": "FBX",
        "settings": {
            "apply_scale_options": "FBX_SCALE_ALL",
            "global_scale": global_scale,
            "axis_forward": axis_forward,
            "axis_up": axis_up,
            "units": "meters",
            "apply_modifiers": bool(apply_modifiers),
        },
        "snapshot": mesh_snapshot(objects),
    }


def export_glb(objects, filepath, apply_modifiers=False):
    """Export selected mesh assets to a binary glTF (GLB) file.

    glTF is defined in meters and exported Y-up (``export_yup=True``); Unreal's
    glTF importer converts the axes and units on import.
    """
    objects = _require_assets(objects)
    path = _validate_suffix(filepath, {".glb"}, "GLB")
    _select_only(objects)
    result = bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLB",
        use_selection=True,
        export_apply=bool(apply_modifiers),
        export_yup=True,
        export_materials="EXPORT",
        export_texcoords=True,
        export_normals=True,
        export_cameras=False,
        export_lights=False,
        export_extras=True,
    )
    if "FINISHED" not in result:
        raise ExportValidationError("GLB export did not finish: {}".format(result))
    if not path.is_file() or path.stat().st_size <= 0:
        raise ExportValidationError("GLB file was not written: {}".format(path))
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "format": "GLB",
        "settings": {
            "export_format": "GLB",
            "export_yup": True,
            "units": "meters",
            "apply_modifiers": bool(apply_modifiers),
        },
        "snapshot": mesh_snapshot(objects),
    }


def _clear_scene():
    if bpy.context.object is not None and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for collection in (bpy.data.meshes, bpy.data.materials, bpy.data.curves, bpy.data.cameras, bpy.data.lights):
        for datablock in list(collection):
            if datablock.users == 0:
                collection.remove(datablock)


def import_asset(filepath, file_format=None, clear_scene=True):
    """Import an FBX/GLB into a clean scene and return the imported objects."""
    path = Path(filepath).expanduser()
    if not path.is_file():
        raise ExportValidationError("export file does not exist: {}".format(path))
    if file_format is None:
        file_format = path.suffix.lower().lstrip(".")
    file_format = file_format.lower()
    if file_format not in {"fbx", "glb", "gltf"}:
        raise ValueError("file_format must be fbx, glb or gltf")
    if clear_scene:
        _clear_scene()
    before = set(bpy.context.scene.objects)
    if file_format == "fbx":
        result = bpy.ops.import_scene.fbx(filepath=str(path))
    elif file_format == "glb":
        result = bpy.ops.import_scene.gltf(filepath=str(path))
    else:
        result = bpy.ops.import_scene.gltf(filepath=str(path))
    if "FINISHED" not in result:
        raise ExportValidationError("{} import did not finish: {}".format(file_format, result))
    imported = [obj for obj in bpy.context.scene.objects if obj not in before]
    if not imported:
        raise ExportValidationError("{} import created no objects".format(file_format))
    bpy.context.view_layer.update()
    meshes = [obj for obj in imported if obj.type == "MESH"]
    return {
        "path": str(path),
        "format": file_format.upper(),
        "objects": imported,
        "mesh_count": len(meshes),
        "snapshot": mesh_snapshot(meshes) if meshes else None,
    }


def _check(checks, name, passed, measured, expected, details=None):
    checks.append(
        {
            "name": name,
            "status": "PASS" if passed else "FAIL",
            "measured": measured,
            "expected": expected,
            "details": details,
        }
    )


def verify_reimport(
    source_snapshot,
    imported_objects,
    dimension_tolerance=1e-4,
    volume_relative_tolerance=0.01,
    material_color_tolerance=0.05,
    require_names=True,
):
    """Compare reimported geometry and materials against a source snapshot.

    ``dimension_tolerance`` is the maximum absolute difference in meters for
    each combined world-space axis. ``volume_relative_tolerance`` is the maximum
    relative difference in total world signed volume. Returns a JSON-ready report.
    """
    if not isinstance(source_snapshot, dict):
        raise TypeError("source_snapshot must be a dictionary")
    dimension_tolerance = float(dimension_tolerance)
    volume_relative_tolerance = float(volume_relative_tolerance)
    material_color_tolerance = float(material_color_tolerance)
    if not math.isfinite(dimension_tolerance) or dimension_tolerance < 0.0:
        raise ValueError("dimension_tolerance must be finite and non-negative")
    if not math.isfinite(volume_relative_tolerance) or volume_relative_tolerance < 0.0:
        raise ValueError("volume_relative_tolerance must be finite and non-negative")
    if not math.isfinite(material_color_tolerance) or material_color_tolerance < 0.0:
        raise ValueError("material_color_tolerance must be finite and non-negative")
    imported = [obj for obj in (imported_objects or []) if getattr(obj, "type", None) == "MESH"]
    if not imported:
        raise ValueError("imported_objects must contain at least one mesh object")
    imported_snapshot = mesh_snapshot(imported)
    checks = []

    _check(
        checks,
        "object_count",
        imported_snapshot["object_count"] == source_snapshot["object_count"],
        imported_snapshot["object_count"],
        source_snapshot["object_count"],
    )
    if require_names:
        source_names = sorted(entry["name"] for entry in source_snapshot["objects"])
        imported_names = sorted(entry["name"] for entry in imported_snapshot["objects"])
        _check(checks, "object_names", imported_names == source_names, imported_names, source_names)

    for axis, label in enumerate(("x", "y", "z")):
        difference = abs(imported_snapshot["dimensions"][axis] - source_snapshot["dimensions"][axis])
        _check(
            checks,
            "dimension_{}".format(label),
            difference <= dimension_tolerance,
            imported_snapshot["dimensions"][axis],
            {
                "source": source_snapshot["dimensions"][axis],
                "max_abs_difference_m": dimension_tolerance,
            },
            details="absolute difference {:.9f} m".format(difference),
        )
        for key, name in (("bounds_min", "min"), ("bounds_max", "max")):
            low = abs(imported_snapshot[key][axis] - source_snapshot[key][axis])
            _check(
                checks,
                "bounds_{}_{}".format(name, label),
                low <= dimension_tolerance,
                imported_snapshot[key][axis],
                {
                    "source": source_snapshot[key][axis],
                    "max_abs_difference_m": dimension_tolerance,
                },
                details="absolute difference {:.9f} m".format(low),
            )

    _check(
        checks,
        "triangle_count",
        imported_snapshot["triangles"] == source_snapshot["triangles"],
        imported_snapshot["triangles"],
        source_snapshot["triangles"],
    )
    denominator = max(abs(source_snapshot["signed_volume"]), 1e-9)
    volume_difference = abs(imported_snapshot["signed_volume"] - source_snapshot["signed_volume"]) / denominator
    _check(
        checks,
        "signed_volume",
        volume_difference <= volume_relative_tolerance,
        imported_snapshot["signed_volume"],
        {
            "source": source_snapshot["signed_volume"],
            "max_relative_difference": volume_relative_tolerance,
        },
        details="relative difference {:.9f}".format(volume_difference),
    )

    source_colors = source_snapshot.get("material_colors", {})
    imported_colors = imported_snapshot.get("material_colors", {})
    common = sorted(set(source_colors) & set(imported_colors))
    _check(
        checks,
        "material_presence",
        (not source_colors and not imported_colors)
        or set(source_colors) == set(imported_colors),
        {
            "source": sorted(source_colors),
            "imported": sorted(imported_colors),
        },
        "same non-empty material set" if source_colors else "no materials expected",
    )
    if source_colors:
        worst = 0.0
        for name in common:
            source_color = source_colors[name]
            imported_color = imported_colors[name]
            if source_color is None or imported_color is None:
                worst = math.inf
                continue
            worst = max(
                worst,
                max(abs(source_color[index] - imported_color[index]) for index in range(3)),
            )
        _check(
            checks,
            "material_base_color",
            worst <= material_color_tolerance,
            worst,
            "<= {:.4f} per channel".format(material_color_tolerance),
        )

    passed = sum(1 for check in checks if check["status"] == "PASS")
    failed = len(checks) - passed
    return {
        "source_snapshot": source_snapshot,
        "imported_snapshot": imported_snapshot,
        "tolerances": {
            "dimension_m": dimension_tolerance,
            "volume_relative": volume_relative_tolerance,
            "material_color": material_color_tolerance,
        },
        "checks": checks,
        "passed": passed,
        "failed": failed,
        "status": "PASS" if failed == 0 else "FAIL",
    }


def write_report(report, filepath):
    """Write an export report as indented JSON and return the path."""
    if not isinstance(report, dict):
        raise TypeError("report must be a dictionary")
    path = Path(filepath).expanduser()
    if path.suffix.lower() != ".json":
        raise ValueError("report filepath must end with .json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return path


def export_demo(output_dir=None, basename="export_demo"):
    """Save .blend/FBX/GLB files, reimport both meshes and compare geometry."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import materials
    import primitives
    from validation import validate_objects

    output_dir = Path(
        output_dir
        or (
            Path(os.environ.get("BAL_OUTPUT_DIR") or (Path(__file__).resolve().parent.parent / "output"))
            / "demos"
            / "export"
        )
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    cube = primitives.create_cube("ExportCube", size=2.0, location=(0.0, 0.0, 1.0))
    cylinder = primitives.create_cylinder(
        "ExportCylinder", radius=0.6, depth=2.0, vertices=24, location=(2.2, 0.0, 1.0)
    )
    material = materials.create_principled_material(
        "ExportMaterial", base_color=(0.2, 0.55, 0.9, 1.0), roughness=0.35
    )
    materials.assign_material(cube, material)
    objects = [cube, cylinder]
    source = mesh_snapshot(objects)
    geometry = validate_objects(objects, closed_solid=True)

    blend_path = save_blend(output_dir / "{}.blend".format(basename))
    fbx_report = export_fbx(objects, output_dir / "{}.fbx".format(basename))
    glb_report = export_glb(objects, output_dir / "{}.glb".format(basename))

    fbx_import = import_asset(fbx_report["path"], clear_scene=True)
    fbx_verification = verify_reimport(source, fbx_import["objects"])

    glb_import = import_asset(glb_report["path"], clear_scene=True)
    glb_verification = verify_reimport(source, glb_import["objects"])

    report = {
        "units": {
            "internal": "meters",
            "unreal_centimeters_per_meter": UNREAL_CENTIMETERS_PER_METER,
            "unreal_note": "Conversion documented, not independently verified in Unreal Engine.",
        },
        "blend": blend_report(blend_path),
        "source_snapshot": source,
        "source_geometry_validation": geometry,
        "fbx": {
            "export": fbx_report,
            "reimport": fbx_verification,
        },
        "glb": {
            "export": glb_report,
            "reimport": glb_verification,
        },
        "status": (
            "PASS"
            if fbx_verification["status"] == "PASS"
            and glb_verification["status"] == "PASS"
            and geometry["status"] == "PASS"
            else "FAIL"
        ),
    }
    report_path = write_report(report, output_dir / "{}_report.json".format(basename))
    report["report_path"] = str(report_path)
    return report


if __name__ == "__main__":
    demo = export_demo()
    print("Export demonstration (meters, Z-up; Unreal = 100x centimeters):")
    blend = demo["blend"]
    print("  blend {} bytes={} objects={}".format(blend["path"], blend["bytes"], len(blend["objects"])))
    for label in ("fbx", "glb"):
        item = demo[label]
        export = item["export"]
        verification = item["reimport"]
        print(
            "  {:3s} {} bytes={} reimport={} checks={} volume={:.6f} dims={}".format(
                label.upper(),
                Path(export["path"]).name,
                export["bytes"],
                verification["status"],
                verification["passed"],
                verification["imported_snapshot"]["signed_volume"],
                tuple(round(value, 6) for value in verification["imported_snapshot"]["dimensions"]),
            )
        )
    print("  Unreal scale: 2.0 m = {:.0f} cm".format(meters_to_unreal_centimeters(2.0)))
    print("  report:", demo["report_path"])
