"""Safe Boolean operations using only the MANIFOLD solver.

The EXACT solver is deliberately rejected everywhere in this module: it has
produced reproducible geometry corruption on this hardware. Boolean modifiers
also require valid operands. This module therefore:

1. validates both operands (closed, manifold, finite, positive signed volume),
2. applies a MANIFOLD boolean modifier,
3. removes the cutter,
4. validates the result (closed, manifold, finite, volume within expectations).

MANIFOLD requires closed manifold operands. Open surfaces and non-manifold
meshes are rejected instead of silently producing broken geometry.

Run the demonstration headlessly::

    blender --background --factory-startup --python references/boolean_operations.py
"""

import math
import sys
from pathlib import Path

import bmesh
import bpy

ALLOWED_OPERATIONS = {"DIFFERENCE", "UNION", "INTERSECT"}
ALLOWED_SOLVER = "MANIFOLD"


class BooleanValidationError(ValueError):
    """Raised when operands or Boolean results fail geometric validation."""


def inspect_solid(obj):
    """Return measured topology and volume for a mesh object.

    ``signed_volume`` is positive for outward-wound closed meshes. Do not take
    its absolute value: a negative signed volume indicates inverted winding.
    """
    if not hasattr(obj, "type") or obj.type != "MESH":
        raise TypeError("expected a mesh object, got {!r}".format(getattr(obj, "type", None)))
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        coordinates = [component for vertex in bm.verts for component in vertex.co]
        boundary = sum(len(edge.link_faces) == 1 for edge in bm.edges)
        non_manifold = sum(len(edge.link_faces) > 2 or len(edge.link_faces) == 0 for edge in bm.edges)
        return {
            "name": obj.name,
            "vertices": len(bm.verts),
            "edges": len(bm.edges),
            "faces": len(bm.faces),
            "boundary_edges": boundary,
            "non_manifold_edges": non_manifold,
            "finite": all(math.isfinite(value) for value in coordinates),
            "signed_volume": bm.calc_volume(signed=True),
        }
    finally:
        bm.free()


def require_solid(obj, label="operand", min_volume=0.0):
    """Validate a closed manifold solid or raise ``BooleanValidationError``.

    Returns the measurement dictionary on success. ``min_volume`` may be zero for
    validation, but Boolean operands normally require a positive volume.
    """
    info = inspect_solid(obj)
    errors = []
    if not info["finite"]:
        errors.append("non-finite vertex coordinates")
    if info["faces"] == 0:
        errors.append("mesh has no faces")
    if info["boundary_edges"]:
        errors.append("{} boundary edges (mesh is open)".format(info["boundary_edges"]))
    if info["non_manifold_edges"]:
        errors.append("{} non-manifold edges".format(info["non_manifold_edges"]))
    if not math.isfinite(info["signed_volume"]):
        errors.append("non-finite signed volume")
    elif info["signed_volume"] <= min_volume:
        errors.append(
            "signed volume {} is not greater than {} (inverted or empty winding)".format(
                info["signed_volume"], min_volume
            )
        )
    if errors:
        raise BooleanValidationError(
            "{} {!r} is not a valid closed solid: {}".format(label, obj.name, "; ".join(errors))
        )
    return info


def add_boolean_modifier(target, cutter, operation="DIFFERENCE", solver=ALLOWED_SOLVER):
    """Add a validated Boolean modifier and return it.

    Only ``MANIFOLD`` and the three standard operations are accepted. Operands are
    validated before the modifier is created. The cutter is not modified.
    """
    if solver != ALLOWED_SOLVER:
        raise ValueError(
            "only the MANIFOLD solver is permitted; the EXACT solver must never be used"
        )
    operation = operation.upper()
    if operation not in ALLOWED_OPERATIONS:
        raise ValueError("operation must be one of {}".format(sorted(ALLOWED_OPERATIONS)))
    require_solid(target, "target", min_volume=0.0)
    require_solid(cutter, "cutter", min_volume=0.0)
    modifier = target.modifiers.new(name="Boolean", type="BOOLEAN")
    modifier.operation = operation
    modifier.solver = ALLOWED_SOLVER
    modifier.object = cutter
    modifier.use_self = False
    return modifier


def apply_modifier(obj, modifier_name):
    """Apply a modifier with a valid active-object context."""
    modifier = obj.modifiers.get(modifier_name)
    if modifier is None:
        raise ValueError("modifier {!r} not found on {}".format(modifier_name, obj.name))
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    result = bpy.ops.object.modifier_apply(modifier=modifier_name)
    if "FINISHED" not in result:
        raise RuntimeError("modifier apply failed: {}".format(result))
    bpy.context.view_layer.update()
    return obj


