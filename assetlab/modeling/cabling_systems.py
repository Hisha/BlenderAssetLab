"""Validated routed cables, conduits, bundles, clamps and connectors.

Routes are world-space polylines. Bend-radius validation checks that adjacent
straight segments provide the tangent length needed by a circular fillet; the
curve itself remains an editable visual interpolation, not a fabrication model.
"""
from __future__ import annotations
import math
from typing import Iterable,Sequence
import bpy
from mathutils import Matrix,Vector
from references import curves,primitives
from . import mechanical_components
from ._core import Assembly,assign_material,box_between,finite_vector,frame_matrix,integer,positive

def validate_route(points: Iterable[Sequence[float]], minimum_bend_radius: float=0.0)->dict:
    """Validate a route and return lengths, turns and supported bend radii."""
    pts=[finite_vector(point,f"points[{i}]") for i,point in enumerate(points)]
    if len(pts)<2:raise ValueError("route requires at least two points")
    segments=[b-a for a,b in zip(pts,pts[1:])]
    if any(v.length<=1e-8 for v in segments):raise ValueError("consecutive route points must be distinct")
    radius=float(minimum_bend_radius)
    if not math.isfinite(radius) or radius<0:raise ValueError("minimum_bend_radius must be finite and non-negative")
    bends=[]
    for i in range(1,len(pts)-1):
        incoming=segments[i-1].normalized();outgoing=segments[i].normalized();dot=max(-1,min(1,incoming.dot(outgoing)));turn=math.acos(dot)
        if turn>=math.pi-1e-6:raise ValueError("route contains a reversing cusp")
        tangent_factor=math.tan(turn/2);supported=math.inf if tangent_factor<=1e-9 else min(segments[i-1].length,segments[i].length)/tangent_factor
        if radius>supported+1e-9:raise ValueError(f"bend {i} cannot support minimum_bend_radius")
        bends.append({"point_index":i,"turn_degrees":math.degrees(turn),"supported_radius_m":supported})
    return {"points":[tuple(p) for p in pts],"segment_lengths_m":[v.length for v in segments],"path_length_m":sum(v.length for v in segments),"minimum_bend_radius_m":radius,"bends":bends}

def endpoint_connector(name: str, point, direction, cable_radius: float=.012,
                       body_radius: float=.028, length: float=.065,
                       material=None)->Assembly:
    """Create a stepped solid endpoint connector aligned to a route tangent."""
    p=finite_vector(point,"point");d=finite_vector(direction,"direction")
    if d.length<=1e-9:raise ValueError("direction must be non-zero")
    d.normalize();cr=positive(cable_radius,"cable_radius");br=positive(body_radius,"body_radius");length=positive(length,"length")
    if br<=cr:raise ValueError("body_radius must exceed cable_radius")
    body=mechanical_components.shaft(name+"_Body",p-d*length*.5,p+d*length*.5,br,20,material)
    strain=mechanical_components.shaft(name+"_StrainRelief",p-d*length*.72,p-d*length*.45,cr*1.35,16,material)
    return Assembly(name,[body,strain],{"body":body,"strain_relief":strain},{"endpoint":tuple(p),"direction":tuple(d)},{"visual_only":True})

def routed_cable(name: str, points, radius: float=.012, minimum_bend_radius: float=.05,
                 resolution: int=2, as_mesh: bool=True, connectors: bool=True,
                 material=None, connector_material=None)->Assembly:
    """Create an editable curve or watertight mesh cable with optional fittings."""
    report=validate_route(points,minimum_bend_radius);radius=positive(radius,"radius");res=integer(resolution,"resolution",1)
    if minimum_bend_radius and minimum_bend_radius<radius*2:raise ValueError("minimum_bend_radius must be at least twice cable radius")
    cable=curves.create_cable(name+"_Cable",report["points"],radius=radius,resolution=res);assign_material(cable,material)
    if as_mesh:cable=curves.curve_to_mesh(cable)
    fittings=[]
    if connectors:
        pts=[Vector(p) for p in report["points"]];fittings=[endpoint_connector(name+"_Start",pts[0],pts[1]-pts[0],radius,radius*2.2,radius*5,connector_material or material),endpoint_connector(name+"_End",pts[-1],pts[-1]-pts[-2],radius,radius*2.2,radius*5,connector_material or material)]
    objects=[cable]+[obj for fitting in fittings for obj in fitting.objects]
    return Assembly(name,objects,{"cable":cable,"connectors":fittings},{"start":report["points"][0],"end":report["points"][-1]},dict(report,editable_curve=not as_mesh))

