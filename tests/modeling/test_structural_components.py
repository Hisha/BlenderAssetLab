"""Executed inside Blender: genuine geometry tests for structural components."""

import json
import math
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bpy
from mathutils import Vector

from assetlab.modeling import structural_components as sc
from references import validation


started = time.perf_counter()
checks = []


def check(name, condition, measured=None, expected=True):
    passed = bool(condition)
    checks.append({"name": name, "status": "PASS" if passed else "FAIL",
                   "measured": measured, "expected": expected})
    if not passed:
        raise AssertionError(f"{name}: measured={measured!r}, expected={expected!r}")


def raises(name, error, function):
    try:
        function()
    except error as exc:
        checks.append({"name": name, "status": "PASS", "measured": type(exc).__name__,
                       "expected": error.__name__})
        return
    raise AssertionError(f"{name}: did not raise {error.__name__}")


def solid(name, obj):
    report = validation.validate_mesh(obj, closed_solid=True)
    check(name + "_solid", report["status"] == "PASS", report["status"], "PASS")
    check(name + "_volume", report["statistics"]["volume"]["world_signed_volume"] > 0,
          report["statistics"]["volume"]["world_signed_volume"], "> 0")
    return report


def near_vec(a, b, tolerance=1e-5):
    return (Vector(a) - Vector(b)).length <= tolerance


