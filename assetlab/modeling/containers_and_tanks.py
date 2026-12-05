"""Editable visual crates, cargo containers, tanks, saddles and ports.

These are asset/layout components only. Tanks are not pressure-rated and no
structural, sealing, fluid or transport certification is provided.
"""
from __future__ import annotations
import math
from typing import Iterable,Sequence
import bpy
from mathutils import Matrix,Vector
from references import mesh_creation,primitives,validation
from . import mechanical_components,structural_components
from ._core import Assembly,assign_material,finite_vector,frame_matrix,integer,positive

def crate(name: str, center=(0,0,0),size=(1.2,.8,.7),wall_thickness: float=.035,
          reinforced: bool=True,material=None,reinforcement_material=None)->Assembly:
    """Create six separate closed wall panels around a measurable inner cavity."""
    if len(size)!=3:raise ValueError("size must contain three values")
    w,d,h=(positive(v,f"size[{i}]") for i,v in enumerate(size));t=positive(wall_thickness,"wall_thickness")
    if 2*t>=min(w,d,h):raise ValueError("wall_thickness collapses the interior")
    c=finite_vector(center,"center");specs=[((w,d,t),(0,0,-h/2+t/2)),((w,d,t),(0,0,h/2-t/2)),((t,d,h-2*t),(-w/2+t/2,0,0)),((t,d,h-2*t),(w/2-t/2,0,0)),((w-2*t,t,h-2*t),(0,-d/2+t/2,0)),((w-2*t,t,h-2*t),(0,d/2-t/2,0))]
    panels=[]
    for i,(dims,offset) in enumerate(specs):panels.append(assign_material(primitives.create_box(f"{name}_Panel{i+1}",dims,c+Vector(offset)),material))
    ribs=[]
    if reinforced:
        r=min(t*1.4,min(w,d)*.06)
        for i,(x,y) in enumerate(((-w/2,-d/2),(w/2,-d/2),(w/2,d/2),(-w/2,d/2))):ribs.append(structural_components.rectangular_beam(f"{name}_Corner{i+1}",c+Vector((x,y,-h/2)),c+Vector((x,y,h/2)),r,r,material=reinforcement_material or material))
    return Assembly(name,panels+ribs,{"panels":panels,"reinforcements":ribs},{"center":tuple(c),"interior_center":tuple(c)},{"outer_size_m":(w,d,h),"inner_size_m":(w-2*t,d-2*t,h-2*t),"wall_thickness_m":t,"visual_only":True})

def cargo_container(name: str, center=(0,0,0),size=(3.0,1.5,1.5),wall_thickness: float=.04,
                    rib_count: int=8,door_gap: float=.012,material=None)->Assembly:
    """Create a closed visual cargo container with split end doors and side ribs."""
    if len(size)!=3:raise ValueError("size must contain three values")
    w,d,h=(positive(v,f"size[{i}]") for i,v in enumerate(size));t=positive(wall_thickness,"wall_thickness");count=integer(rib_count,"rib_count",2);gap=positive(door_gap,"door_gap")
    if gap>=d*.2 or 2*t>=min(w,d,h):raise ValueError("wall thickness or door gap is too large")
    c=finite_vector(center,"center");body=crate(name+"_Body",c,(w,d,h),t,False,material);end=body.parts["panels"].pop();body.objects.remove(end);bpy.data.objects.remove(end,do_unlink=True)
    door_width=(w-gap)/2;doors=[]
    for i,sign in enumerate((-1,1)):
        door=primitives.create_box(f"{name}_Door{i+1}",(door_width,t,h-2*t));door.location=c+Vector((sign*(door_width+gap)/2,d/2-t/2,0));assign_material(door,material);doors.append(door)
    ribs=[]
    for i in range(count):
        x=-w/2+w*(i+.5)/count
        for sign in (-1,1):
            rib=primitives.create_box(f"{name}_Rib{i+1}_{'A' if sign<0 else 'B'}",(t*.8,t*.65,h-2*t));rib.location=c+Vector((x,sign*(d/2+t*.3),0));assign_material(rib,material);ribs.append(rib)
    objects=body.objects+doors+ribs
    return Assembly(name,objects,{"body":body,"doors":doors,"ribs":ribs},{"center":tuple(c),"door_center":tuple(c+Vector((0,d/2,0)))},{"outer_size_m":(w,d,h),"wall_thickness_m":t,"door_gap_m":gap,"rib_count":count,"visual_only":True})

