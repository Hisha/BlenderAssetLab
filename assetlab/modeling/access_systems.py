"""Hinged doors/hatches, ladders, handrails, walkways and removable panels."""
from __future__ import annotations
import math
import bpy
from mathutils import Matrix,Vector
from . import armor_panels,mechanical_components,structural_components
from ._core import Assembly,finite_vector,frame_matrix,integer,positive,segment

def hinged_door(name,center=(0,0,0),normal=(0,-1,0),up=(0,0,1),size=(.9,1.9),thickness=.04,frame_width=.06,open_angle_degrees=0,material=None)->Assembly:
    """Create a framed door whose panel is rotated about its left hinge line."""
    if len(size)!=2:raise ValueError("size must contain width and height")
    w,h=positive(size[0],"size[0]"),positive(size[1],"size[1]");t=positive(thickness,"thickness");fw=positive(frame_width,"frame_width");angle=math.radians(float(open_angle_degrees))
    if not math.isfinite(angle) or abs(angle)>math.pi:raise ValueError("open_angle_degrees must be between -180 and 180")
    c=finite_vector(center,"center");base=frame_matrix(c,normal,up);x=(base@Vector((1,0,0))-c).normalized();y=(base@Vector((0,1,0))-c).normalized();lower_left=c-x*w/2-y*h/2
    frame=structural_components.rectangular_frame(name+"_Frame",lower_left,w,h,fw,t,x,y,False,material)
    panel=armor_panels.polygonal_panel(name+"_Panel",[(-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2)],t,material=material)
    panel.matrix_world=base@Matrix.Translation((-w/2,0,0))@Matrix.Rotation(angle,4,"Y")@Matrix.Translation((w/2,0,0))
    hinge_start=lower_left;hinge_end=lower_left+y*h;hinge=mechanical_components.hinge(name+"_Hinge",hinge_start,hinge_end,fw*1.25,t*.7,fw*.38,5,max(.002,h*.002),material)
    bpy.context.view_layer.update();objects=frame.objects+[panel]+hinge.objects
    return Assembly(name,objects,{"frame":frame,"panel":panel,"hinge":hinge},{"hinge_bottom":tuple(hinge_start),"hinge_top":tuple(hinge_end),"handle":tuple(panel.matrix_world@Vector((w*.38,0,0)))},{"open_angle_degrees":float(open_angle_degrees)})

def hatch(name,center=(0,0,0),size=(.8,.65),thickness=.035,open_angle_degrees=0,material=None)->Assembly:
    """Create a horizontal upward-opening framed hatch."""
    return hinged_door(name,center,(0,0,1),(0,1,0),size,thickness,min(size)*.075,open_angle_degrees,material)

def ladder(name,bottom,top,width=.45,rungs=8,rail_radius=.025,rung_radius=.018,plane_normal=(0,1,0),material=None)->Assembly:
    """Create a ladder between arbitrary endpoints in an explicit plane."""
    b,t,d,length=segment(bottom,top);width=positive(width,"width");count=integer(rungs,"rungs",2);rr=positive(rail_radius,"rail_radius");rgr=positive(rung_radius,"rung_radius")
    n=finite_vector(plane_normal,"plane_normal");side=n.cross(d)
    if side.length<=1e-9:raise ValueError("plane_normal must not be parallel to ladder")
    side.normalize();rails=[structural_components.round_beam(name+"_RailL",b-side*width/2,t-side*width/2,rr,20,material=material),structural_components.round_beam(name+"_RailR",b+side*width/2,t+side*width/2,rr,20,material=material)]
    rung_objects=[]
    for i in range(count):
        p=b+d*(length*(i+.5)/count);rung_objects.append(structural_components.round_beam(f"{name}_Rung{i+1}",p-side*width/2,p+side*width/2,rgr,16,material=material))
    return Assembly(name,rails+rung_objects,{"rails":rails,"rungs":rung_objects},{"bottom":tuple(b),"top":tuple(t)},{"rungs":count,"width":width})

def handrail(name,path,height=.9,rail_radius=.025,post_radius=.022,post_direction=(0,0,-1),material=None)->Assembly:
    """Create top-rail segments and a post at every path point."""
    points=[finite_vector(p,f"path[{i}]") for i,p in enumerate(path)]
    if len(points)<2:raise ValueError("path needs at least two points")
    height=positive(height,"height");rail_radius=positive(rail_radius,"rail_radius");post_radius=positive(post_radius,"post_radius");down=finite_vector(post_direction,"post_direction")
    if down.length<=1e-9:raise ValueError("post_direction must be non-zero")
    down.normalize();rails=[structural_components.round_beam(f"{name}_Rail{i+1}",points[i],points[i+1],rail_radius,18,material=material) for i in range(len(points)-1)]
    posts=[structural_components.round_beam(f"{name}_Post{i+1}",p,p+down*height,post_radius,16,material=material) for i,p in enumerate(points)]
    return Assembly(name,rails+posts,{"rails":rails,"posts":posts},{"start":tuple(points[0]),"end":tuple(points[-1])},{"height":height})

def walkway(name,origin=(0,0,0),size=(2.4,.8),deck_thickness=.045,frame_depth=.14,rail_height=.9,both_sides=True,material=None)->Assembly:
    """Create a supported walkway with one or two handrail assemblies."""
    if len(size)!=2:raise ValueError("size must contain width and depth")
    o=finite_vector(origin,"origin");w,d=positive(size[0],"size[0]"),positive(size[1],"size[1]");rail_height=positive(rail_height,"rail_height");positive(deck_thickness,"deck_thickness");positive(frame_depth,"frame_depth")
    platform=structural_components.platform(name+"_Platform",origin,(w,d),deck_thickness,frame_depth,material)
    rails=[]
    sides=(-1,1) if both_sides else (1,)
    for sign in sides:
        path=[o+Vector((-w/2,sign*d/2,rail_height)),o+Vector((0,sign*d/2,rail_height)),o+Vector((w/2,sign*d/2,rail_height))]
        rails.append(handrail(f"{name}_Rail{'L' if sign<0 else 'R'}",path,rail_height,material=material))
    objects=platform.objects+[obj for rail in rails for obj in rail.objects]
    return Assembly(name,objects,{"platform":platform,"handrails":rails},{"start":tuple(o+Vector((-w/2,0,0))),"end":tuple(o+Vector((w/2,0,0)))},{"both_sides":bool(both_sides)})

def removable_access_panel(name,outline,thickness,mount_points,location=(0,0,0),normal=(0,0,1),as_holes=False,material=None)->Assembly:
    """Create a removable polygonal panel with mounting bosses or through-holes."""
    panel=armor_panels.polygonal_panel(name+"_Panel",outline,thickness,location,normal,material=material)
    mounts=armor_panels.mounting_points(name+"_Mounts",panel,mount_points,min(thickness*.32,.025),min(thickness*.18,.01),16,as_holes,material)
    return Assembly(name,mounts.objects,{"panel":panel,"mounts":mounts},mounts.attachments,{"removable":True,"as_holes":bool(as_holes)})

__all__=["hinged_door","hatch","ladder","handrail","walkway","removable_access_panel"]