try:
    bpy.ops.wm.read_factory_settings(use_empty=True)

    beam = sc.rectangular_beam("DiagonalBeam", (-1, 2, 0.5), (2, -1, 3.5), 0.2, 0.12)
    solid("rectangular_beam", beam)
    check("beam_center", near_vec(beam.matrix_world.translation, (0.5, 0.5, 2.0)),
          tuple(beam.matrix_world.translation), (0.5, 0.5, 2.0))
    check("beam_length", math.isclose(beam.dimensions.length, Vector((3, -3, 3)).length + 0.32,
                                      rel_tol=0.2), tuple(beam.dimensions), "oriented bounds")

    round_member = sc.round_beam("Round", (0, 0, 0), (0, 0, 2.4), 0.08, 18)
    round_report = solid("round_beam", round_member)
    check("round_radial_segments", len(round_member.data.vertices) == 36,
          len(round_member.data.vertices), 36)
    check("round_depth", math.isclose(round_member.dimensions.z, 2.4, abs_tol=1e-5),
          round_member.dimensions.z, 2.4)

    rhs = sc.rectangular_hollow_section("RHS", (1, 0, 0), (1, 2, 1), 0.4, 0.25, 0.035)
    rhs_report = solid("rectangular_hollow", rhs)
    check("rhs_faces", rhs_report["statistics"]["counts"]["faces"] == 16,
          rhs_report["statistics"]["counts"]["faces"], 16)

    chs = sc.round_hollow_section("CHS", (-1, 0, 0), (2, 1, 0.5), 0.22, 0.025, 20)
    chs_report = solid("round_hollow", chs)
    check("chs_faces", chs_report["statistics"]["counts"]["faces"] == 80,
          chs_report["statistics"]["counts"]["faces"], 80)

    for index, kind in enumerate(("I", "U", "L")):
        obj = sc.profile_beam(kind+"Profile", kind, (index, 0, 0), (index+0.5, 0.75, 1.2),
                              0.35, 0.5, 0.06)
        report = solid(kind.lower()+"_profile", obj)
        check(kind.lower()+"_profile_complexity", report["statistics"]["counts"]["faces"] >= 8,
              report["statistics"]["counts"]["faces"], ">= 8")

    plate = sc.gusset("AngledGusset", (1, 2, 3), (1, 1, 0), (-1, 1, 2), 0.6, 0.4, 0.03)
    plate_report = solid("gusset", plate)
    check("gusset_vertices", plate_report["statistics"]["counts"]["vertices"] == 6,
          plate_report["statistics"]["counts"]["vertices"], 6)

    bracket = sc.mounting_bracket("Bracket", (0, 0, 0), 0.5, 0.35, 0.22, 0.025)
    check("bracket_part_count", len(bracket.objects) == 4, len(bracket.objects), 4)
    check("bracket_gussets", len(bracket.parts["gussets"]) == 2, len(bracket.parts["gussets"]), 2)
    for i, obj in enumerate(bracket.objects):
        solid(f"bracket_{i}", obj)

    frame = sc.rectangular_frame("TiltedFrame", (1, -2, 0.5), 2.2, 1.3, 0.09, 0.07,
                                 (1, 1, 0), (-0.2, 0.2, 1), True)
    check("frame_part_count", len(frame.objects) == 6, len(frame.objects), 6)
    check("frame_attachments", len(frame.attachments) == 4, len(frame.attachments), 4)
    for i, obj in enumerate(frame.objects):
        solid(f"frame_{i}", obj)

    truss = sc.truss("Truss", (-2, -1, 0.2), (3, 2, 1.2), 0.65, 5, 0.045, (0, 0, 1))
    check("truss_part_count", len(truss.objects) == 13, len(truss.objects), 13)
    check("truss_bays", truss.metadata["bays"] == 5, truss.metadata["bays"], 5)
    for i, obj in enumerate(truss.objects):
        solid(f"truss_{i}", obj)

    platform = sc.platform("ServicePlatform", (0, 0, 0), (2.4, 1.1), 0.05, 0.14)
    check("platform_has_deck", platform.parts["deck"] in platform.objects)
    check("platform_part_count", len(platform.objects) == 7, len(platform.objects), 7)
    for i, obj in enumerate(platform.objects):
        solid(f"platform_{i}", obj)

    count_before = len(bpy.data.objects)
    raises("reject_coincident_endpoints", ValueError,
           lambda: sc.rectangular_beam("Bad", (0, 0, 0), (0, 0, 0)))
    raises("reject_excessive_rhs_wall", ValueError,
           lambda: sc.rectangular_hollow_section("Bad", (0, 0, 0), (0, 0, 1), 0.2, 0.2, 0.11))
    raises("reject_excessive_profile_thickness", ValueError,
           lambda: sc.profile_beam("Bad", "I", (0, 0, 0), (0, 0, 1), 0.2, 0.3, 0.11))
    raises("reject_parallel_gusset_axes", ValueError,
           lambda: sc.gusset("Bad", (0, 0, 0), (1, 0, 0), (2, 0, 0), 1, 1, 0.1))
    raises("reject_parallel_frame_axes", ValueError,
           lambda: sc.rectangular_frame("Bad", x_axis=(1, 0, 0), y_axis=(2, 0, 0)))
    raises("reject_parallel_truss_up", ValueError,
           lambda: sc.truss("Bad", (0, 0, 0), (1, 0, 0), up_hint=(1, 0, 0)))
    check("invalid_inputs_no_objects", len(bpy.data.objects) == count_before,
          len(bpy.data.objects), count_before)

    status = "PASS"
except Exception as exc:
    status = "FAIL"
    checks.append({"name": "uncaught_exception", "status": "FAIL", "measured": repr(exc), "expected": "none"})
    raise
finally:
    report = {"module": "structural_components", "status": status,
              "assertions": len(checks), "failures": sum(c["status"] == "FAIL" for c in checks),
              "duration_seconds": round(time.perf_counter() - started, 6), "checks": checks}
    output = Path(os.environ.get("BAL_OUTPUT_DIR", str(ROOT / "output"))) / "bal005"
    output.mkdir(parents=True, exist_ok=True)
    (output / "structural_components.json").write_text(json.dumps(report, indent=2) + "\n")
    print("BAL005_RESULT " + json.dumps({k: report[k] for k in ("module", "status", "assertions", "failures", "duration_seconds")}))
