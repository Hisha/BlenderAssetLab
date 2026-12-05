"""Executed inside Blender: geometry tests for BAL-006 tracks and wheels."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import tracks_and_wheels as tw
from references import validation

started=time.perf_counter();checks=[]
def check(name,condition,measured=None,expected=True):
    passed=bool(condition);checks.append({"name":name,"status":"PASS" if passed else "FAIL","measured":measured,"expected":expected})
    if not passed:raise AssertionError(f"{name}: measured={measured!r}, expected={expected!r}")
def raises(name,error,function):
    before=len(bpy.data.objects)
    try:function()
    except error as exc:
        checks.append({"name":name,"status":"PASS","measured":type(exc).__name__,"expected":error.__name__});check(name+"_no_objects",len(bpy.data.objects)==before,len(bpy.data.objects),before);return
    raise AssertionError(f"{name}: did not raise {error.__name__}")
def solid(name,obj):
    report=validation.validate_mesh(obj,closed_solid=True);check(name+"_solid",report["status"]=="PASS",report["status"],"PASS");check(name+"_volume",report["statistics"]["volume"]["world_signed_volume"]>0,report["statistics"]["volume"]["world_signed_volume"],">0")
def near(a,b,tol=1e-5):return (Vector(a)-Vector(b)).length<=tol

try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    smooth=tw.tire("Smooth",(1,2,3),(1,1,.5),.46,.17,"SMOOTH")
    check("smooth_single",len(smooth.objects)==1,len(smooth.objects),1);solid("smooth_body",smooth.parts["body"])
    block=tw.tire("Block",(-1,.5,.8),(0,1,0),.52,.2,"BLOCK",12,.02)
    check("block_count",len(block.parts["treads"])==12,len(block.parts["treads"]),12)
    for i,obj in enumerate(block.objects):solid(f"block_{i}",obj)

    wheel=tw.road_wheel("Road",(.3,-.4,1.2),(1,1,0),.4,.16,.09,.76)
    check("wheel_center",near(wheel.attachments["center"],(.3,-.4,1.2)),wheel.attachments["center"],(.3,-.4,1.2))
    for i,obj in enumerate(wheel.objects):solid(f"wheel_{i}",obj)
    idler=tw.idler_wheel("Idler",(2,0,.5),(0,1,1),.44,.15,.04)
    check("idler_flanges",len(idler.parts["flanges"])==2,len(idler.parts["flanges"]),2)
    for i,obj in enumerate(idler.objects):solid(f"idler_{i}",obj)
    roller=tw.track_roller("Roller",(0,0,2),(0,0,1),.17,.11)
    for i,obj in enumerate(roller.objects):solid(f"roller_{i}",obj)
    sprocket=tw.drive_sprocket("Drive",(0,0,0),(0,1,0),16,.1,.13,.045)
    check("sprocket_plates",len(sprocket.parts["plates"])==2,len(sprocket.parts["plates"]),2)
    check("sprocket_pitch_radius",math.isclose(sprocket.metadata["pitch_radius_m"],.1/(2*math.sin(math.pi/16)),rel_tol=1e-7),sprocket.metadata["pitch_radius_m"],"analytic")
    for i,obj in enumerate(sprocket.objects):solid(f"sprocket_{i}",obj)

    centers=[(-1.4,0,.3),(0,0,.3),(1.7,0,.3)]
    path=tw.capsule_track_path(centers,.48,(0,1,0),16)
    check("path_points",len(path)==34,len(path),34)
    check("path_plane",max(abs(Vector(p).y) for p in path)<1e-8,max(abs(Vector(p).y) for p in path),0)
    loop=tw.continuous_track_loop("Track",centers,.48,(0,1,0),.14,.2,.04,16)
    links=loop.parts["links"];check("link_count",len(links)==loop.metadata["link_count"],len(links),loop.metadata["link_count"])
    check("closure",loop.metadata["closure_error_m"]<1e-9,loop.metadata["closure_error_m"],"< 1e-9")
    check("pitch_adjustment",abs(loop.metadata["actual_pitch_m"]-.14)<.01,loop.metadata["actual_pitch_m"],"within .01")
    for i,obj in enumerate(links):solid(f"link_{i}",obj)
    first_tangent=(path[1] and Vector(path[1])-Vector(path[0])).normalized();link_z=links[0].matrix_world.to_3x3()@Vector((0,0,1))
    check("first_link_tangent",abs(first_tangent.dot(link_z.normalized()))>.999,first_tangent.dot(link_z.normalized()),"> .999")

    mount=tw.suspension_mount("Suspension",(-.5,.2,1.1),(.7,.2,.45),(0,1,0),.12,.08,.06)
    check("mount_pivot",near(mount.attachments["chassis_pivot"],(-.5,.2,1.1)),mount.attachments["chassis_pivot"],(-.5,.2,1.1))
    check("mount_axle",near(mount.attachments["axle_center"],(.7,.2,.45)),mount.attachments["axle_center"],(.7,.2,.45))
    for i,obj in enumerate(mount.objects):solid(f"mount_{i}",obj)

    rotated=tw.continuous_track_loop("Rotated",[(0,0,0),(1,1,0),(2,2,0)],.3,(-1,1,0),.12,.15,.03,10)
    check("rotated_closure",rotated.metadata["closure_error_m"]<1e-9,rotated.metadata["closure_error_m"],"< 1e-9")
    for i,obj in enumerate(rotated.objects):solid(f"rotated_{i}",obj)

    raises("bad_tread",ValueError,lambda:tw.tire("Bad",tread="CHEVRON"))
    raises("bad_wheel",ValueError,lambda:tw.road_wheel("Bad",hub_radius=.35,radius=.4,rim_ratio=.7))
    raises("bad_path_count",ValueError,lambda:tw.capsule_track_path([(0,0,0)],.3))
    raises("bad_path_axis",ValueError,lambda:tw.capsule_track_path([(0,0,0),(0,1,0)],.3,(0,1,0)))
    raises("bad_intermediate",ValueError,lambda:tw.capsule_track_path([(0,0,0),(1,.2,0),(2,0,0)],.3))
    raises("bad_link_path",ValueError,lambda:tw.track_links("Bad",[(0,0,0),(1,0,0),(1,0,1)]))
    raises("bad_suspension",ValueError,lambda:tw.suspension_mount("Bad",(0,0,0),(.01,0,0)))
    status="PASS"
except Exception as exc:
    status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(exc),"expected":"none"});raise
finally:
    report={"module":"tracks_and_wheels","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks}
    out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal006";out.mkdir(parents=True,exist_ok=True);(out/"tracks_and_wheels.json").write_text(json.dumps(report,indent=2)+"\n");print("BAL006_RESULT "+json.dumps({k:report[k] for k in ("module","status","assertions","failures","duration_seconds")}))