def conduit(name: str, points, outer_radius: float=.035, wall_thickness: float=.006,
            minimum_bend_radius: float=.15, resolution: int=2, material=None)->Assembly:
    """Create a visual routed conduit as a solid cable plus endpoint collars.

    The centerline and outside envelope are modeled; ``wall_thickness`` is
    recorded layout intent rather than a hollow swept wall.
    """
    outer=positive(outer_radius,"outer_radius");wall=positive(wall_thickness,"wall_thickness")
    if wall>=outer:raise ValueError("wall_thickness must be smaller than outer_radius")
    result=routed_cable(name,points,outer,minimum_bend_radius,resolution,True,False,material)
    pts=[Vector(p) for p in result.metadata["points"]];collars=[]
    for i,(p,d) in enumerate(((pts[0],pts[1]-pts[0]),(pts[-1],pts[-1]-pts[-2]))):
        collars.append(mechanical_components.shaft_collar(f"{name}_Collar{i+1}",p,d,outer*1.35,outer*.82,outer*1.2,24,material))
    result.objects.extend(collars);result.parts["collars"]=collars;result.metadata.update({"wall_thickness_m":wall,"hollow_sweep_modeled":False,"visual_only":True});return result

def cable_bundle(name: str, points, cable_count: int=4, cable_radius: float=.01,
                 spacing: float=.028, minimum_bend_radius: float=.06,
                 bundle_up=(0,0,1), as_mesh: bool=True, material=None)->Assembly:
    """Create parallel offset cable routes with deterministic endpoint spacing."""
    report=validate_route(points,minimum_bend_radius);count=integer(cable_count,"cable_count",2);spacing=positive(spacing,"spacing");radius=positive(cable_radius,"cable_radius")
    if spacing<radius*2:raise ValueError("spacing must be at least one cable diameter")
    pts=[Vector(p) for p in report["points"]];tangent=(pts[1]-pts[0]).normalized();up=finite_vector(bundle_up,"bundle_up");lateral=up-tangent*up.dot(tangent)
    if lateral.length<=1e-8:raise ValueError("bundle_up must not parallel the initial route")
    lateral.normalize();cables=[]
    for i in range(count):
        offset=lateral*((i-(count-1)/2)*spacing);route=[tuple(p+offset) for p in pts]
        cables.append(routed_cable(f"{name}_{i+1}",route,radius,minimum_bend_radius,2,as_mesh,False,material))
    objects=[obj for cable in cables for obj in cable.objects]
    return Assembly(name,objects,{"cables":cables},{"start_center":tuple(pts[0]),"end_center":tuple(pts[-1]),"lateral":tuple(lateral)},{"cable_count":count,"spacing_m":spacing,"minimum_bend_radius_m":minimum_bend_radius})

def cable_clamp(name: str, point, tangent, cable_radius: float=.012,
                band_width: float=.018, base_size=(.08,.045,.012),material=None)->Assembly:
    """Create an annular clamp band and solid mounting foot at a route point."""
    p=finite_vector(point,"point");d=finite_vector(tangent,"tangent")
    if d.length<=1e-9:raise ValueError("tangent must be non-zero")
    d.normalize();radius=positive(cable_radius,"cable_radius");band=positive(band_width,"band_width")
    if len(base_size)!=3:raise ValueError("base_size must contain three values")
    dims=tuple(positive(v,f"base_size[{i}]") for i,v in enumerate(base_size))
    ring=mechanical_components.shaft_collar(name+"_Band",p,d,radius+band*.55,radius,band,24,material)
    frame=frame_matrix(p,d,(0,0,1));base=primitives.create_box(name+"_Base",dims);base.matrix_world=frame@Matrix.Translation((0,-radius-dims[1]/2,0));assign_material(base,material);bpy.context.view_layer.update()
    return Assembly(name,[ring,base],{"band":ring,"base":base},{"center":tuple(p),"tangent":tuple(d)},{"cable_radius_m":radius})

__all__=["validate_route","endpoint_connector","routed_cable","conduit","cable_bundle","cable_clamp"]
