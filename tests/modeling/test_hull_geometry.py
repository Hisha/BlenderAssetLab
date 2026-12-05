"""Executed inside Blender: section loft, shell and rejection tests."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import hull_geometry as hg
from references import validation
started=time.perf_counter();checks=[]
def check(name,condition,measured=None,expected=True):
    passed=bool(condition);checks.append({"name":name,"status":"PASS" if passed else "FAIL","measured":measured,"expected":expected})
    if not passed:raise AssertionError(f"{name}: measured={measured!r}, expected={expected!r}")
def raises(name,error,function):
    before=len(bpy.data.objects)
    try:function()
    except error as exc:checks.append({"name":name,"status":"PASS","measured":type(exc).__name__,"expected":error.__name__});check(name+"_no_object",len(bpy.data.objects)==before,len(bpy.data.objects),before);return
    raise AssertionError(f"{name}: did not raise {error.__name__}")
def solid(name,obj):
    r=validation.validate_mesh(obj,closed_solid=True);check(name+"_solid",r["status"]=="PASS",r["status"],"PASS");check(name+"_manifold",r["statistics"]["topology"]["boundary_edges"]==0,r["statistics"]["topology"]["boundary_edges"],0);check(name+"_volume",r["statistics"]["volume"]["world_signed_volume"]>0,r["statistics"]["volume"]["world_signed_volume"],">0");return r
try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rect=hg.cross_section("RECTANGLE",(2,1));ellipse=hg.cross_section("ELLIPSE",(1.5,.7),12);rounded=hg.cross_section("ROUNDED_RECTANGLE",(2,1),16,.16)
    check("rect_vertices",len(rect)==4,len(rect),4);check("ellipse_vertices",len(ellipse)==12,len(ellipse),12);check("rounded_vertices",len(rounded)==16,len(rounded),16)
    check("rounded_ccw",sum(rounded[i][0]*rounded[(i+1)%16][1]-rounded[(i+1)%16][0]*rounded[i][1] for i in range(16))>0)

    profiles=[hg.cross_section("ELLIPSE",size,16) for size in ((1.4,.8),(1.8,1.0),(.9,.55))]
    sections=[{"profile":profiles[0],"center":(-1,0,0),"normal":(1,.2,.1),"up_hint":(0,0,1)},
              {"profile":profiles[1],"center":(.2,.25,.25),"normal":(1,.15,.2),"up_hint":(0,0,1)},
              {"profile":profiles[2],"center":(1.5,.4,.7),"normal":(1,.1,.3),"up_hint":(0,0,1)}]
    loft=hg.section_loft("OrientedLoft",sections,True);report=solid("loft",loft)
    check("loft_sections",loft["bal_section_count"]==3,loft["bal_section_count"],3);check("loft_faces",report["statistics"]["counts"]["faces"]==34,report["statistics"]["counts"]["faces"],34)

    tapered=hg.tapered_body("Taper",(1,-1,.5),(2.5,.8,1.7),(1.1,.7),(.45,.3),"ROUNDED_RECTANGLE",16,(0,0,1));solid("taper",tapered)
    curved=hg.curved_body("Curved",[(0,0,0),(.8,.1,.2),(1.5,.45,.65),(2.0,.9,1.1)],[(.7,.5),(.85,.55),(.65,.45),(.4,.3)],"ELLIPSE",16,(0,0,1),True);solid("curved",curved)
    check("curved_sections",curved["bal_section_count"]==4,curved["bal_section_count"],4)
    open_obj=hg.curved_body("Open",[(0,0,0),(0,0,1)],[(1,.6),(.8,.4)],"ELLIPSE",12,(0,1,0),False)
    open_report=validation.validate_mesh(open_obj,closed_solid=False);check("open_valid",open_report["status"]=="PASS",open_report["status"],"PASS");check("open_boundaries",open_report["statistics"]["topology"]["boundary_edges"]==24,open_report["statistics"]["topology"]["boundary_edges"],24);check("open_tag",open_obj["bal_closed_solid"] is False)

    shell_profiles=[hg.cross_section("ELLIPSE",size,20) for size in ((1.6,1.0),(1.8,1.15),(1.3,.8))]
    shell_sections=[{"profile":p,"center":(0,0,i*.8),"normal":(0,0,1),"up_hint":(0,1,0)} for i,p in enumerate(shell_profiles)]
    shell=hg.shell_loft("Shell",shell_sections,.07);shell_report=solid("shell",shell)
    count=20;rings=3;inner_base=count*rings;distances=[(Vector(shell.data.vertices[i].co)-Vector(shell.data.vertices[inner_base+i].co)).length for i in range(count)]
    check("shell_thickness",all(math.isclose(v,.07,abs_tol=1e-6) for v in distances),(min(distances),max(distances)),(.07,.07));check("shell_faces",shell_report["statistics"]["counts"]["faces"]==120,shell_report["statistics"]["counts"]["faces"],120)

    raises("self_intersection",ValueError,lambda:hg.validate_section([(0,0),(2,2),(0,2),(2,0)]))
    raises("unequal_topology",ValueError,lambda:hg.section_loft("Bad",[{"profile":rect,"center":(0,0,0),"normal":(0,0,1)},{"profile":ellipse,"center":(0,0,1),"normal":(0,0,1)}]))
    raises("coincident_sections",ValueError,lambda:hg.section_loft("Bad",[{"profile":rect,"center":(0,0,0),"normal":(0,0,1)},{"profile":rect,"center":(0,0,0),"normal":(0,0,1)}]))
    raises("bad_rounded_count",ValueError,lambda:hg.cross_section("ROUNDED_RECTANGLE",(1,.5),10,.1))
    raises("collapsed_shell",ValueError,lambda:hg.shell_loft("Bad",shell_sections,.7))
    raises("duplicate_curve_center",ValueError,lambda:hg.curved_body("Bad",[(0,0,0),(0,0,0)],[(1,1),(1,1)]))
    status="PASS"
except Exception as exc:
    status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(exc),"expected":"none"});raise
finally:
    report={"module":"hull_geometry","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks}
    out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal006";out.mkdir(parents=True,exist_ok=True);(out/"hull_geometry.json").write_text(json.dumps(report,indent=2)+"\n");print("BAL006_RESULT "+json.dumps({k:report[k] for k in ("module","status","assertions","failures","duration_seconds")}))
