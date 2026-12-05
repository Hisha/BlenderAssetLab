"""Editable visual buckets, grippers, claws, augers and tool mounts.

Components are poseable layout geometry without digging/contact simulation,
strength analysis or engineering certification. All dimensions are metres.
"""
from __future__ import annotations
import math
import bpy
from mathutils import Matrix,Vector
from references import extrusion,primitives
from . import mechanical_components,modular_connections
from ._core import Assembly,assign_material,finite_vector,frame_matrix,integer,positive

def _tool_frame(origin,forward,up):
    o=finite_vector(origin,"origin");f=finite_vector(forward,"forward");u=finite_vector(up,"up")
    if f.length<=1e-9 or u.length<=1e-9:raise ValueError("forward and up must be non-zero")
    f.normalize();u=u-f*u.dot(f)
    if u.length<=1e-9:raise ValueError("forward and up must not be parallel")
    u.normalize();side=f.cross(u).normalized();return o,f,u,side,Matrix(((side.x,f.x,u.x,o.x),(side.y,f.y,u.y,o.y),(side.z,f.z,u.z,o.z),(0,0,0,1)))

def mounting_interface(name: str,origin=(0,0,0),normal=(0,-1,0),up=(0,0,1),
                       pin_radius: float=.045,outer_radius: float=.10,width: float=.12,material=None)->Assembly:
    """Create a reusable annular tool attachment socket and backing plate."""
    pin=positive(pin_radius,"pin_radius");outer=positive(outer_radius,"outer_radius")
    if pin>=outer:raise ValueError("pin_radius must be smaller than outer_radius")
    return modular_connections.attachment_socket(name,origin,normal,up,outer,pin,positive(width,"width"),(.32,.24,.035),material)

def excavator_bucket(name: str,origin=(0,0,0),forward=(0,1,0),up=(0,0,1),width: float=1.0,
                     depth: float=.75,height: float=.65,side_thickness: float=.035,
                     tooth_count: int=5,tooth_length: float=.16,material=None,tooth_material=None)->Assembly:
    """Create a tapered open visual bucket with side plates, shell and teeth."""
    o,f,u,side,frame=_tool_frame(origin,forward,up);width,depth,height=positive(width,"width"),positive(depth,"depth"),positive(height,"height");st=positive(side_thickness,"side_thickness");count=integer(tooth_count,"tooth_count",0);tl=positive(tooth_length,"tooth_length")
    if 2*st>=width:raise ValueError("side_thickness collapses bucket width")
    profile=[(-depth*.5,height*.45),(depth*.5,height*.18),(depth*.45,-height*.5),(-depth*.32,-height*.5)]
    sides=[]
    side_matrix=Matrix(((f.x,u.x,side.x,o.x),(f.y,u.y,side.y,o.y),(f.z,u.z,side.z,o.z),(0,0,0,1)))
    for i,sign in enumerate((-1,1)):
        plate=extrusion.extrude_profile(f"{name}_Side{i+1}",profile,st);plate.matrix_world=side_matrix@Matrix.Translation((0,0,sign*(width-st)/2));assign_material(plate,material);sides.append(plate)
    back=primitives.create_box(name+"_Back",(width-2*st,st,height*.82));back.matrix_world=frame@Matrix.Translation((0,-depth*.48,0));assign_material(back,material)
    floor=primitives.create_box(name+"_Floor",(width-2*st,depth*.82,st));floor.matrix_world=frame@Matrix.Translation((0,depth*.05,-height*.48));assign_material(floor,material)
    teeth=[]
    if count:
        tooth_width=min((width-2*st)/count*.62,width*.13)
        for i in range(count):
            x=-width/2+(i+.5)*width/count;tooth=primitives.create_box(f"{name}_Tooth{i+1}",(tooth_width,tl,st*1.8));tooth.matrix_world=frame@Matrix.Translation((x,depth*.5+tl/2,-height*.48));assign_material(tooth,tooth_material or material);teeth.append(tooth)
    mount=mounting_interface(name+"_Mount",o-f*depth*.55+u*height*.24,-f,u,min(st*1.2,.045),max(height*.14,.09),width*.16,material)
    objects=sides+[back,floor]+teeth+mount.objects;bpy.context.view_layer.update()
    return Assembly(name,objects,{"sides":sides,"back":back,"floor":floor,"teeth":teeth,"mount":mount},{"mount":mount.attachments["mate_origin"],"cutting_edge":tuple(o+f*depth*.5-u*height*.48),"forward":tuple(f)},{"tooth_count":count,"width_m":width,"visual_only":True,"engineering_certified":False})

