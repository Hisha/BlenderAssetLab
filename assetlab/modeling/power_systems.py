"""Configurable motor, generator and mounted power-unit assemblies."""
from __future__ import annotations
import bpy
from mathutils import Matrix,Vector
from references import primitives
from . import cooling_systems,mechanical_components,structural_components
from ._core import Assembly,assign_material,finite_vector,frame_matrix,integer,positive

def equipment_mount(name,center=(0,0,0),size=(1.0,.6),height=.12,rail_width=.08,material=None)->Assembly:
    """Create two support rails and four solid equipment pads."""
    if len(size)!=2:raise ValueError("size must contain length and width")
    length,width=positive(size[0],"size[0]"),positive(size[1],"size[1]");height=positive(height,"height");rw=positive(rail_width,"rail_width")
    if rw*2>=width:raise ValueError("rail_width is too large")
    c=finite_vector(center,"center");objects=[];rails=[]
    for sign in (-1,1):
        o=primitives.create_box(f"{name}_Rail{'L' if sign<0 else 'R'}",(length,rw,height),(c.x,c.y+sign*(width/2-rw/2),c.z+height/2));rails.append(assign_material(o,material))
    pads=[]
    for x in (-length*.35,length*.35):
        for y in (-width*.32,width*.32):
            o=primitives.create_box(f"{name}_Pad{len(pads)+1}",(rw*1.6,rw*1.6,height*.35),(c.x+x,c.y+y,c.z+height*1.175));pads.append(assign_material(o,material))
    objects=rails+pads;return Assembly(name,objects,{"rails":rails,"pads":pads},{"center":tuple(c),"top":tuple(c+Vector((0,0,height*1.35)))},{"size":(length,width)})

def motor(name,center=(0,0,0),axis=(1,0,0),body_radius=.28,body_length=.65,shaft_radius=.045,
          shaft_extension=.16,cooling_fins=7,material=None,shaft_material=None)->Assembly:
    """Create a finned motor housing with end bells, shaft and terminal box."""
    r=positive(body_radius,"body_radius");length=positive(body_length,"body_length");sr=positive(shaft_radius,"shaft_radius");ext=positive(shaft_extension,"shaft_extension");count=integer(cooling_fins,"cooling_fins",0)
    if sr>=r*.45:raise ValueError("shaft_radius is too large")
    c=finite_vector(center,"center");a=finite_vector(axis,"axis")
    if a.length<=1e-9:raise ValueError("axis must be non-zero")
    a.normalize();rear=c-a*length/2;front=c+a*length/2
    body=mechanical_components.shaft(name+"_Body",rear,front,r,36,material)
    caps=[mechanical_components.shaft(name+"_RearBell",rear-a*length*.035,rear+a*length*.035,r*1.04,32,material),mechanical_components.shaft(name+"_FrontBell",front-a*length*.035,front+a*length*.035,r*1.04,32,material)]
    shaft=mechanical_components.shaft(name+"_Shaft",front-a*length*.08,front+a*ext,sr,24,shaft_material or material)
    fins=[]
    for i in range(count):
        offset=-length*.38+length*.76*(i+.5)/max(1,count);fins.append(mechanical_components.shaft_collar(f"{name}_Fin{i+1}",c+a*offset,a,r*1.09,r*.995,min(length/(count*4),.012),36,material))
    frame=frame_matrix(c,a,(0,0,1));terminal=primitives.create_box(name+"_Terminal",(r*.65,r*.48,length*.22));terminal.matrix_world=frame@Matrix.Translation((0,r*1.05,0));assign_material(terminal,material);bpy.context.view_layer.update()
    objects=[body]+caps+[shaft]+fins+[terminal]
    return Assembly(name,objects,{"body":body,"end_bells":caps,"shaft":shaft,"fins":fins,"terminal":terminal},{"shaft_end":tuple(front+a*ext),"rear_center":tuple(rear),"electrical":tuple(terminal.matrix_world.translation),"mount_center":tuple(c-Vector((0,0,r)))},{"visual_only":True,"cooling_fins":count})

def generator(name,center=(0,0,0),axis=(1,0,0),body_radius=.34,body_length=.8,
              shaft_radius=.055,shaft_extension=.18,cooling_fins=8,fan_blades=7,material=None)->Assembly:
    """Create a motor-derived generator with rear cooling fan and output box."""
    base=motor(name,center,axis,body_radius,body_length,shaft_radius,shaft_extension,cooling_fins,material)
    c=finite_vector(center,"center");a=finite_vector(axis,"axis");a.normalize();rear=c-a*body_length/2
    fan_center=rear-a*body_radius*.28;fan=cooling_systems.fan(name+"_CoolingFan",fan_center,a,body_radius*.72,fan_blades,body_radius*.18,body_radius*.2,body_radius*.08,material)
    objects=base.objects+fan.objects;return Assembly(name,objects,{"motor_core":base,"fan":fan},dict(base.attachments,air_inlet=tuple(fan_center)),{"visual_only":True,"generator":True})

def power_unit(name,origin=(0,0,0),motor_length=.7,motor_radius=.28,include_generator=False,material=None)->Assembly:
    """Create a mounted motor/generator with coupling and cooling fan."""
    o=finite_vector(origin,"origin");motor_length=positive(motor_length,"motor_length");motor_radius=positive(motor_radius,"motor_radius")
    mount=equipment_mount(name+"_Mount",o,(motor_length*1.7,motor_radius*2.8),motor_radius*.24,motor_radius*.22,material)
    center=o+Vector((0,0,motor_radius*1.3));machine=(generator if include_generator else motor)(name+"_Machine",center,(1,0,0),motor_radius,motor_length,material=material)
    shaft_end=Vector(machine.attachments["shaft_end"]);coupling=mechanical_components.coupling(name+"_Coupling",shaft_end+Vector((.06,0,0)),(1,0,0),motor_radius*.28,motor_radius*.11,.12,.01,material)
    objects=mount.objects+machine.objects+coupling.objects
    return Assembly(name,objects,{"mount":mount,"machine":machine,"coupling":coupling},{"input":tuple(shaft_end+Vector((.12,0,0))),"electrical":machine.attachments["electrical"],"mount_center":tuple(o)},{"machine_type":"generator" if include_generator else "motor"})

__all__=["equipment_mount","motor","generator","power_unit"]
