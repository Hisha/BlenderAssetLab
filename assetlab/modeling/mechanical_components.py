"""Reusable visual mechanical components for procedural assets.

These functions create mechanically recognizable, dimensioned geometry but do
not perform strength, tolerance, involute-contact or standards certification.
Gears and sprockets are explicitly visual representations, not manufacturing
profiles. Dimensions are meters and rotational axes are explicit world vectors.
"""

from __future__ import annotations

import math
from typing import Sequence

import bpy
from mathutils import Matrix, Vector

from references import extrusion, primitives

from . import structural_components as structural
from ._core import (Assembly, assign_material, box_between, cylinder_between,
                    finite_vector, frame_matrix, integer, manifold_difference,
                    positive)


def _axis_segment(center, axis, length):
    center_v = finite_vector(center, "center")
    direction = finite_vector(axis, "axis")
    if direction.length <= 1e-9:
        raise ValueError("axis must be non-zero")
    direction.normalize(); length = positive(length, "length")
    return center_v-direction*length/2, center_v+direction*length/2, direction


def shaft(name: str, start, end, radius: float, vertices: int = 32, material=None):
    """Create a capped solid shaft spanning arbitrary world endpoints."""
    return assign_material(cylinder_between(name, start, end, radius, vertices), material)


def shaft_collar(name: str, center, axis=(0, 0, 1), outer_radius: float = 0.12,
                 bore_radius: float = 0.06, width: float = 0.05, vertices: int = 32,
                 material=None):
    """Create a closed annular collar around an explicit axis."""
    outer_radius, bore_radius = positive(outer_radius, "outer_radius"), positive(bore_radius, "bore_radius")
    if bore_radius >= outer_radius:
        raise ValueError("bore_radius must be smaller than outer_radius")
    start, end, _ = _axis_segment(center, axis, width)
    return structural.round_hollow_section(name, start, end, outer_radius,
                                           outer_radius-bore_radius, vertices, material=material)


def bushing(name: str, center, axis=(0, 0, 1), outer_radius: float = 0.1,
            bore_radius: float = 0.05, length: float = 0.12, flange_radius: float | None = None,
            flange_width: float = 0.025, vertices: int = 32, material=None) -> Assembly:
    """Create a sleeve bushing with an optional annular end flange."""
    outer_radius, bore_radius = positive(outer_radius, "outer_radius"), positive(bore_radius, "bore_radius")
    if bore_radius >= outer_radius:
        raise ValueError("bore_radius must be smaller than outer_radius")
    if flange_radius is not None:
        flange_radius = positive(flange_radius, "flange_radius")
        if flange_radius <= outer_radius:
            raise ValueError("flange_radius must exceed outer_radius")
        flange_width = positive(flange_width, "flange_width")
    start, end, direction = _axis_segment(center, axis, length)
    sleeve = shaft_collar(name+"_Sleeve", center, direction, outer_radius, bore_radius,
                          length, vertices, material)
    objects = [sleeve]; flange = None
    if flange_radius is not None:
        flange_center = end-direction*flange_width/2
        flange = shaft_collar(name+"_Flange", flange_center, direction, flange_radius,
                              bore_radius, flange_width, vertices, material)
        objects.append(flange)
    return Assembly(name, objects, {"sleeve": sleeve, "flange": flange},
                    {"start": tuple(start), "end": tuple(end), "axis": tuple(direction)},
                    {"visual_only": True})


def bearing_housing(name: str, center, axis=(0, 0, 1), bore_radius: float = 0.1,
                    housing_radius: float = 0.18, length: float = 0.14,
                    base_width: float = 0.5, base_height: float = 0.08, material=None) -> Assembly:
    """Create a pillow-block-like housing with annular body and solid base."""
    if positive(bore_radius, "bore_radius") >= positive(housing_radius, "housing_radius"):
        raise ValueError("bore_radius must be smaller than housing_radius")
    start, end, direction = _axis_segment(center, axis, length)
    body = structural.round_hollow_section(name+"_Body", start, end, housing_radius,
                                           housing_radius-bore_radius, 36, material=material)
    base_width, base_height = positive(base_width, "base_width"), positive(base_height, "base_height")
    frame = frame_matrix(center, direction, (0, 1, 0))
    base = primitives.create_box(name+"_Base", (base_width, base_height, length))
    base.matrix_world = frame @ Matrix.Translation((0, -housing_radius-base_height/2, 0))
    assign_material(base, material); bpy.context.view_layer.update()
    return Assembly(name, [body, base], {"body": body, "base": base},
                    {"bore_start": tuple(start), "bore_end": tuple(end)}, {"visual_only": True})


