"""Executed in Blender: access assembly and kinematic geometry tests."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import access_systems as ac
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
 r=validation.validate_mesh(o,closed_solid=True);check(n+"_solid",r["status"]=="PASS",r["status"],"PASS");check(n+"_volume",r["statistics"]["volume"]["world_signed_volume"]>0);return r
try:
 bpy.ops.wm.read_factory_settings(use_empty=True)
 closed=ac.hinged_door("DoorClosed",(0,0,1),(0,-1,0),(0,0,1),(.9,1.8),.04,.06,0);opened=ac.hinged_door("DoorOpen",(2,0,1),(0,-1,0),(0,0,1),(.9,1.8),.04,.06,75)
 for label,door in (("closed",closed),("open",opened)):
  check(label+"_parts",len(door.objects)==13,len(door.objects),13);check(label+"_angle",door.metadata["open_angle_degrees"]==(0 if label=="closed" else 75));check(label+"_hinge",len(door.parts["hinge"].objects)==8)
  for i,o in enumerate(door.objects):solid(f"{label}_{i}",o)
 check("door_rotation_changes",closed.parts["panel"].matrix_world.to_quaternion().rotation_difference(opened.parts["panel"].matrix_world.to_quaternion()).angle>1.0)
 hatch=ac.hatch("Hatch",(0,2,.5),(1.0,.7),.035,55);check("hatch_parts",len(hatch.objects)==13,len(hatch.objects),13);check("hatch_angle",hatch.metadata["open_angle_degrees"]==55)
 for i,o in enumerate(hatch.objects):solid(f"hatch_{i}",o)
 ladder=ac.ladder("Ladder",(-1,-1,0),(1,0,3),.5,9,.026,.018,(0,1,0));check("ladder_parts",len(ladder.objects)==11,len(ladder.objects),11);check("ladder_rungs",len(ladder.parts["rungs"])==9);check("ladder_rails",len(ladder.parts["rails"])==2)
 for i,o in enumerate(ladder.objects):solid(f"ladder_{i}",o)
 rail=ac.handrail("Handrail",[(0,0,1),(1,.2,1.1),(2,0,1.2),(3,.4,1.1)],.95,.028,.022,(0,0,-1));check("handrail_parts",len(rail.objects)==7,len(rail.objects),7);check("handrail_posts",len(rail.parts["posts"])==4);check("handrail_segments",len(rail.parts["rails"])==3)
 for i,o in enumerate(rail.objects):solid(f"handrail_{i}",o)
 walk=ac.walkway("Walkway",(0,-3,0),(2.6,.9),.05,.15,.95,True);check("walkway_parts",len(walk.objects)==17,len(walk.objects),17);check("walkway_rails",len(walk.parts["handrails"])==2);check("walkway_flag",walk.metadata["both_sides"] is True)
 for i,o in enumerate(walk.objects):solid(f"walk_{i}",o)
 outline=[(-.7,-.45),(.7,-.45),(.8,.1),(.45,.5),(-.6,.45)];panel=ac.removable_access_panel("Removable",outline,.06,[(-.45,-.25),(.45,-.25),(.42,.22),(-.4,.22)],(3,2,1),(1,1,1),False);check("panel_parts",len(panel.objects)==5,len(panel.objects),5);check("panel_mounts",len(panel.parts["mounts"].parts["bosses"])==4);check("panel_removable",panel.metadata["removable"] is True)
 for i,o in enumerate(panel.objects):solid(f"panel_{i}",o)
 holes=ac.removable_access_panel("HolePanel",[(-.5,-.3),(.5,-.3),(.5,.3),(-.5,.3)],.05,[(-.3,0),(.3,0)],as_holes=True);check("hole_panel_single",len(holes.objects)==1,len(holes.objects),1);solid("hole_panel",holes.objects[0])
 count=len(bpy.data.objects)
 raises("reject_door_angle",ValueError,lambda:ac.hinged_door("Bad",open_angle_degrees=200))
 raises("reject_door_size",ValueError,lambda:ac.hinged_door("Bad",size=(1,)))
 raises("reject_ladder_points",ValueError,lambda:ac.ladder("Bad",(0,0,0),(0,0,0)))
 raises("reject_ladder_plane",ValueError,lambda:ac.ladder("Bad",(0,0,0),(0,0,1),plane_normal=(0,0,1)))
 raises("reject_handrail_path",ValueError,lambda:ac.handrail("Bad",[(0,0,0)]))
 raises("reject_handrail_direction",ValueError,lambda:ac.handrail("Bad",[(0,0,0),(1,0,0)],post_direction=(0,0,0)))
 raises("reject_walkway_height",ValueError,lambda:ac.walkway("Bad",rail_height=0))
 check("invalid_inputs_no_objects",len(bpy.data.objects)==count,len(bpy.data.objects),count)
 status="PASS"
except Exception as x:
 status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(x),"expected":"none"});raise
finally:
 result={"module":"access_systems","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks};out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005";out.mkdir(parents=True,exist_ok=True);(out/"access_systems.json").write_text(json.dumps(result,indent=2)+"\n");print("BAL005_RESULT "+json.dumps({k:result[k] for k in ("module","status","assertions","failures","duration_seconds")}))
