"""Current hardware acceptance suite (MANIFOLD Boolean solver).

Exercises geometry creation, a MANIFOLD Boolean, materials, FBX/GLB export,
Blender project save, and a CPU Cycles render. Output defaults to
``<repository>/output/acceptance`` and can be redirected with
``BAL_OUTPUT_DIR``. This is the acceptance script used by BAL-001 verification.
"""

import bpy
import os
import sys
import math
import time
import json
import bmesh
from mathutils import Vector
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = Path(os.environ.get("BAL_OUTPUT_DIR") or (ROOT / "output")) / "acceptance"
REQUIRED_BLENDER = os.environ.get("BAL_REQUIRE_BLENDER_VERSION") or "4.5.17"

OUTPUT.mkdir(parents=True, exist_ok=True)

actual_version = ".".join(str(part) for part in bpy.app.version)
if actual_version != REQUIRED_BLENDER:
    print(
        "BLENDER VERSION ERROR: {} is required, found {}".format(
            REQUIRED_BLENDER, actual_version
        ),
        file=sys.stderr,
    )
    raise SystemExit(2)

results = {}
start_time = time.perf_counter()


def run_test(name, function):
    print(f"\n--- TEST: {name} ---", flush=True)
    started = time.perf_counter()

    try:
        details = function()
        elapsed = time.perf_counter() - started

        results[name] = {
            "status": "PASS",
            "seconds": round(elapsed, 3),
            "details": details
        }

        print(f"PASS: {name} ({elapsed:.3f}s)", flush=True)

    except Exception as exc:
        results[name] = {
            "status": "FAIL",
            "error": str(exc)
        }

        print(f"FAIL: {name}: {exc}", flush=True)


def create_material(name, color, metallic, roughness):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True

    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = color
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness

    return mat


def add_box(name, location, dimensions, material):
    bpy.ops.mesh.primitive_cube_add(
        size=1,
        location=location
    )

    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dimensions

    bpy.ops.object.transform_apply(
        location=False,
        rotation=False,
        scale=True
    )

    obj.data.materials.append(material)

    return obj


def point_at(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat(
        "-Z", "Y"
    ).to_euler()


def test_geometry():
    global hull

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    armor = create_material(
        "Hull Armor",
        (0.22, 0.27, 0.32, 1),
        0.75,
        0.35
    )

    engine = create_material(
        "Engine Housing",
        (0.06, 0.07, 0.09, 1),
        0.85,
        0.3
    )

    hull = add_box(
        "Main Hull",
        (0, 0, 0),
        (12, 4, 2),
        armor
    )

    bevel = hull.modifiers.new(
        "Hull Bevel", "BEVEL"
    )

    bevel.width = 0.3
    bevel.segments = 3

    bpy.context.view_layer.objects.active = hull
    bpy.ops.object.modifier_apply(modifier=bevel.name)

    add_box(
        "Port Engine",
        (-4, -3, 0),
        (5, 1.5, 1.5),
        engine
    )

    add_box(
        "Starboard Engine",
        (-4, 3, 0),
        (5, 1.5, 1.5),
        engine
    )

    add_box(
        "Bridge",
        (2, 0, 1.5),
        (3, 2, 1),
        armor
    )

    meshes = [
        obj for obj in bpy.context.scene.objects
        if obj.type == "MESH"
    ]

    assert len(meshes) == 4

    return {
        "mesh_objects": len(meshes),
        "vertices": sum(
            len(obj.data.vertices) for obj in meshes
        ),
        "faces": sum(
            len(obj.data.polygons) for obj in meshes
        )
    }


def test_boolean():

    def inspect_mesh(obj):
        bm = bmesh.new()

        try:
            bm.from_mesh(obj.data)

            return {
                "vertices": len(bm.verts),
                "edges": len(bm.edges),
                "faces": len(bm.faces),
                "non_manifold_edges": sum(
                    1 for edge in bm.edges
                    if not edge.is_manifold
                ),
                "volume": bm.calc_volume(signed=False)
            }

        finally:
            bm.free()

    before = inspect_mesh(hull)

    print("Hull before Boolean:", before, flush=True)

    assert before["non_manifold_edges"] == 0, (
        "Hull is non-manifold before Boolean operation"
    )

    assert before["volume"] > 0, (
        "Hull has no enclosed volume"
    )

    bpy.ops.object.select_all(action="DESELECT")

    bpy.ops.mesh.primitive_cylinder_add(
        vertices=48,
        radius=0.65,
        depth=6.0,
        location=(2.75, 0.15, 0.0),
        rotation=(0.0, 0.0, 0.137)
    )

    cutter = bpy.context.object
    cutter.name = "Boolean Cutter"

    cutter_info = inspect_mesh(cutter)

    print("Cutter:", cutter_info, flush=True)

    assert cutter_info["non_manifold_edges"] == 0

    try:
        bpy.ops.object.select_all(action="DESELECT")

        hull.select_set(True)
        bpy.context.view_layer.objects.active = hull

        modifier = hull.modifiers.new(
            "Hull Opening", "BOOLEAN"
        )

        modifier.operation = "DIFFERENCE"
        modifier.solver = "MANIFOLD"
        modifier.object = cutter

        result = bpy.ops.object.modifier_apply(
            modifier=modifier.name
        )

        assert "FINISHED" in result, (
            "Boolean modifier did not finish"
        )

    finally:
        bpy.data.objects.remove(
            cutter,
            do_unlink=True
        )

    after = inspect_mesh(hull)

    print("Hull after Boolean:", after, flush=True)

    assert after["non_manifold_edges"] == 0, (
        f"Non-manifold edges: "
        f"{after['non_manifold_edges']}"
    )

    assert after["volume"] > 0, (
        "Boolean removed entire hull"
    )

    removed_volume = (
        before["volume"] - after["volume"]
    )

    assert removed_volume > 0.1, (
        "Boolean did not remove meaningful geometry"
    )

    return {
        "before": before,
        "after": after,
        "removed_volume": round(
            removed_volume, 6
        )
    }


def test_materials():
    meshes = [
        obj for obj in bpy.context.scene.objects
        if obj.type == "MESH"
    ]

    for obj in meshes:
        assert len(obj.data.materials) > 0, (
            f"Missing material: {obj.name}"
        )

    return {
        "validated_objects": len(meshes)
    }


def select_meshes():
    bpy.ops.object.select_all(action="DESELECT")

    for obj in bpy.context.scene.objects:
        if obj.type == "MESH":
            obj.select_set(True)


def test_fbx():
    select_meshes()

    path = OUTPUT / "test_ship.fbx"

    bpy.ops.export_scene.fbx(
        filepath=str(path),
        use_selection=True,
        object_types={"MESH"}
    )

    assert path.exists()
    assert path.stat().st_size > 0

    return {"bytes": path.stat().st_size}


def test_glb():
    select_meshes()

    path = OUTPUT / "test_ship.glb"

    bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLB",
        use_selection=True
    )

    assert path.exists()
    assert path.stat().st_size > 0

    return {"bytes": path.stat().st_size}


