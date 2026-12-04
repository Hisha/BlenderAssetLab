"""Independent Blender tests for references/boolean_operations.py."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _helpers import run

import bpy
import boolean_operations
import mesh_creation
import primitives

TARGET_VOLUME = 8.0
CUTTER_VOLUME = 1.0
OVERLAP_VOLUME = 0.125  # 1 m cube overlapping a 2 m cube by 0.5 m on each axis.


def make_pair(prefix):
    target = primitives.create_cube("{}Target".format(prefix), size=2.0)
    cutter = primitives.create_cube("{}Cutter".format(prefix), size=1.0, location=(1.0, 1.0, 1.0))
    return target, cutter


def test(checker):
    # Operand inspection ---------------------------------------------------
    target, cutter = make_pair("Inspect")
    target_info = boolean_operations.inspect_solid(target)
    cutter_info = boolean_operations.inspect_solid(cutter)
    checker.close("target_volume", target_info["signed_volume"], TARGET_VOLUME, abs_tol=1e-6)
    checker.close("cutter_volume", cutter_info["signed_volume"], CUTTER_VOLUME, abs_tol=1e-6)
    checker.equal("target_boundary_edges", target_info["boundary_edges"], 0)
    checker.equal("target_non_manifold_edges", target_info["non_manifold_edges"], 0)
    checker.check("target_finite", target_info["finite"], measured=target_info["finite"], expected=True)
    checker.equal("required_solid_name", boolean_operations.require_solid(target)["name"], "InspectTarget")

    # Difference -----------------------------------------------------------
    target, cutter = make_pair("Difference")
    cutter_name = cutter.name
    report = boolean_operations.boolean_operation(
        target,
        cutter,
        operation="DIFFERENCE",
        expected_volume=TARGET_VOLUME - OVERLAP_VOLUME,
    )
    result = report["result"]
    checker.equal("difference_operation", report["operation"], "DIFFERENCE")
    checker.check("difference_applied", report["applied"], measured=report["applied"], expected=True)
    checker.close("difference_volume", result["signed_volume"], TARGET_VOLUME - OVERLAP_VOLUME, abs_tol=1e-4)
    checker.equal("difference_non_manifold", result["non_manifold_edges"], 0)
    checker.equal("difference_boundary", result["boundary_edges"], 0)
    checker.check("difference_finite", result["finite"], measured=result["finite"], expected=True)
    checker.check("difference_positive_volume", result["signed_volume"] > 0.0, measured=result["signed_volume"], expected="> 0")
    checker.check("difference_cutter_removed", cutter_name not in bpy.data.objects, measured=cutter_name in bpy.data.objects, expected=False)
    checker.close("difference_dimension_x", target.dimensions.x, 2.0, abs_tol=1e-4)

    # Union ----------------------------------------------------------------
    target, cutter = make_pair("Union")
    report = boolean_operations.boolean_operation(
        target,
        cutter,
        operation="UNION",
        expected_volume=TARGET_VOLUME + CUTTER_VOLUME - OVERLAP_VOLUME,
    )
    result = report["result"]
    checker.close("union_volume", result["signed_volume"], 8.875, abs_tol=1e-4)
    checker.equal("union_non_manifold", result["non_manifold_edges"], 0)
    checker.equal("union_boundary", result["boundary_edges"], 0)
    checker.check("union_larger_than_target", result["signed_volume"] > TARGET_VOLUME, measured=result["signed_volume"], expected="> 8")

    # Intersection ---------------------------------------------------------
    target, cutter = make_pair("Intersect")
    report = boolean_operations.boolean_operation(
        target,
        cutter,
        operation="INTERSECT",
        expected_volume=OVERLAP_VOLUME,
    )
    result = report["result"]
    checker.close("intersection_volume", result["signed_volume"], OVERLAP_VOLUME, abs_tol=1e-4)
    checker.equal("intersection_non_manifold", result["non_manifold_edges"], 0)
    checker.equal("intersection_boundary", result["boundary_edges"], 0)
    checker.close("intersection_dimension_x", target.dimensions.x, 0.5, abs_tol=1e-4)

    # Deferred application -------------------------------------------------
    target, cutter = make_pair("Deferred")
    deferred = boolean_operations.boolean_operation(target, cutter, operation="DIFFERENCE", apply=False)
    checker.check("deferred_not_applied", not deferred["applied"], measured=deferred["applied"], expected=False)
    modifier = target.modifiers.get("Boolean")
    checker.check("deferred_modifier_exists", modifier is not None, measured=modifier is not None, expected=True)
    checker.equal("deferred_solver", modifier.solver, "MANIFOLD")
    checker.equal("deferred_operation", modifier.operation, "DIFFERENCE")
    checker.check("deferred_cutter_retained", cutter.name in bpy.data.objects, measured=cutter.name in bpy.data.objects, expected=True)
    boolean_operations.apply_modifier(target, modifier.name)
    deferred_result = boolean_operations.validate_boolean_result(
        target, "DIFFERENCE", TARGET_VOLUME, CUTTER_VOLUME, expected_volume=7.875
    )
    checker.close("deferred_volume", deferred_result["signed_volume"], 7.875, abs_tol=1e-4)
    deferred_cutter_name = cutter.name
    boolean_operations.remove_cutter(cutter)
    checker.check("deferred_cutter_removed", deferred_cutter_name not in bpy.data.objects, measured=deferred_cutter_name in bpy.data.objects, expected=False)

    # Solver policy --------------------------------------------------------
    target, cutter = make_pair("SolverPolicy")
    checker.raises(
        "reject_exact_solver",
        ValueError,
        lambda: boolean_operations.add_boolean_modifier(target, cutter, solver="EXACT"),
    )
    checker.raises(
        "reject_fast_solver",
        ValueError,
        lambda: boolean_operations.add_boolean_modifier(target, cutter, solver="FAST"),
    )
    checker.raises(
        "reject_unknown_operation",
        ValueError,
        lambda: boolean_operations.add_boolean_modifier(target, cutter, operation="XOR"),
    )
    # The rejected calls must not leave modifiers behind.
    checker.equal("rejected_solver_no_modifier", len(target.modifiers), 0)

    # Operand validation ---------------------------------------------------
    open_surface = mesh_creation.mesh_from_pydata(
        "OpenSurface",
        [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)],
        faces=[(0, 1, 2, 3)],
    )
    checker.raises(
        "reject_open_operand",
        boolean_operations.BooleanValidationError,
        lambda: boolean_operations.require_solid(open_surface),
    )
    inverted = primitives.create_cube("Inverted", size=1.0)
    mesh_creation.flip_normals(inverted)
    checker.raises(
        "reject_inverted_winding",
        boolean_operations.BooleanValidationError,
        lambda: boolean_operations.require_solid(inverted),
    )
    checker.raises(
        "reject_non_mesh_operand",
        TypeError,
        lambda: boolean_operations.inspect_solid(bpy.data.cameras.new("CameraData")),
    )
    checker.raises(
        "reject_missing_modifier",
        ValueError,
        lambda: boolean_operations.apply_modifier(target, "Missing"),
    )

    # Result/expected-volume validation ------------------------------------
    target, cutter = make_pair("Mismatch")
    checker.raises(
        "reject_wrong_expected_volume",
        boolean_operations.BooleanValidationError,
        lambda: boolean_operations.boolean_operation(
            target, cutter, operation="DIFFERENCE", expected_volume=999.0
        ),
    )
    checker.equal("mismatch_result_still_manifold", boolean_operations.inspect_solid(target)["non_manifold_edges"], 0)

    # Wrappers -------------------------------------------------------------
    target, cutter = make_pair("Wrapper")
    returned = boolean_operations.boolean_difference(target, cutter, expected_volume=7.875)
    checker.check("wrapper_returns_target", returned == target, measured=returned.name, expected=target.name)
    checker.close("wrapper_volume", boolean_operations.inspect_solid(returned)["signed_volume"], 7.875, abs_tol=1e-4)

    # Demo -----------------------------------------------------------------
    demo = boolean_operations.create_boolean_demo()
    checker.equal("demo_operation_count", len(demo), 3)
    checker.close("demo_difference_volume", demo["DIFFERENCE"]["result"]["signed_volume"], 7.875, abs_tol=1e-4)
    checker.close("demo_union_volume", demo["UNION"]["result"]["signed_volume"], 8.875, abs_tol=1e-4)
    checker.close("demo_intersect_volume", demo["INTERSECT"]["result"]["signed_volume"], 0.125, abs_tol=1e-4)
    for operation, report in demo.items():
        checker.equal("demo_{}_non_manifold".format(operation.lower()), report["result"]["non_manifold_edges"], 0)


run("boolean_operations", test)
