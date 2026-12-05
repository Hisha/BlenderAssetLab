"""Geometric fasteners, vents, louvers, grilles, seams, ribs and access details."""

from __future__ import annotations

import math
from typing import Iterable, Sequence

import bpy
from mathutils import Matrix, Vector

from references import extrusion, primitives

from . import armor_panels, mechanical_components
from ._core import (Assembly, assign_material, finite_vector, frame_matrix, integer,
                    manifold_difference, positive)


def _regular(radius, count=6, phase=math.pi/6):
    return [(radius*math.cos(phase+math.tau*i/count), radius*math.sin(phase+math.tau*i/count))
            for i in range(count)]


def bolt(name: str, point=(0,0,0), normal=(0,0,1), head_radius: float = 0.04,
         head_height: float = 0.025, shaft_radius: float = 0.018,
         shaft_length: float = 0.08, material=None) -> Assembly:
    """Create a hex-head visual bolt; ``point`` is the head bearing surface."""
    head_radius, head_height = positive(head_radius,"head_radius"), positive(head_height,"head_height")
    shaft_radius, shaft_length = positive(shaft_radius,"shaft_radius"), positive(shaft_length,"shaft_length")
    if shaft_radius >= head_radius: raise ValueError("shaft_radius must be smaller than head_radius")
    frame=frame_matrix(point,normal,(0,1,0))
    head=extrusion.extrude_profile(name+"_Head",_regular(head_radius),head_height)
    head.matrix_world=frame@Matrix.Translation((0,0,head_height/2))
    shaft=primitives.create_cylinder(name+"_Shaft",shaft_radius,shaft_length,20)
    shaft.matrix_world=frame@Matrix.Translation((0,0,-shaft_length/2))
    assign_material(head,material); assign_material(shaft,material); bpy.context.view_layer.update()
    return Assembly(name,[head,shaft],{"head":head,"shaft":shaft},{"bearing_point":tuple(finite_vector(point))},{"visual_only":True})


def nut(name: str, point=(0,0,0), normal=(0,0,1), outer_radius: float = 0.045,
        hole_radius: float = 0.019, height: float = 0.025, material=None):
    """Create a hex nut with a real circular through-hole (threads omitted)."""
    outer_radius,hole_radius,height=positive(outer_radius,"outer_radius"),positive(hole_radius,"hole_radius"),positive(height,"height")
    if hole_radius>=outer_radius*.72: raise ValueError("hole_radius is too large for nut")
    frame=frame_matrix(point,normal,(0,1,0)); obj=extrusion.extrude_profile(name,_regular(outer_radius),height)
    obj.matrix_world=frame@Matrix.Translation((0,0,height/2))
    cutter=primitives.create_cylinder(name+"_HoleCutter",hole_radius,height*2.5,20)
    cutter.matrix_world=frame@Matrix.Translation((0,0,height/2)); bpy.context.view_layer.update(); manifold_difference(obj,cutter)
    obj["bal_threads_mode"]="omitted"; return assign_material(obj,material)


def washer(name: str, point=(0,0,0), normal=(0,0,1), outer_radius: float = 0.04,
           inner_radius: float = 0.02, thickness: float = 0.004, vertices: int = 24, material=None):
    """Create a closed annular washer."""
    return mechanical_components.shaft_collar(name,point,normal,outer_radius,inner_radius,thickness,vertices,material)


def rivet(name: str, point=(0,0,0), normal=(0,0,1), head_radius: float = 0.025,
          stem_radius: float = 0.012, stem_length: float = 0.035, material=None) -> Assembly:
    """Create a spherical-head visual rivet with a solid stem."""
    head_radius,stem_radius,stem_length=positive(head_radius,"head_radius"),positive(stem_radius,"stem_radius"),positive(stem_length,"stem_length")
    if stem_radius>=head_radius: raise ValueError("stem_radius must be smaller than head_radius")
    frame=frame_matrix(point,normal,(0,1,0))
    head=primitives.create_uv_sphere(name+"_Head",head_radius,20,10); head.scale.z=.55
    bpy.context.view_layer.objects.active=head; bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    head.matrix_world=frame@Matrix.Translation((0,0,head_radius*.35))
    stem=primitives.create_cylinder(name+"_Stem",stem_radius,stem_length,16); stem.matrix_world=frame@Matrix.Translation((0,0,-stem_length/2))
    assign_material(head,material); assign_material(stem,material); bpy.context.view_layer.update()
    return Assembly(name,[head,stem],{"head":head,"stem":stem},{"surface":tuple(finite_vector(point))},{"visual_only":True})