def setup_render():
    scene = bpy.context.scene

    bpy.ops.object.camera_add(
        location=(16, -20, 14)
    )

    camera = bpy.context.object
    point_at(camera, (0, 0, 0))
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 19
    scene.camera = camera

    lights = [
        ((5, -8, 10), 2500, 8),
        ((-6, 5, 8), 1800, 6),
        ((8, 6, 4), 1200, 5)
    ]

    for location, power, size in lights:
        bpy.ops.object.light_add(
            type="AREA",
            location=location
        )

        light = bpy.context.object
        light.data.energy = power
        light.data.shape = "DISK"
        light.data.size = size
        point_at(light, (0, 0, 0))

    scene.world.use_nodes = True

    background = scene.world.node_tree.nodes.get(
        "Background"
    )

    background.inputs["Color"].default_value = (
        0.15, 0.15, 0.15, 1
    )

    background.inputs["Strength"].default_value = 0.3

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 32
    scene.cycles.use_denoising = False

    scene.render.resolution_x = 800
    scene.render.resolution_y = 600
    scene.render.resolution_percentage = 100

    scene.render.threads_mode = "FIXED"
    scene.render.threads = 16

    scene.render.image_settings.file_format = "PNG"


def test_save():
    setup_render()

    path = OUTPUT / "test_ship.blend"

    bpy.ops.wm.save_as_mainfile(filepath=str(path))

    assert path.exists()
    assert path.stat().st_size > 0

    return {"bytes": path.stat().st_size}


def test_render():
    scene = bpy.context.scene
    path = OUTPUT / "test_ship.png"

    scene.render.filepath = str(path)

    bpy.ops.render.render(write_still=True)

    assert path.exists()
    assert path.stat().st_size > 0

    return {
        "engine": scene.render.engine,
        "device": scene.cycles.device,
        "threads": scene.render.threads,
        "samples": scene.cycles.samples,
        "resolution": "800x600",
        "bytes": path.stat().st_size
    }


print("========================================")
print("BLENDERASSETLAB - HARDWARE ACCEPTANCE (CURRENT)")
print("========================================")
print("Blender:", bpy.app.version_string)
print("Hostname:", os.uname().nodename)
print("CPU threads:", os.cpu_count())

run_test("Geometry Creation", test_geometry)
run_test("Boolean Operations", test_boolean)
run_test("Material Assignment", test_materials)
run_test("FBX Export", test_fbx)
run_test("GLB Export", test_glb)
run_test("Blender Project Save", test_save)
run_test("Cycles CPU Render", test_render)

passed = sum(
    result["status"] == "PASS"
    for result in results.values()
)

failed = len(results) - passed

report = {
    "hostname": os.uname().nodename,
    "blender_version": bpy.app.version_string,
    "blender_required": REQUIRED_BLENDER,
    "release": {
        "version": os.environ.get("BAL_RELEASE_VERSION"),
        "commit": os.environ.get("BAL_RELEASE_COMMIT"),
        "content_digest_sha256": os.environ.get("BAL_RELEASE_CONTENT_DIGEST"),
        "path": os.environ.get("BAL_RELEASE_PATH"),
    },
    "cpu_threads": os.cpu_count(),
    "passed": passed,
    "failed": failed,
    "total_seconds": round(
        time.perf_counter() - start_time, 3
    ),
    "tests": results
}

report_path = OUTPUT / "acceptance_report.json"

report_path.write_text(
    json.dumps(report, indent=4)
)

print("\n========================================")
print("ACCEPTANCE SUMMARY")
print("========================================")
print(json.dumps(report, indent=4))
print("Report:", report_path)

if failed:
    raise RuntimeError("Acceptance tests failed")

print("ALL ACCEPTANCE TESTS PASSED")
