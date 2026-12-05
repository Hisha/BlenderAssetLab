"""Validated equal-topology section lofts and visual hull shells.

Sections may vary in size, position and orientation, but every section must use
the same vertex count and simple polygon topology. Arbitrary topology changes
between sections are intentionally unsupported. All dimensions are metres.
"""
from __future__ import annotations
import math
from typing import Iterable, Mapping, Sequence
import bpy
from mathutils import Vector
from references import extrusion, mesh_creation
from ._core import assign_material, finite_vector, frame_matrix, integer, positive

def _segments_intersect(a,b,c,d,eps=1e-10):
    def orient(p,q,r):return (q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0])
    o1,o2,o3,o4=orient(a,b,c),orient(a,b,d),orient(c,d,a),orient(c,d,b)
    return ((o1>eps and o2<-eps) or (o1<-eps and o2>eps)) and ((o3>eps and o4<-eps) or (o3<-eps and o4>eps))

def validate_section(profile: Iterable[Sequence[float]])->list[tuple[float,float]]:
    """Return a CCW finite simple 2D profile, rejecting self intersections."""
    points=extrusion.validate_profile(list(profile),ensure_ccw=True);count=len(points)
    for i in range(count):
        a,b=points[i],points[(i+1)%count]
        for j in range(i+1,count):
            if j in {i,(i+1)%count} or (j+1)%count in {i,(i+1)%count}:continue
            if _segments_intersect(a,b,points[j],points[(j+1)%count]):raise ValueError("profile self-intersects")
    return points

def cross_section(shape: str="RECTANGLE", size=(1.0,.6), vertices: int=16,
                  corner_radius: float=0.0)->list[tuple[float,float]]:
    """Create a CCW rectangle, ellipse or rounded-rectangle section profile."""
    if len(size)!=2:raise ValueError("size must contain width and height")
    width,height=positive(size[0],"width"),positive(size[1],"height");mode=str(shape).upper()
    if mode=="RECTANGLE":return [(-width/2,-height/2),(width/2,-height/2),(width/2,height/2),(-width/2,height/2)]
    if mode=="ELLIPSE":
        count=integer(vertices,"vertices",8);return [(width*.5*math.cos(math.tau*i/count),height*.5*math.sin(math.tau*i/count)) for i in range(count)]
    if mode!="ROUNDED_RECTANGLE":raise ValueError("shape must be RECTANGLE, ELLIPSE or ROUNDED_RECTANGLE")
    radius=positive(corner_radius,"corner_radius")
    if radius>=min(width,height)/2:raise ValueError("corner_radius must be smaller than half the short side")
    count=integer(vertices,"vertices",8)
    if count%4:raise ValueError("rounded rectangle vertices must be divisible by four")
    per=count//4;points=[]
    for cx,cy,start in ((width/2-radius,height/2-radius,0),(-width/2+radius,height/2-radius,math.pi/2),(-width/2+radius,-height/2+radius,math.pi),(width/2-radius,-height/2+radius,3*math.pi/2)):
        for i in range(per):
            angle=start+math.pi/2*i/per;points.append((cx+radius*math.cos(angle),cy+radius*math.sin(angle)))
    return validate_section(points)

def _sections(sections):
    values=[];expected=None
    for index,section in enumerate(sections):
        if not isinstance(section,Mapping):raise TypeError("sections must contain mappings")
        profile=validate_section(section.get("profile",[]));center=finite_vector(section.get("center"),f"sections[{index}].center")
        normal=finite_vector(section.get("normal"),f"sections[{index}].normal");up=finite_vector(section.get("up_hint",(0,1,0)),f"sections[{index}].up_hint")
        if normal.length<=1e-9 or up.length<=1e-9:raise ValueError("section normal and up_hint must be non-zero")
        if expected is None:expected=len(profile)
        elif len(profile)!=expected:raise ValueError("all sections must have equal vertex counts")
        frame=frame_matrix(center,normal,up);ring=[tuple(frame@Vector((x,y,0))) for x,y in profile]
        values.append({"profile":profile,"center":center,"normal":normal.normalized(),"ring":ring,"frame":frame})
    if len(values)<2:raise ValueError("sections must contain at least two entries")
    for first,last in zip(values,values[1:]):
        if (last["center"]-first["center"]).length<=1e-8:raise ValueError("adjacent section centers must be distinct")
    return values

def section_loft(name: str, sections, cap_ends: bool=True, material=None):
    """Loft equal-topology oriented sections into a closed solid or open surface."""
    values=_sections(list(sections));rings=[value["ring"] for value in values]
    obj=extrusion.loft_cross_sections(name,rings,cap_ends,cap_ends);assign_material(obj,material)
    obj["bal_closed_solid"]=bool(cap_ends);obj["bal_section_count"]=len(values);obj["bal_section_vertices"]=len(rings[0]);obj["bal_topology_limit"]="equal vertex count only"
    return obj

