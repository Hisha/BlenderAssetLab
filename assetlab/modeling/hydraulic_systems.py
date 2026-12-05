"""Articulated hydraulic cylinders, mounts, hoses and fittings.

Cylinder geometry is visual/mechanical layout geometry, not pressure-vessel or
seal engineering. Extension is measured in meters from the closed mount
distance, and rod engagement is retained as real overlapping rod geometry.
"""

from __future__ import annotations

from typing import Iterable, Sequence

import bpy
from mathutils import Vector

from references import curves

from . import mechanical_components
from ._core import Assembly, assign_material, cylinder_between, finite_vector, positive, segment


def cylinder_barrel(name: str, start, end, outer_radius: float, vertices: int=32, material=None):
    """Create the solid visual barrel envelope between endpoints."""
    return assign_material(cylinder_between(name,start,end,outer_radius,vertices),material)


def piston_rod(name: str, start, end, radius: float, vertices: int=28, material=None):
    """Create a solid piston rod including its engaged portion."""
    return assign_material(cylinder_between(name,start,end,radius,vertices),material)


def end_caps(name: str, base, front, axis, barrel_radius: float, rod_radius: float,
             cap_width: float=.025, material=None) -> Assembly:
    """Create rear solid and front annular caps around a barrel axis."""
    d=finite_vector(axis,"axis")
    if d.length<=1e-9:raise ValueError("axis must be non-zero")
    d.normalize();cap_width=positive(cap_width,"cap_width");barrel_radius=positive(barrel_radius,"barrel_radius");rod_radius=positive(rod_radius,"rod_radius")
    if rod_radius>=barrel_radius:raise ValueError("rod_radius must be smaller than barrel_radius")
    rear=mechanical_components.shaft(name+"_Rear",finite_vector(base)-d*cap_width/2,finite_vector(base)+d*cap_width/2,barrel_radius*1.04,32,material)
    front_cap=mechanical_components.shaft_collar(name+"_Front",finite_vector(front),d,
                                                  barrel_radius*1.04,rod_radius*1.08,cap_width,32,material)
    return Assembly(name,[rear,front_cap],{"rear":rear,"front":front_cap},{"base":tuple(finite_vector(base)),"front":tuple(finite_vector(front))})


def clevis_mount(name: str, center, actuator_axis, pin_radius: float, lug_radius: float,
                 lug_width: float, gap: float, material=None) -> Assembly:
    """Create a transverse-pin double-lug clevis at an actuator endpoint."""
    d=finite_vector(actuator_axis,"actuator_axis")
    if d.length<=1e-9:raise ValueError("actuator_axis must be non-zero")
    d.normalize();reference=Vector((0,0,1)) if abs(d.z)<.9 else Vector((0,1,0));pin_axis=d.cross(reference).normalized()
    return mechanical_components.pin_joint(name,center,pin_axis,pin_radius,lug_radius,lug_width,gap,material)


