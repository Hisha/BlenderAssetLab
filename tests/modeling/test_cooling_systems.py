"""Executed in Blender: cooling component geometry tests."""
import json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from assetlab.modeling import cooling_systems as cs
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
 radiator=cs.radiator_core("Radiator",(1.2,.8,.14),14,5,.04);check("radiator_parts",len(radiator.objects)==23,len(radiator.objects),23);check("radiator_fins",len(radiator.parts["fins"])==14);check("radiator_tubes",len(radiator.parts["tubes"])==5);check("radiator_attachments",set(radiator.attachments)=={"inlet","outlet"})
 for i,o in enumerate(radiator.objects):solid(f"radiator_{i}",o)
 fan=cs.fan("Fan",(2,1,.5),(1,1,1),.42,7,.09,.105,.035);check("fan_parts",len(fan.objects)==9,len(fan.objects),9);check("fan_blades",len(fan.parts["blades"])==7);check("fan_metadata",fan.metadata["blade_count"]==7)
 for i,o in enumerate(fan.objects):solid(f"fan_{i}",o)
 exchanger=cs.heat_exchanger("Exchanger",(1.3,.75,.18),3,5,12);check("exchanger_parts",len(exchanger.objects)==29,len(exchanger.objects),29);check("exchanger_tubes",len(exchanger.parts["tubes"])==15);check("exchanger_fins",len(exchanger.parts["fins"])==12);check("exchanger_tanks",len(exchanger.parts["tanks"])==2)
 for i,o in enumerate(exchanger.objects):solid(f"exchanger_{i}",o)
 duct=cs.rectangular_duct("Duct",(-1,-2,.5),(1,1,2),(.5,.32),.028);dr=solid("duct",duct);check("duct_faces",dr["statistics"]["counts"]["faces"]==16,dr["statistics"]["counts"]["faces"],16)
 vent=cs.vent_assembly("VentAssembly",(0,0,2),(1,.5,1),(.9,.55),.5,6);check("vent_parts",len(vent.objects)==2,len(vent.objects),2);check("vent_slots",vent.parts["face"]["bal_slot_count"]==6);solid("vent_face",vent.parts["face"]);solid("vent_duct",vent.parts["duct"])
 count=len(bpy.data.objects)
 raises("reject_radiator_size",ValueError,lambda:cs.radiator_core("Bad",(1,1)))
 raises("reject_radiator_frame",ValueError,lambda:cs.radiator_core("Bad",(.1,.1,.1),frame_width=.06))
 raises("reject_fan_blades",ValueError,lambda:cs.fan("Bad",blades=2))
 raises("reject_fan_hub",ValueError,lambda:cs.fan("Bad",radius=.2,hub_radius=.15))
 raises("reject_exchanger_rows",ValueError,lambda:cs.heat_exchanger("Bad",rows=0))
 raises("reject_duct_wall",ValueError,lambda:cs.rectangular_duct("Bad",(0,0,0),(0,0,1),(.1,.1),.06))
 raises("reject_vent_normal",ValueError,lambda:cs.vent_assembly("Bad",normal=(0,0,0)))
 check("invalid_inputs_no_objects",len(bpy.data.objects)==count,len(bpy.data.objects),count)
 status="PASS"
except Exception as x:
 status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(x),"expected":"none"});raise
finally:
 result={"module":"cooling_systems","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks};out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005";out.mkdir(parents=True,exist_ok=True);(out/"cooling_systems.json").write_text(json.dumps(result,indent=2)+"\n");print("BAL005_RESULT "+json.dumps({k:result[k] for k in ("module","status","assertions","failures","duration_seconds")}))
