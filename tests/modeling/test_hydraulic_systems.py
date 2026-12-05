"""Executed in Blender: extension, engagement, hose and fitting tests."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import hydraulic_systems as hs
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
 base=Vector((1,-2,.5));direction=Vector((1,2,1)).normalized();barrel=.9;stroke=.55;engagement=.22
 cylinders=[]
 for label,extension in (("closed",0.0),("mid",.275),("near_full",.52)):
  end=base+direction*(barrel+extension);assembly=hs.hydraulic_cylinder_between("Cylinder_"+label,base,end,barrel,stroke,.11,.04,engagement,.025,.03);cylinders.append(assembly)
  check(label+"_extension",math.isclose(assembly.metadata["extension_m"],extension,abs_tol=1e-6),assembly.metadata["extension_m"],extension)
  check(label+"_engagement",math.isclose(assembly.metadata["engagement_m"],engagement,abs_tol=1e-9),assembly.metadata["engagement_m"],engagement)
  check(label+"_mount_distance",math.isclose(assembly.metadata["mount_distance_m"],barrel+extension,abs_tol=1e-6),assembly.metadata["mount_distance_m"],barrel+extension)
  check(label+"_parts",len(assembly.objects)==10,len(assembly.objects),10)
  check(label+"_rod_endpoint",(Vector(assembly.attachments["rod_pin"])-end).length<1e-6,assembly.attachments["rod_pin"],tuple(end))
  front=Vector(assembly.attachments["barrel_front"]);rod_start=Vector(assembly.attachments["rod_engagement_start"])
  check(label+"_measured_engagement",math.isclose((front-rod_start).length,engagement,abs_tol=1e-6),(front-rod_start).length,engagement)
  for i,o in enumerate(assembly.objects):solid(f"{label}_{i}",o)
 check("rod_lengths_increase",cylinders[0].parts["rod"].dimensions.length<cylinders[1].parts["rod"].dimensions.length<cylinders[2].parts["rod"].dimensions.length,[a.parts["rod"].dimensions.length for a in cylinders],"strictly increasing")

 barrel_obj=hs.cylinder_barrel("StandaloneBarrel",(-1,0,0),(0,1,2),.13);solid("standalone_barrel",barrel_obj)
 rod_obj=hs.piston_rod("StandaloneRod",(2,0,0),(2,1,.5),.035);solid("standalone_rod",rod_obj)
 caps=hs.end_caps("Caps",(0,0,0),(0,0,1),(0,0,1),.12,.04,.025);check("cap_parts",len(caps.objects)==2,len(caps.objects),2)
 for i,o in enumerate(caps.objects):solid(f"cap_{i}",o)
 clevis=hs.clevis_mount("Clevis",(0,2,1),(1,1,1),.03,.09,.04,.05);check("clevis_parts",len(clevis.objects)==3,len(clevis.objects),3)
 for i,o in enumerate(clevis.objects):solid(f"clevis_{i}",o)

 points=[(-1,-1,.5),(-.4,-.8,1.1),(.5,-.2,.8),(1.2,.4,1.3)]
 hose=hs.hydraulic_hose("Hose",points,.018,.032,.055,True);check("hose_objects",len(hose.objects)==3,len(hose.objects),3);check("hose_mesh",hose.parts["hose"].type=="MESH",hose.parts["hose"].type,"MESH");check("hose_editable_flag",hose.metadata["editable_curve"] is False)
 for i,o in enumerate(hose.objects):solid(f"hose_{i}",o)
 editable=hs.hydraulic_hose("EditableHose",[(0,0,0),(.5,.2,.3),(1,0,.2)],.015,None,as_mesh=False);check("editable_curve",editable.parts["hose"].type=="CURVE",editable.parts["hose"].type,"CURVE");check("editable_no_fittings",len(editable.parts["fittings"])==0,len(editable.parts["fittings"]),0)

 count=len(bpy.data.objects)
 raises("reject_short_mount",ValueError,lambda:hs.hydraulic_cylinder_between("Bad",(0,0,0),(0,0,.8),.9,.5))
 raises("reject_long_mount",ValueError,lambda:hs.hydraulic_cylinder_between("Bad",(0,0,0),(0,0,1.5),.9,.5))
 raises("reject_engagement",ValueError,lambda:hs.hydraulic_cylinder_between("Bad",(0,0,0),(0,0,1),.9,.5,min_engagement=.9))
 raises("reject_rod_radius",ValueError,lambda:hs.hydraulic_cylinder_between("Bad",(0,0,0),(0,0,1),.9,.5,barrel_radius=.1,rod_radius=.09))
 raises("reject_cap_radii",ValueError,lambda:hs.end_caps("Bad",(0,0,0),(0,0,1),(0,0,1),.1,.1))
 raises("reject_clevis_axis",ValueError,lambda:hs.clevis_mount("Bad",(0,0,0),(0,0,0),.03,.1,.04,.05))
 raises("reject_short_hose",ValueError,lambda:hs.hydraulic_hose("Bad",[(0,0,0)]))
 raises("reject_duplicate_hose_points",ValueError,lambda:hs.hydraulic_hose("Bad",[(0,0,0),(0,0,0)]))
 raises("reject_fitting_radius",ValueError,lambda:hs.hydraulic_hose("Bad",[(0,0,0),(1,0,0)],fitting_radius=0))
 check("invalid_inputs_no_objects",len(bpy.data.objects)==count,len(bpy.data.objects),count)
 status="PASS"
except Exception as x:
 status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(x),"expected":"none"});raise
finally:
 result={"module":"hydraulic_systems","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks};out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005";out.mkdir(parents=True,exist_ok=True);(out/"hydraulic_systems.json").write_text(json.dumps(result,indent=2)+"\n");print("BAL005_RESULT "+json.dumps({k:result[k] for k in ("module","status","assertions","failures","duration_seconds")}))
