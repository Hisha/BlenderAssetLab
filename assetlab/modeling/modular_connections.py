"""Explicit attachment frames, deterministic mating and mounting hardware.

Attachment frames use local +Z as the outward mating normal and local +Y as
close as possible to ``up_hint``. Frame matrices map local coordinates to their
declared coordinate space; source sockets supplied to ``mating_transform`` are
object-local and targets are world-space.
"""
from __future__ import annotations
from dataclasses import dataclass
import math
from typing import Sequence
import bpy
from mathutils import Matrix,Vector
from references import mesh_creation,primitives,validation
from . import mechanical_components,surface_detailing
from ._core import Assembly,assign_material,finite_vector,frame_matrix,integer,positive

@dataclass(frozen=True)
class AttachmentFrame:
    """Named right-handed attachment frame with origin, normal and roll hint."""
    name:str
    origin:tuple[float,float,float]
    normal:tuple[float,float,float]
    up_hint:tuple[float,float,float]
    matrix:Matrix

def attachment_frame(name: str, origin=(0,0,0), normal=(0,0,1), up_hint=(0,1,0))->AttachmentFrame:
    """Create a normalized, stable attachment frame without scene mutation."""
    origin_v=finite_vector(origin,"origin");normal_v=finite_vector(normal,"normal");up_v=finite_vector(up_hint,"up_hint")
    matrix=frame_matrix(origin_v,normal_v,up_v);return AttachmentFrame(str(name),tuple(origin_v),tuple(matrix.to_3x3()@Vector((0,0,1))),tuple(matrix.to_3x3()@Vector((0,1,0))),matrix)

def transformed_frame(frame: AttachmentFrame, transform: Matrix, name: str|None=None)->AttachmentFrame:
    """Transform a frame and return its resulting world origin and axes."""
    if not isinstance(frame,AttachmentFrame) or not isinstance(transform,Matrix):raise TypeError("frame and transform have invalid types")
    matrix=transform@frame.matrix;origin=matrix.translation;normal=(matrix.to_3x3()@Vector((0,0,1))).normalized();up=(matrix.to_3x3()@Vector((0,1,0))).normalized()
    return AttachmentFrame(name or frame.name,tuple(origin),tuple(normal),tuple(up),matrix)

def mating_transform(source_local: AttachmentFrame,target_world: AttachmentFrame,
                     offset: float=0.0,twist_degrees: float=0.0)->Matrix:
    """Return the object transform mating a local source to a world target.

    Positive ``offset`` separates along target +Z. ``twist_degrees`` rotates
    about that target normal. Mating normals point in the same declared +Z
    direction; define the source socket normal accordingly when face-to-face
    reversal is desired.
    """
    if not isinstance(source_local,AttachmentFrame) or not isinstance(target_world,AttachmentFrame):raise TypeError("source_local and target_world must be AttachmentFrame")
    offset=float(offset);twist=float(twist_degrees)
    if not math.isfinite(offset) or not math.isfinite(twist):raise ValueError("offset and twist_degrees must be finite")
    adjustment=Matrix.Translation((0,0,offset))@Matrix.Rotation(math.radians(twist),4,"Z")
    return target_world.matrix@adjustment@source_local.matrix.inverted()

def mate_object(obj: bpy.types.Object,source_local: AttachmentFrame,target_world: AttachmentFrame,
                offset: float=0.0,twist_degrees: float=0.0)->AttachmentFrame:
    """Place one object by mating its local source frame to a world target."""
    if not isinstance(obj,bpy.types.Object):raise TypeError("obj must be a Blender object")
    obj.matrix_world=mating_transform(source_local,target_world,offset,twist_degrees);bpy.context.view_layer.update();return transformed_frame(source_local,obj.matrix_world,source_local.name)

def bolt_pattern_points(pattern: str="RECTANGLE",count: int=4,size=(.3,.2),radius: float=.15,
                        phase_degrees: float=0.0)->list[tuple[float,float]]:
    """Return deterministic local XY points for rectangular or circular bolts."""
    mode=str(pattern).upper();count=integer(count,"count",2)
    if mode=="CIRCLE":
        r=positive(radius,"radius");phase=math.radians(float(phase_degrees));return [(r*math.cos(phase+math.tau*i/count),r*math.sin(phase+math.tau*i/count)) for i in range(count)]
    if mode!="RECTANGLE":raise ValueError("pattern must be RECTANGLE or CIRCLE")
    if count!=4:raise ValueError("RECTANGLE pattern currently requires count=4")
    if len(size)!=2:raise ValueError("size must contain two values")
    x,y=positive(size[0],"size[0]")/2,positive(size[1],"size[1]")/2;return [(-x,-y),(x,-y),(x,y),(-x,y)]

