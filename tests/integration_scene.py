"""BlenderAssetLab integration scene and deliverable verification.

Builds a small mechanical assembly from the verified reference library, then
produces and independently checks every required deliverable:

* editable .blend
* selected-asset FBX and GLB exports
* 1280 x 720 CPU Cycles PNG preview
* geometry validation JSON
* export/reimport validation JSON

Run headlessly::

    blender --background --factory-startup --python-exit-code 1 \
        --python tests/integration_scene.py
"""

import json
import os
import sys
import time
import traceback
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "tests" / "references"))

from _helpers import reset_scene

import bpy

import beveled_geometry
import boolean_operations
import camera_lighting
import curves
import export
import extrusion
import materials
import modifiers
import primitives
import rendering
import validation

OUTPUT_ROOT = Path(os.environ.get("BAL_OUTPUT_DIR") or (WORKSPACE / "output"))
OUTPUT_DIR = OUTPUT_ROOT / "reference_suite" / "integration"
GEOMETRY_REPORT = OUTPUT_DIR / "geometry_validation.json"
EXPORT_REPORT = OUTPUT_DIR / "export_reimport_validation.json"
INTEGRATION_REPORT = OUTPUT_DIR / "integration_report.json"


def check(checks, name, passed, measured, expected):
    checks.append(
        {
            "name": name,
            "status": "PASS" if passed else "FAIL",
            "measured": measured,
            "expected": expected,
        }
    )


def build_scene():
    reset_scene()

    enclosure = beveled_geometry.create_beveled_box(
        "MechanicalEnclosure",
        dimensions=(3.2, 2.4, 2.0),
        bevel_width=0.08,
        segments=3,
        location=(-3.0, 0.0, 1.0),
    )

    bracket_profile = [
        (-0.9, -0.9),
        (0.9, -0.9),
        (0.9, -0.5),
        (0.2, -0.5),
        (0.2, 0.9),
        (-0.3, 0.9),
        (-0.3, -0.5),
        (-0.9, -0.5),
    ]
    bracket = extrusion.extrude_profile(
        "ExtrudedBracket", profile=bracket_profile, depth=0.8, location=(0.0, 0.0, 0.7)
    )
    beveled_geometry.bevel_custom_mesh(bracket, width=0.025, segments=2, apply=True)

    hollow = primitives.create_cylinder(
        "HollowCylinder", radius=0.9, depth=2.0, vertices=48, location=(3.3, 0.0, 1.1)
    )
    bore = primitives.create_cylinder(
        "HollowCylinderBore", radius=0.62, depth=2.4, vertices=48, location=(3.3, 0.0, 1.1)
    )
    boolean_operations.boolean_difference(hollow, bore)

    core = primitives.create_cylinder(
        "EmissiveCore", radius=0.4, depth=1.4, vertices=32, location=(3.3, 0.0, 1.1)
    )

    pipe_curve = curves.create_cable(
        "CurvedPipe",
        points=[
            (-4.3, 1.7, 1.1),
            (-3.9, 1.9, 2.5),
            (-3.0, 1.9, 3.0),
            (-2.1, 1.9, 2.6),
            (-1.6, 1.7, 1.2),
        ],
        radius=0.12,
        resolution=4,
    )
    pipe = curves.curve_to_mesh(pipe_curve)
    pipe.name = "CurvedPipe"

    ribs = primitives.create_box(
        "StructuralRib",
        dimensions=(0.12, 1.8, 0.25),
        location=(-4.2, 0.0, 2.05),
    )
    array = modifiers.add_array_modifier(
        ribs, count=7, constant_offset=(0.4, 0.0, 0.0), use_relative=False
    )
    modifiers.apply_modifier(ribs, array.name)

    ground = primitives.create_plane("GroundPlane", size=16.0, location=(0.0, 0.0, 0.0))

    enclosure_material = materials.create_metal_material(
        "EnclosureMetal", base_color=(0.32, 0.36, 0.42, 1.0), roughness=0.32
    )
    bracket_material = materials.create_metal_material(
        "BracketCopper", base_color=(0.65, 0.32, 0.14, 1.0), roughness=0.28
    )
    tube_material = materials.create_metal_material(
        "TubeSteel", base_color=(0.45, 0.50, 0.58, 1.0), roughness=0.22
    )
    rib_material = materials.create_metal_material(
        "RibMetal", base_color=(0.22, 0.24, 0.28, 1.0), roughness=0.40
    )
    pipe_material = materials.create_dielectric_material(
        "PipePaint", base_color=(0.78, 0.30, 0.12, 1.0), roughness=0.35
    )
    core_material = materials.create_emissive_material(
        "CoreEmissive", color=(1.0, 0.42, 0.10, 1.0), strength=8.0
    )
    ground_material = materials.create_dielectric_material(
        "GroundFinish", base_color=(0.05, 0.055, 0.065, 1.0), roughness=0.75
    )

    def assign_clean(obj, material):
        # Applying a Boolean can leave an empty material slot; fill it instead
        # of appending a second slot.
        empty = next(
            (index for index, slot in enumerate(obj.material_slots) if slot.material is None),
            None,
        )
        if empty is None:
            materials.assign_material(obj, material)
        else:
            materials.assign_material(obj, material, slot_index=empty)

    for obj, material in (
        (enclosure, enclosure_material),
        (bracket, bracket_material),
        (hollow, tube_material),
        (core, core_material),
        (pipe, pipe_material),
        (ribs, rib_material),
        (ground, ground_material),
    ):
        assign_clean(obj, material)

    assets = [enclosure, bracket, hollow, core, pipe, ribs]
    bounds = camera_lighting.world_space_bounds(assets)
    camera = camera_lighting.create_camera("IntegrationCamera", lens=48.0)
    camera_lighting.frame_objects(
        camera, assets, margin=1.22, direction=(1.0, -1.35, 0.75)
    )
    camera_lighting.set_scene_camera(camera)
    lights = camera_lighting.create_studio_lighting(target=bounds["center"], radius=7.0)
    camera_lighting.configure_world(color=(0.025, 0.03, 0.04), strength=0.45)

    return {
        "assets": assets,
        "ground": ground,
        "camera": camera,
        "lights": lights,
        "materials": {
            "enclosure": enclosure_material,
            "bracket": bracket_material,
            "tube": tube_material,
            "ribs": rib_material,
            "pipe": pipe_material,
            "core": core_material,
            "ground": ground_material,
        },
        "roles": {
            "MechanicalEnclosure": "beveled mechanical enclosure",
            "ExtrudedBracket": "custom extruded component",
            "HollowCylinder": "hollow cylindrical component",
            "CurvedPipe": "curved pipe",
            "StructuralRib": "repeated structural elements (array of 7)",
            "EmissiveCore": "metallic/emissive accent",
        },
        "bounds": bounds,
    }