def pin_joint(name: str, center, axis=(0, 0, 1), pin_radius: float = 0.045,
              lug_outer_radius: float = 0.11, lug_width: float = 0.05,
              gap: float = 0.055, material=None) -> Assembly:
    """Create a double-lug pin joint with removable solid pin."""
    pin_radius, lug_outer_radius = positive(pin_radius, "pin_radius"), positive(lug_outer_radius, "lug_outer_radius")
    lug_width, gap = positive(lug_width, "lug_width"), positive(gap, "gap")
    if pin_radius >= lug_outer_radius:
        raise ValueError("pin_radius must be smaller than lug_outer_radius")
    c = finite_vector(center, "center"); d = finite_vector(axis, "axis")
    if d.length <= 1e-9: raise ValueError("axis must be non-zero")
    d.normalize(); total = 2*lug_width+gap
    pin = shaft(name+"_Pin", c-d*(total/2+lug_width*0.25), c+d*(total/2+lug_width*0.25),
                pin_radius, 28, material)
    offsets = (-(gap+lug_width)/2, (gap+lug_width)/2)
    lugs = [shaft_collar(f"{name}_Lug{i+1}", c+d*offset, d, lug_outer_radius,
                         pin_radius*1.12, lug_width, 28, material) for i, offset in enumerate(offsets)]
    return Assembly(name, [pin]+lugs, {"pin": pin, "lugs": lugs},
                    {"axis_center": tuple(c), "axis": tuple(d)}, {"visual_only": True})


def hinge(name: str, start, end, leaf_width: float = 0.18, leaf_thickness: float = 0.012,
          knuckle_radius: float = 0.025, knuckles: int = 5, gap: float = 0.004,
          material=None) -> Assembly:
    """Create two editable hinge leaves, alternating knuckles and a pin."""
    start_v = finite_vector(start, "start"); end_v = finite_vector(end, "end")
    delta = end_v-start_v; length = delta.length
    if length <= 1e-9: raise ValueError("hinge endpoints must be distinct")
    direction = delta.normalized(); leaf_width = positive(leaf_width, "leaf_width")
    leaf_thickness = positive(leaf_thickness, "leaf_thickness"); knuckle_radius = positive(knuckle_radius, "knuckle_radius")
    count = integer(knuckles, "knuckles", 3); gap = positive(gap, "gap")
    if gap*count >= length: raise ValueError("knuckle gaps consume the hinge length")
    frame = frame_matrix((start_v+end_v)/2, direction, (0, 1, 0))
    leaves = []
    for side in (-1, 1):
        leaf = primitives.create_box(f"{name}_Leaf{'A' if side < 0 else 'B'}",
                                     (leaf_width, leaf_thickness, length))
        leaf.matrix_world = frame @ Matrix.Translation((side*(knuckle_radius+leaf_width/2), 0, 0))
        leaves.append(assign_material(leaf, material))
    segment_length = (length-gap*(count-1))/count
    knuckle_objects = []
    cursor = -length/2
    for i in range(count):
        center_z = cursor+segment_length/2
        kcenter = frame @ Vector((0, 0, center_z))
        knuckle = shaft_collar(f"{name}_Knuckle{i+1}", kcenter, direction,
                               knuckle_radius, knuckle_radius*0.55, segment_length, 20, material)
        knuckle["bal_hinge_leaf"] = i % 2
        knuckle_objects.append(knuckle); cursor += segment_length+gap
    pin = shaft(name+"_Pin", start_v-direction*gap, end_v+direction*gap,
                knuckle_radius*0.48, 20, material)
    return Assembly(name, leaves+knuckle_objects+[pin],
                    {"leaves": leaves, "knuckles": knuckle_objects, "pin": pin},
                    {"axis_start": tuple(start_v), "axis_end": tuple(end_v)}, {"visual_only": True})


def flange(name: str, center, axis=(0, 0, 1), outer_radius: float = 0.25,
           bore_radius: float = 0.08, thickness: float = 0.04, bolt_count: int = 6,
           bolt_circle_radius: float = 0.17, bolt_radius: float = 0.018,
           vertices: int = 40, material=None):
    """Create an annular flange with real through bolt holes."""
    outer_radius, bore_radius = positive(outer_radius, "outer_radius"), positive(bore_radius, "bore_radius")
    thickness = positive(thickness, "thickness"); bolt_circle_radius = positive(bolt_circle_radius, "bolt_circle_radius")
    bolt_radius = positive(bolt_radius, "bolt_radius"); count = integer(bolt_count, "bolt_count", 2)
    if bore_radius >= outer_radius or bolt_circle_radius+bolt_radius >= outer_radius or bolt_circle_radius-bolt_radius <= bore_radius:
        raise ValueError("bore and bolt circle must fit inside flange")
    start, end, direction = _axis_segment(center, axis, thickness)
    result = structural.round_hollow_section(name, start, end, outer_radius,
                                             outer_radius-bore_radius, vertices, material=material)
    frame = frame_matrix(center, direction, (0, 1, 0))
    for i in range(count):
        angle = math.tau*i/count
        cutter = primitives.create_cylinder(f"{name}_BoltCutter{i+1}", bolt_radius, thickness*2.5, 16)
        cutter.matrix_world = frame @ Matrix.Translation((bolt_circle_radius*math.cos(angle),
                                                          bolt_circle_radius*math.sin(angle), 0))
        bpy.context.view_layer.update(); manifold_difference(result, cutter)
    result["bal_bolt_hole_count"] = count; result["bal_visual_only"] = True
    return result


