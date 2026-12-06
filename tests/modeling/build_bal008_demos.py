"""Build the two BAL-008 general-purpose mechanical-assembly demonstrations.

Demo A is an articulated industrial transfer linkage with two serial revolute
joints, a fixed end tool and two hydraulic actuators.  Demo B is a folding
sensor mast mounted on a deliberately rotated and tilted support with a single
hydraulic ram.  Both use only the public ``mechanical_assembly`` API; no
hand-coded corrective transforms are applied in the demonstrations.

Run headlessly with Blender 4.5.17::

    BAL_OUTPUT_DIR=/tmp/bal008/out blender --background --factory-startup \
        --python-exit-code 1 --python tests/modeling/build_bal008_demos.py
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import bpy
from mathutils import Matrix, Vector

from assetlab.modeling import assembly_validation, asset_pipeline
from assetlab.modeling import industrial_materials
from assetlab.modeling import mechanical_assembly as ma
from references import export, primitives, rendering, validation


def _box(name, dimensions, world_matrix, material):
    obj = primitives.create_box(name, dimensions)
    obj.matrix_world = world_matrix
    bpy.context.view_layer.update()
    industrial_materials.assign(obj, material)
    return obj


def _offset(matrix, offset):
    return matrix @ Matrix.Translation(Vector(offset))


def build_linkage():
    """Return an articulated transfer linkage assembly and its description."""
    palette = industrial_materials.standard_palette("Linkage")
    accent = industrial_materials.painted_steel(
        "LinkageAccent", color=(0.62, 0.30, 0.08, 1.0), roughness=0.38
    )
    asm = ma.MechanicalAssembly("IndustrialTransferLinkage")

    base_plinth = _box(
        "Linkage_BasePlinth",
        (1.30, 0.90, 0.25),
        Matrix.Translation((0.0, 0.0, 0.125)),
        palette["paint"],
    )
    base_column = _box(
        "Linkage_BaseColumn",
        (0.40, 0.40, 0.35),
        Matrix.Translation((0.0, 0.0, 0.425)),
        palette["paint"],
    )
    asm.add_component("base", [base_plinth, base_column], stationary=True)
    asm.add_attachment("base", "hinge", (0.0, 0.0, 0.60), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.add_attachment("base", "lift", (0.20, 0.0, 0.25), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))

    link1_body = _box(
        "Linkage_Link1Body",
        (1.90, 0.24, 0.18),
        Matrix.Translation((1.0, 0.0, 0.60)),
        accent,
    )
    link1_rib = _box(
        "Linkage_Link1Rib",
        (1.50, 0.07, 0.26),
        Matrix.Translation((1.0, 0.0, 0.60)),
        palette["metal"],
    )
    asm.add_component("link1", [link1_body, link1_rib], location=(0.0, 0.0, 0.60))
    asm.add_attachment("link1", "root", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.add_attachment("link1", "end", (2.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.add_attachment("link1", "lift", (1.20, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.add_attachment("link1", "lift2", (1.50, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.mate("link1", "root", "base", "hinge")
    asm.add_joint(
        "hinge1",
        "base",
        "link1",
        origin=(0.0, 0.0, 0.60),
        axis=(0.0, 1.0, 0.0),
        limits_degrees=(-20.0, 30.0),
        angle_degrees=0.0,
    )

    link2_body = _box(
        "Linkage_Link2Body",
        (1.80, 0.18, 0.15),
        Matrix.Translation((3.0, 0.0, 0.60)),
        palette["metal"],
    )
    asm.add_component("link2", [link2_body], location=(2.0, 0.0, 0.60))
    asm.add_attachment("link2", "root", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.add_attachment("link2", "end", (2.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.add_attachment("link2", "lift2", (0.50, 0.0, 0.15), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.mate("link2", "root", "link1", "end")
    asm.add_joint(
        "hinge2",
        "link1",
        "link2",
        origin=(2.0, 0.0, 0.0),
        axis=(0.0, 1.0, 0.0),
        limits_degrees=(-35.0, 35.0),
        angle_degrees=0.0,
    )

    tool_plate = _box(
        "Linkage_ToolPlate",
        (0.14, 0.34, 0.26),
        Matrix.Translation((4.08, 0.0, 0.60)),
        accent,
    )
    finger_a = _box(
        "Linkage_ToolFingerA",
        (0.34, 0.05, 0.08),
        Matrix.Translation((4.30, 0.13, 0.60)),
        palette["metal"],
    )
    finger_b = _box(
        "Linkage_ToolFingerB",
        (0.34, 0.05, 0.08),
        Matrix.Translation((4.30, -0.13, 0.60)),
        palette["metal"],
    )
    asm.add_component("tool", [tool_plate, finger_a, finger_b], location=(4.0, 0.0, 0.60))
    asm.add_attachment("tool", "root", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.mate("tool", "root", "link2", "end")
    asm.add_joint("tool_mount", "link2", "tool", kind="FIXED")

    asm.connect_actuator(
        "lift1",
        "base",
        "lift",
        "link1",
        "lift",
        barrel_length=0.80,
        stroke=0.50,
        min_engagement=0.15,
        barrel_radius=0.100,
        rod_radius=0.040,
        pin_radius=0.030,
        material=palette["paint"],
        rod_material=palette["metal"],
    )
    asm.connect_actuator(
        "lift2",
        "link1",
        "lift2",
        "link2",
        "lift2",
        barrel_length=0.75,
        stroke=0.50,
        min_engagement=0.15,
        barrel_radius=0.085,
        rod_radius=0.035,
        pin_radius=0.025,
        material=palette["paint"],
        rod_material=palette["metal"],
    )

    asm.define_pose("default", {"hinge1": 0.0, "hinge2": 0.0}, default=True)
    asm.define_pose("alternate", {"hinge1": 25.0, "hinge2": -20.0})
    asm.define_pose("stowed", {"hinge1": -15.0, "hinge2": -30.0})
    description = {
        "category": "articulated industrial linkage",
        "configuration": "stationary plinth, two serial revolute links, fixed gripper, two hydraulic actuators",
        "components": ["base", "link1", "link2", "tool"],
        "joints": ["hinge1", "hinge2", "tool_mount"],
        "actuators": ["lift1", "lift2"],
        "default_pose": "default",
        "alternate_pose": "alternate",
    }
    return asm, description


def build_mast():
    """Return a deployable sensor mast mounted on a rotated support."""
    palette = industrial_materials.standard_palette("Mast")
    accent = industrial_materials.painted_steel(
        "MastAccent", color=(0.20, 0.46, 0.36, 1.0), roughness=0.40
    )
    asm = ma.MechanicalAssembly("DeployableSensorMast")

    support_root = bpy.data.objects.new("Mast_SupportRoot", None)
    bpy.context.scene.collection.objects.link(support_root)
    support_root.matrix_world = (
        Matrix.Translation((0.15, 0.05, 0.12))
        @ Matrix.Rotation(math.radians(28.0), 4, "Z")
        @ Matrix.Rotation(math.radians(8.0), 4, "Y")
    )
    support_root.empty_display_type = "PLAIN_AXES"
    bpy.context.view_layer.update()
    support_basis = support_root.matrix_world.copy()
    table = _box(
        "Mast_SupportTable",
        (1.30, 0.95, 0.18),
        _offset(support_basis, (0.0, 0.0, 0.09)),
        palette["paint"],
    )
    brace = _box(
        "Mast_SupportBrace",
        (0.90, 0.14, 0.10),
        _offset(support_basis, (0.0, 0.0, 0.05)),
        palette["paint"],
    )
    asm.add_component("support", [table, brace], root=support_root, stationary=True)

    world_up_local = (support_basis.to_3x3().inverted() @ Vector((0.0, 0.0, 1.0))).normalized()
    world_y_local = (support_basis.to_3x3().inverted() @ Vector((0.0, 1.0, 0.0))).normalized()
    world_x_local = (support_basis.to_3x3().inverted() @ Vector((1.0, 0.0, 0.0))).normalized()
    asm.add_attachment("support", "mast_socket", (0.0, 0.0, 0.18), world_up_local, world_y_local)
    asm.add_attachment("support", "ram_base", (0.42, 0.0, 0.18), world_up_local, world_y_local)

    pivot = (support_basis @ Vector((0.0, 0.0, 0.18))).copy()
    lower_root = Matrix.Translation(pivot)
    lower_body = _box(
        "Mast_LowerBody",
        (0.18, 0.18, 1.10),
        _offset(lower_root, (0.0, 0.0, 0.55)),
        palette["paint"],
    )
    lower_collar = _box(
        "Mast_LowerCollar",
        (0.28, 0.28, 0.12),
        _offset(lower_root, (0.0, 0.0, 0.08)),
        palette["metal"],
    )
    lower_root_obj = bpy.data.objects.new("Mast_LowerRoot", None)
    bpy.context.scene.collection.objects.link(lower_root_obj)
    lower_root_obj.empty_display_type = "PLAIN_AXES"
    lower_root_obj.matrix_world = lower_root
    bpy.context.view_layer.update()
    asm.add_component("mast_lower", [lower_body, lower_collar], root=lower_root_obj)
    asm.add_attachment("mast_lower", "root", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.add_attachment("mast_lower", "ram", (0.0, 0.0, 0.60), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.add_attachment("mast_lower", "top", (0.0, 0.0, 1.10), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.mate("mast_lower", "root", "support", "mast_socket")
    asm.add_joint(
        "mast_hinge",
        "support",
        "mast_lower",
        origin=(0.0, 0.0, 0.18),
        axis=world_x_local,
        limits_degrees=(-5.0, 55.0),
        angle_degrees=0.0,
    )

    upper_root = Matrix.Translation(pivot + Vector((0.0, 0.0, 1.10)))
    upper_body = _box(
        "Mast_UpperBody",
        (0.13, 0.13, 0.90),
        _offset(upper_root, (0.0, 0.0, 0.45)),
        accent,
    )
    asm.add_component("mast_upper", [upper_body], location=upper_root.translation)
    asm.add_attachment("mast_upper", "root", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.add_attachment("mast_upper", "top", (0.0, 0.0, 0.90), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.mate("mast_upper", "root", "mast_lower", "top")
    asm.add_joint(
        "elbow",
        "mast_lower",
        "mast_upper",
        origin=(0.0, 0.0, 1.10),
        axis=(1.0, 0.0, 0.0),
        limits_degrees=(-5.0, 60.0),
        angle_degrees=0.0,
    )

    head_root = Matrix.Translation(pivot + Vector((0.0, 0.0, 2.00)))
    head_body = _box(
        "Mast_SensorHousing",
        (0.30, 0.24, 0.20),
        _offset(head_root, (0.0, 0.0, 0.10)),
        palette["paint"],
    )
    head_lens = primitives.create_cylinder("Mast_SensorLens", radius=0.09, depth=0.14, vertices=32)
    head_lens.matrix_world = _offset(head_root, (0.0, 0.0, 0.27))
    industrial_materials.assign(head_lens, palette["glass"])
    bpy.context.view_layer.update()
    asm.add_component("sensor_head", [head_body, head_lens], location=head_root.translation)
    asm.add_attachment("sensor_head", "root", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
    asm.mate("sensor_head", "root", "mast_upper", "top")
    asm.add_joint("sensor_mount", "mast_upper", "sensor_head", kind="FIXED")

    asm.connect_actuator(
        "ram",
        "support",
        "ram_base",
        "mast_lower",
        "ram",
        barrel_length=0.55,
        stroke=0.35,
        min_engagement=0.15,
        barrel_radius=0.070,
        rod_radius=0.025,
        pin_radius=0.020,
        material=palette["metal"],
        rod_material=palette["paint"],
    )

    asm.define_pose("default", {"mast_hinge": 0.0, "elbow": 0.0}, default=True)
    asm.define_pose("alternate", {"mast_hinge": 35.0, "elbow": 30.0})
    asm.define_pose("folded", {"mast_hinge": -5.0, "elbow": 55.0})
    description = {
        "category": "deployable equipment on rotated support",
        "configuration": "rotated/tilted support table, folding two-segment sensor mast, fixed sensor head, one hydraulic ram",
        "support_rotation_degrees": {"z": 28.0, "y": 8.0},
        "components": ["support", "mast_lower", "mast_upper", "sensor_head"],
        "joints": ["mast_hinge", "elbow", "sensor_mount"],
        "actuators": ["ram"],
        "default_pose": "default",
        "alternate_pose": "alternate",
    }
    return asm, description


def _pose_evidence(assembly, pose):
    assembly.apply_pose(pose)
    bpy.context.view_layer.update()
    evidence = {
        "pose": pose,
        "joints_degrees": {name: float(joint.angle) for name, joint in assembly.joints.items()},
        "actuators": {name: assembly.measure_actuator(name) for name in assembly.actuators},
        "component_world": {
            name: {
                "translation": [float(value) for value in comp.root.matrix_world.translation],
                "matrix": [float(value) for row in comp.root.matrix_world for value in row],
            }
            for name, comp in assembly.components.items()
        },
    }
    return evidence


def _mesh_objects(assembly):
    objects = []
    for comp in assembly.components.values():
        objects.extend(comp.parts)
    for actuator in assembly.actuators.values():
        objects.extend(actuator.barrel_group)
        objects.extend(actuator.rod_group)
    return objects


def build_and_export(name, builder, output_root):
    started = time.perf_counter()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assembly, description = builder()
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"

    default_evidence = _pose_evidence(assembly, "default")
    alternate_evidence = _pose_evidence(assembly, "alternate")
    assembly.apply_pose("default")
    bpy.context.view_layer.update()

    output = Path(output_root) / name
    output.mkdir(parents=True, exist_ok=True)
    manifest = assembly.save(output / "assembly_manifest.json")
    default_roots = {comp.root.name: comp.root.matrix_world.copy() for comp in assembly.components.values()}
    blend_path = output / f"{name}.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))

    objects = _mesh_objects(assembly)
    geometry = validation.validate_objects(objects, closed_solid=True)
    if geometry["status"] != "PASS":
        raise RuntimeError(f"{name}: pre-export geometry validation failed: {geometry}")
    source_snapshot = export.mesh_snapshot(objects)
    fbx_report = export.export_fbx(objects, output / f"{name}.fbx")
    glb_report = export.export_glb(objects, output / f"{name}.glb")
    (output / "source_snapshot.json").write_text(json.dumps(source_snapshot, indent=2) + "\n")

    preview_setup = asset_pipeline.setup_preview(objects, resolution=(640, 480), margin=1.2)
    preview = rendering.render_scene(
        scene,
        output / f"{name}_preview.png",
        samples=24,
        resolution=(640, 480),
        threads=4,
        transparent=False,
        denoise=True,
        max_bounces=6,
        validate=True,
    )

    evidence = {
        "schema": "blenderassetlab.bal008-demo.v1",
        "name": name,
        "description": description,
        "units": {"internal": "meters", "unreal_centimeters_per_meter": 100, "unreal_import_tested": False},
        "manifest_schema": manifest["schema"],
        "default_pose": assembly.default_pose,
        "poses": {pose: _pose_evidence(assembly, pose) for pose in ("default", "alternate")},
        "captured_default": default_evidence,
        "captured_alternate": alternate_evidence,
        "blend": str(blend_path),
        "geometry_validation": geometry,
        "source_snapshot": source_snapshot,
        "fbx": fbx_report,
        "glb": glb_report,
        "preview": preview,
        "preview_bounds": preview_setup["bounds"],
        "seconds": round(time.perf_counter() - started, 6),
    }
    # Restore the saved default state after evidence collection.
    assembly.apply_pose("default")
    for root_name, world in default_roots.items():
        bpy.data.objects[root_name].matrix_world = world
    bpy.context.view_layer.update()
    (output / "build_evidence.json").write_text(json.dumps(evidence, indent=2) + "\n")
    return evidence


def run():
    output_root = Path(os.environ.get("BAL_OUTPUT_DIR", str(ROOT / "output"))) / "bal008" / "demos"
    output_root.mkdir(parents=True, exist_ok=True)
    results = []
    for name, builder in (
        ("industrial-transfer-linkage", build_linkage),
        ("deployable-sensor-mast", build_mast),
    ):
        evidence = build_and_export(name, builder, output_root)
        results.append(
            {
                "name": name,
                "geometry": evidence["geometry_validation"]["status"],
                "preview": evidence["preview"]["statistics"],
                "seconds": evidence["seconds"],
            }
        )
    summary = {
        "schema": "blenderassetlab.bal008-demos.v1",
        "status": "PASS",
        "demos": results,
        "count": len(results),
        "output_root": str(output_root),
    }
    (output_root / "build_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("BAL008_DEMOS " + json.dumps({"status": "PASS", "count": len(results), "output": str(output_root)}))
    return summary


if __name__ == "__main__":
    run()
