"""Kinematically posed visual joints, booms, linkages and arm assemblies.

Angles are relative rotations in degrees about an explicit world ``joint_axis``.
Geometry is editable and hierarchy-aware, but no physics, collision, strength or
inverse-kinematics certification is provided. All dimensions are metres.
"""
from __future__ import annotations
import math
from typing import Iterable, Sequence
import bpy
from mathutils import Matrix, Vector
from . import hydraulic_systems, mechanical_components
from ._core import Assembly, assign_material, box_between, finite_vector, integer, positive

def _unit(value,label):
    result=finite_vector(value,label)
    if result.length<=1e-9:raise ValueError(f"{label} must be non-zero")
    return result.normalized()

def _angle(value,label):
    result=float(value)
    if not math.isfinite(result):raise ValueError(f"{label} must be finite")
    return result

def _empty(name,point):
    obj=bpy.data.objects.new(name,None);bpy.context.scene.collection.objects.link(obj);obj.location=point;return obj

def pivot_joint(name: str, center=(0,0,0), axis=(0,1,0), pin_radius: float=.04,
                lug_radius: float=.10, lug_width: float=.045, gap: float=.055,
                limits_degrees=(-90.0,90.0), pose_degrees: float=0.0,
                material=None)->Assembly:
    """Create a double-lug pivot with explicit axis, limits and pose metadata."""
    low,high=(_angle(limits_degrees[0],"limit minimum"),_angle(limits_degrees[1],"limit maximum"))
    pose=_angle(pose_degrees,"pose_degrees")
    if low>=high or not low<=pose<=high:raise ValueError("pose must lie within increasing limits")
    center_v=finite_vector(center,"center");axis_v=_unit(axis,"axis")
    result=mechanical_components.pin_joint(name,center_v,axis_v,pin_radius,lug_radius,lug_width,gap,material)
    result.attachments.update({"pivot":tuple(center_v),"axis":tuple(axis_v)})
    result.metadata.update({"limits_degrees":(low,high),"pose_degrees":pose,"visual_only":True})
    return result

def boom_segment(name: str, start, end, width: float=.18, depth: float=.12,
                 joint_axis=(0,1,0), end_radius: float=.10, pin_radius: float=.035,
                 material=None)->Assembly:
    """Create a box-section visual boom with annular collars at both endpoints."""
    start_v=finite_vector(start,"start");end_v=finite_vector(end,"end")
    direction=end_v-start_v
    if direction.length<=1e-9:raise ValueError("start and end must be distinct")
    axis=_unit(joint_axis,"joint_axis")
    if abs(direction.normalized().dot(axis))>.999:raise ValueError("joint_axis must not parallel the segment")
    width,depth=positive(width,"width"),positive(depth,"depth")
    end_radius,pin_radius=positive(end_radius,"end_radius"),positive(pin_radius,"pin_radius")
    if pin_radius>=end_radius:raise ValueError("pin_radius must be smaller than end_radius")
    body=box_between(name+"_Body",start_v,end_v,width,depth,axis);assign_material(body,material)
    collar_width=min(width,depth)*.42
    collars=[mechanical_components.shaft_collar(f"{name}_{label}Collar",point,axis,end_radius,pin_radius,collar_width,24,material)
             for label,point in (("Start",start_v),("End",end_v))]
    return Assembly(name,[body]+collars,{"body":body,"collars":collars},
                    {"start":tuple(start_v),"end":tuple(end_v),"joint_axis":tuple(axis)},
                    {"length_m":direction.length,"visual_only":True})

def multi_segment_boom(name: str, base, lengths: Sequence[float], angles_degrees: Sequence[float],
                       joint_axis=(0,1,0), initial_direction=(1,0,0),
                       limits_degrees: Sequence[Sequence[float]]|None=None,
                       width: float=.18, depth: float=.12, end_radius: float=.10,
                       pin_radius: float=.035, material=None)->Assembly:
    """Build a posed serial boom and return joints, endpoints and parent hierarchy.

    Angle ``i`` rotates segment ``i`` relative to segment ``i-1``. The first is
    relative to ``initial_direction``. Every joint uses the same world axis.
    """
    base_v=finite_vector(base,"base");axis=_unit(joint_axis,"joint_axis");direction=_unit(initial_direction,"initial_direction")
    direction=direction-axis*direction.dot(axis)
    if direction.length<=1e-9:raise ValueError("initial_direction must not parallel joint_axis")
    direction.normalize();values=[positive(v,f"lengths[{i}]") for i,v in enumerate(lengths)]
    angles=[_angle(v,f"angles_degrees[{i}]") for i,v in enumerate(angles_degrees)]
    if not values or len(values)!=len(angles):raise ValueError("lengths and angles_degrees must be equally non-empty")
    if limits_degrees is None:limits=[(-180.0,180.0)]*len(values)
    else:
        if len(limits_degrees)!=len(values):raise ValueError("limits_degrees must match lengths")
        limits=[]
        for i,pair in enumerate(limits_degrees):
            if len(pair)!=2:raise ValueError("each joint limit must contain two values")
            low,high=_angle(pair[0],f"limit {i} minimum"),_angle(pair[1],f"limit {i} maximum")
            if low>=high:raise ValueError("joint limits must increase")
            limits.append((low,high))
    for i,(pose,(low,high)) in enumerate(zip(angles,limits)):
        if not low<=pose<=high:raise ValueError(f"angle {i} lies outside its joint limits")
    # Compute the entire pose before scene mutation.
    endpoints=[base_v];directions=[];current=direction
    for length,angle in zip(values,angles):
        current=(Matrix.Rotation(math.radians(angle),4,axis)@current).normalized();directions.append(current.copy());endpoints.append(endpoints[-1]+current*length)
    joints=[_empty(f"{name}_Joint{i}",point) for i,point in enumerate(endpoints)]
    # A dependency-graph update is required before reading matrix_world from
    # freshly created empties.  Without it every child joint inherits a stale
    # identity transform and the whole chain collapses onto the root.
    bpy.context.view_layer.update()
    worlds=[joint.matrix_world.copy() for joint in joints]
    for i in range(1,len(joints)):
        joints[i].parent=joints[i-1];joints[i].matrix_world=worlds[i]
    bpy.context.view_layer.update()
    segments=[];objects=[]
    for i in range(len(values)):
        segment=boom_segment(f"{name}_Segment{i+1}",endpoints[i],endpoints[i+1],width,depth,axis,end_radius,pin_radius,material)
        for obj in segment.objects:
            world=obj.matrix_world.copy();obj.parent=joints[i];obj.matrix_world=world
        segments.append(segment);objects.extend(segment.objects)
    bpy.context.view_layer.update()
    attachments={f"joint_{i}":tuple(point) for i,point in enumerate(endpoints)}
    attachments.update({"base":tuple(endpoints[0]),"tool":tuple(endpoints[-1]),"joint_axis":tuple(axis)})
    return Assembly(name,objects,{"segments":segments,"joints":joints},attachments,
                    {"lengths_m":values,"angles_degrees":angles,"limits_degrees":limits,
                     "directions":[tuple(v) for v in directions],"visual_only":True})

