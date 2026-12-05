"""Polygonal armor plates, layers, recesses, cutouts and mounting features.

Panel outlines and feature positions use local XY meters. Thickness follows
local +Z; ``normal`` and ``up_hint`` define the panel's world frame. Applied
cutouts use only the validated MANIFOLD Boolean solver.
"""

from __future__ import annotations

import math
from typing import Iterable, Mapping, Sequence

import bpy
from mathutils import Matrix, Vector

from references import beveled_geometry, extrusion, primitives

from ._core import (Assembly, assign_material, finite_vector, frame_matrix, integer,
                    manifold_difference, positive)


def _outline(points: Iterable[Sequence[float]]):
    return extrusion.validate_profile(list(points))


def _centroid(points):
    # Suitable for feature scaling; it is intentionally not presented as an
    # area centroid for irregular polygons.
    return Vector((sum(p[0] for p in points) / len(points),
                   sum(p[1] for p in points) / len(points)))


def _scaled(points, scale: float):
    scale = positive(scale, "scale")
    center = _centroid(points)
    return [tuple(center + (Vector(point) - center) * scale) for point in points]


def polygonal_panel(name: str, outline: Iterable[Sequence[float]], thickness: float,
                    location=(0, 0, 0), normal=(0, 0, 1), up_hint=(0, 1, 0),
                    material=None):
    """Create a closed plate from an arbitrary simple nonrectangular outline."""
    points = _outline(outline)
    obj = extrusion.extrude_profile(name, points, positive(thickness, "thickness"))
    obj.matrix_world = frame_matrix(location, normal, up_hint)
    bpy.context.view_layer.update()
    obj["bal_panel_thickness_m"] = float(thickness)
    obj["bal_panel_outline"] = [value for point in points for value in point]
    return assign_material(obj, material)


def beveled_plate(name: str, outline: Iterable[Sequence[float]], thickness: float,
                  bevel_width: float = 0.01, bevel_segments: int = 2, **kwargs):
    """Create a polygonal plate and apply a clamped hard-surface bevel."""
    thickness = positive(thickness, "thickness")
    width = positive(bevel_width, "bevel_width")
    if width >= thickness * 0.5:
        raise ValueError("bevel_width must be less than half the plate thickness")
    segments = integer(bevel_segments, "bevel_segments")
    obj = polygonal_panel(name, outline, thickness, **kwargs)
    beveled_geometry.bevel_custom_mesh(obj, width=width,
                                       segments=segments)
    obj["bal_bevel_width_m"] = width
    return obj


def layered_armor(name: str, outline: Iterable[Sequence[float]], layer_thicknesses: Sequence[float],
                  gap: float = 0.01, scale_step: float = 0.04, location=(0, 0, 0),
                  normal=(0, 0, 1), up_hint=(0, 1, 0), materials=None) -> Assembly:
    """Stack independently editable armor layers along the panel normal."""
    points = _outline(outline)
    if not layer_thicknesses:
        raise ValueError("layer_thicknesses must not be empty")
    thicknesses = [positive(value, f"layer_thicknesses[{i}]") for i, value in enumerate(layer_thicknesses)]
    gap = float(gap)
    if not math.isfinite(gap) or gap < 0:
        raise ValueError("gap must be finite and non-negative")
    scale_step = float(scale_step)
    if not math.isfinite(scale_step) or scale_step < 0 or scale_step * (len(thicknesses)-1) >= 1:
        raise ValueError("scale_step shrinks a layer to zero")
    mats = list(materials or [])
    frame = frame_matrix(location, normal, up_hint)
    objects, offset = [], 0.0
    for index, thickness in enumerate(thicknesses):
        material = mats[index] if index < len(mats) else None
        layer = polygonal_panel(f"{name}_Layer{index+1}", _scaled(points, 1-scale_step*index), thickness,
                                material=material)
        layer.matrix_world = frame @ Matrix.Translation((0, 0, offset + thickness/2))
        objects.append(layer)
        offset += thickness + gap
    bpy.context.view_layer.update()
    return Assembly(name, objects, {"layers": objects},
                    {"base": tuple(finite_vector(location)),
                     "outer_surface": tuple(frame @ Vector((0, 0, offset-gap)))},
                    {"layer_thicknesses": thicknesses, "gap": gap})


def add_cutouts(panel, cutouts: Iterable[Mapping[str, object]], thickness: float | None = None):
    """Apply local-XY circular or rectangular through-cutouts to ``panel``.

    Each specification is ``{"shape": "CIRCLE", "center": (x,y),
    "radius": r, "vertices": 24}`` or ``{"shape": "RECTANGLE", "center":
    (x,y), "size": (width,height)}``. The panel is mutated and returned.
    """
    if not hasattr(panel, "type") or panel.type != "MESH":
        raise TypeError("panel must be a mesh object")
    depth = positive(thickness if thickness is not None else panel.get("bal_panel_thickness_m", 0), "thickness")
    specs = list(cutouts)
    if not specs:
        raise ValueError("cutouts must not be empty")
    for index, spec in enumerate(specs):
        if not isinstance(spec, Mapping):
            raise TypeError("each cutout must be a mapping")
        center = spec.get("center", (0, 0))
        if len(center) != 2 or not all(math.isfinite(float(v)) for v in center):
            raise ValueError("cutout center must contain two finite values")
        shape = str(spec.get("shape", "CIRCLE")).upper()
        cutter_depth = depth * 2.5
        if shape == "CIRCLE":
            cutter = primitives.create_cylinder(f"{panel.name}_Cutter{index+1}",
                                                positive(spec.get("radius", 0), "radius"), cutter_depth,
                                                integer(spec.get("vertices", 24), "vertices", 8))
        elif shape == "RECTANGLE":
            size = spec.get("size", ())
            if len(size) != 2:
                raise ValueError("rectangular cutout size must contain width and height")
            cutter = primitives.create_box(f"{panel.name}_Cutter{index+1}",
                                           (positive(size[0], "size[0]"), positive(size[1], "size[1]"), cutter_depth))
        else:
            raise ValueError("cutout shape must be CIRCLE or RECTANGLE")
        cutter.matrix_world = panel.matrix_world @ Matrix.Translation((float(center[0]), float(center[1]), 0))
        bpy.context.view_layer.update()
        manifold_difference(panel, cutter)
    panel["bal_cutout_count"] = int(panel.get("bal_cutout_count", 0)) + len(specs)
    return panel


