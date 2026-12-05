"""Executed in Blender: real geometric surface-detail tests."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from assetlab.modeling import armor_panels,surface_detailing as sd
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
 r=validation.validate_mesh(o,closed_solid=True);check(n+"_solid",r["status"]=="PASS",r["status"],"PASS");v=r["statistics"]["volume"]["world_signed_volume"];check(n+"_volume",v>0,v,"> 0");return r
try:
 bpy.ops.wm.read_factory_settings(use_empty=True)
 bolt=sd.bolt("Bolt",(1,2,3),(1,1,1),.05,.03,.018,.09);check("bolt_parts",len(bolt.objects)==2,len(bolt.objects),2)
 for i,o in enumerate(bolt.objects):solid(f"bolt_{i}",o)
 nut=sd.nut("Nut",(-1,0,2),(0,1,1),.05,.02,.028);nr=solid("nut",nut);check("nut_hole_complexity",nr["statistics"]["counts"]["faces"]>20,nr["statistics"]["counts"]["faces"],"> 20");check("nut_threads_omitted",nut["bal_threads_mode"]=="omitted")
 washer=sd.washer("Washer",(0,-1,1),(1,0,1),.045,.022,.005,28);solid("washer",washer)
 rivet=sd.rivet("Rivet",(2,0,0),(0,0,1),.028,.011,.04);check("rivet_parts",len(rivet.objects)==2,len(rivet.objects),2)
 for i,o in enumerate(rivet.objects):solid(f"rivet_{i}",o)
 pattern=sd.fastener_pattern("Pattern",[(-.4,-.2),(.4,-.2),(.4,.2),(-.4,.2)],"BOLT",(0,0,1),(0,1,1),head_radius=.025,head_height=.015,shaft_radius=.009,shaft_length=.03)
 check("pattern_count",pattern.metadata["count"]==4,pattern.metadata["count"],4);check("pattern_objects",len(pattern.objects)==8,len(pattern.objects),8)
 for i,o in enumerate(pattern.objects):solid(f"pattern_{i}",o)
 vent=sd.slotted_vent("Vent",(1.2,.7),.05,5,.08,(0,2,1),(1,0,1));vr=solid("vent",vent);check("vent_slots",vent["bal_slot_count"]==5,vent["bal_slot_count"],5);check("vent_faces",vr["statistics"]["counts"]["faces"]>30,vr["statistics"]["counts"]["faces"],"> 30")
 louvers=sd.louvers("Louvers",(1,.6),6,.09,.009,32,(0,-2,1),(0,1,1));check("louver_count",len(louvers.objects)==6,len(louvers.objects),6)
 for i,o in enumerate(louvers.objects):solid(f"louver_{i}",o)
 grille=sd.grille("Grille",(1.1,.65),(7,4),.016,.018,(2,2,1),(1,1,0));check("grille_count",len(grille.objects)==11,len(grille.objects),11);check("grille_density",grille.metadata["density"]==(7,4),grille.metadata["density"],(7,4))
 for i,o in enumerate(grille.objects):solid(f"grille_{i}",o)
 seam_panel=armor_panels.polygonal_panel("SeamPanel",[(-1,-.6),(1,-.6),(1,.6),(-1,.6)],.08)
 before=validation.signed_volume(seam_panel)["world_signed_volume"];sd.recessed_seam(seam_panel,(-.8,-.2),(.7,.35),.025,.012);sr=solid("seam",seam_panel);after=sr["statistics"]["volume"]["world_signed_volume"]
 check("seam_reduces_volume",after<before,{"before":before,"after":after},"after < before");check("seam_count",seam_panel["bal_recessed_seams"]==1)
 ribs=sd.ribs("Ribs",(1.2,.7),6,.035,.022,(-2,-2,1),(1,.2,1));check("rib_count",len(ribs.objects)==6,len(ribs.objects),6)
 for i,o in enumerate(ribs.objects):solid(f"rib_{i}",o)
 access=sd.recessed_access_detail("Access",[(-.7,-.45),(.7,-.45),(.8,.25),(.35,.55),(-.65,.48)],.1,.04,[(-.4,-.2),(.4,-.2),(.35,.25),(-.35,.25)],(0,0,2),(0,0,1))
 check("access_parts",len(access.objects)==6,len(access.objects),6);check("access_fasteners",len(access.parts["fasteners"].parts["bosses"])==4)
 for i,o in enumerate(access.objects):solid(f"access_{i}",o)
 count=len(bpy.data.objects)
 raises("reject_bolt_radius",ValueError,lambda:sd.bolt("Bad",head_radius=.02,shaft_radius=.02))
 raises("reject_nut_hole",ValueError,lambda:sd.nut("Bad",outer_radius=.04,hole_radius=.03))
 raises("reject_rivet_stem",ValueError,lambda:sd.rivet("Bad",head_radius=.02,stem_radius=.02))
 raises("reject_empty_pattern",ValueError,lambda:sd.fastener_pattern("Bad",[]))
 raises("reject_pattern_kind",ValueError,lambda:sd.fastener_pattern("Bad",[(0,0)],"SCREW"))
 raises("reject_vent_margin",ValueError,lambda:sd.slotted_vent("Bad",(1,.1),slot_margin=.06))
 raises("reject_louver_angle",ValueError,lambda:sd.louvers("Bad",angle_degrees=0))
 raises("reject_grille_width",ValueError,lambda:sd.grille("Bad",(.1,.1),bar_width=.1))
 raises("reject_seam_points",ValueError,lambda:sd.recessed_seam(seam_panel,(0,0),(0,0)))
 raises("reject_seam_depth",ValueError,lambda:sd.recessed_seam(seam_panel,(0,0),(.2,0),depth=.1))
 raises("reject_rib_fit",ValueError,lambda:sd.ribs("Bad",(.1,1),5,.03))
 check("invalid_inputs_no_objects",len(bpy.data.objects)==count,len(bpy.data.objects),count)
 status="PASS"
except Exception as x:
 status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(x),"expected":"none"});raise
finally:
 result={"module":"surface_detailing","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks}
 out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005";out.mkdir(parents=True,exist_ok=True);(out/"surface_detailing.json").write_text(json.dumps(result,indent=2)+"\n");print("BAL005_RESULT "+json.dumps({k:result[k] for k in ("module","status","assertions","failures","duration_seconds")}))