def hydraulic_cylinder_between(name: str, base_mount, rod_mount, barrel_length: float,
                               stroke: float, barrel_radius: float=.12, rod_radius: float=.045,
                               min_engagement: float=.16, cap_width: float=.025,
                               pin_radius: float=.035, material=None, rod_material=None) -> Assembly:
    """Build an articulated cylinder between mount centers.

    Closed mount distance equals ``barrel_length``. The mount distance must be
    in ``[barrel_length, barrel_length + stroke]``. The rod begins
    ``min_engagement`` behind the barrel front at every extension.
    """
    base,rod_end,direction,distance=segment(base_mount,rod_mount)
    barrel_length,stroke=positive(barrel_length,"barrel_length"),positive(stroke,"stroke")
    barrel_radius,rod_radius=positive(barrel_radius,"barrel_radius"),positive(rod_radius,"rod_radius")
    engagement=positive(min_engagement,"min_engagement")
    if rod_radius>=barrel_radius*.8:raise ValueError("rod_radius is too large for barrel")
    if engagement>=barrel_length:raise ValueError("min_engagement must be smaller than barrel_length")
    extension=distance-barrel_length;tolerance=max(1e-6,barrel_length*1e-5)
    if extension < -tolerance or extension > stroke+tolerance:raise ValueError("mount distance is outside cylinder stroke")
    extension=max(0.0,min(stroke,extension));front=base+direction*barrel_length;rod_start=front-direction*engagement
    barrel=cylinder_barrel(name+"_Barrel",base,front,barrel_radius,36,material)
    rod=piston_rod(name+"_Rod",rod_start,rod_end,rod_radius,28,rod_material or material)
    caps=end_caps(name+"_Caps",base,front,direction,barrel_radius,rod_radius,cap_width,material)
    lug_radius=max(pin_radius*2.2,barrel_radius*.72);lug_width=max(cap_width*1.5,pin_radius*1.2);gap=max(barrel_radius*.42,pin_radius*1.3)
    base_clevis=clevis_mount(name+"_BaseClevis",base,direction,pin_radius,lug_radius,lug_width,gap,material)
    rod_clevis=clevis_mount(name+"_RodClevis",rod_end,direction,pin_radius,lug_radius*.82,lug_width,gap,rod_material or material)
    objects=[barrel,rod]+caps.objects+base_clevis.objects+rod_clevis.objects
    return Assembly(name,objects,{"barrel":barrel,"rod":rod,"caps":caps,"base_clevis":base_clevis,"rod_clevis":rod_clevis},
                    {"base_pin":tuple(base),"rod_pin":tuple(rod_end),"barrel_front":tuple(front),"rod_engagement_start":tuple(rod_start)},
                    {"extension_m":extension,"stroke_m":stroke,"engagement_m":engagement,"mount_distance_m":distance,"visual_only":True})


def hose_fitting(name: str, point, direction, radius: float=.035, length: float=.06, material=None):
    """Create a stepped visual hose fitting aligned with a path tangent."""
    p=finite_vector(point,"point");d=finite_vector(direction,"direction")
    if d.length<=1e-9:raise ValueError("direction must be non-zero")
    d.normalize();radius=positive(radius,"radius");length=positive(length,"length")
    body=mechanical_components.shaft(name,p-d*length/2,p+d*length/2,radius,20,material);body["bal_visual_only"]=True;return body


def hydraulic_hose(name: str, points: Iterable[Sequence[float]], radius: float=.018,
                   fitting_radius: float | None=.03, fitting_length: float=.05,
                   as_mesh: bool=False, material=None) -> Assembly:
    """Create an editable smooth hose with optional endpoint fittings.

    ``as_mesh=False`` preserves the curve. ``as_mesh=True`` converts it to a
    watertight mesh suitable for topology validation/export.
    """
    pts=[tuple(finite_vector(p,f"points[{i}]")) for i,p in enumerate(points)]
    if len(pts)<2:raise ValueError("hose requires at least two points")
    radius=positive(radius,"radius")
    if any((Vector(pts[i+1])-Vector(pts[i])).length<=1e-9 for i in range(len(pts)-1)):raise ValueError("consecutive hose points must be distinct")
    if fitting_radius is not None:
        fitting_radius=positive(fitting_radius,"fitting_radius")
        fitting_length=positive(fitting_length,"fitting_length")
    hose=curves.create_cable(name+"_Hose",pts,radius=radius,resolution=2);assign_material(hose,material)
    if as_mesh:hose=curves.curve_to_mesh(hose)
    fittings=[]
    if fitting_radius is not None:
        fittings=[hose_fitting(name+"_FittingA",pts[0],Vector(pts[1])-Vector(pts[0]),fitting_radius,fitting_length,material),
                  hose_fitting(name+"_FittingB",pts[-1],Vector(pts[-1])-Vector(pts[-2]),fitting_radius,fitting_length,material)]
    return Assembly(name,[hose]+fittings,{"hose":hose,"fittings":fittings},{"start":pts[0],"end":pts[-1]},{"editable_curve":not as_mesh})


__all__=["cylinder_barrel","piston_rod","end_caps","clevis_mount","hydraulic_cylinder_between","hose_fitting","hydraulic_hose"]