def validate_boolean_result(obj, operation, target_volume, cutter_volume, expected_volume=None, tolerance=1e-4):
    """Validate a Boolean result and its volume change.

    ``operation`` is the operation that produced the result. Without
    ``expected_volume`` the check uses conservative bounds: difference and
    intersection cannot exceed the operands, union must be at least as large as
    either operand. Supply ``expected_volume`` when the overlap is known.
    """
    info = require_solid(obj, "result", min_volume=-1e-12)
    volume = info["signed_volume"]
    operation = operation.upper()
    allowed = None
    if expected_volume is not None:
        ok = math.isclose(volume, float(expected_volume), rel_tol=tolerance, abs_tol=tolerance)
        if not ok:
            raise BooleanValidationError(
                "result volume {} does not match expected {} (tolerance {})".format(
                    volume, expected_volume, tolerance
                )
            )
        allowed = (float(expected_volume), float(expected_volume))
    elif operation == "DIFFERENCE":
        allowed = (0.0, target_volume + tolerance)
    elif operation == "INTERSECT":
        allowed = (0.0, min(target_volume, cutter_volume) + tolerance)
    elif operation == "UNION":
        allowed = (max(target_volume, cutter_volume) - tolerance, target_volume + cutter_volume + tolerance)
    else:
        raise ValueError("unsupported operation: {}".format(operation))
    if allowed is not None and not (allowed[0] - tolerance <= volume <= allowed[1] + tolerance):
        raise BooleanValidationError(
            "{} result volume {} outside expected range {}".format(operation, volume, allowed)
        )
    info["operation"] = operation
    info["target_volume"] = target_volume
    info["cutter_volume"] = cutter_volume
    info["expected_volume"] = expected_volume
    return info


def boolean_operation(
    target,
    cutter,
    operation="DIFFERENCE",
    solver=ALLOWED_SOLVER,
    apply=True,
    remove_cutter=True,
    expected_volume=None,
    tolerance=1e-4,
):
    """Run a validated Boolean operation and return a measurement report.

    With ``apply=True`` the modifier is applied, the cutter is optionally removed
    and the result is validated. With ``apply=False`` the configured modifier and
    cutter remain in the scene for inspection; no result validation is possible
    until the modifier is applied.
    """
    target_info = require_solid(target, "target", min_volume=0.0)
    cutter_info = require_solid(cutter, "cutter", min_volume=0.0)
    modifier = add_boolean_modifier(target, cutter, operation=operation, solver=solver)
    if not apply:
        return {
            "target": target,
            "cutter": cutter,
            "modifier": modifier.name,
            "operation": operation.upper(),
            "applied": False,
            "target_before": target_info,
            "cutter_before": cutter_info,
        }
    apply_modifier(target, modifier.name)
    if remove_cutter:
        bpy.data.objects.remove(cutter, do_unlink=True)
        bpy.context.view_layer.update()
    result_info = validate_boolean_result(
        target,
        operation=operation,
        target_volume=target_info["signed_volume"],
        cutter_volume=cutter_info["signed_volume"],
        expected_volume=expected_volume,
        tolerance=tolerance,
    )
    return {
        "target": target,
        "cutter": None if remove_cutter else cutter,
        "modifier": modifier.name,
        "operation": operation.upper(),
        "applied": True,
        "target_before": target_info,
        "cutter_before": cutter_info,
        "result": result_info,
    }


def boolean_difference(target, cutter, **kwargs):
    """Apply ``target - cutter`` with the MANIFOLD solver. Returns the target."""
    boolean_operation(target, cutter, operation="DIFFERENCE", **kwargs)
    return target


def boolean_union(target, cutter, **kwargs):
    """Apply ``target + cutter`` with the MANIFOLD solver. Returns the target."""
    boolean_operation(target, cutter, operation="UNION", **kwargs)
    return target


def boolean_intersection(target, cutter, **kwargs):
    """Apply ``target ∩ cutter`` with the MANIFOLD solver. Returns the target."""
    boolean_operation(target, cutter, operation="INTERSECT", **kwargs)
    return target


def remove_cutter(cutter):
    """Remove a cutter object and its datablock if unused."""
    if cutter is None:
        return
    data = cutter.data if cutter.type == "MESH" else None
    bpy.data.objects.remove(cutter, do_unlink=True)
    if data is not None and data.users == 0:
        bpy.data.meshes.remove(data)
    bpy.context.view_layer.update()


def create_boolean_demo():
    """Demonstrate difference, union and intersection on a cube corner overlap."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from primitives import create_cube

    reports = {}
    for operation in ("DIFFERENCE", "UNION", "INTERSECT"):
        target = create_cube("DemoTarget_{}".format(operation), size=2.0, location=(0.0, 0.0, 0.0))
        cutter = create_cube(
            "DemoCutter_{}".format(operation),
            size=1.0,
            location=(1.0, 1.0, 1.0),
        )
        reports[operation] = boolean_operation(
            target,
            cutter,
            operation=operation,
            remove_cutter=True,
        )
        target.name = "Demo{}".format(operation.title())
    return reports


if __name__ == "__main__":
    reports = create_boolean_demo()
    print("Boolean demonstration (MANIFOLD solver):")
    for operation, report in reports.items():
        before = report["target_before"]["signed_volume"]
        cutter = report["cutter_before"]["signed_volume"]
        after = report["result"]["signed_volume"]
        print(
            "  {:10s} target={:.4f} cutter={:.4f} result={:.4f} non_manifold={}".format(
                operation,
                before,
                cutter,
                after,
                report["result"]["non_manifold_edges"],
            )
        )