def gripper(name: str,origin=(0,0,0),forward=(0,1,0),up=(0,0,1),jaw_length: float=.55,
            jaw_width: float=.12,jaw_depth: float=.10,jaw_angle_degrees: float=20,
            tooth_count: int=3,material=None)->Assembly:
    """Create a two-jaw visual gripper with symmetric explicit jaw pose."""
    o,f,u,side,frame=_tool_frame(origin,forward,up);length=positive(jaw_length,"jaw_length");width=positive(jaw_width,"jaw_width");depth=positive(jaw_depth,"jaw_depth");angle=float(jaw_angle_degrees)
    if not math.isfinite(angle) or not 0<=angle<=75:raise ValueError("jaw_angle_degrees must be 0..75")
    count=integer(tooth_count,"tooth_count",0);base=primitives.create_box(name+"_Base",(width*4,depth,width*1.5));base.matrix_world=frame;assign_material(base,material);jaws=[];teeth=[];tips=[]
    for index,sign in enumerate((-1,1)):
        pivot=Vector((sign*width*1.55,0,0));rotation=Matrix.Rotation(sign*math.radians(angle),4,"Z");jaw=primitives.create_box(f"{name}_Jaw{index+1}",(width,length,depth));jaw.matrix_world=frame@Matrix.Translation(pivot)@rotation@Matrix.Translation((0,length/2,0));assign_material(jaw,material);jaws.append(jaw);tip=frame@Matrix.Translation(pivot)@rotation@Vector((0,length,0));tips.append(tuple(tip))
        for j in range(count):
            tooth=primitives.create_box(f"{name}_Jaw{index+1}Tooth{j+1}",(width*.7,depth*.7,depth*.65));tooth.matrix_world=frame@Matrix.Translation(pivot)@rotation@Matrix.Translation((0,length*(.72+.2*j/max(count,1)), -depth*.72));assign_material(tooth,material);teeth.append(tooth)
    return Assembly(name,[base]+jaws+teeth,{"base":base,"jaws":jaws,"teeth":teeth},{"pivot":tuple(o),"jaw_tip_a":tips[0],"jaw_tip_b":tips[1],"forward":tuple(f)},{"jaw_angle_degrees":angle,"tooth_count_per_jaw":count,"visual_only":True})

def claw(name: str,center=(0,0,0),axis=(0,0,1),radius: float=.32,length: float=.55,
         claw_count: int=4,angle_degrees: float=28,material=None)->Assembly:
    """Create evenly spaced radial claw fingers around an explicit axis."""
    c=finite_vector(center,"center");a=finite_vector(axis,"axis")
    if a.length<=1e-9:raise ValueError("axis must be non-zero")
    a.normalize();radius=positive(radius,"radius");length=positive(length,"length");count=integer(claw_count,"claw_count",2);angle=float(angle_degrees)
    if not math.isfinite(angle) or not 0<=angle<=75:raise ValueError("angle_degrees must be 0..75")
    frame=frame_matrix(c,a,(0,1,0));hub=mechanical_components.shaft(name+"_Hub",c-a*radius*.22,c+a*radius*.22,radius*.34,28,material);fingers=[];tips=[]
    for i in range(count):
        azimuth=math.tau*i/count;transform=frame@Matrix.Rotation(azimuth,4,"Z")@Matrix.Translation((radius*.62,0,0))@Matrix.Rotation(math.radians(angle),4,"Y");finger=primitives.create_box(f"{name}_Finger{i+1}",(radius*.18,radius*.14,length));finger.matrix_world=transform@Matrix.Translation((0,0,length/2));assign_material(finger,material);fingers.append(finger);tips.append(tuple(transform@Vector((0,0,length))))
    return Assembly(name,[hub]+fingers,{"hub":hub,"fingers":fingers},{"center":tuple(c),"axis":tuple(a),**{f"tip_{i}":p for i,p in enumerate(tips)}},{"claw_count":count,"angle_degrees":angle,"visual_only":True})

def auger(name: str,start,end,shaft_radius: float=.05,flight_radius: float=.22,pitch: float=.18,
          turns: float=4.0,segments_per_turn: int=12,material=None)->Assembly:
    """Create a visual auger with solid shaft, segmented helical flights and tip."""
    first,last=finite_vector(start,"start"),finite_vector(end,"end");axis=last-first;length=axis.length
    if length<=1e-9:raise ValueError("start and end must be distinct")
    axis.normalize();shaft=positive(shaft_radius,"shaft_radius");flight=positive(flight_radius,"flight_radius");pitch=positive(pitch,"pitch");turns=float(turns);segments=integer(segments_per_turn,"segments_per_turn",6)
    if not math.isfinite(turns) or turns<=0 or flight<=shaft*1.4:raise ValueError("turns and flight radius are invalid")
    if turns*pitch>length*1.05:raise ValueError("turns * pitch exceeds auger length")
    frame=frame_matrix(first,axis,(0,0,1));shaft_obj=mechanical_components.shaft(name+"_Shaft",first,last,shaft,24,material);flights=[];count=max(1,int(round(turns*segments)))
    for i in range(count):
        t=(i+.5)/count;angle=math.tau*turns*t;z=min(length,t*turns*pitch);blade=primitives.create_box(f"{name}_Flight{i+1}",((flight-shaft),flight*.22,pitch/segments*.72));blade.matrix_world=frame@Matrix.Translation(((shaft+flight)/2,0,z))@Matrix.Rotation(angle,4,"Z");assign_material(blade,material);flights.append(blade)
    tip=primitives.create_cone(name+"_Tip",flight*.32,0,flight*.65,24);tip.matrix_world=frame@Matrix.Translation((0,0,length+flight*.325));assign_material(tip,material);bpy.context.view_layer.update()
    return Assembly(name,[shaft_obj]+flights+[tip],{"shaft":shaft_obj,"flights":flights,"tip":tip},{"start":tuple(first),"end":tuple(last),"axis":tuple(axis)},{"turns":turns,"pitch_m":pitch,"flight_segment_count":count,"visual_only":True})

__all__=["mounting_interface","excavator_bucket","gripper","claw","auger"]
