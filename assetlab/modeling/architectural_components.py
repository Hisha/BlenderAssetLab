"""Modular visual walls, floors, columns, stairs, platforms and railings.

Dimensions are metres. Components are layout assets and carry no building-code,
load, egress or accessibility certification.
"""
from __future__ import annotations
from typing import Mapping,Sequence
import bpy
from mathutils import Matrix,Vector
from references import primitives
from . import access_systems,structural_components
from ._core import Assembly,assign_material,finite_vector,frame_matrix,integer,positive

def modular_wall(name: str, origin=(0,0,0),size=(3.0,2.4),thickness: float=.15,
                 normal=(0,-1,0),up_hint=(0,0,1),opening: Mapping|None=None,
                 material=None)->Assembly:
    """Create a wall centered at ``origin`` with an optional rectangular opening.

    Opening coordinates ``center`` and ``size`` are in local wall XY, where X
    is width and Y is height. Four non-overlapping solids surround the opening.
    """
    if len(size)!=2:raise ValueError("size must contain width and height")
    width,height=positive(size[0],"width"),positive(size[1],"height");thickness=positive(thickness,"thickness");frame=frame_matrix(origin,normal,up_hint);objects=[]
    specs=[]
    if opening is None:specs=[(0,0,width,height)]
    else:
        center=opening.get("center",(0,0));extent=opening.get("size")
        if len(center)!=2 or extent is None or len(extent)!=2:raise ValueError("opening requires 2D center and size")
        cx,cy=float(center[0]),float(center[1]);ow,oh=positive(extent[0],"opening width"),positive(extent[1],"opening height")
        left,right=cx-ow/2,cx+ow/2;bottom,top=cy-oh/2,cy+oh/2
        if left<=-width/2 or right>=width/2 or bottom<=-height/2 or top>=height/2:raise ValueError("opening must leave material on every wall edge")
        specs=[((-width/2+left)/2,0,left+width/2,height),((right+width/2)/2,0,width/2-right,height),(cx,(-height/2+bottom)/2,ow,bottom+height/2),(cx,(top+height/2)/2,ow,height/2-top)]
    for i,(x,y,w,h) in enumerate(specs):
        obj=primitives.create_box(f"{name}_Panel{i+1}",(w,h,thickness));obj.matrix_world=frame@Matrix.Translation((x,y,0));assign_material(obj,material);objects.append(obj)
    bpy.context.view_layer.update();attachments={"center":tuple(finite_vector(origin)),"normal":tuple((frame.to_3x3()@Vector((0,0,1))).normalized()),"bottom_left":tuple(frame@Vector((-width/2,-height/2,0))),"top_right":tuple(frame@Vector((width/2,height/2,0)))}
    return Assembly(name,objects,{"panels":objects},attachments,{"size_m":(width,height),"thickness_m":thickness,"has_opening":opening is not None,"building_code_certified":False})

def floor_slab(name: str, origin=(0,0,0),size=(3.0,2.0),thickness: float=.12,
               up=(0,0,1),forward=(0,1,0),material=None):
    """Create a closed floor slab whose top-center attachment is ``origin``."""
    if len(size)!=2:raise ValueError("size must contain two values")
    width,depth=positive(size[0],"width"),positive(size[1],"depth");thickness=positive(thickness,"thickness");frame=frame_matrix(origin,up,forward)
    slab=primitives.create_box(name,(width,depth,thickness));slab.matrix_world=frame@Matrix.Translation((0,0,-thickness/2));assign_material(slab,material);slab["bal_top_center"]=tuple(finite_vector(origin));return slab

