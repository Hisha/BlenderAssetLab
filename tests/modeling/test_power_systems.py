"""Executed in Blender: power assembly geometry and attachment tests."""
import json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from assetlab.modeling import power_systems as ps
from references import validation
started=time.perf_counter();checks=[]
def check(n,c,m=None,e=True):
 o=bool(c);checks.append({"name":n,"status":"PASS" if o else "FAIL","measured":m,"expected":e})
 if not o:raise AssertionError(f"{n}: {m!r} != {e!r}")
def raises(n,t,f):
 try:f()
 except t as x:checks.append({"name":n,"status":"PASS","measured":type(x).__name__,"expected":t.__name__});return
 raise AssertionError(f"{n}: expected {t.__name__}")
def solid(n,o):
 r=validation.validate_mesh(o,closed_solid=True);check(n+"_solid",r["status"]=="PASS",r["status"],"PASS");check(n+"_volume",r["statistics"]["volume"]["world_signed_volume"]>0);return r
try:
 bpy.ops.wm.read_factory_settings(use_empty=True)
 mount=ps.equipment_mount("Mount",(1,2,.5),(1.2,.7),.14,.09);check("mount_parts",len(mount.objects)==6,len(mount.objects),6);check("mount_pads",len(mount.parts["pads"])==4);check("mount_rails",len(mount.parts["rails"])==2)
 for i,o in enumerate(mount.objects):solid(f"mount_{i}",o)
 motor=ps.motor("Motor",(0,0,1),(1,1,.3),.3,.72,.05,.17,7);check("motor_parts",len(motor.objects)==12,len(motor.objects),12);check("motor_fins",len(motor.parts["fins"])==7);check("motor_attachments",set(motor.attachments)=={"shaft_end","rear_center","electrical","mount_center"});check("motor_visual",motor.metadata["visual_only"] is True)
 for i,o in enumerate(motor.objects):solid(f"motor_{i}",o)
 generator=ps.generator("Generator",(-2,1,1),(0,1,1),.36,.82,.055,.19,6,5);check("generator_parts",len(generator.objects)==18,len(generator.objects),18);check("generator_fan_blades",len(generator.parts["fan"].parts["blades"])==5);check("generator_flag",generator.metadata["generator"] is True);check("generator_air_inlet","air_inlet" in generator.attachments)
 for i,o in enumerate(generator.objects):solid(f"generator_{i}",o)
 unit=ps.power_unit("PowerUnit",(0,-2,0),.68,.27,False);check("unit_parts",len(unit.objects)==21,len(unit.objects),21);check("unit_type",unit.metadata["machine_type"]=="motor");check("unit_components",set(unit.parts)=={"mount","machine","coupling"});check("unit_attachments",set(unit.attachments)=={"input","electrical","mount_center"})
 for i,o in enumerate(unit.objects):solid(f"unit_{i}",o)
 gen_unit=ps.power_unit("GeneratorUnit",(3,-2,0),.7,.28,True);check("gen_unit_type",gen_unit.metadata["machine_type"]=="generator");check("gen_unit_more_parts",len(gen_unit.objects)>len(unit.objects),len(gen_unit.objects),"> motor unit")
 for i,o in enumerate(gen_unit.objects):solid(f"gen_unit_{i}",o)
 count=len(bpy.data.objects)
 raises("reject_mount_size",ValueError,lambda:ps.equipment_mount("Bad",size=(1,)))
 raises("reject_mount_rail",ValueError,lambda:ps.equipment_mount("Bad",size=(1,.1),rail_width=.06))
 raises("reject_motor_axis",ValueError,lambda:ps.motor("Bad",axis=(0,0,0)))
 raises("reject_motor_shaft",ValueError,lambda:ps.motor("Bad",body_radius=.1,shaft_radius=.05))
 raises("reject_motor_fins",ValueError,lambda:ps.motor("Bad",cooling_fins=-1))
 raises("reject_unit_length",ValueError,lambda:ps.power_unit("Bad",motor_length=0))
 check("invalid_inputs_no_objects",len(bpy.data.objects)==count,len(bpy.data.objects),count)
 status="PASS"
except Exception as x:
 status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(x),"expected":"none"});raise
finally:
 result={"module":"power_systems","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks};out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005";out.mkdir(parents=True,exist_ok=True);(out/"power_systems.json").write_text(json.dumps(result,indent=2)+"\n");print("BAL005_RESULT "+json.dumps({k:result[k] for k in ("module","status","assertions","failures","duration_seconds")}))