def fastener_pattern(name: str, points: Iterable[Sequence[float]], kind: str = "BOLT",
                     origin=(0,0,0), normal=(0,0,1), up_hint=(0,1,0), **kwargs) -> Assembly:
    """Place bolt, nut, washer or rivet geometry at explicit local XY points."""
    positions=[tuple(p) for p in points]
    if not positions or any(len(p)!=2 for p in positions): raise ValueError("points must contain local XY pairs")
    kind=str(kind).upper(); makers={"BOLT":bolt,"NUT":nut,"WASHER":washer,"RIVET":rivet}
    if kind not in makers: raise ValueError("kind must be BOLT, NUT, WASHER or RIVET")
    frame=frame_matrix(origin,normal,up_hint); objects=[]; items=[]; attachments={}
    for i,p in enumerate(positions):
        world=frame@Vector((float(p[0]),float(p[1]),0)); item=makers[kind](f"{name}_{kind.title()}{i+1}",world,normal,**kwargs)
        parts=item.objects if isinstance(item,Assembly) else [item]; objects.extend(parts); items.append(item); attachments[f"point_{i}"]=tuple(world)
    return Assembly(name,objects,{"items":items},attachments,{"kind":kind,"count":len(items)})


def slotted_vent(name: str, size=(1.0,.6), thickness: float = .04, slots: int = 5,
                 slot_margin: float = .08, location=(0,0,0), normal=(0,0,1), material=None):
    """Create a rectangular solid vent plate with real parallel through-slots."""
    if len(size)!=2: raise ValueError("size must contain width and height")
    width,height=positive(size[0],"size[0]"),positive(size[1],"size[1]"); count=integer(slots,"slots",1)
    margin=positive(slot_margin,"slot_margin"); thickness=positive(thickness,"thickness")
    usable=height-2*margin
    if usable<=0 or margin*2>=width: raise ValueError("slot_margin leaves no vent area")
    slot_height=usable/(count*2-1); slot_width=width-2*margin
    panel=armor_panels.polygonal_panel(name,[(-width/2,-height/2),(width/2,-height/2),(width/2,height/2),(-width/2,height/2)],thickness,location,normal,material=material)
    centers=[-usable/2+slot_height/2+i*slot_height*2 for i in range(count)]
    armor_panels.add_cutouts(panel,[{"shape":"RECTANGLE","center":(0,y),"size":(slot_width,slot_height)} for y in centers])
    panel["bal_slot_count"]=count; return panel


def louvers(name: str, size=(1.0,.6), blades: int = 5, blade_depth: float = .08,
            blade_thickness: float = .008, angle_degrees: float = 35,
            location=(0,0,0), normal=(0,0,1), material=None) -> Assembly:
    """Create angled louver blades in an explicit panel frame."""
    if len(size)!=2: raise ValueError("size must contain width and height")
    width,height=positive(size[0],"size[0]"),positive(size[1],"size[1]"); count=integer(blades,"blades",1)
    blade_depth,blade_thickness=positive(blade_depth,"blade_depth"),positive(blade_thickness,"blade_thickness")
    angle=math.radians(float(angle_degrees))
    if not math.isfinite(angle) or not math.radians(5)<=abs(angle)<=math.radians(80): raise ValueError("angle_degrees magnitude must be 5..80")
    frame=frame_matrix(location,normal,(0,1,0)); spacing=height/(count+1); objects=[]
    for i in range(count):
        blade=primitives.create_box(f"{name}_Blade{i+1}",(width,blade_depth,blade_thickness))
        blade.matrix_world=frame@Matrix.Translation((0,-height/2+spacing*(i+1),0))@Matrix.Rotation(angle,4,"X")
        objects.append(assign_material(blade,material))
    bpy.context.view_layer.update(); return Assembly(name,objects,{"blades":objects},{"center":tuple(finite_vector(location))},{"blade_count":count})