def column(name: str, base, top,section: str="RECTANGULAR",size=(.25,.25),radius: float=.15,material=None):
    """Create a rectangular or round column between arbitrary endpoints."""
    mode=str(section).upper()
    if mode=="RECTANGULAR":
        if len(size)!=2:raise ValueError("size must contain two values")
        return structural_components.rectangular_beam(name,base,top,positive(size[0],"size[0]"),positive(size[1],"size[1]"),material=material)
    if mode=="ROUND":return structural_components.round_beam(name,base,top,positive(radius,"radius"),32,material=material)
    raise ValueError("section must be RECTANGULAR or ROUND")

def staircase(name: str, origin=(0,0,0),direction=(0,1,0),up=(0,0,1),width: float=1.0,
              total_rise: float=1.8,steps: int=10,run: float=.28,material=None)->Assembly:
    """Create stacked closed step blocks with measured uniform rise and run."""
    origin_v=finite_vector(origin,"origin");forward=finite_vector(direction,"direction");up_v=finite_vector(up,"up")
    if forward.length<=1e-9 or up_v.length<=1e-9:raise ValueError("direction and up must be non-zero")
    up_v.normalize();forward=forward-up_v*forward.dot(up_v)
    if forward.length<=1e-9:raise ValueError("direction must not parallel up")
    forward.normalize();side=forward.cross(up_v).normalized();width=positive(width,"width");rise_total=positive(total_rise,"total_rise");count=integer(steps,"steps",1);run=positive(run,"run");rise=rise_total/count
    frame=Matrix(((side.x,forward.x,up_v.x,origin_v.x),(side.y,forward.y,up_v.y,origin_v.y),(side.z,forward.z,up_v.z,origin_v.z),(0,0,0,1)));objects=[]
    for i in range(count):
        height=rise*(i+1);step=primitives.create_box(f"{name}_Step{i+1}",(width,run,height));step.matrix_world=frame@Matrix.Translation((0,run*(i+.5),height/2));assign_material(step,material);objects.append(step)
    bpy.context.view_layer.update();top=origin_v+forward*(run*count)+up_v*rise_total
    return Assembly(name,objects,{"steps":objects},{"bottom":tuple(origin_v),"top":tuple(top),"direction":tuple(forward),"up":tuple(up_v)},{"step_count":count,"rise_m":rise,"run_m":run,"width_m":width,"building_code_certified":False})

def architectural_platform(name: str, origin=(0,0,0),size=(2.4,1.2),deck_thickness: float=.05,
                           frame_depth: float=.15,rail_height: float|None=.9,both_sides: bool=True,
                           material=None)->Assembly:
    """Reuse the verified structural platform with optional access railings."""
    platform=structural_components.platform(name+"_Structure",origin,size,deck_thickness,frame_depth,material)
    objects=list(platform.objects);rails=[]
    if rail_height is not None:
        rail_height=positive(rail_height,"rail_height");width,depth=positive(size[0],"size[0]"),positive(size[1],"size[1]")
        ys=(-depth/2,depth/2) if both_sides else (depth/2,)
        for i,y in enumerate(ys):rails.append(access_systems.handrail(f"{name}_Rail{i+1}",[(origin[0]-width/2,origin[1]+y,origin[2]+deck_thickness+rail_height),(origin[0]+width/2,origin[1]+y,origin[2]+deck_thickness+rail_height)],rail_height,material=material))
        objects.extend(obj for rail in rails for obj in rail.objects)
    attachments=dict(platform.attachments);attachments["deck_center"]=tuple(finite_vector(origin,"origin")+Vector((0,0,deck_thickness)))
    return Assembly(name,objects,{"platform":platform,"railings":rails},attachments,{"rail_count":len(rails),"building_code_certified":False})

def railing(name: str,path,height: float=.9,rail_radius: float=.025,post_radius: float=.022,
            post_direction=(0,0,-1),material=None)->Assembly:
    """Create a path railing via the verified BAL-005 access component."""
    result=access_systems.handrail(name,path,height,rail_radius,post_radius,post_direction,material);result.metadata["building_code_certified"]=False;return result

__all__=["modular_wall","floor_slab","column","staircase","architectural_platform","railing"]
