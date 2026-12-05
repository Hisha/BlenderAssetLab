"""Executed in Blender: topology and assembly tests for mechanical_components."""

import json, math, os, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import mechanical_components as mc
from references import validation

started=time.perf_counter(); checks=[]
def check(name, condition, measured=None, expected=True):
    ok=bool(condition); checks.append({"name":name,"status":"PASS" if ok else "FAIL","measured":measured,"expected":expected})
    if not ok: raise AssertionError(f"{name}: {measured!r} != {expected!r}")
def raises(name,error,fn):
    try: fn()
    except error as exc: checks.append({"name":name,"status":"PASS","measured":type(exc).__name__,"expected":error.__name__}); return
    raise AssertionError(f"{name}: expected {error.__name__}")
def solid(name,obj):
    r=validation.validate_mesh(obj,closed_solid=True); check(name+"_solid",r["status"]=="PASS",r["status"],"PASS")
    v=r["statistics"]["volume"]["world_signed_volume"]; check(name+"_volume",v>0,v,"> 0"); return r

try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    shaft=mc.shaft("DriveShaft",(-1,2,.5),(2,-1,3.5),.07,24); solid("shaft",shaft)
    check("shaft_center",(shaft.matrix_world.translation-Vector((.5,.5,2))).length<1e-6,tuple(shaft.matrix_world.translation),(.5,.5,2))

    collar=mc.shaft_collar("Collar",(1,0,2),(1,1,1),.16,.075,.065,28); cr=solid("collar",collar)
    check("collar_annular_faces",cr["statistics"]["counts"]["faces"]==112,cr["statistics"]["counts"]["faces"],112)

    bush=mc.bushing("Bushing",(-1,0,1),(0,1,1),.13,.055,.18,.19,.03,30)
    check("bushing_parts",len(bush.objects)==2,len(bush.objects),2)
    for i,o in enumerate(bush.objects): solid(f"bushing_{i}",o)
    check("bushing_attachments",set(bush.attachments)=={"start","end","axis"},sorted(bush.attachments),["axis","end","start"])

    housing=mc.bearing_housing("Bearing",(0,2,1),(1,.3,.2),.09,.19,.16,.58,.09)
    check("housing_parts",len(housing.objects)==2,len(housing.objects),2)
    for i,o in enumerate(housing.objects): solid(f"housing_{i}",o)

    joint=mc.pin_joint("Joint",(2,1,.5),(0,1,1),.04,.12,.055,.07)
    check("joint_parts",len(joint.objects)==3,len(joint.objects),3)
    check("joint_lugs",len(joint.parts["lugs"])==2,len(joint.parts["lugs"]),2)
    for i,o in enumerate(joint.objects): solid(f"joint_{i}",o)

    hinge=mc.hinge("Hinge",(-2,-1,0),(-1,1,2),.22,.014,.032,5,.005)
    check("hinge_parts",len(hinge.objects)==8,len(hinge.objects),8)
    check("hinge_knuckles",len(hinge.parts["knuckles"])==5,len(hinge.parts["knuckles"]),5)
    check("hinge_alternates",[o["bal_hinge_leaf"] for o in hinge.parts["knuckles"]]==[0,1,0,1,0])
    for i,o in enumerate(hinge.objects): solid(f"hinge_{i}",o)

    flange=mc.flange("Flange",(0,-2,1),(1,1,.5),.3,.08,.055,6,.205,.018,40)
    fr=solid("flange",flange)
    check("flange_holes",flange["bal_bolt_hole_count"]==6,flange["bal_bolt_hole_count"],6)
    check("flange_complexity",fr["statistics"]["counts"]["faces"]>160,fr["statistics"]["counts"]["faces"],"> 160")
    check("flange_no_modifiers",len(flange.modifiers)==0,len(flange.modifiers),0)

    coupling=mc.coupling("Coupling",(3,0,1),(1,0,1),.15,.052,.24,.016)
    check("coupling_parts",len(coupling.objects)==3,len(coupling.objects),3)
    for i,o in enumerate(coupling.objects): solid(f"coupling_{i}",o)

    gear=mc.spur_gear("Gear",(0,0,2),(0,1,1),24,.018,.065,20,.045)
    gr=solid("gear",gear)
    check("gear_teeth",gear["bal_teeth"]==24,gear["bal_teeth"],24)
    check("gear_visual_only",gear["bal_visual_only"] is True,gear["bal_visual_only"],True)
    check("gear_pitch_radius",math.isclose(gear["bal_pitch_radius_m"],.216,abs_tol=1e-9),gear["bal_pitch_radius_m"],.216)
    check("gear_complexity",gr["statistics"]["counts"]["faces"]>100,gr["statistics"]["counts"]["faces"],"> 100")

    sprocket=mc.sprocket("Sprocket",(-3,0,1),(1,2,0),15,.048,.03,.04)
    sr=solid("sprocket",sprocket)
    check("sprocket_teeth",sprocket["bal_teeth"]==15,sprocket["bal_teeth"],15)
    check("sprocket_visual_only",sprocket["bal_visual_only"] is True)
    check("sprocket_complexity",sr["statistics"]["counts"]["faces"]>70,sr["statistics"]["counts"]["faces"],"> 70")

    before=len(bpy.data.objects)
    raises("reject_zero_shaft",ValueError,lambda:mc.shaft("Bad",(0,0,0),(0,0,0),.1))
    raises("reject_collar_bore",ValueError,lambda:mc.shaft_collar("Bad",(0,0,0),outer_radius=.1,bore_radius=.1))
    raises("reject_flange_radius",ValueError,lambda:mc.bushing("Bad",(0,0,0),outer_radius=.1,bore_radius=.05,flange_radius=.09))
    raises("reject_housing_bore",ValueError,lambda:mc.bearing_housing("Bad",(0,0,0),bore_radius=.2,housing_radius=.1))
    raises("reject_pin_radius",ValueError,lambda:mc.pin_joint("Bad",(0,0,0),pin_radius=.2,lug_outer_radius=.1))
    raises("reject_hinge_gap",ValueError,lambda:mc.hinge("Bad",(0,0,0),(0,0,.1),gap=.1))
    raises("reject_flange_layout",ValueError,lambda:mc.flange("Bad",(0,0,0),outer_radius=.2,bore_radius=.1,bolt_circle_radius=.12,bolt_radius=.03))
    raises("reject_coupling_gap",ValueError,lambda:mc.coupling("Bad",(0,0,0),length=.1,gap=.06))
    raises("reject_gear_teeth",ValueError,lambda:mc.spur_gear("Bad",teeth=4))
    raises("reject_gear_bore",ValueError,lambda:mc.spur_gear("Bad",teeth=8,module=.01,bore_radius=.1))
    raises("reject_sprocket_bore",ValueError,lambda:mc.sprocket("Bad",teeth=8,pitch=.02,bore_radius=.2))
    check("invalid_inputs_no_objects",len(bpy.data.objects)==before,len(bpy.data.objects),before)
    status="PASS"
except Exception as exc:
    status="FAIL"; checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(exc),"expected":"none"}); raise
finally:
    result={"module":"mechanical_components","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks}
    out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005"; out.mkdir(parents=True,exist_ok=True)
    (out/"mechanical_components.json").write_text(json.dumps(result,indent=2)+"\n")
    print("BAL005_RESULT "+json.dumps({k:result[k] for k in ("module","status","assertions","failures","duration_seconds")}))
