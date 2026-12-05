"""Executed inside Blender: bucket, gripper, claw and auger tests."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import tooling_components as tc
from references import validation
started=time.perf_counter();checks=[]
def check(name,condition,measured=None,expected=True):
    passed=bool(condition);checks.append({"name":name,"status":"PASS" if passed else "FAIL","measured":measured,"expected":expected})
    if not passed:raise AssertionError(f"{name}: measured={measured!r}, expected={expected!r}")
def raises(name,error,function):
    before=len(bpy.data.objects)
    try:function()
    except error as exc:checks.append({"name":name,"status":"PASS","measured":type(exc).__name__,"expected":error.__name__});check(name+"_no_objects",len(bpy.data.objects)==before,len(bpy.data.objects),before);return
    raise AssertionError(f"{name}: did not raise {error.__name__}")
def solid(name,obj):
    r=validation.validate_mesh(obj,closed_solid=True);check(name+"_solid",r["status"]=="PASS",r["status"],"PASS");check(name+"_volume",r["statistics"]["volume"]["world_signed_volume"]>0,r["statistics"]["volume"]["world_signed_volume"],">0")
def near(a,b,tol=1e-5):return (Vector(a)-Vector(b)).length<=tol
try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mount=tc.mounting_interface("Mount",(1,2,3),(1,1,0),(0,0,1),.04,.1,.11);check("mount_origin",near(mount.attachments["mate_origin"],(1,2,3)),mount.attachments["mate_origin"],(1,2,3));check("mount_normal",near(mount.attachments["mate_normal"],Vector((1,1,0)).normalized()))
    for i,obj in enumerate(mount.objects):solid(f"mount_{i}",obj)
    bucket=tc.excavator_bucket("Bucket",(.2,-.3,.8),(1,1,.1),(0,0,1),1.1,.78,.68,.04,6,.17)
    check("bucket_teeth",len(bucket.parts["teeth"])==6,len(bucket.parts["teeth"]),6);check("bucket_sides",len(bucket.parts["sides"])==2,len(bucket.parts["sides"]),2);check("bucket_width",bucket.metadata["width_m"]==1.1);check("bucket_forward",math.isclose(Vector(bucket.attachments["forward"]).length,1,abs_tol=1e-6))
    for i,obj in enumerate(bucket.objects):solid(f"bucket_{i}",obj)
    bucket2=tc.excavator_bucket("BucketSmall",(0,0,0),(0,1,0),(0,0,1),.65,.5,.45,.025,3,.11);check("bucket_variation",len(bucket2.parts["teeth"])==3,len(bucket2.parts["teeth"]),3)
    for i,obj in enumerate(bucket2.objects):solid(f"bucket2_{i}",obj)

    gripper=tc.gripper("Gripper",(0,0,1),(1,.2,0),(0,0,1),.6,.11,.09,32,4)
    check("gripper_jaws",len(gripper.parts["jaws"])==2,len(gripper.parts["jaws"]),2);check("gripper_teeth",len(gripper.parts["teeth"])==8,len(gripper.parts["teeth"]),8);check("gripper_pose",gripper.metadata["jaw_angle_degrees"]==32);check("gripper_tip_separation",(Vector(gripper.attachments["jaw_tip_a"])-Vector(gripper.attachments["jaw_tip_b"])).length>.1)
    for i,obj in enumerate(gripper.objects):solid(f"gripper_{i}",obj)
    claw=tc.claw("Claw",(1,-1,.5),(1,1,1),.3,.48,5,35)
    check("claw_count",len(claw.parts["fingers"])==5,len(claw.parts["fingers"]),5);check("claw_tips",sum(key.startswith("tip_") for key in claw.attachments)==5);check("claw_axis",math.isclose(Vector(claw.attachments["axis"]).length,1,abs_tol=1e-6))
    for i,obj in enumerate(claw.objects):solid(f"claw_{i}",obj)
    auger=tc.auger("Auger",(-.5,.2,0),(1,.8,1.9),.045,.2,.16,5,10)
    check("auger_flights",len(auger.parts["flights"])==50,len(auger.parts["flights"]),50);check("auger_end",near(auger.attachments["end"],(1,.8,1.9)),auger.attachments["end"],(1,.8,1.9));check("auger_axis",math.isclose(Vector(auger.attachments["axis"]).length,1,abs_tol=1e-6))
    for i,obj in enumerate(auger.objects):solid(f"auger_{i}",obj)

    raises("parallel_bucket_frame",ValueError,lambda:tc.excavator_bucket("Bad",forward=(0,0,1),up=(0,0,1)))
    raises("bucket_thickness",ValueError,lambda:tc.excavator_bucket("Bad",width=.1,side_thickness=.06))
    raises("gripper_angle",ValueError,lambda:tc.gripper("Bad",jaw_angle_degrees=90))
    raises("claw_count",ValueError,lambda:tc.claw("Bad",claw_count=1))
    raises("auger_length",ValueError,lambda:tc.auger("Bad",(0,0,0),(0,0,1),pitch=.5,turns=3))
    status="PASS"
except Exception as exc:
    status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(exc),"expected":"none"});raise
finally:
    report={"module":"tooling_components","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks}
    out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal006";out.mkdir(parents=True,exist_ok=True);(out/"tooling_components.json").write_text(json.dumps(report,indent=2)+"\n");print("BAL006_RESULT "+json.dumps({k:report[k] for k in ("module","status","assertions","failures","duration_seconds")}))
