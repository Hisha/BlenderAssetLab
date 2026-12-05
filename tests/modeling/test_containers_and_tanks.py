"""Executed inside Blender: containers, tanks, saddles and access fittings."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import containers_and_tanks as ct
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
    crate=ct.crate("Crate",(1,-1,.5),(1.4,.9,.75),.04,True)
    check("crate_panels",len(crate.parts["panels"])==6,len(crate.parts["panels"]),6);check("crate_ribs",len(crate.parts["reinforcements"])==4,len(crate.parts["reinforcements"]),4);check("crate_inner",all(math.isclose(a,b,abs_tol=1e-8) for a,b in zip(crate.metadata["inner_size_m"],(1.32,.82,.67))),crate.metadata["inner_size_m"],(1.32,.82,.67));check("crate_wall",crate.metadata["wall_thickness_m"]==.04)
    for i,obj in enumerate(crate.objects):solid(f"crate_{i}",obj)
    cargo=ct.cargo_container("Cargo",(0,0,0),(3.2,1.5,1.6),.045,7,.014)
    check("cargo_doors",len(cargo.parts["doors"])==2,len(cargo.parts["doors"]),2);check("cargo_ribs",len(cargo.parts["ribs"])==14,len(cargo.parts["ribs"]),14);check("cargo_door_gap",math.isclose(cargo.metadata["door_gap_m"],.014,abs_tol=1e-9));check("cargo_door_center",near(cargo.attachments["door_center"],(0,.75,0)),cargo.attachments["door_center"],(0,.75,0))
    for i,obj in enumerate(cargo.objects):solid(f"cargo_{i}",obj)

    tank=ct.cylindrical_tank("Tank",(.2,.3,1.1),(1,1,.3),.55,1.8,"ROUNDED",.24,4)
    check("tank_heads",len(tank.parts["heads"])==2,len(tank.parts["heads"]),2);check("tank_hoops",len(tank.parts["reinforcements"])==4,len(tank.parts["reinforcements"]),4);check("tank_length",math.isclose(tank.metadata["overall_length_m"],2.28,abs_tol=1e-9),tank.metadata["overall_length_m"],2.28);check("tank_axis",math.isclose(Vector(tank.attachments["axis"]).length,1,abs_tol=1e-8));check("not_pressure_rated",tank.metadata["pressure_rated"] is False)
    check("tank_end_distance",math.isclose((Vector(tank.attachments["end_b"])-Vector(tank.attachments["end_a"])).length,2.28,abs_tol=1e-6))
    for i,obj in enumerate(tank.objects):solid(f"tank_{i}",obj)
    flat=ct.cylindrical_tank("FlatTank",(0,0,0),(0,0,1),.4,1.2,"FLAT",.2,0);check("flat_heads",len(flat.parts["heads"])==0,len(flat.parts["heads"]),0);check("flat_length",flat.metadata["overall_length_m"]==1.2);solid("flat_barrel",flat.parts["barrel"])

    saddles=ct.mounting_saddles("Saddles",(.2,.3,1.1),(1,1,.3),.55,(-.6,.55),.18,(.75,.5,.12));check("saddle_count",saddles.metadata["saddle_count"]==2,saddles.metadata["saddle_count"],2);check("saddle_parts",len(saddles.objects)==6,len(saddles.objects),6)
    for i,obj in enumerate(saddles.objects):solid(f"saddle_{i}",obj)
    port=ct.access_port("Port",(.4,-.2,1.5),(1,-1,1),.08,.11,.15,.025,6)
    check("port_direction",math.isclose(Vector(port.attachments["direction"]).length,1,abs_tol=1e-6),Vector(port.attachments["direction"]).length,1);check("port_not_cut",port.metadata["tank_wall_cut"] is False);check("port_open_bore",port.parts["flange"]["bal_bolt_hole_count"]==6)
    for i,obj in enumerate(port.objects):solid(f"port_{i}",obj)

    raises("crate_collapsed",ValueError,lambda:ct.crate("Bad",size=(1,1,1),wall_thickness=.51))
    raises("cargo_gap",ValueError,lambda:ct.cargo_container("Bad",size=(2,1,1),door_gap=.3))
    raises("tank_axis",ValueError,lambda:ct.cylindrical_tank("Bad",axis=(0,0,0)))
    raises("tank_head",ValueError,lambda:ct.cylindrical_tank("Bad",radius=.5,head_depth=.6))
    raises("port_flange",ValueError,lambda:ct.access_port("Bad",(0,0,0),(0,0,1),.1,flange_radius=.11))
    status="PASS"
except Exception as exc:
    status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(exc),"expected":"none"});raise
finally:
    report={"module":"containers_and_tanks","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks}
    out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal006";out.mkdir(parents=True,exist_ok=True);(out/"containers_and_tanks.json").write_text(json.dumps(report,indent=2)+"\n");print("BAL006_RESULT "+json.dumps({k:report[k] for k in ("module","status","assertions","failures","duration_seconds")}))
