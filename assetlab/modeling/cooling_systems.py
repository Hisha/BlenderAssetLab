"""Radiators, heat exchangers, fans, ducts and vent assemblies."""
from __future__ import annotations
import math
import bpy
from mathutils import Matrix,Vector
from references import extrusion,primitives
from . import mechanical_components,structural_components,surface_detailing
from ._core import Assembly,assign_material,finite_vector,frame_matrix,integer,positive

def radiator_core(name,size=(1.0,.7,.12),fin_count=18,tube_count=6,frame_width=.035,material=None,fin_material=None)->Assembly:
    """Create an editable framed radiator core with solid fins and tubes."""
    if len(size)!=3:raise ValueError("size must contain width, height and depth")
    w,h,d=[positive(v,f"size[{i}]") for i,v in enumerate(size)];nf=integer(fin_count,"fin_count",2);nt=integer(tube_count,"tube_count",1);fw=positive(frame_width,"frame_width")
    if fw*2>=min(w,h):raise ValueError("frame_width leaves no core opening")
    objects=[];frame=structural_components.rectangular_frame(name+"_Frame",(-w/2,-h/2,0),w,h,fw,d,(1,0,0),(0,1,0),False,material);objects.extend(frame.objects)
    fins=[];fin_thickness=min((w-2*fw)/(nf*4),.006)
    for i in range(nf):
        x=-w/2+fw+(w-2*fw)*(i+.5)/nf;o=primitives.create_box(f"{name}_Fin{i+1}",(fin_thickness,h-2*fw,d*.88),location=(x,0,0));fins.append(assign_material(o,fin_material or material))
    tubes=[];tube_radius=min((h-2*fw)/(nt*5),d*.18)
    for i in range(nt):
        y=-h/2+fw+(h-2*fw)*(i+.5)/nt;o=mechanical_components.shaft(f"{name}_Tube{i+1}",(-w/2+fw,y,0),(w/2-fw,y,0),tube_radius,16,material);tubes.append(o)
    objects.extend(fins+tubes);return Assembly(name,objects,{"frame":frame,"fins":fins,"tubes":tubes},{"inlet":(-w/2, h*.35,0),"outlet":(-w/2,-h*.35,0)},{"fin_count":nf,"tube_count":nt,"size":(w,h,d)})

def fan(name,center=(0,0,0),axis=(0,0,1),radius=.4,blades=7,depth=.08,hub_radius=.1,housing_wall=.035,material=None)->Assembly:
    """Create annular housing, hub and swept solid fan blades."""
    radius=positive(radius,"radius");depth=positive(depth,"depth");hub_radius=positive(hub_radius,"hub_radius");wall=positive(housing_wall,"housing_wall");count=integer(blades,"blades",3)
    if hub_radius>=radius*.65 or wall>=radius-hub_radius:raise ValueError("hub/housing dimensions leave no blade span")
    c=finite_vector(center,"center");a=finite_vector(axis,"axis")
    if a.length<=1e-9:raise ValueError("axis must be non-zero")
    a.normalize();start=c-a*depth/2;end=c+a*depth/2
    housing=structural_components.round_hollow_section(name+"_Housing",start,end,radius,radius-wall,40,material=material)
    hub=mechanical_components.shaft(name+"_Hub",start,end,hub_radius,28,material);frame=frame_matrix(c,a,(0,1,0));blade_objects=[]
    inner=hub_radius*1.05;outer=radius-wall*1.2;chord=(outer-inner)*.34
    profile=[(inner,-chord/2),(outer,-chord*.18),(outer,chord*.18),(inner,chord/2)]
    for i in range(count):
        blade=extrusion.extrude_profile(f"{name}_Blade{i+1}",profile,depth*.55);blade.matrix_world=frame@Matrix.Rotation(math.tau*i/count+.22,4,"Z");blade_objects.append(assign_material(blade,material))
    bpy.context.view_layer.update();return Assembly(name,[housing,hub]+blade_objects,{"housing":housing,"hub":hub,"blades":blade_objects},{"center":tuple(c),"axis":tuple(a)},{"blade_count":count})

def heat_exchanger(name,size=(1.2,.7,.16),rows=2,tubes_per_row=6,fin_count=16,material=None)->Assembly:
    """Create a multi-row tube/fin heat exchanger with end tanks."""
    if len(size)!=3:raise ValueError("size must contain three values")
    w,h,d=[positive(v,f"size[{i}]") for i,v in enumerate(size)];rows=integer(rows,"rows",1);tpr=integer(tubes_per_row,"tubes_per_row",2);fin_count=integer(fin_count,"fin_count",2)
    tank_w=min(w*.1,.1);tanks=[primitives.create_box(name+"_TankL",(tank_w,h,d),(-w/2+tank_w/2,0,0)),primitives.create_box(name+"_TankR",(tank_w,h,d),(w/2-tank_w/2,0,0))]
    tubes=[]
    for row in range(rows):
        z=(-d*.3 if rows>1 else 0)+row*(d*.6/max(1,rows-1))
        for i in range(tpr):
            y=-h*.4+h*.8*(i+.5)/tpr;tubes.append(mechanical_components.shaft(f"{name}_Tube{row+1}_{i+1}",(-w/2+tank_w,y,z),(w/2-tank_w,y,z),min(h/(tpr*8),d/(rows*5)),14,material))
    fins=[]
    for i in range(fin_count):
        x=-w/2+tank_w+(w-2*tank_w)*(i+.5)/fin_count;fins.append(assign_material(primitives.create_box(f"{name}_Fin{i+1}",(min((w-2*tank_w)/(fin_count*5),.005),h*.9,d*.9),(x,0,0)),material))
    for o in tanks:assign_material(o,material)
    return Assembly(name,tanks+tubes+fins,{"tanks":tanks,"tubes":tubes,"fins":fins},{"inlet":(-w/2,0,d*.3),"outlet":(w/2,0,-d*.3)},{"rows":rows,"tubes_per_row":tpr})

def rectangular_duct(name,start,end,size=(.5,.3),wall=.025,material=None):
    """Create a closed rectangular hollow duct between arbitrary endpoints."""
    if len(size)!=2:raise ValueError("size must contain width and height")
    return structural_components.rectangular_hollow_section(name,start,end,positive(size[0],"size[0]"),positive(size[1],"size[1]"),wall,material=material)

def vent_assembly(name,location=(0,0,0),normal=(0,0,1),size=(.8,.5),duct_length=.45,slots=5,material=None)->Assembly:
    """Combine a through-slotted face plate with an aligned hollow duct."""
    n=finite_vector(normal,"normal")
    if n.length<=1e-9:raise ValueError("normal must be non-zero")
    n.normalize();length=positive(duct_length,"duct_length");c=finite_vector(location,"location")
    plate=surface_detailing.slotted_vent(name+"_Face",size,.035,slots,.06,location,normal,material)
    duct=rectangular_duct(name+"_Duct",c-n*.02,c-n*length,(size[0]*.88,size[1]*.82),.025,material)
    return Assembly(name,[plate,duct],{"face":plate,"duct":duct},{"front":tuple(c),"rear":tuple(c-n*length)},{"slots":slots})

__all__=["radiator_core","fan","heat_exchanger","rectangular_duct","vent_assembly"]
