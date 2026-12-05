"""Explicit local frames, patterns and raycast-based surface placement.

Convention: local +Z follows the supplied normal/direction and local +Y is
chosen as close as possible to ``up_hint``. All input points and directions are
world-space unless documented as local pattern offsets.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Optional, Sequence

import bpy
from mathutils import Matrix, Vector

from ._core import finite_vector, frame_matrix, integer, positive, segment


@dataclass(frozen=True)
class SurfaceHit:
    """Typed world-space raycast outcome; miss fields remain ``None``."""

    hit: bool
    point: Optional[tuple] = None
    normal: Optional[tuple] = None
    distance: Optional[float] = None
    face_index: Optional[int] = None
    object: Optional[bpy.types.Object] = None


def local_frame(origin, normal, up_hint=(0,1,0)) -> Matrix:
    """Return a stable right-handed local-to-world matrix (+Z = normal)."""
    return frame_matrix(origin,normal,up_hint)


def place_on_point(obj, point, normal, up_hint=(0,1,0), offset: float = 0.0):
    """Place ``obj`` with local +Z on a world normal and optional normal offset."""
    offset=float(offset)
    if not math.isfinite(offset): raise ValueError("offset must be finite")
    obj.matrix_world=frame_matrix(point,normal,up_hint)@Matrix.Translation((0,0,offset))
    bpy.context.view_layer.update(); return obj


def align_along_segment(obj, start, end, up_hint=(0,0,1), fit_length: bool = False):
    """Align local +Z between endpoints; optionally scale mesh length to fit."""
    first,last,direction,length=segment(start,end)
    matrix=frame_matrix((first+last)/2,direction,up_hint)
    if fit_length:
        local_length=float(obj.dimensions.z)
        if not math.isfinite(local_length) or local_length<=1e-9: raise ValueError("object has no positive local Z length")
        matrix=matrix@Matrix.Diagonal((1,1,length/local_length,1))
    obj.matrix_world=matrix; bpy.context.view_layer.update(); return obj


def duplicate_object(source, name: str, linked_data: bool = False, collection=None):
    """Duplicate an object and link it without relying on selection/context."""
    if not isinstance(source,bpy.types.Object): raise TypeError("source must be a Blender object")
    obj=source.copy()
    if source.data is not None and not linked_data: obj.data=source.data.copy()
    obj.name=name; (collection or bpy.context.scene.collection).objects.link(obj); return obj


def linear_pattern(source, count: int, spacing: float, direction=(1,0,0),
                   origin=None, linked_data: bool = False, name: str | None = None):
    """Create ``count`` duplicates at regular world-space linear positions."""
    count=integer(count,"count",1); spacing=positive(spacing,"spacing"); d=finite_vector(direction,"direction")
    if d.length<=1e-9: raise ValueError("direction must be non-zero")
    d.normalize(); base=finite_vector(origin if origin is not None else source.matrix_world.translation,"origin")
    objects=[]
    for i in range(count):
        obj=duplicate_object(source,f"{name or source.name}_L{i+1}",linked_data)
        matrix=source.matrix_world.copy(); matrix.translation=base+d*(spacing*i); obj.matrix_world=matrix; objects.append(obj)
    bpy.context.view_layer.update(); return objects


def grid_pattern(source, counts=(2,2), spacing=(1.0,1.0), origin=None,
                 x_axis=(1,0,0), y_axis=(0,1,0), linked_data=False, name: str | None=None):
    """Create duplicates on an explicit two-axis world grid."""
    if len(counts)!=2 or len(spacing)!=2: raise ValueError("counts and spacing must contain two values")
    nx,ny=integer(counts[0],"counts[0]",1),integer(counts[1],"counts[1]",1)
    sx,sy=positive(spacing[0],"spacing[0]"),positive(spacing[1],"spacing[1]")
    x=finite_vector(x_axis,"x_axis"); y=finite_vector(y_axis,"y_axis")
    if x.length<=1e-9 or y.length<=1e-9: raise ValueError("grid axes must be non-zero")
    x.normalize(); y=y-x*y.dot(x)
    if y.length<=1e-9: raise ValueError("grid axes must not be parallel")
    y.normalize(); base=finite_vector(origin if origin is not None else source.matrix_world.translation,"origin"); objects=[]
    for row in range(ny):
        for column in range(nx):
            obj=duplicate_object(source,f"{name or source.name}_G{row+1}_{column+1}",linked_data)
            matrix=source.matrix_world.copy();matrix.translation=base+x*(column*sx)+y*(row*sy);obj.matrix_world=matrix;objects.append(obj)
    bpy.context.view_layer.update();return objects


def radial_pattern(source, count: int, radius: float, center=(0,0,0), axis=(0,0,1),
                   start_angle: float=0.0, orientation: str="RADIAL", linked_data=False,
                   name: str | None=None):
    """Create duplicates around an axis; orientation is RADIAL, TANGENT or FIXED."""
    count=integer(count,"count",2);radius=positive(radius,"radius");center_v=finite_vector(center,"center");axis_v=finite_vector(axis,"axis")
    if axis_v.length<=1e-9:raise ValueError("axis must be non-zero")
    axis_v.normalize();mode=str(orientation).upper()
    if mode not in {"RADIAL","TANGENT","FIXED"}:raise ValueError("orientation must be RADIAL, TANGENT or FIXED")
    basis=frame_matrix(center_v,axis_v,(0,1,0));bx=(basis@Vector((1,0,0))-center_v).normalized();by=(basis@Vector((0,1,0))-center_v).normalized();objects=[]
    for i in range(count):
        angle=float(start_angle)+math.tau*i/count;radial=(bx*math.cos(angle)+by*math.sin(angle)).normalized();point=center_v+radial*radius
        obj=duplicate_object(source,f"{name or source.name}_R{i+1}",linked_data)
        if mode=="FIXED":matrix=source.matrix_world.copy();matrix.translation=point
        elif mode=="RADIAL":matrix=frame_matrix(point,radial,axis_v)
        else:matrix=frame_matrix(point,axis_v.cross(radial).normalized(),axis_v)
        obj.matrix_world=matrix;objects.append(obj)
    bpy.context.view_layer.update();return objects


def raycast_surface(origin, direction, max_distance: float=1.0, scene=None, depsgraph=None) -> SurfaceHit:
    """Raycast in world space and return an explicit hit/miss record."""
    origin_v=finite_vector(origin,"origin");direction_v=finite_vector(direction,"direction")
    if direction_v.length<=1e-9:raise ValueError("direction must be non-zero")
    direction_v.normalize();max_distance=positive(max_distance,"max_distance");scene=scene or bpy.context.scene;depsgraph=depsgraph or bpy.context.evaluated_depsgraph_get()
    hit,point,normal,index,obj,_matrix=scene.ray_cast(depsgraph,origin_v,direction_v,distance=max_distance)
    if not hit:return SurfaceHit(False)
    return SurfaceHit(True,tuple(point),tuple(normal),float((point-origin_v).length),int(index),obj)


def place_by_raycast(obj, origin, direction, max_distance: float=1.0, up_hint=(0,1,0),
                     offset: float=0.0, on_miss: str="RETURN_NONE"):
    """Raycast and place; on miss return ``None`` or raise when ``on_miss='RAISE'``."""
    mode=str(on_miss).upper()
    if mode not in {"RETURN_NONE","RAISE"}:raise ValueError("on_miss must be RETURN_NONE or RAISE")
    hit=raycast_surface(origin,direction,max_distance)
    if not hit.hit:
        if mode=="RAISE":raise LookupError("ray did not hit a surface")
        return None
    place_on_point(obj,hit.point,hit.normal,up_hint,offset);return hit


__all__=["SurfaceHit","local_frame","place_on_point","align_along_segment","duplicate_object",
         "linear_pattern","grid_pattern","radial_pattern","raycast_surface","place_by_raycast"]
