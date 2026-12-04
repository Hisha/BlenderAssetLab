"""LEGACY optional station stress diagnostic (historical; not run by BAL-001).

Preserved as an unmaintained diagnostic. It is resource-intensive (millions of
faces and a 4K render) and is not part of the reference suite or hardware
acceptance. Output defaults to ``<repository>/output/legacy/station_stress``.
"""

import bpy
import bmesh
import math
import random
import time
import json
import os
import resource
import sys

from pathlib import Path
from mathutils import Vector


# ==========================================
# CONFIGURATION
# ==========================================

HOST = os.uname().nodename

ROOT = Path(__file__).resolve().parent.parent

RUN_ID = time.strftime("%Y%m%d-%H%M%S")

BASE_OUTPUT = Path(os.environ.get("BAL_OUTPUT_DIR") or (ROOT / "output")) / "legacy" / "station_stress"

OUTPUT = BASE_OUTPUT / f"{HOST}-{RUN_ID}"
OUTPUT.mkdir(parents=True, exist_ok=False)

TARGET_FACES = 5_000_000

THREADS = int(os.environ.get("STATION_THREADS", "32"))
SAMPLES = int(os.environ.get("STATION_SAMPLES", "256"))

RESOLUTION_X = 3840
RESOLUTION_Y = 2160

SEED = 42001

random.seed(SEED)

START = time.perf_counter()

TIMINGS = {}
REPORT = {}

MATERIALS = {}



# ==========================================
# UTILITIES
# ==========================================

def log(message):
    print(message, flush=True)


def peak_memory_gib():
    return resource.getrusage(
        resource.RUSAGE_SELF
    ).ru_maxrss / 1024 / 1024


def timed(name, function):
    log(f"\n--- {name} ---")

    start = time.perf_counter()

    result = function()

    elapsed = time.perf_counter() - start

    TIMINGS[name] = round(elapsed, 3)

    log(
        f"PASS {name}: "
        f"{elapsed:.3f}s | "
        f"Peak RAM: {peak_memory_gib():.3f} GiB"
    )

    return result


def activate(obj):
    bpy.ops.object.select_all(action="DESELECT")

    obj.select_set(True)

    bpy.context.view_layer.objects.active = obj


def assign_material(obj, material):
    obj.data.materials.append(
        MATERIALS[material]
    )


def point_at(obj, target):
    direction = Vector(target) - obj.location

    obj.rotation_euler = direction.to_track_quat(
        "-Z", "Y"
    ).to_euler()


def mesh_objects():
    return [
        obj for obj in bpy.context.scene.objects
        if obj.type == "MESH"
    ]


def mesh_statistics():
    objects = mesh_objects()

    vertices = 0
    edges = 0
    faces = 0
    triangles = 0

    for obj in objects:
        mesh = obj.data

        vertices += len(mesh.vertices)
        edges += len(mesh.edges)
        faces += len(mesh.polygons)

        mesh.calc_loop_triangles()

        triangles += len(mesh.loop_triangles)

    return {
        "objects": len(objects),
        "vertices": vertices,
        "edges": edges,
        "faces": faces,
        "triangles": triangles
    }



# ==========================================
# MATERIALS
# ==========================================

def create_material(
    name,
    color,
    metallic,
    roughness,
    emission=None
):
    mat = bpy.data.materials.new(name)

    mat.use_nodes = True

    shader = mat.node_tree.nodes.get(
        "Principled BSDF"
    )

    shader.inputs["Base Color"].default_value = (
        *color, 1.0
    )

    shader.inputs["Metallic"].default_value = metallic

    shader.inputs["Roughness"].default_value = roughness

    if emission:
        shader.inputs[
            "Emission Color"
        ].default_value = (*emission, 1.0)

        shader.inputs[
            "Emission Strength"
        ].default_value = 5.0

    MATERIALS[name] = mat