def tapered_body(name: str, start, end, start_size=(1.0,.7), end_size=(.55,.4),
                 shape: str="RECTANGLE", vertices: int=16, up_hint=(0,1,0),material=None):
    """Create a capped two-section tapered body between arbitrary endpoints."""
    start_v,end_v=finite_vector(start,"start"),finite_vector(end,"end");axis=end_v-start_v
    if axis.length<=1e-9:raise ValueError("start and end must be distinct")
    a=cross_section(shape,start_size,vertices,min(start_size)*.12 if str(shape).upper()=="ROUNDED_RECTANGLE" else 0)
    b=cross_section(shape,end_size,vertices,min(end_size)*.12 if str(shape).upper()=="ROUNDED_RECTANGLE" else 0)
    return section_loft(name,[{"profile":a,"center":start_v,"normal":axis,"up_hint":up_hint},{"profile":b,"center":end_v,"normal":axis,"up_hint":up_hint}],True,material)

def curved_body(name: str, centers: Iterable[Sequence[float]], sizes,
                shape: str="ELLIPSE", vertices: int=16, up_hint=(0,0,1),
                cap_ends: bool=True, material=None):
    """Loft sections along a polyline using centered-difference tangents."""
    points=[finite_vector(p,"center") for p in centers];dims=list(sizes)
    if len(points)<2 or len(dims)!=len(points):raise ValueError("centers and sizes must have equal length >= 2")
    if any((b-a).length<=1e-8 for a,b in zip(points,points[1:])):raise ValueError("centers must be consecutively distinct")
    sections=[]
    for i,point in enumerate(points):
        tangent=(points[1]-points[0]) if i==0 else (points[-1]-points[-2]) if i==len(points)-1 else (points[i+1]-points[i-1])
        profile=cross_section(shape,dims[i],vertices,min(dims[i])*.12 if str(shape).upper()=="ROUNDED_RECTANGLE" else 0)
        sections.append({"profile":profile,"center":point,"normal":tangent,"up_hint":up_hint})
    return section_loft(name,sections,cap_ends,material)

def shell_loft(name: str, sections, wall_thickness: float, material=None):
    """Create a closed loft wall using radial vertex inset at every section.

    Thickness is exact along each profile's centroid-to-vertex ray, not a
    manufacturing-normal offset. End rims close the wall while leaving the
    interior cavity open at both ends.
    """
    thickness=positive(wall_thickness,"wall_thickness");values=_sections(list(sections));count=len(values[0]["profile"])
    outer=[];inner=[]
    for value in values:
        profile=value["profile"];cx=sum(p[0] for p in profile)/count;cy=sum(p[1] for p in profile)/count;inner_profile=[]
        for x,y in profile:
            radial=Vector((x-cx,y-cy));length=radial.length
            if length<=thickness*1.05:raise ValueError("wall_thickness collapses a section")
            q=Vector((x,y))-radial.normalized()*thickness;inner_profile.append(tuple(q))
        inner_profile=validate_section(inner_profile)
        frame=value["frame"];outer.append(value["ring"]);inner.append([tuple(frame@Vector((x,y,0))) for x,y in inner_profile])
    rings=len(outer);vertices=[p for ring in outer for p in ring]+[p for ring in inner for p in ring];faces=[];inner_base=rings*count
    for r in range(rings-1):
        for i in range(count):
            j=(i+1)%count;a=r*count+i;b=r*count+j;c=(r+1)*count+j;d=(r+1)*count+i;faces.append((a,b,c,d))
            ia=inner_base+r*count+i;ib=inner_base+r*count+j;ic=inner_base+(r+1)*count+j;id_=inner_base+(r+1)*count+i;faces.append((ib,ia,id_,ic))
    for r in (0,rings-1):
        for i in range(count):
            j=(i+1)%count;o=r*count+i;on=r*count+j;inn=inner_base+r*count+i;innn=inner_base+r*count+j
            faces.append((o,inn,innn,on) if r==0 else (o,on,innn,inn))
    obj=mesh_creation.mesh_from_pydata(name,vertices,faces=faces,recalc=True);assign_material(obj,material)
    obj["bal_closed_solid"]=True;obj["bal_wall_thickness_m"]=thickness;obj["bal_thickness_convention"]="radial vertex inset";obj["bal_section_count"]=rings
    return obj

__all__=["validate_section","cross_section","section_loft","tapered_body","curved_body","shell_loft"]