def main():
    started = time.perf_counter()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    checks = []
    try:
        scene = build_scene()
        assets = scene["assets"]
        ground = scene["ground"]

        geometry = validation.validate_objects(
            assets,
            report_path=GEOMETRY_REPORT,
            closed_solid=True,
            require_materials=True,
            max_triangles=50000,
        )
        ground_validation = validation.validate_mesh(
            ground, closed_solid=False, require_materials=True, max_triangles=100
        )
        geometry_document = {
            "closed_solids": geometry,
            "open_surface": ground_validation,
            "status": "PASS"
            if geometry["status"] == "PASS" and ground_validation["status"] == "PASS"
            else "FAIL",
        }
        validation.write_report(geometry_document, GEOMETRY_REPORT)
        check(checks, "geometry_validation", geometry["status"] == "PASS", geometry["status"], "PASS")
        check(
            checks,
            "ground_open_surface",
            ground_validation["status"] == "PASS",
            ground_validation["status"],
            "PASS",
        )
        for item in geometry["objects"]:
            check(
                checks,
                "closed_{}".format(item["object"]),
                item["status"] == "PASS",
                {"status": item["status"], "volume": item["statistics"]["volume"]["local_signed_volume"]},
                "PASS with positive signed volume",
            )

        preview_path = OUTPUT_DIR / "integration_preview.png"
        render = rendering.render_scene(
            bpy.context.scene,
            preview_path,
            samples=32,
            resolution=(1280, 720),
            threads=8,
            transparent=False,
            validate=True,
        )
        stats = render["statistics"]
        check(
            checks,
            "preview_exists",
            Path(render["path"]).is_file() and stats["bytes"] > 0,
            {"path": render["path"], "bytes": stats["bytes"]},
            "existing non-empty PNG",
        )
        check(
            checks,
            "preview_dimensions",
            (stats["width"], stats["height"]) == (1280, 720),
            (stats["width"], stats["height"]),
            (1280, 720),
        )
        check(checks, "preview_opaque", stats["opaque_fraction"] > 0.99, stats["opaque_fraction"], "> 0.99")
        check(checks, "preview_color_range", stats["rgb_range"] > 0.05, stats["rgb_range"], "> 0.05")
        check(checks, "preview_color_std", stats["rgb_std"] > 0.01, stats["rgb_std"], "> 0.01")

        blend_path = export.save_blend(OUTPUT_DIR / "integration_scene.blend")
        blend = export.blend_report(blend_path)
        check(checks, "blend_saved", blend["status"] == "PASS", blend["header"], "valid BLENDER file")
        check(
            checks,
            "blend_contains_assets",
            all(name in blend["objects"] for name in scene["roles"]),
            blend["objects"],
            sorted(scene["roles"]),
        )

        object_rows = [
            {
                "name": obj.name,
                "role": scene["roles"].get(obj.name, "support"),
                "dimensions": tuple(round(value, 6) for value in obj.dimensions),
                "volume": round(validation.signed_volume(obj)["world_signed_volume"], 6),
            }
            for obj in assets + [ground]
        ]
        source_snapshot = export.mesh_snapshot(assets)
        fbx = export.export_fbx(assets, OUTPUT_DIR / "integration_scene.fbx")
        glb = export.export_glb(assets, OUTPUT_DIR / "integration_scene.glb")
        check(checks, "fbx_written", Path(fbx["path"]).is_file() and fbx["bytes"] > 0, fbx["bytes"], "> 0 bytes")
        check(checks, "glb_written", Path(glb["path"]).is_file() and glb["bytes"] > 0, glb["bytes"], "> 0 bytes")

        fbx_import = export.import_asset(fbx["path"], clear_scene=True)
        fbx_verification = export.verify_reimport(source_snapshot, fbx_import["objects"])
        glb_import = export.import_asset(glb["path"], clear_scene=True)
        glb_verification = export.verify_reimport(source_snapshot, glb_import["objects"])
        check(checks, "fbx_reimport", fbx_verification["status"] == "PASS", fbx_verification["status"], "PASS")
        check(checks, "glb_reimport", glb_verification["status"] == "PASS", glb_verification["status"], "PASS")

        export_document = {
            "units": {
                "internal": "meters",
                "unreal_centimeters_per_meter": export.UNREAL_CENTIMETERS_PER_METER,
                "unreal_compatibility": "documented, not independently verified in Unreal Engine",
            },
            "source_snapshot": source_snapshot,
            "fbx": {"export": fbx, "reimport": fbx_verification},
            "glb": {"export": glb, "reimport": glb_verification},
            "status": "PASS"
            if fbx_verification["status"] == "PASS" and glb_verification["status"] == "PASS"
            else "FAIL",
        }
        export.write_report(export_document, EXPORT_REPORT)

        passed = sum(1 for item in checks if item["status"] == "PASS")
        failed = len(checks) - passed
        duration = time.perf_counter() - started
        report = {
            "status": "PASS" if failed == 0 else "FAIL",
            "duration_seconds": round(duration, 3),
            "blender_version": bpy.app.version_string,
            "objects": object_rows,
            "checks": checks,
            "passed": passed,
            "failed": failed,
            "geometry_report": str(GEOMETRY_REPORT),
            "export_report": str(EXPORT_REPORT),
            "preview": render,
            "blend": blend,
            "fbx": fbx_verification,
            "glb": glb_verification,
            "deliverables": {
                "blend": blend["path"],
                "fbx": fbx["path"],
                "glb": glb["path"],
                "preview": render["path"],
                "geometry_report": str(GEOMETRY_REPORT),
                "export_report": str(EXPORT_REPORT),
            },
        }
        validation.write_report(report, INTEGRATION_REPORT)
        print("Integration scene:")
        print("  status: {}".format(report["status"]))
        for item in report["objects"]:
            print(
                "  {:20s} {:36s} dims={} volume={:.6f}".format(
                    item["name"], item["role"], item["dimensions"], item["volume"]
                )
            )
        print(
            "  preview: {}x{} seconds={:.2f} rgb_range={:.3f}".format(
                stats["width"], stats["height"], render["seconds"], stats["rgb_range"]
            )
        )
        print("  fbx: {} reimport={}".format(fbx["path"], fbx_verification["status"]))
        print("  glb: {} reimport={}".format(glb["path"], glb_verification["status"]))
        print("  blend: {}".format(blend_path))
        print("  report: {}".format(INTEGRATION_REPORT))
        if failed:
            raise RuntimeError("integration checks failed: {}".format(failed))
    except Exception:
        duration = time.perf_counter() - started
        failure = {
            "status": "FAIL",
            "duration_seconds": round(duration, 3),
            "error": traceback.format_exc(),
            "checks": checks,
            "passed": sum(1 for item in checks if item["status"] == "PASS"),
            "failed": sum(1 for item in checks if item["status"] != "PASS") + 1,
        }
        if INTEGRATION_REPORT.is_file():
            validation.write_report(failure, OUTPUT_DIR / "integration_failure.json")
        else:
            validation.write_report(failure, INTEGRATION_REPORT)
        raise


if __name__ == "__main__":
    main()