def setup_materials():

    create_material(
        "Armor",
        (0.19, 0.23, 0.28),
        0.8,
        0.32
    )

    create_material(
        "Structural",
        (0.08, 0.09, 0.11),
        0.9,
        0.4
    )

    create_material(
        "Industrial",
        (0.55, 0.23, 0.06),
        0.65,
        0.42
    )

    create_material(
        "Habitation",
        (0.55, 0.58, 0.62),
        0.55,
        0.3
    )

    create_material(
        "Glass",
        (0.03, 0.12, 0.22),
        0.4,
        0.15
    )

    create_material(
        "BlueLight",
        (0.02, 0.1, 0.4),
        0.1,
        0.3,
        (0.1, 0.4, 1.0)
    )

    create_material(
        "AmberLight",
        (0.5, 0.2, 0.01),
        0.1,
        0.3,
        (1.0, 0.4, 0.05)
    )



# ==========================================
# GEOMETRY PRIMITIVES
# ==========================================

def box(name, location, dimensions, material):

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

    assign_material(obj, material)

    return obj


def cylinder(
    name,
    location,
    radius,
    depth,
    vertices,
    material
):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices,
        radius=radius,
        depth=depth,
        location=location
    )

    obj = bpy.context.object

    obj.name = name

    assign_material(obj, material)

    return obj


def torus(
    name,
    location,
    radius,
    thickness,
    major_segments,
    minor_segments,
    material
):
    bpy.ops.mesh.primitive_torus_add(
        location=location,
        major_segments=major_segments,
        minor_segments=minor_segments,
        major_radius=radius,
        minor_radius=thickness
    )

    obj = bpy.context.object

    obj.name = name

    assign_material(obj, material)

    return obj


def beam(name, start, end, width, material):

    start = Vector(start)
    end = Vector(end)

    direction = end - start

    obj = box(
        name,
        (start + end) / 2,
        (width, width, direction.length),
        material
    )

    obj.rotation_euler = direction.to_track_quat(
        "Z", "Y"
    ).to_euler()

    return obj



# ==========================================
# CENTRAL STATION CORE
# ==========================================

def build_core():

    core = cylinder(
        "Central Command Core",
        (0, 0, 0),
        120,
        650,
        256,
        "Armor"
    )

    cutter = cylinder(
        "Core Bore Cutter",
        (0, 0, 0),
        45,
        800,
        128,
        "Structural"
    )

    activate(core)

    modifier = core.modifiers.new(
        "Central Bore",
        "BOOLEAN"
    )

    modifier.operation = "DIFFERENCE"
    modifier.solver = "MANIFOLD"
    modifier.object = cutter

    result = bpy.ops.object.modifier_apply(
        modifier=modifier.name
    )

    assert "FINISHED" in result

    bpy.data.objects.remove(
        cutter,
        do_unlink=True
    )

    for z in range(-300, 301, 50):

        torus(
            f"Core Reinforcement {z}",
            (0, 0, z),
            125,
            8,
            256,
            32,
            "Structural"
        )

    cylinder(
        "Upper Command Tower",
        (0, 0, 365),
        75,
        120,
        128,
        "Habitation"
    )

    cylinder(
        "Lower Engineering Tower",
        (0, 0, -365),
        90,
        120,
        128,
        "Industrial"
    )



# ==========================================
# ORBITAL RINGS
# ==========================================

def build_rings():

    rings = [
        (400, 180, 30),
        (650, 0, 45),
        (950, -180, 35)
    ]

    for index, (radius, z, thickness) in enumerate(rings):

        torus(
            f"Primary Ring {index}",
            (0, 0, z),
            radius,
            thickness,
            1024,
            128,
            "Armor"
        )

        for offset in (-20, 20):

            torus(
                f"Ring Rail {index} {offset}",
                (0, 0, z + offset),
                radius,
                5,
                512,
                32,
                "Structural"
            )

        for segment in range(12):

            angle = math.tau * segment / 12

            x = math.cos(angle) * radius
            y = math.sin(angle) * radius

            beam(
                f"Radial Support {index}-{segment}",
                (0, 0, z),
                (x, y, z),
                28,
                "Structural"
            )



# ==========================================
# STATION MODULES
# ==========================================

def build_modules():

    for ring_index, radius in enumerate(
        (400, 650, 950)
    ):

        z = (180, 0, -180)[ring_index]

        for index in range(64):

            angle = math.tau * index / 64

            x = math.cos(angle) * radius
            y = math.sin(angle) * radius

            material = random.choice(
                (
                    "Armor",
                    "Habitation",
                    "Industrial"
                )
            )

            module = box(
                f"Module {ring_index}-{index}",
                (x, y, z + 50),
                (
                    random.uniform(25, 45),
                    random.uniform(20, 35),
                    random.uniform(25, 65)
                ),
                material
            )

            module.rotation_euler.z = angle

            light = box(
                f"Window {ring_index}-{index}",
                (x, y, z + 85),
                (15, 5, 3),
                "BlueLight"
            )

            light.rotation_euler.z = angle