def recessed_panel(name: str, outline: Iterable[Sequence[float]], thickness: float,
                   recess_depth: float, inset_scale: float = 0.72, insert_thickness: float | None = None,
                   location=(0, 0, 0), normal=(0, 0, 1), up_hint=(0, 1, 0),
                   base_material=None, insert_material=None) -> Assembly:
    """Create a plate with a real MANIFOLD-cut recess and optional inset plate."""
    points = _outline(outline)
    thickness, recess_depth = positive(thickness, "thickness"), positive(recess_depth, "recess_depth")
    if recess_depth >= thickness:
        raise ValueError("recess_depth must be smaller than thickness")
    if not 0 < float(inset_scale) < 1:
        raise ValueError("inset_scale must be between zero and one")
    if insert_thickness is not None:
        insert_thickness = positive(insert_thickness, "insert_thickness")
        if insert_thickness >= recess_depth:
            raise ValueError("insert_thickness must be smaller than recess_depth")
    base = polygonal_panel(name+"_Base", points, thickness, location, normal, up_hint, base_material)
    inner = _scaled(points, float(inset_scale))
    epsilon = min(0.001, recess_depth * 0.1)
    cutter = extrusion.extrude_profile(name+"_RecessCutter", inner, recess_depth+epsilon)
    cutter.matrix_world = base.matrix_world @ Matrix.Translation((0, 0, thickness/2-recess_depth/2+epsilon/2))
    bpy.context.view_layer.update()
    manifold_difference(base, cutter)
    objects = [base]
    insert = None
    if insert_thickness is not None:
        insert = polygonal_panel(name+"_Insert", _scaled(inner, 0.96), insert_thickness, material=insert_material)
        insert.matrix_world = base.matrix_world @ Matrix.Translation((0, 0, thickness/2-recess_depth+insert_thickness/2))
        objects.append(insert)
    bpy.context.view_layer.update()
    return Assembly(name, objects, {"base": base, "insert": insert},
                    {"recess_center": tuple(base.matrix_world @ Vector((0, 0, thickness/2-recess_depth)))},
                    {"recess_depth": recess_depth, "inset_scale": float(inset_scale)})


def segmented_plating(name: str, outlines: Iterable[Iterable[Sequence[float]]], thickness: float,
                      location=(0, 0, 0), normal=(0, 0, 1), up_hint=(0, 1, 0),
                      materials=None) -> Assembly:
    """Create arbitrary non-overlapping plate segments in one explicit frame."""
    segments = [_outline(points) for points in outlines]
    if not segments:
        raise ValueError("outlines must contain at least one segment")
    frame = frame_matrix(location, normal, up_hint)
    mats = list(materials or [])
    objects = []
    for index, points in enumerate(segments):
        obj = polygonal_panel(f"{name}_Segment{index+1}", points, thickness,
                              material=mats[index] if index < len(mats) else None)
        obj.matrix_world = frame
        objects.append(obj)
    bpy.context.view_layer.update()
    return Assembly(name, objects, {"segments": objects}, {"origin": tuple(finite_vector(location))},
                    {"segment_count": len(objects)})


def mounting_points(name: str, panel, points: Iterable[Sequence[float]], radius: float = 0.025,
                    height: float = 0.012, vertices: int = 16, as_holes: bool = False,
                    material=None) -> Assembly:
    """Add geometric mounting bosses or MANIFOLD through-holes at local points."""
    positions = [tuple(point) for point in points]
    if not positions or any(len(point) != 2 for point in positions):
        raise ValueError("points must contain local XY pairs")
    radius, height = positive(radius, "radius"), positive(height, "height")
    if as_holes:
        add_cutouts(panel, [{"shape": "CIRCLE", "center": point, "radius": radius,
                             "vertices": vertices} for point in positions])
        return Assembly(name, [panel], {"panel": panel, "holes": []},
                        {f"mount_{i}": tuple(panel.matrix_world @ Vector((p[0], p[1], 0)))
                         for i, p in enumerate(positions)}, {"as_holes": True})
    thickness = positive(panel.get("bal_panel_thickness_m", 0), "panel thickness")
    bosses = []
    for index, point in enumerate(positions):
        boss = primitives.create_cylinder(f"{name}_Boss{index+1}", radius, height,
                                          integer(vertices, "vertices", 8))
        boss.matrix_world = panel.matrix_world @ Matrix.Translation((float(point[0]), float(point[1]),
                                                                     thickness/2+height/2))
        assign_material(boss, material)
        bosses.append(boss)
    bpy.context.view_layer.update()
    return Assembly(name, [panel]+bosses, {"panel": panel, "bosses": bosses},
                    {f"mount_{i}": tuple(b.matrix_world.translation) for i, b in enumerate(bosses)},
                    {"as_holes": False})


__all__ = ["polygonal_panel", "beveled_plate", "layered_armor", "add_cutouts",
           "recessed_panel", "segmented_plating", "mounting_points"]