def linkage(name: str, points: Iterable[Sequence[float]], joint_axis=(0,1,0),
            bar_width: float=.08, bar_depth: float=.045, closed: bool=False,
            material=None)->Assembly:
    """Create pin-connected bars through ordered world points, optionally closed."""
    values=[finite_vector(point,"linkage point") for point in points]
    if len(values)<3:raise ValueError("points must contain at least three positions")
    axis=_unit(joint_axis,"joint_axis");pairs=list(zip(values,values[1:]))
    if closed:pairs.append((values[-1],values[0]))
    if any((b-a).length<=1e-8 for a,b in pairs):raise ValueError("linkage contains a zero-length bar")
    bars=[box_between(f"{name}_Bar{i+1}",a,b,positive(bar_width,"bar_width"),positive(bar_depth,"bar_depth"),axis) for i,(a,b) in enumerate(pairs)]
    pins=[]
    for i,point in enumerate(values):
        pin=mechanical_components.shaft(f"{name}_Pin{i+1}",point-axis*bar_width*.65,point+axis*bar_width*.65,bar_depth*.42,20,material);pins.append(pin)
    for obj in bars:assign_material(obj,material)
    return Assembly(name,bars+pins,{"bars":bars,"pins":pins},
                    {**{f"joint_{i}":tuple(p) for i,p in enumerate(values)},"joint_axis":tuple(axis)},
                    {"closed":bool(closed),"bar_lengths_m":[(b-a).length for a,b in pairs],"visual_only":True})

def articulated_arm(name: str, base, lengths: Sequence[float], angles_degrees: Sequence[float],
                    joint_axis=(0,1,0), initial_direction=(1,0,0), limits_degrees=None,
                    width: float=.20, depth: float=.13, hydraulic: dict|None=None,
                    material=None, rod_material=None)->Assembly:
    """Create a serial boom with optional verified BAL-005 hydraulic actuator.

    ``hydraulic`` accepts ``base_joint``, ``rod_joint``, ``barrel_length``,
    ``stroke`` and optional cylinder dimensions. Joint references index the
    returned boom endpoints.
    """
    boom=multi_segment_boom(name+"_Boom",base,lengths,angles_degrees,joint_axis,initial_direction,limits_degrees,width,depth,max(width,depth)*.55,min(width,depth)*.22,material)
    objects=list(boom.objects);actuator=None
    if hydraulic is not None:
        config=dict(hydraulic);base_index=integer(config.pop("base_joint",0),"base_joint",0);rod_index=integer(config.pop("rod_joint",len(lengths)),"rod_joint",0)
        if base_index>len(lengths) or rod_index>len(lengths) or base_index==rod_index:raise ValueError("hydraulic joint indices are invalid")
        start=boom.attachments[f"joint_{base_index}"];end=boom.attachments[f"joint_{rod_index}"]
        if "barrel_length" not in config or "stroke" not in config:raise ValueError("hydraulic requires barrel_length and stroke")
        actuator=hydraulic_systems.hydraulic_cylinder_between(name+"_Hydraulic",start,end,material=material,rod_material=rod_material,**config);objects.extend(actuator.objects)
    parts={"boom":boom,"hydraulic":actuator,"joints":boom.parts["joints"]}
    metadata=dict(boom.metadata);metadata["hydraulic_engaged_m"]=None if actuator is None else actuator.metadata["engagement_m"]
    return Assembly(name,objects,parts,dict(boom.attachments),metadata)

__all__=["pivot_joint","boom_segment","multi_segment_boom","linkage","articulated_arm"]