# ==========================================
# DOCKING STRUCTURES
# ==========================================

def build_docks():

    for index in range(12):

        angle = math.tau * index / 12

        x = math.cos(angle)
        y = math.sin(angle)

        beam(
            f"Docking Arm {index}",
            (x * 650, y * 650, 0),
            (x * 900, y * 900, 0),
            30,
            "Industrial"
        )

        platform = box(
            f"Docking Platform {index}",
            (x * 850, y * 850, 0),
            (150, 65, 15),
            "Structural"
        )

        platform.rotation_euler.z = angle

        box(
            f"Dock Beacon {index}",
            (x * 900, y * 900, 15),
            (8, 8, 8),
            "AmberLight"
        )



# ==========================================
# HIGH-DENSITY GEOMETRY
# ==========================================

def build_dense_geometry():

    current = sum(
        len(obj.data.polygons)
        for obj in mesh_objects()
    )

    log(f"Initial face count: {current:,}")

    index = 0

    while current < TARGET_FACES:

        angle = math.tau * (index % 32) / 32

        radius = 650 + (
            (index // 32) % 3
        ) * 100

        z = -100 + (
            (index // 96) % 5
        ) * 50

        obj = torus(
            f"High Density Engineering Coil {index:04d}",
            (
                math.cos(angle) * radius,
                math.sin(angle) * radius,
                z
            ),
            20,
            4,
            512,
            128,
            "Structural"
        )

        obj.rotation_euler = (
            math.pi / 2,
            0,
            angle
        )

        current += len(obj.data.polygons)

        index += 1

        if index % 10 == 0:

            log(
                f"Faces: {current:,} | "
                f"Peak RAM: "
                f"{peak_memory_gib():.3f} GiB"
            )

    log(f"Final face count: {current:,}")

    assert current >= TARGET_FACES



# ==========================================
# MESH VALIDATION
# ==========================================

def validate_geometry():

    invalid = []

    objects = mesh_objects()

    for index, obj in enumerate(objects):

        bm = bmesh.new()

        try:

            bm.from_mesh(obj.data)

            non_manifold = sum(
                not edge.is_manifold
                for edge in bm.edges
            )

            non_finite = sum(
                not math.isfinite(value)
                for vertex in bm.verts
                for value in vertex.co
            )

            volume = bm.calc_volume(
                signed=True
            )

            degenerate_faces = sum(
                face.calc_area() <= 1e-10
                for face in bm.faces
            )

            if (
                non_manifold
                or non_finite
                or degenerate_faces
                or not math.isfinite(volume)
                or volume <= 0
            ):

                invalid.append({
                    "object": obj.name,
                    "non_manifold": non_manifold,
                    "non_finite": non_finite,
                    "degenerate_faces": degenerate_faces,
                    "volume": volume
                })

        finally:

            bm.free()

        if index % 50 == 0:

            log(
                f"Validated {index + 1}/"
                f"{len(objects)} objects"
            )

    REPORT["invalid_meshes"] = invalid

    if invalid:

        log(json.dumps(invalid, indent=2))

        raise RuntimeError(
            f"{len(invalid)} invalid meshes"
        )

    log(
        f"All {len(objects)} mesh objects "
        f"passed validation"
    )



# ==========================================
# RENDER CONFIGURATION
# ==========================================

def setup_render():

    scene = bpy.context.scene

    bpy.ops.object.camera_add(
        location=(2600, -3000, 2200)
    )

    camera = bpy.context.object

    point_at(camera, (0, 0, 0))

    camera.data.type = "ORTHO"

    camera.data.ortho_scale = 2500

    camera.data.clip_end = 20000

    scene.camera = camera

    lights = [
        ((1500, -2000, 2500), 500000000, 1500),
        ((-2000, 1000, 1800), 300000000, 1200),
        ((1000, 2000, 500), 200000000, 1000)
    ]

    for location, energy, size in lights:

        bpy.ops.object.light_add(
            type="AREA",
            location=location
        )

        light = bpy.context.object

        light.data.energy = energy

        light.data.shape = "DISK"

        light.data.size = size

        point_at(light, (0, 0, 0))

    scene.world.use_nodes = True

    background = scene.world.node_tree.nodes.get(
        "Background"
    )

    background.inputs["Color"].default_value = (
        0.025, 0.035, 0.06, 1
    )

    background.inputs["Strength"].default_value = 0.2

    scene.render.engine = "CYCLES"

    scene.cycles.device = "CPU"

    scene.cycles.samples = SAMPLES

    scene.cycles.use_denoising = False

    scene.cycles.use_adaptive_sampling = False

    scene.render.threads_mode = "FIXED"

    scene.render.threads = THREADS

    scene.render.resolution_x = RESOLUTION_X

    scene.render.resolution_y = RESOLUTION_Y

    scene.render.resolution_percentage = 100

    scene.render.image_settings.file_format = "PNG"



# ==========================================
# SAVE AND RELOAD
# ==========================================

def save_project():

    path = OUTPUT / "large_station.blend"

    bpy.ops.wm.save_as_mainfile(
        filepath=str(path)
    )

    assert path.exists()

    assert path.stat().st_size > 0

    REPORT["blend_bytes"] = path.stat().st_size


def reload_project():

    before = mesh_statistics()

    bpy.ops.wm.open_mainfile(
        filepath=str(
            OUTPUT / "large_station.blend"
        )
    )

    after = mesh_statistics()

    assert before == after, (
        "Geometry statistics changed after reload"
    )

    REPORT["reload_statistics"] = after



# ==========================================
# CPU RENDER
# ==========================================

def render_station():

    path = OUTPUT / "large_station.png"

    scene = bpy.context.scene

    scene.render.filepath = str(path)

    bpy.ops.render.render(
        write_still=True
    )

    assert path.exists()

    assert path.stat().st_size > 0

    REPORT["render_bytes"] = path.stat().st_size



# ==========================================
# MAIN
# ==========================================

log("=" * 60)
log("SPACE ASSET LAB - LARGE STATION STRESS TEST")
log("=" * 60)

log(f"Hostname: {HOST}")
log(f"Blender: {bpy.app.version_string}")
log(f"Available CPU threads: {os.cpu_count()}")
log(f"Render threads: {THREADS}")
log(f"Target faces: {TARGET_FACES:,}")
log(f"Resolution: {RESOLUTION_X}x{RESOLUTION_Y}")
log(f"Samples: {SAMPLES}")
log(f"Seed: {SEED}")
log(f"Output: {OUTPUT}")

REPORT.update({
    "hostname": HOST,
    "blender": bpy.app.version_string,
    "threads": THREADS,
    "samples": SAMPLES,
    "seed": SEED,
    "target_faces": TARGET_FACES,
    "status": "FAIL"
})

try:

    bpy.ops.object.select_all(action="SELECT")

    bpy.ops.object.delete(use_global=False)

    timed("Material Creation", setup_materials)

    timed("Central Core", build_core)

    timed("Orbital Rings", build_rings)

    timed("Station Modules", build_modules)

    timed("Docking Structures", build_docks)

    timed("High Density Geometry", build_dense_geometry)

    REPORT["geometry"] = timed(
        "Geometry Statistics",
        mesh_statistics
    )

    log(
        json.dumps(
            REPORT["geometry"],
            indent=2
        )
    )

    timed("Mesh Validation", validate_geometry)

    timed("Render Configuration", setup_render)

    timed("Project Save", save_project)

    timed("Project Reload", reload_project)

    timed("CPU Render", render_station)

    REPORT["status"] = "PASS"

except Exception as exc:

    REPORT["error"] = str(exc)

    raise

finally:

    REPORT["timings"] = TIMINGS

    REPORT["peak_memory_gib"] = round(
        peak_memory_gib(), 3
    )

    REPORT["total_seconds"] = round(
        time.perf_counter() - START, 3
    )

    report_path = OUTPUT / "stress_report.json"

    report_path.write_text(
        json.dumps(REPORT, indent=4)
    )

    log("\n" + "=" * 60)

    log("STRESS TEST SUMMARY")

    log("=" * 60)

    log(json.dumps(REPORT, indent=4))

    log(f"Report: {report_path}")