def attachment_socket(name: str, origin=(0,0,0), normal=(0,0,1), up_hint=(0,1,0),
                      outer_radius: float=.10,bore_radius: float=.045,depth: float=.06,
                      plate_size=(.28,.22,.025),material=None)->Assembly:
    """Create an annular receiving socket and backing plate with a named frame."""
    frame=attachment_frame(name+"_Mate",origin,normal,up_hint);outer=positive(outer_radius,"outer_radius");bore=positive(bore_radius,"bore_radius");depth=positive(depth,"depth")
    if bore>=outer:raise ValueError("bore_radius must be smaller than outer_radius")
    if len(plate_size)!=3:raise ValueError("plate_size must contain three values")
    dims=tuple(positive(v,f"plate_size[{i}]") for i,v in enumerate(plate_size));axis=Vector(frame.normal);center=Vector(frame.origin)-axis*depth/2
    socket=mechanical_components.shaft_collar(name+"_Socket",center,axis,outer,bore,depth,28,material)
    plate=primitives.create_box(name+"_Plate",dims);plate.matrix_world=frame.matrix@Matrix.Translation((0,0,-depth-dims[2]/2));assign_material(plate,material);bpy.context.view_layer.update()
    return Assembly(name,[socket,plate],{"socket":socket,"plate":plate,"frame":frame},{"mate_origin":frame.origin,"mate_normal":frame.normal},{"frame_convention":"+Z outward"})

def mounting_plate(name: str, origin=(0,0,0),normal=(0,0,1),up_hint=(0,1,0),
                   size=(.5,.35),thickness: float=.025,pattern: str="RECTANGLE",
                   bolt_count: int=4,bolt_span=(.36,.24),bolt_circle_radius: float=.16,
                   bolt_radius: float=.022,material=None,fastener_material=None)->Assembly:
    """Create a solid plate and explicit reusable bolt pattern."""
    if len(size)!=2:raise ValueError("size must contain two values")
    width,height=positive(size[0],"size[0]"),positive(size[1],"size[1]");thickness=positive(thickness,"thickness")
    frame=attachment_frame(name+"_Frame",origin,normal,up_hint);plate=primitives.create_box(name+"_Plate",(width,height,thickness));plate.matrix_world=frame.matrix@Matrix.Translation((0,0,-thickness/2));assign_material(plate,material)
    points=bolt_pattern_points(pattern,bolt_count,bolt_span,bolt_circle_radius)
    bolts=surface_detailing.fastener_pattern(name+"_Fasteners",points,"BOLT",origin,normal,up_hint,head_radius=bolt_radius*2.1,head_height=bolt_radius,shaft_radius=bolt_radius,shaft_length=thickness*1.8,material=fastener_material or material)
    return Assembly(name,[plate]+bolts.objects,{"plate":plate,"bolts":bolts,"frame":frame},{"center":frame.origin,"normal":frame.normal}, {"bolt_count":len(points),"bolt_points_local":points})

def flanged_connection(name: str, frame: AttachmentFrame, outer_radius: float=.20,
                       bore_radius: float=.06,thickness: float=.035,bolt_count: int=6,
                       bolt_circle_radius: float=.14,bolt_radius: float=.014,
                       separation: float=.006,material=None)->Assembly:
    """Create two aligned bolt-hole flanges separated along an attachment normal."""
    if not isinstance(frame,AttachmentFrame):raise TypeError("frame must be AttachmentFrame")
    separation=float(separation)
    if not math.isfinite(separation) or separation<0:raise ValueError("separation must be finite and non-negative")
    origin=Vector(frame.origin);axis=Vector(frame.normal)
    first=mechanical_components.flange(name+"_A",origin-axis*(separation+thickness)/2,axis,outer_radius,bore_radius,thickness,bolt_count,bolt_circle_radius,bolt_radius,40,material)
    second=mechanical_components.flange(name+"_B",origin+axis*(separation+thickness)/2,axis,outer_radius,bore_radius,thickness,bolt_count,bolt_circle_radius,bolt_radius,40,material)
    # Sequential MANIFOLD cuts can retain sub-micron zero-length edges at
    # coincident tessellation points. Dissolve only those degeneracies, then
    # require the actual result to pass the full closed-solid validator.
    for flange in (first,second):
        mesh_creation.cleanup_mesh(flange,merge_distance=1e-6,recalculate=True,remove_loose=True)
        report=validation.validate_mesh(flange,closed_solid=True)
        if report["status"]!="PASS":raise ValueError(f"generated flange failed closed-solid validation: {report['checks']}")
    return Assembly(name,[first,second],{"flange_a":first,"flange_b":second,"frame":frame},{"mate_origin":frame.origin,"normal":frame.normal},{"separation_m":separation,"bolt_count":bolt_count,"visual_only":True})

__all__=["AttachmentFrame","attachment_frame","transformed_frame","mating_transform","mate_object","bolt_pattern_points","attachment_socket","mounting_plate","flanged_connection"]