def cylindrical_tank(name: str, center=(0,0,0),axis=(1,0,0),radius: float=.6,
                     straight_length: float=2.0,end_geometry: str="ROUNDED",
                     head_depth: float=.25,reinforcement_count: int=3,material=None)->Assembly:
    """Create a capped barrel with flat ends or separate ellipsoidal visual heads."""
    c=finite_vector(center,"center");a=finite_vector(axis,"axis")
    if a.length<=1e-9:raise ValueError("axis must be non-zero")
    a.normalize();radius=positive(radius,"radius");length=positive(straight_length,"straight_length");mode=str(end_geometry).upper();heads=[]
    if mode not in {"FLAT","ROUNDED"}:raise ValueError("end_geometry must be FLAT or ROUNDED")
    depth=positive(head_depth,"head_depth")
    if depth>=radius:raise ValueError("head_depth must be smaller than radius")
    barrel=structural_components.round_beam(name+"_Barrel",c-a*length/2,c+a*length/2,radius,40,material=material);frame=frame_matrix(c,a,(0,0,1))
    if mode=="ROUNDED":
        for i,sign in enumerate((-1,1)):
            head=primitives.create_uv_sphere(f"{name}_Head{i+1}",1,32,16);head.matrix_world=frame@Matrix.Translation((0,0,sign*length/2))@Matrix.Diagonal((radius,radius,depth,1));assign_material(head,material);heads.append(head)
    hoops=[];count=integer(reinforcement_count,"reinforcement_count",0)
    for i in range(count):
        offset=-length/2+length*(i+1)/(count+1);hoops.append(mechanical_components.shaft_collar(f"{name}_Hoop{i+1}",c+a*offset,a,radius*.055+radius,radius*.98,radius*.045,36,material))
    bpy.context.view_layer.update();total=length+(2*depth if mode=="ROUNDED" else 0)
    return Assembly(name,[barrel]+heads+hoops,{"barrel":barrel,"heads":heads,"reinforcements":hoops},{"center":tuple(c),"axis":tuple(a),"end_a":tuple(c-a*total/2),"end_b":tuple(c+a*total/2)},{"radius_m":radius,"straight_length_m":length,"overall_length_m":total,"end_geometry":mode,"reinforcement_count":count,"pressure_rated":False,"visual_only":True})

def mounting_saddles(name: str,tank_center=(0,0,0),tank_axis=(1,0,0),tank_radius: float=.6,
                     offsets=(-.55,.55),saddle_width: float=.16,base_size=(.7,.5,.12),material=None)->Assembly:
    """Create paired-block visual saddles at offsets along a tank axis."""
    c=finite_vector(tank_center,"tank_center");a=finite_vector(tank_axis,"tank_axis")
    if a.length<=1e-9:raise ValueError("tank_axis must be non-zero")
    a.normalize();radius=positive(tank_radius,"tank_radius");width=positive(saddle_width,"saddle_width")
    if len(base_size)!=3:raise ValueError("base_size must contain three values")
    dims=tuple(positive(v,f"base_size[{i}]") for i,v in enumerate(base_size));frame=frame_matrix(c,a,(0,0,1));objects=[];centers=[]
    for i,value in enumerate(offsets):
        offset=float(value)
        if not math.isfinite(offset):raise ValueError("offsets must be finite")
        local=Vector((0,0,offset));center=frame@local;centers.append(tuple(center));base=primitives.create_box(f"{name}_Base{i+1}",(dims[0],dims[1],dims[2]));base.matrix_world=frame@Matrix.Translation((0,-radius-dims[1]/2,offset));assign_material(base,material);objects.append(base)
        for side in (-1,1):
            block=primitives.create_box(f"{name}_Cradle{i+1}_{side}",(width,dims[1]*.55,dims[2]*2.2));block.matrix_world=frame@Matrix.Translation((side*(radius*.48),-radius*.72,offset))@Matrix.Rotation(side*math.radians(28),4,"Z");assign_material(block,material);objects.append(block)
    bpy.context.view_layer.update();return Assembly(name,objects,{"saddles":objects},{**{f"saddle_{i}":p for i,p in enumerate(centers)},"tank_axis":tuple(a)},{"saddle_count":len(centers),"visual_only":True})

def access_port(name: str,point,direction,neck_radius: float=.09,neck_length: float=.12,
                flange_radius: float=.16,flange_thickness: float=.025,bolt_count: int=6,
                material=None)->Assembly:
    """Create an open-bore neck/flange fitting; it does not cut the tank wall."""
    p=finite_vector(point,"point");d=finite_vector(direction,"direction")
    if d.length<=1e-9:raise ValueError("direction must be non-zero")
    d.normalize();neck=positive(neck_radius,"neck_radius");length=positive(neck_length,"neck_length");fr=positive(flange_radius,"flange_radius")
    if fr<=neck*1.3:raise ValueError("flange_radius must exceed neck radius")
    collar=mechanical_components.shaft_collar(name+"_Neck",p+d*length/2,d,neck*1.18,neck,length,28,material)
    flange=mechanical_components.flange(name+"_Flange",p+d*(length+flange_thickness/2),d,fr,neck,flange_thickness,bolt_count,fr*.68,min(neck*.14,fr*.07),36,material)
    mesh_creation.cleanup_mesh(flange,merge_distance=1e-6,recalculate=True,remove_loose=True)
    report=validation.validate_mesh(flange,closed_solid=True)
    if report["status"]!="PASS":raise ValueError(f"generated access flange failed closed-solid validation: {report['checks']}")
    return Assembly(name,[collar,flange],{"neck":collar,"flange":flange},{"wall_point":tuple(p),"port_end":tuple(p+d*(length+flange_thickness)),"direction":tuple(d)},{"tank_wall_cut":False,"pressure_rated":False,"visual_only":True})

__all__=["crate","cargo_container","cylindrical_tank","mounting_saddles","access_port"]
