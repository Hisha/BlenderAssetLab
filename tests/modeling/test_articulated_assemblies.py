"""Executed inside Blender: kinematic and geometry tests for articulation."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import articulated_assemblies as aa
from references import validation
started=time.perf_counter();checks=[]
def check(name,condition,measured=None,expected=True):
    passed=bool(condition);checks.append({"name":name,"status":"PASS" if passed else "FAIL","measured":measured,"expected":expected})
    if not passed:raise AssertionError(f"{name}: measured={measured!r}, expected={expected!r}")
def raises(name,error,function):
    try:function()
    except error as exc:checks.append({"name":name,"status":"PASS","measured":type(exc).__name__,"expected":error.__name__});return
    raise AssertionError(f"{name}: did not raise {error.__name__}")
def solid(name,obj):
    r=validation.validate_mesh(obj,closed_solid=True);check(name+"_solid",r["status"]=="PASS",r["status"],"PASS");check(name+"_positive",r["statistics"]["volume"]["world_signed_volume"]>0,r["statistics"]["volume"]["world_signed_volume"],">0")
def near(a,b,tol=1e-5):return (Vector(a)-Vector(b)).length<=tol
try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    pivot=aa.pivot_joint("Pivot",(1,-2,.5),(1,1,.5),.04,.11,.045,.06,(-35,70),25)
    check("pivot_pose",pivot.metadata["pose_degrees"]==25,pivot.metadata["pose_degrees"],25);check("pivot_axis_length",math.isclose(Vector(pivot.attachments["axis"]).length,1,abs_tol=1e-7))
    for i,obj in enumerate(pivot.objects):solid(f"pivot_{i}",obj)
    segment=aa.boom_segment("Diagonal",(-1,0,.2),(1.3,.8,1.7),.2,.12,(0,1,0),.11,.035)
    check("segment_length",math.isclose(segment.metadata["length_m"],Vector((2.3,.8,1.5)).length,rel_tol=1e-7),segment.metadata["length_m"],"analytic")
    for i,obj in enumerate(segment.objects):solid(f"segment_{i}",obj)

    boom=aa.multi_segment_boom("Boom",(0,0,0),(1.2,.9,.65),(20,-35,50),(0,1,0),(1,0,0),((-30,45),(-50,20),(0,70)),.18,.11,.095,.03)
    check("boom_segments",len(boom.parts["segments"])==3,len(boom.parts["segments"]),3);check("boom_joints",len(boom.parts["joints"])==4,len(boom.parts["joints"]),4)
    expected=Vector((0,0,0));direction=Vector((1,0,0))
    from mathutils import Matrix
    for length,angle in zip((1.2,.9,.65),(20,-35,50)):
        direction=(Matrix.Rotation(math.radians(angle),4,Vector((0,1,0)))@direction).normalized();expected+=direction*length
    check("boom_endpoint",near(boom.attachments["tool"],expected),boom.attachments["tool"],tuple(expected));check("base_preserved",near(boom.attachments["base"],(0,0,0)),boom.attachments["base"],(0,0,0))
    check("joint_hierarchy",all(boom.parts["joints"][i].parent==boom.parts["joints"][i-1] for i in range(1,4)))
    check("segment_parenting",all(obj.parent==boom.parts["joints"][i] for i,seg in enumerate(boom.parts["segments"]) for obj in seg.objects))
    for i,obj in enumerate(boom.objects):solid(f"boom_{i}",obj)

    points=[(0,0,0),(.8,0,.35),(1.45,0,.1),(.65,0,-.2)]
    linkage=aa.linkage("FourBar",points,(0,1,0),.08,.045,True)
    check("linkage_bars",len(linkage.parts["bars"])==4,len(linkage.parts["bars"]),4);check("linkage_pins",len(linkage.parts["pins"])==4,len(linkage.parts["pins"]),4)
    check("closed_length",math.isclose(linkage.metadata["bar_lengths_m"][-1],Vector(points[-1]).length,rel_tol=1e-7),linkage.metadata["bar_lengths_m"][-1],Vector(points[-1]).length)
    for i,obj in enumerate(linkage.objects):solid(f"linkage_{i}",obj)

    arm=aa.articulated_arm("LiftArm",(0,0,.4),(1.2,1.0),(0,0),(0,1,0),(1,0,0),((-5,30),(-20,45)),.2,.13,
        {"base_joint":0,"rod_joint":2,"barrel_length":1.65,"stroke":.75,"barrel_radius":.10,"rod_radius":.035,"min_engagement":.18,"cap_width":.025,"pin_radius":.03})
    check("arm_tool",near(arm.attachments["tool"],(2.2,0,.4)),arm.attachments["tool"],(2.2,0,.4));check("hydraulic_present",arm.parts["hydraulic"] is not None)
    check("hydraulic_extension",math.isclose(arm.parts["hydraulic"].metadata["extension_m"],.55,abs_tol=1e-6),arm.parts["hydraulic"].metadata["extension_m"],.55)
    check("hydraulic_engagement",math.isclose(arm.metadata["hydraulic_engaged_m"],.18,abs_tol=1e-7),arm.metadata["hydraulic_engaged_m"],.18)
    for i,obj in enumerate(arm.objects):solid(f"arm_{i}",obj)

    tilted=aa.multi_segment_boom("Tilted",(1,2,3),(.7,.6),(15,-25),(1,1,0),(0,0,1),((-20,20),(-30,10)))
    check("tilted_base",near(tilted.attachments["base"],(1,2,3)),tilted.attachments["base"],(1,2,3));check("tilted_axis",near(tilted.attachments["joint_axis"],Vector((1,1,0)).normalized()),tilted.attachments["joint_axis"],"normalized")
    for i,obj in enumerate(tilted.objects):solid(f"tilted_{i}",obj)

    raises("pose_outside_limits",ValueError,lambda:aa.pivot_joint("Bad",limits_degrees=(-10,10),pose_degrees=20))
    raises("parallel_segment_axis",ValueError,lambda:aa.boom_segment("Bad",(0,0,0),(0,1,0),joint_axis=(0,1,0)))
    raises("length_angle_mismatch",ValueError,lambda:aa.multi_segment_boom("Bad",(0,0,0),(1,2),(0,)))
    raises("parallel_initial",ValueError,lambda:aa.multi_segment_boom("Bad",(0,0,0),(1,),(0,),joint_axis=(1,0,0),initial_direction=(1,0,0)))
    raises("angle_outside_limit",ValueError,lambda:aa.multi_segment_boom("Bad",(0,0,0),(1,),(30,),limits_degrees=((-10,10),)))
    raises("linkage_too_short",ValueError,lambda:aa.linkage("Bad",[(0,0,0),(1,0,0)]))
    raises("linkage_zero_bar",ValueError,lambda:aa.linkage("Bad",[(0,0,0),(1,0,0),(1,0,0)]))
    status="PASS"
except Exception as exc:
    status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(exc),"expected":"none"});raise
finally:
    report={"module":"articulated_assemblies","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks}
    out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal006";out.mkdir(parents=True,exist_ok=True);(out/"articulated_assemblies.json").write_text(json.dumps(report,indent=2)+"\n");print("BAL006_RESULT "+json.dumps({k:report[k] for k in ("module","status","assertions","failures","duration_seconds")}))