def grille(name: str, size=(1.0,.6), bars=(6,4), bar_width: float = .018,
           bar_depth: float = .02, location=(0,0,0), normal=(0,0,1), material=None) -> Assembly:
    """Create an editable crossed-bar grille with configurable density."""
    if len(size)!=2 or len(bars)!=2: raise ValueError("size and bars must each contain two values")
    width,height=positive(size[0],"size[0]"),positive(size[1],"size[1]")
    nx,ny=integer(bars[0],"bars[0]",1),integer(bars[1],"bars[1]",1); bw=positive(bar_width,"bar_width"); bd=positive(bar_depth,"bar_depth")
    if bw>=min(width,height): raise ValueError("bar_width is too large")
    frame=frame_matrix(location,normal,(0,1,0)); objects=[]
    for i in range(nx):
        x=-width/2+width*(i+.5)/nx; obj=primitives.create_box(f"{name}_V{i+1}",(bw,height,bd)); obj.matrix_world=frame@Matrix.Translation((x,0,0)); objects.append(assign_material(obj,material))
    for i in range(ny):
        y=-height/2+height*(i+.5)/ny; obj=primitives.create_box(f"{name}_H{i+1}",(width,bw,bd)); obj.matrix_world=frame@Matrix.Translation((0,y,bd)); objects.append(assign_material(obj,material))
    bpy.context.view_layer.update(); return Assembly(name,objects,{"vertical":objects[:nx],"horizontal":objects[nx:]},{"center":tuple(finite_vector(location))},{"density":(nx,ny)})


def recessed_seam(panel, start: Sequence[float], end: Sequence[float], width: float = .008, depth: float = .004):
    """Cut a straight local-XY recessed seam into a panel using MANIFOLD."""
    a=Vector(start); b=Vector(end)
    if len(a)!=2 or len(b)!=2 or (b-a).length<=1e-9: raise ValueError("seam endpoints must be distinct XY points")
    width,depth=positive(width,"width"),positive(depth,"depth"); thickness=positive(panel.get("bal_panel_thickness_m",0),"panel thickness")
    if depth>=thickness: raise ValueError("depth must be smaller than panel thickness")
    delta=b-a; center=(a+b)/2; angle=math.atan2(delta.y,delta.x); epsilon=min(.001,depth*.1)
    cutter=primitives.create_box(panel.name+"_SeamCutter",(delta.length,width,depth+epsilon))
    cutter.matrix_world=panel.matrix_world@Matrix.Translation((center.x,center.y,thickness/2-depth/2+epsilon/2))@Matrix.Rotation(angle,4,"Z")
    bpy.context.view_layer.update(); manifold_difference(panel,cutter); panel["bal_recessed_seams"]=int(panel.get("bal_recessed_seams",0))+1; return panel


def ribs(name: str, size=(1.0,.6), count: int = 5, rib_width: float = .025,
         rib_height: float = .018, location=(0,0,0), normal=(0,0,1), material=None) -> Assembly:
    """Create parallel raised reinforcing ribs across a local rectangular area."""
    if len(size)!=2: raise ValueError("size must contain width and height")
    width,height=positive(size[0],"size[0]"),positive(size[1],"size[1]"); count=integer(count,"count",1)
    rib_width,rib_height=positive(rib_width,"rib_width"),positive(rib_height,"rib_height")
    if rib_width*count>=width: raise ValueError("ribs do not fit within width")
    frame=frame_matrix(location,normal,(0,1,0)); objects=[]
    for i in range(count):
        x=-width/2+width*(i+.5)/count; obj=primitives.create_box(f"{name}_Rib{i+1}",(rib_width,height,rib_height))
        obj.matrix_world=frame@Matrix.Translation((x,0,rib_height/2)); objects.append(assign_material(obj,material))
    bpy.context.view_layer.update(); return Assembly(name,objects,{"ribs":objects},{"center":tuple(finite_vector(location))},{"count":count})


def recessed_access_detail(name: str, outline, thickness: float, recess_depth: float,
                           fastener_points=(), location=(0,0,0), normal=(0,0,1), material=None) -> Assembly:
    """Create a recessed access plate plus geometric mounting bosses."""
    recess=armor_panels.recessed_panel(name,outline,thickness,recess_depth,.76,recess_depth*.32,location,normal,base_material=material,insert_material=material)
    points=list(fastener_points); objects=list(recess.objects); fasteners=None
    if points:
        fasteners=armor_panels.mounting_points(name+"_Mounts",recess.parts["insert"],points,
                                               radius=min(thickness*.18,.025),height=min(recess_depth*.12,.008),material=material)
        objects.extend(fasteners.parts["bosses"])
    return Assembly(name,objects,{"recess":recess,"fasteners":fasteners},recess.attachments,{"detail_type":"recessed_access"})


__all__=["bolt","nut","washer","rivet","fastener_pattern","slotted_vent","louvers","grille","recessed_seam","ribs","recessed_access_detail"]
