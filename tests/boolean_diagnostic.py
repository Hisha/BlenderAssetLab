"""LEGACY Boolean diagnostic (historical; not run by BAL-001).

Preserved as an unmaintained diagnostic. Output defaults to
``<repository>/output/legacy/boolean_diagnostic``.
"""

import bpy
import bmesh
import math
import json
import os
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
OUTPUT = Path(os.environ.get("BAL_OUTPUT_DIR") or (ROOT / "output")) / "legacy" / "boolean_diagnostic"
OUTPUT.mkdir(parents=True, exist_ok=True)

results = []


def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def inspect_mesh(obj):
    bm = bmesh.new()

    try:
        bm.from_mesh(obj.data)

        coordinates = [
            float(value)
            for vert in bm.verts
            for value in vert.co
        ]

        finite = all(
            math.isfinite(value)
            for value in coordinates
        )

        max_coordinate = max(
            (abs(value) for value in coordinates),
            default=0.0
        )

        volume = bm.calc_volume(signed=False)

        return {
            "vertices": len(bm.verts),
            "edges": len(bm.edges),
            "faces": len(bm.faces),
            "non_manifold_edges": sum(
                not edge.is_manifold
                for edge in bm.edges
            ),
            "non_finite_coordinates": sum(
                not math.isfinite(value)
                for value in coordinates
            ),
            "max_abs_coordinate": max_coordinate,
            "volume": volume,
            "finite": finite
        }

    finally:
        bm.free()


def activate(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def create_hull(beveled=False):
    bpy.ops.mesh.primitive_cube_add(
        size=1,
        location=(0, 0, 0)
    )

    obj = bpy.context.object
    obj.name = "TestHull"
    obj.dimensions = (12, 4, 2)

    bpy.ops.object.transform_apply(
        location=False,
        rotation=False,
        scale=True
    )

    if beveled:
        modifier = obj.modifiers.new(
            "TestBevel", "BEVEL"
        )

        modifier.width = 0.3
        modifier.segments = 3

        activate(obj)

        bpy.ops.object.modifier_apply(
            modifier=modifier.name
        )

    return obj


def create_cutter(cutter_type):
    if cutter_type == "CUBE":
        bpy.ops.mesh.primitive_cube_add(
            size=1,
            location=(2.75, 0.15, 0)
        )

        obj = bpy.context.object
        obj.dimensions = (1.2, 1.2, 6)

        bpy.ops.object.transform_apply(
            location=False,
            rotation=False,
            scale=True
        )

    else:
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=48,
            radius=0.65,
            depth=6,
            location=(2.75, 0.15, 0),
            rotation=(0, 0, 0.137)
        )

        obj = bpy.context.object

    obj.name = "TestCutter"

    return obj


def run_case(solver, beveled, cutter_type):
    clear_scene()

    name = (
        f"{solver}_"
        f"{'BEVELED' if beveled else 'PLAIN'}_"
        f"{cutter_type}"
    )

    print(f"\n--- {name} ---", flush=True)

    result = {
        "name": name,
        "solver": solver,
        "beveled": beveled,
        "cutter": cutter_type,
        "status": "FAIL"
    }

    started = time.perf_counter()

    try:
        hull = create_hull(beveled)
        cutter = create_cutter(cutter_type)

        before = inspect_mesh(hull)
        cutter_info = inspect_mesh(cutter)

        result["before"] = before
        result["cutter_mesh"] = cutter_info

        print("BEFORE:", before, flush=True)
        print("CUTTER:", cutter_info, flush=True)

        for info in (before, cutter_info):
            assert info["finite"]
            assert info["non_manifold_edges"] == 0
            assert math.isfinite(info["volume"])
            assert info["volume"] > 0

        activate(hull)

        modifier = hull.modifiers.new(
            "DiagnosticBoolean", "BOOLEAN"
        )

        modifier.operation = "DIFFERENCE"
        modifier.solver = solver
        modifier.object = cutter

        bpy.context.view_layer.update()

        operation = bpy.ops.object.modifier_apply(
            modifier=modifier.name
        )

        assert "FINISHED" in operation

        bpy.data.objects.remove(
            cutter,
            do_unlink=True
        )

        bpy.context.view_layer.update()

        after = inspect_mesh(hull)
        result["after"] = after

        print("AFTER:", after, flush=True)

        expected_removed = (
            cutter_info["volume"] / 3.0
        )

        expected_volume = (
            before["volume"] - expected_removed
        )

        result["expected_volume"] = expected_volume

        errors = []

        if not after["finite"]:
            errors.append("Non-finite coordinates")

        if after["max_abs_coordinate"] > 6.01:
            errors.append("Coordinates outside hull bounds")

        if after["non_manifold_edges"] != 0:
            errors.append(
                f"Non-manifold edges: "
                f"{after['non_manifold_edges']}"
            )

        if not math.isfinite(after["volume"]):
            errors.append("Non-finite volume")

        elif not math.isclose(
            after["volume"],
            expected_volume,
            rel_tol=0.001,
            abs_tol=0.001
        ):
            errors.append(
                f"Incorrect volume: "
                f"{after['volume']} "
                f"expected {expected_volume}"
            )

        if errors:
            result["errors"] = errors
        else:
            result["status"] = "PASS"

    except Exception as exc:
        result["errors"] = [str(exc)]

    result["seconds"] = round(
        time.perf_counter() - started, 4
    )

    print(
        result["status"],
        name,
        result.get("errors", ""),
        flush=True
    )

    return result


print("========================================")
print("BLENDER BOOLEAN SOLVER DIAGNOSTIC")
print("========================================")
print("Blender:", bpy.app.version_string)
print("Hostname:", os.uname().nodename)
print("CPU threads:", os.cpu_count())

for solver in ("FAST", "EXACT", "MANIFOLD"):
    for beveled in (False, True):
        for cutter_type in ("CUBE", "CYLINDER"):
            results.append(
                run_case(
                    solver,
                    beveled,
                    cutter_type
                )
            )

passed = sum(
    r["status"] == "PASS"
    for r in results
)

failed = len(results) - passed

report = {
    "hostname": os.uname().nodename,
    "blender": bpy.app.version_string,
    "passed": passed,
    "failed": failed,
    "results": results
}

path = OUTPUT / "boolean_diagnostic.json"

path.write_text(
    json.dumps(report, indent=4)
)

print("\n========================================")
print("BOOLEAN DIAGNOSTIC SUMMARY")
print("========================================")

for result in results:
    print(
        f"{result['status']:5s} "
        f"{result['name']}"
    )

print(f"\nPassed: {passed}")
print(f"Failed: {failed}")
print(f"Report: {path}")

if failed:
    raise RuntimeError(
        f"{failed} Boolean diagnostic cases failed"
    )
