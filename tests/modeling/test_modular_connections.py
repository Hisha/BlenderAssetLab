"""Executed inside Blender: attachment, mating, plate and flange tests."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from references import primitives,validation
from assetlab.modeling import modular_connections as mc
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
    r=validation.validate_mesh(obj,closed_solid=True)
    if r["status"]!="PASS":print("SOLID_DIAGNOSTIC "+json.dumps({"name":name,"checks":r["checks"],"topology":r["statistics"]["topology"],"volume":r["statistics"]["volume"]}))
    check(name+"_solid",r["status"]=="PASS",r["status"],"PASS");check(name+"_volume",r["statistics"]["volume"]["world_signed_volume"]>0,r["statistics"]["volume"]["world_signed_volume"],">0")
def near(a,b,tol=1e-5):return (Vector(a)-Vector(b)).length<=tol
try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    frame=mc.attachment_frame("Target",(1,-2,.7),(1,1,.5),(0,0,1));normal=Vector(frame.normal);up=Vector(frame.up_hint)
    check("frame_normal_unit",math.isclose(normal.length,1,abs_tol=1e-7),normal.length,1);check("frame_up_unit",math.isclose(up.length,1,abs_tol=1e-7),up.length,1);check("frame_orthogonal",abs(normal.dot(up))<1e-7,normal.dot(up),0);check("frame_origin",near(frame.matrix.translation,(1,-2,.7)),tuple(frame.matrix.translation),(1,-2,.7))
    local=mc.attachment_frame("Local",(.15,-.1,-.25),(0,0,1),(0,1,0));obj=primitives.create_box("Module",(.5,.3,.4));placed=mc.mate_object(obj,local,frame,.08,37)
    check("mated_origin",near(placed.origin,Vector(frame.origin)+normal*.08),placed.origin,tuple(Vector(frame.origin)+normal*.08));check("mated_normal",near(placed.normal,frame.normal),placed.normal,frame.normal);solid("module",obj)
    first=tuple(v for row in obj.matrix_world for v in row);mc.mate_object(obj,local,frame,.08,37);second=tuple(v for row in obj.matrix_world for v in row);check("deterministic_transform",all(math.isclose(a,b,abs_tol=1e-9) for a,b in zip(first,second)))
    untwisted=mc.transformed_frame(local,mc.mating_transform(local,frame,.08,0));check("twist_changes_up",abs(Vector(untwisted.up_hint).dot(Vector(placed.up_hint)))<.999,Vector(untwisted.up_hint).dot(Vector(placed.up_hint)),"< .999")

    circle=mc.bolt_pattern_points("CIRCLE",6,radius=.18,phase_degrees=30);rect=mc.bolt_pattern_points("RECTANGLE",4,(.3,.2));check("circle_count",len(circle)==6,len(circle),6);check("circle_radii",all(math.isclose(Vector(p).length,.18,abs_tol=1e-7) for p in circle));check("rect_points",set(rect)=={(-.15,-.1),(.15,-.1),(.15,.1),(-.15,.1)},rect,"corners")
    socket=mc.attachment_socket("Socket",(.4,.5,.6),(0,1,1),(0,0,1),.11,.045,.07,(.32,.25,.025))
    check("socket_frame",near(socket.attachments["mate_origin"],(.4,.5,.6)),socket.attachments["mate_origin"],(.4,.5,.6));forbidden=False
    for i,item in enumerate(socket.objects):solid(f"socket_{i}",item)
    plate=mc.mounting_plate("Plate",(-.5,.2,1.1),(1,0,1),(0,1,0),(.55,.4),.03,"CIRCLE",6,(.3,.2),.15,.016)
    check("plate_bolts",plate.metadata["bolt_count"]==6,plate.metadata["bolt_count"],6);check("plate_attachments",near(plate.attachments["center"],(-.5,.2,1.1)),plate.attachments["center"],(-.5,.2,1.1))
    for i,item in enumerate(plate.objects):solid(f"plate_{i}",item)
    flange_frame=mc.attachment_frame("Flange",(0,0,.5),(0,1,0),(0,0,1));flanges=mc.flanged_connection("Connection",flange_frame,.22,.06,.035,6,.15,.014,.008)
    check("flange_count",len(flanges.objects)==2,len(flanges.objects),2);check("flange_bolts",all(obj["bal_bolt_hole_count"]==6 for obj in flanges.objects));check("flange_normal",near(flanges.attachments["normal"],(0,1,0)),flanges.attachments["normal"],(0,1,0))
    for i,item in enumerate(flanges.objects):solid(f"flange_{i}",item)

    raises("zero_normal",ValueError,lambda:mc.attachment_frame("Bad",normal=(0,0,0)))
    raises("bad_pattern",ValueError,lambda:mc.bolt_pattern_points("GRID",4))
    raises("bad_rect_count",ValueError,lambda:mc.bolt_pattern_points("RECTANGLE",5))
    raises("bad_socket_bore",ValueError,lambda:mc.attachment_socket("Bad",outer_radius=.1,bore_radius=.12))
    raises("bad_separation",ValueError,lambda:mc.flanged_connection("Bad",frame,separation=-.1))
    status="PASS"
except Exception as exc:
    status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(exc),"expected":"none"});raise
finally:
    report={"module":"modular_connections","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks}
    out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal006";out.mkdir(parents=True,exist_ok=True);(out/"modular_connections.json").write_text(json.dumps(report,indent=2)+"\n");print("BAL006_RESULT "+json.dumps({k:report[k] for k in ("module","status","assertions","failures","duration_seconds")}))
