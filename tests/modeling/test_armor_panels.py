"""Executed inside Blender: real geometry tests for armor_panels."""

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

from assetlab.modeling import armor_panels as ap
from references import validation

started = time.perf_counter()
checks = []


def check(name, condition, measured=None, expected=True):
    ok = bool(condition)
    checks.append({"name": name, "status": "PASS" if ok else "FAIL", "measured": measured, "expected": expected})
    if not ok:
        raise AssertionError(f"{name}: {measured!r} != {expected!r}")


def raises(name, error, fn):
    try:
        fn()
    except error as exc:
        checks.append({"name": name, "status": "PASS", "measured": type(exc).__name__, "expected": error.__name__})
        return
    raise AssertionError(f"{name}: expected {error.__name__}")


def solid(name, obj):
    report = validation.validate_mesh(obj, closed_solid=True)
    check(name+"_closed_solid", report["status"] == "PASS", report["status"], "PASS")
    volume = report["statistics"]["volume"]["world_signed_volume"]
    check(name+"_positive_volume", volume > 0, volume, "> 0")
    return report


outline = [(-1.2, -0.65), (0.7, -0.8), (1.3, -0.1), (0.9, 0.75),
           (0.0, 0.95), (-1.0, 0.55)]

try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    panel = ap.polygonal_panel("AngledPanel", outline, 0.08, (2, -1, 0.5), (1, 2, 3), (0, 0, 1))
    report = solid("polygonal", panel)
    check("polygon_vertex_count", report["statistics"]["counts"]["vertices"] == 12,
          report["statistics"]["counts"]["vertices"], 12)
    check("panel_location", (panel.matrix_world.translation-Vector((2, -1, 0.5))).length < 1e-6,
          tuple(panel.matrix_world.translation), (2, -1, 0.5))

    beveled = ap.beveled_plate("Beveled", [(-1,-.5),(1,-.5),(1,.5),(-1,.5)], 0.12,
                               0.015, 3, location=(-2, 0, 1), normal=(0, 1, 1))
    bevel_report = solid("beveled", beveled)
    check("bevel_geometry_added", bevel_report["statistics"]["counts"]["vertices"] > 8,
          bevel_report["statistics"]["counts"]["vertices"], "> 8")
    check("bevel_modifier_applied", len(beveled.modifiers) == 0, len(beveled.modifiers), 0)

    layers = ap.layered_armor("LayerStack", outline, [0.05, 0.035, 0.025], 0.012, 0.06,
                              (0, 3, 1), (0.2, -0.4, 1), (0, 1, 0))
    check("layer_count", len(layers.objects) == 3, len(layers.objects), 3)
    check("layer_metadata", layers.metadata["layer_thicknesses"] == [0.05, 0.035, 0.025],
          layers.metadata["layer_thicknesses"], [0.05, 0.035, 0.025])
    for i, obj in enumerate(layers.objects):
        solid(f"layer_{i}", obj)
    distances = [(layers.objects[i+1].matrix_world.translation-layers.objects[i].matrix_world.translation).length
                 for i in range(2)]
    check("layers_separated", all(value > 0.04 for value in distances), distances, "> 0.04")

    cut_panel = ap.polygonal_panel("CutPanel", [(-1,-.7),(1,-.7),(1,.7),(-1,.7)], 0.1)
    before_volume = validation.signed_volume(cut_panel)["world_signed_volume"]
    ap.add_cutouts(cut_panel, [
        {"shape": "CIRCLE", "center": (-0.45, 0), "radius": 0.18, "vertices": 20},
        {"shape": "RECTANGLE", "center": (0.45, 0), "size": (0.3, 0.45)},
    ])
    cut_report = solid("cut_panel", cut_panel)
    after_volume = cut_report["statistics"]["volume"]["world_signed_volume"]
    circle_area = 0.5 * 20 * 0.18**2 * math.sin(math.tau/20)
    expected_after = before_volume - (circle_area + 0.3*0.45)*0.1
    check("cutouts_expected_volume", math.isclose(after_volume, expected_after, abs_tol=2e-4),
          {"before": before_volume, "after": after_volume}, expected_after)
    check("cutout_count", cut_panel["bal_cutout_count"] == 2, cut_panel["bal_cutout_count"], 2)
    check("manifold_solver_only", all(mod.type != "BOOLEAN" or mod.solver == "MANIFOLD" for mod in cut_panel.modifiers))

    recessed = ap.recessed_panel("Recessed", outline, 0.14, 0.055, 0.7, 0.018,
                                 (3, 1, 2), (1, 0, 1), (0, 1, 0))
    check("recess_parts", len(recessed.objects) == 2, len(recessed.objects), 2)
    base_report = solid("recess_base", recessed.parts["base"])
    solid("recess_insert", recessed.parts["insert"])
    check("recess_topology_changed", base_report["statistics"]["counts"]["faces"] > len(outline)+2,
          base_report["statistics"]["counts"]["faces"], f"> {len(outline)+2}")

    segments = ap.segmented_plating("Segments", [
        [(-1,-.5),(-.08,-.5),(-.08,.5),(-1,.5)],
        [(0.08,-.5),(1,-.35),(.85,.55),(0.08,.5)],
        [(-.04,-.45),(.04,-.45),(.04,.45),(-.04,.45)],
    ], 0.045, (0, -3, 1), (0, 1, 0), (0, 0, 1))
    check("segment_count", segments.metadata["segment_count"] == 3, segments.metadata["segment_count"], 3)
    for i, obj in enumerate(segments.objects):
        solid(f"segment_{i}", obj)

    mount_panel = ap.polygonal_panel("MountPanel", [(-.8,-.5),(.8,-.5),(.8,.5),(-.8,.5)], 0.06,
                                     (0, 0, 2), (0, 0, 1))
    mounts = ap.mounting_points("Mounts", mount_panel,
                               [(-.6,-.32),(.6,-.32),(.6,.32),(-.6,.32)], 0.04, 0.018, 14)
    check("boss_count", len(mounts.parts["bosses"]) == 4, len(mounts.parts["bosses"]), 4)
    check("mount_attachment_count", len(mounts.attachments) == 4, len(mounts.attachments), 4)
    for i, obj in enumerate(mounts.objects):
        solid(f"mount_{i}", obj)

    hole_panel = ap.polygonal_panel("HolePanel", [(-.6,-.4),(.6,-.4),(.6,.4),(-.6,.4)], 0.05)
    holes = ap.mounting_points("Holes", hole_panel, [(-.35,0),(.35,0)], 0.05, as_holes=True)
    check("hole_assembly_single_object", len(holes.objects) == 1, len(holes.objects), 1)
    check("hole_count_metadata", hole_panel["bal_cutout_count"] == 2, hole_panel["bal_cutout_count"], 2)
    solid("mounting_holes", hole_panel)

    before = len(bpy.data.objects)
    raises("reject_degenerate_outline", ValueError, lambda: ap.polygonal_panel("Bad", [(0,0),(1,0),(2,0)], .1))
    raises("reject_wide_bevel", ValueError,
           lambda: ap.beveled_plate("Bad", [(-1,-1),(1,-1),(1,1),(-1,1)], .1, .051))
    raises("reject_empty_layers", ValueError, lambda: ap.layered_armor("Bad", outline, []))
    raises("reject_empty_cutouts", ValueError, lambda: ap.add_cutouts(panel, []))
    raises("reject_unknown_cutout", ValueError,
           lambda: ap.add_cutouts(panel, [{"shape": "TRIANGLE", "center": (0,0)}]))
    raises("reject_deep_recess", ValueError, lambda: ap.recessed_panel("Bad", outline, .1, .1))
    raises("reject_oversize_insert", ValueError, lambda: ap.recessed_panel("Bad", outline, .1, .04, insert_thickness=.05))
    raises("reject_empty_segments", ValueError, lambda: ap.segmented_plating("Bad", [], .1))
    raises("reject_empty_mounts", ValueError, lambda: ap.mounting_points("Bad", panel, []))
    check("invalid_inputs_no_objects", len(bpy.data.objects) == before, len(bpy.data.objects), before)
    status = "PASS"
except Exception as exc:
    status = "FAIL"
    checks.append({"name": "uncaught_exception", "status": "FAIL", "measured": repr(exc), "expected": "none"})
    raise
finally:
    result = {"module": "armor_panels", "status": status, "assertions": len(checks),
              "failures": sum(item["status"] == "FAIL" for item in checks),
              "duration_seconds": round(time.perf_counter()-started, 6), "checks": checks}
    output = Path(os.environ.get("BAL_OUTPUT_DIR", str(ROOT/"output"))) / "bal005"
    output.mkdir(parents=True, exist_ok=True)
    (output/"armor_panels.json").write_text(json.dumps(result, indent=2)+"\n")
    print("BAL005_RESULT "+json.dumps({k: result[k] for k in ("module","status","assertions","failures","duration_seconds")}))