def coupling(name: str, center, axis=(0, 0, 1), outer_radius: float = 0.14,
             bore_radius: float = 0.055, length: float = 0.22, gap: float = 0.012,
             material=None) -> Assembly:
    """Create a three-piece visual shaft coupling with two hubs and spacer."""
    length, gap = positive(length, "length"), positive(gap, "gap")
    if gap >= length*0.5: raise ValueError("gap is too large for coupling")
    c = finite_vector(center, "center"); d = finite_vector(axis, "axis")
    if d.length <= 1e-9: raise ValueError("axis must be non-zero")
    d.normalize(); hub_length=(length-gap)/2
    hubs=[]
    for index, sign in enumerate((-1, 1)):
        hc=c+d*sign*(gap/2+hub_length/2)
        hubs.append(shaft_collar(f"{name}_Hub{index+1}", hc, d, outer_radius,
                                 bore_radius, hub_length, 28, material))
    spacer = shaft_collar(name+"_Spacer", c, d, outer_radius*0.88, bore_radius,
                          gap, 28, material)
    return Assembly(name, hubs+[spacer], {"hubs": hubs, "spacer": spacer},
                    {"center": tuple(c), "axis": tuple(d)}, {"visual_only": True})


def _toothed_profile(teeth: int, root_radius: float, tip_radius: float, top_fraction: float):
    points=[]
    pitch=math.tau/teeth
    for tooth in range(teeth):
        center=tooth*pitch
        # Leave a narrow root land between teeth; using +/-0.5 would duplicate
        # the last point of one tooth as the first point of the next.
        for offset, radius in ((-0.48, root_radius), (-top_fraction/2, tip_radius),
                               (top_fraction/2, tip_radius), (0.48, root_radius)):
            angle=center+offset*pitch
            points.append((radius*math.cos(angle), radius*math.sin(angle)))
    return points


def spur_gear(name: str, center=(0, 0, 0), axis=(0, 0, 1), teeth: int = 20,
              module: float = 0.02, thickness: float = 0.06, pressure_angle_degrees: float = 20,
              bore_radius: float = 0.04, material=None):
    """Create a configurable visual spur gear with trapezoidal teeth.

    Pitch radius is ``module * teeth / 2``. The polygon is not an involute and
    must not be used for manufacturing or contact analysis.
    """
    count=integer(teeth, "teeth", 6); module=positive(module, "module"); thickness=positive(thickness, "thickness")
    angle=float(pressure_angle_degrees)
    if not math.isfinite(angle) or not 5 <= angle <= 35: raise ValueError("pressure_angle_degrees must be 5..35")
    pitch_radius=module*count/2; tip_radius=pitch_radius+module; root_radius=max(module*0.5, pitch_radius-1.25*module)
    bore_radius=positive(bore_radius, "bore_radius")
    if bore_radius >= root_radius*0.8: raise ValueError("bore_radius is too large for gear root")
    obj=extrusion.extrude_profile(name, _toothed_profile(count, root_radius, tip_radius, 0.42), thickness)
    frame=frame_matrix(center, axis, (0, 1, 0)); obj.matrix_world=frame
    cutter=primitives.create_cylinder(name+"_BoreCutter", bore_radius, thickness*2.5, max(20, count))
    cutter.matrix_world=frame; bpy.context.view_layer.update(); manifold_difference(obj, cutter)
    assign_material(obj, material)
    obj["bal_visual_only"]=True; obj["bal_teeth"]=count; obj["bal_module_m"]=module; obj["bal_pitch_radius_m"]=pitch_radius
    return obj


def sprocket(name: str, center=(0, 0, 0), axis=(0, 0, 1), teeth: int = 16,
             pitch: float = 0.05, thickness: float = 0.025, bore_radius: float = 0.035,
             material=None):
    """Create a visual roller-chain sprocket; dimensions are not standards-certified."""
    count=integer(teeth, "teeth", 8); pitch=positive(pitch, "pitch"); thickness=positive(thickness, "thickness")
    pitch_radius=pitch/(2*math.sin(math.pi/count)); root_radius=pitch_radius-pitch*0.32; tip_radius=pitch_radius+pitch*0.22
    bore_radius=positive(bore_radius, "bore_radius")
    if root_radius <= bore_radius*1.3: raise ValueError("bore_radius is too large for sprocket")
    obj=extrusion.extrude_profile(name, _toothed_profile(count, root_radius, tip_radius, 0.28), thickness)
    frame=frame_matrix(center, axis, (0, 1, 0)); obj.matrix_world=frame
    cutter=primitives.create_cylinder(name+"_BoreCutter", bore_radius, thickness*2.5, max(20, count))
    cutter.matrix_world=frame; bpy.context.view_layer.update(); manifold_difference(obj, cutter)
    assign_material(obj, material)
    obj["bal_visual_only"]=True; obj["bal_teeth"]=count; obj["bal_chain_pitch_m"]=pitch
    return obj


__all__=["shaft", "shaft_collar", "bushing", "bearing_housing", "pin_joint", "hinge",
         "flange", "coupling", "spur_gear", "sprocket"]
