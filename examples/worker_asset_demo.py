"""Deterministic BAL worker asset-generation acceptance demonstration.

The worker supplies BAL_TOOLKIT_ROOT, BAL_INPUT_DIR and BAL_OUTPUT_DIR. This
script writes only to the output directory and uses the installed v1.0.0
reference toolkit. Dimensions are meters; Blender is Z-up.
"""

import json
import os
import sys
from pathlib import Path

import bpy


toolkit_root = Path(os.environ["BAL_TOOLKIT_ROOT"])
output_dir = Path(os.environ["BAL_OUTPUT_DIR"])
output_dir.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(toolkit_root / "references"))

import camera_lighting
import export
import materials
import primitives
import rendering
import validation


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0

    body = primitives.create_box("DemoBody", dimensions=(2.0, 1.2, 0.8), location=(0.0, 0.0, 0.4))
    marker = primitives.create_cylinder("DemoMarker", radius=0.28, depth=0.35, vertices=32, location=(0.0, 0.0, 0.975))
    materials.assign_material(body, materials.create_metal_material("DemoMetal", (0.12, 0.32, 0.62, 1.0), 0.28))
    materials.assign_material(marker, materials.create_dielectric_material("DemoAccent", (0.9, 0.28, 0.08, 1.0), 0.32))
    assets = [body, marker]

    geometry = [validation.validate_mesh(obj, closed_solid=True, max_triangles=200, require_materials=True) for obj in assets]
    if any(item["status"] != "PASS" for item in geometry):
        raise RuntimeError("geometry validation failed")

    camera = camera_lighting.create_camera("DemoCamera", lens=52.0)
    camera_lighting.frame_objects(camera, assets, margin=1.35, direction=(1.3, -1.5, 0.9), aspect=4.0 / 3.0)
    camera_lighting.set_scene_camera(camera)
    camera_lighting.create_studio_lighting(target=(0.0, 0.0, 0.45), radius=2.8, energy_scale=0.75)

    blend_path = export.save_blend(output_dir / "demo.blend")
    fbx = export.export_fbx(assets, output_dir / "demo.fbx")
    glb = export.export_glb(assets, output_dir / "demo.glb")
    render = rendering.render_scene(
        scene, output_dir / "preview.png", samples=16, resolution=(320, 240),
        threads=4, transparent=False, denoise=False, max_bounces=4, validate=True,
    )
    report = {
        "schema": "blenderassetlab.demo-report.v1",
        "status": "PASS",
        "units": "meters",
        "orientation": "Blender Z-up; GLB exported Y-up",
        "objects": [obj.name for obj in assets],
        "geometry": geometry,
        "blend": export.blend_report(blend_path),
        "fbx": fbx,
        "glb": glb,
        "render": render,
    }
    (output_dir / "validation_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({"status": "PASS", "artifacts": ["demo.blend", "demo.fbx", "demo.glb", "preview.png", "validation_report.json"]}, sort_keys=True))


if __name__ == "__main__":
    main()
