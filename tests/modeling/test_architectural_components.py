"""Executed inside Blender: modular architecture geometry and relationships."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import architectural_components as ac
from references import camera_lighting,validation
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
    wall=ac.modular_wall("Wall",(1,2,1.5),(4,3),.18,(1,-1,0),(0,0,1),{"center":(.35,-.25),"size":(1.1,1.7)})
    check("wall_parts",len(wall.objects)==4,len(wall.objects),4);check("wall_opening",wall.metadata["has_opening"] is True);check("wall_normal",near(wall.attachments["normal"],Vector((1,-1,0)).normalized()),wall.attachments["normal"],"normalized")
    for i,obj in enumerate(wall.objects):solid(f"wall_{i}",obj)
    plain=ac.modular_wall("Plain",(0,0,0),(2,2),.12);check("plain_part",len(plain.objects)==1,len(plain.objects),1);solid("plain",plain.objects[0])

    floor=ac.floor_slab("Floor",(.5,-.5,1.2),(3,2),.14,(1,0,1),(0,1,0));solid("floor",floor)
    up=Vector((1,0,1)).normalized();top=max((floor.matrix_world@Vector(corner)).dot(up) for corner in floor.bound_box);check("floor_top",math.isclose(top,Vector((.5,-.5,1.2)).dot(up),abs_tol=1e-5),top,Vector((.5,-.5,1.2)).dot(up))
    rectangular=ac.column("RectColumn",(-1,0,0),(-.2,.6,2.5),"RECTANGULAR",(.3,.22));round_col=ac.column("RoundColumn",(1,0,0),(1,0,2.2),"ROUND",radius=.16)
    solid("rect_column",rectangular);solid("round_column",round_col)

    stairs=ac.staircase("Stairs",(0,0,0),(1,1,0),(0,0,1),1.1,1.8,9,.27)
    check("step_count",len(stairs.parts["steps"])==9,len(stairs.parts["steps"]),9);check("step_rise",math.isclose(stairs.metadata["rise_m"],.2,abs_tol=1e-8),stairs.metadata["rise_m"],.2);check("step_run",math.isclose(stairs.metadata["run_m"],.27,abs_tol=1e-8),stairs.metadata["run_m"],.27)
    expected=Vector((1,1,0)).normalized()*(9*.27)+Vector((0,0,1))*1.8;check("stair_top",near(stairs.attachments["top"],expected),stairs.attachments["top"],tuple(expected))
    for i,obj in enumerate(stairs.objects):solid(f"stairs_{i}",obj)

    platform=ac.architectural_platform("Platform",(0,0,.4),(2.8,1.2),.06,.16,.95,True)
    check("platform_rails",len(platform.parts["railings"])==2,len(platform.parts["railings"]),2);check("platform_rail_metadata",platform.metadata["rail_count"]==2,platform.metadata["rail_count"],2);check("platform_deck_attachment",near(platform.attachments["deck_center"],(0,0,.46)),platform.attachments["deck_center"],(0,0,.46))
    for i,obj in enumerate(platform.objects):solid(f"platform_{i}",obj)
    rail=ac.railing("Railing",[(0,0,1),(1,.2,1.1),(2,.5,1.1)],.85,.025,.02,(0,0,-1));check("rail_segments",len(rail.parts["rails"])==2,len(rail.parts["rails"]),2);check("rail_posts",len(rail.parts["posts"])==3,len(rail.parts["posts"]),3)
    for i,obj in enumerate(rail.objects):solid(f"rail_{i}",obj)

    raises("opening_outside",ValueError,lambda:ac.modular_wall("Bad",size=(2,2),opening={"center":(0,0),"size":(2,1)}))
    raises("bad_floor",ValueError,lambda:ac.floor_slab("Bad",size=(2,-1)))
    raises("bad_column",ValueError,lambda:ac.column("Bad",(0,0,0),(0,0,1),"TRIANGLE"))
    raises("parallel_stairs",ValueError,lambda:ac.staircase("Bad",direction=(0,0,1),up=(0,0,1)))
    status="PASS"
except Exception as exc:
    status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(exc),"expected":"none"});raise
finally:
    report={"module":"architectural_components","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks}
    out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal006";out.mkdir(parents=True,exist_ok=True);(out/"architectural_components.json").write_text(json.dumps(report,indent=2)+"\n");print("BAL006_RESULT "+json.dumps({k:report[k] for k in ("module","status","assertions","failures","duration_seconds")}))
