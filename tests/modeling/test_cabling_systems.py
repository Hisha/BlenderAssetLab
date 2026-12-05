"""Executed inside Blender: cabling routes, spacing, fittings and bends."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import cabling_systems as cs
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
    route=[(-1,0,.2),(-.2,0,.2),(.4,.35,.5),(1.2,.35,.7)]
    report=cs.validate_route(route,.12);check("route_segments",len(report["segment_lengths_m"])==3,len(report["segment_lengths_m"]),3);check("route_bends",len(report["bends"])==2,len(report["bends"]),2);check("bend_support",min(b["supported_radius_m"] for b in report["bends"])>.12,min(b["supported_radius_m"] for b in report["bends"]),"> .12")
    cable=cs.routed_cable("Cable",route,.014,.12,3,True,True)
    check("cable_start",near(cable.attachments["start"],route[0]),cable.attachments["start"],route[0]);check("cable_end",near(cable.attachments["end"],route[-1]),cable.attachments["end"],route[-1]);check("connectors",len(cable.parts["connectors"])==2,len(cable.parts["connectors"]),2)
    for i,obj in enumerate(cable.objects):solid(f"cable_{i}",obj)

    conduit=cs.conduit("Conduit",[(0,0,0),(0,0,.7),(.4,.2,1.3)],.04,.007,.18,2)
    check("conduit_wall_intent",math.isclose(conduit.metadata["wall_thickness_m"],.007,abs_tol=1e-9),conduit.metadata["wall_thickness_m"],.007);check("conduit_collars",len(conduit.parts["collars"])==2,len(conduit.parts["collars"]),2)
    for i,obj in enumerate(conduit.objects):solid(f"conduit_{i}",obj)

    bundle=cs.cable_bundle("Bundle",[(0,0,0),(.8,.2,.3),(1.4,.5,.65)],5,.01,.032,.08,(0,0,1),True)
    check("bundle_count",len(bundle.parts["cables"])==5,len(bundle.parts["cables"]),5);starts=[Vector(c.attachments["start"]) for c in bundle.parts["cables"]]
    distances=[(starts[i+1]-starts[i]).length for i in range(4)];check("bundle_spacing",all(math.isclose(v,.032,abs_tol=1e-6) for v in distances),distances,.032)
    check("bundle_center",near(sum(starts,Vector())/len(starts),(0,0,0)),tuple(sum(starts,Vector())/len(starts)),(0,0,0))
    for i,obj in enumerate(bundle.objects):solid(f"bundle_{i}",obj)

    connector=cs.endpoint_connector("Plug",(1,2,3),(1,-1,.5),.012,.03,.07)
    check("connector_endpoint",near(connector.attachments["endpoint"],(1,2,3)),connector.attachments["endpoint"],(1,2,3))
    for i,obj in enumerate(connector.objects):solid(f"connector_{i}",obj)
    clamp=cs.cable_clamp("Clamp",(.4,-.2,.7),(1,1,0),.014,.02,(.09,.05,.014))
    check("clamp_center",near(clamp.attachments["center"],(.4,-.2,.7)),clamp.attachments["center"],(.4,-.2,.7))
    for i,obj in enumerate(clamp.objects):solid(f"clamp_{i}",obj)

    curve=cs.routed_cable("Editable",[(0,0,0),(0,1,.2)],.01,.03,2,False,False)
    check("editable_curve_type",curve.parts["cable"].type=="CURVE",curve.parts["cable"].type,"CURVE");check("editable_metadata",curve.metadata["editable_curve"] is True)

    raises("duplicate_point",ValueError,lambda:cs.validate_route([(0,0,0),(0,0,0)]))
    raises("reversing_cusp",ValueError,lambda:cs.validate_route([(0,0,0),(1,0,0),(0,0,0)],.1))
    raises("unsupported_bend",ValueError,lambda:cs.validate_route([(0,0,0),(.1,0,0),(.1,.1,0)],.2))
    raises("tight_cable_radius",ValueError,lambda:cs.routed_cable("Bad",[(0,0,0),(1,0,0)],.05,.08))
    raises("bad_conduit_wall",ValueError,lambda:cs.conduit("Bad",[(0,0,0),(1,0,0)],.03,.04))
    raises("bundle_collision",ValueError,lambda:cs.cable_bundle("Bad",[(0,0,0),(1,0,0)],3,.02,.03))
    raises("bundle_parallel_up",ValueError,lambda:cs.cable_bundle("Bad",[(0,0,0),(1,0,0)],bundle_up=(1,0,0)))
    status="PASS"
except Exception as exc:
    status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(exc),"expected":"none"});raise
finally:
    report={"module":"cabling_systems","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks}
    out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal006";out.mkdir(parents=True,exist_ok=True);(out/"cabling_systems.json").write_text(json.dumps(report,indent=2)+"\n");print("BAL006_RESULT "+json.dumps({k:report[k] for k in ("module","status","assertions","failures","duration_seconds")}))
