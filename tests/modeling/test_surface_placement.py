"""Executed in Blender: coordinate, pattern and raycast placement tests."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import surface_placement as sp
from references import primitives,validation
started=time.perf_counter();checks=[]
def check(n,c,m=None,e=True):
 o=bool(c);checks.append({"name":n,"status":"PASS" if o else "FAIL","measured":m,"expected":e})
 if not o:raise AssertionError(f"{n}: {m!r} != {e!r}")
def raises(n,t,f):
 try:f()
 except t as x:checks.append({"name":n,"status":"PASS","measured":type(x).__name__,"expected":t.__name__});return
 raise AssertionError(f"{n}: expected {t.__name__}")
def near(a,b,t=1e-5):return (Vector(a)-Vector(b)).length<=t
def solid(n,o):
 r=validation.validate_mesh(o,closed_solid=True);check(n+"_solid",r["status"]=="PASS",r["status"],"PASS");return r
try:
 bpy.ops.wm.read_factory_settings(use_empty=True)
 matrix=sp.local_frame((1,2,3),(1,2,3),(0,0,1));z=(matrix@Vector((0,0,1))-matrix.translation).normalized()
 check("frame_origin",near(matrix.translation,(1,2,3)),tuple(matrix.translation),(1,2,3));check("frame_z",near(z,Vector((1,2,3)).normalized()),tuple(z),tuple(Vector((1,2,3)).normalized()));check("frame_right_handed",matrix.to_3x3().determinant()>0,matrix.to_3x3().determinant(),"> 0")
 obj=primitives.create_box("Placed",(.2,.3,.4));sp.place_on_point(obj,(2,-1,.5),(.2,1,1),(0,0,1),.07);solid("placed",obj)
 check("placed_offset",math.isclose((obj.matrix_world.translation-Vector((2,-1,.5))).length,.07,abs_tol=1e-6),(obj.matrix_world.translation-Vector((2,-1,.5))).length,.07)
 fitted=primitives.create_box("Fitted",(.2,.2,1));sp.align_along_segment(fitted,(-1,0,0),(2,2,1),(0,0,1),True);solid("fitted",fitted)
 check("fitted_center",near(fitted.matrix_world.translation,(.5,1,.5)),tuple(fitted.matrix_world.translation),(.5,1,.5));check("fitted_length",math.isclose(fitted.scale.z,Vector((3,2,1)).length,rel_tol=1e-5),fitted.scale.z,Vector((3,2,1)).length)
 source=primitives.create_cube("PatternSource",.1,location=(10,10,10))
 linear=sp.linear_pattern(source,5,.3,(1,1,0),(0,0,0),False,"Linear");check("linear_count",len(linear)==5,len(linear),5);check("linear_last",near(linear[-1].matrix_world.translation,Vector((1,1,0)).normalized()*1.2),tuple(linear[-1].matrix_world.translation),tuple(Vector((1,1,0)).normalized()*1.2));check("linear_unlinked",all(o.data!=source.data for o in linear))
 grid=sp.grid_pattern(source,(3,2),(.4,.25),(1,2,3),(1,0,1),(0,1,0),True,"Grid");check("grid_count",len(grid)==6,len(grid),6);check("grid_linked",all(o.data==source.data for o in grid));check("grid_unique_positions",len({tuple(round(v,5) for v in o.matrix_world.translation) for o in grid})==6)
 radial=sp.radial_pattern(source,8,1.5,(0,0,1),(1,1,1),.2,"RADIAL",False,"Radial");check("radial_count",len(radial)==8,len(radial),8);distances=[]
 axis=Vector((1,1,1)).normalized();center=Vector((0,0,1))
 for i,o in enumerate(radial):
  delta=o.matrix_world.translation-center;distances.append((delta-axis*delta.dot(axis)).length);solid(f"radial_{i}",o)
 check("radial_radius",all(math.isclose(v,1.5,abs_tol=1e-5) for v in distances),distances,1.5)
 tangent=sp.radial_pattern(source,4,.8,(2,0,0),(0,0,1),0,"TANGENT");check("tangent_count",len(tangent)==4,len(tangent),4)
 fixed=sp.radial_pattern(source,4,.8,(-2,0,0),(0,1,0),0,"FIXED");check("fixed_rotations",all(o.matrix_world.to_quaternion().rotation_difference(source.matrix_world.to_quaternion()).angle<1e-5 for o in fixed))
 target=primitives.create_box("RayTarget",(2,2,.4),location=(0,0,0));bpy.context.view_layer.update()
 hit=sp.raycast_surface((0,0,2),(0,0,-1),5);check("ray_hit",hit.hit,hit.hit,True);check("ray_object",hit.object.original==target if hasattr(hit.object,"original") else hit.object==target,hit.object.name,target.name);check("ray_point",near(hit.point,(0,0,.2)),hit.point,(0,0,.2));check("ray_normal",near(hit.normal,(0,0,1)),hit.normal,(0,0,1));check("ray_distance",math.isclose(hit.distance,1.8,abs_tol=1e-5),hit.distance,1.8)
 miss=sp.raycast_surface((0,0,2),(1,0,0),.5);check("ray_miss_explicit",not miss.hit and miss.point is None,miss.hit,False)
 marker=primitives.create_cube("Marker",.1);placed_hit=sp.place_by_raycast(marker,(.5,.5,2),(0,0,-1),5,offset=.02);check("placed_hit",placed_hit.hit);check("marker_position",near(marker.matrix_world.translation,(.5,.5,.22)),tuple(marker.matrix_world.translation),(.5,.5,.22))
 marker2=primitives.create_cube("Marker2",.1);before=marker2.matrix_world.copy();result=sp.place_by_raycast(marker2,(0,0,2),(1,0,0),.5,on_miss="RETURN_NONE");check("miss_returns_none",result is None,result,None);check("miss_does_not_move",marker2.matrix_world==before)
 count=len(bpy.data.objects)
 raises("reject_zero_normal",ValueError,lambda:sp.local_frame((0,0,0),(0,0,0)))
 raises("reject_zero_segment",ValueError,lambda:sp.align_along_segment(obj,(0,0,0),(0,0,0)))
 raises("reject_linear_direction",ValueError,lambda:sp.linear_pattern(source,2,1,(0,0,0)))
 raises("reject_grid_parallel",ValueError,lambda:sp.grid_pattern(source,x_axis=(1,0,0),y_axis=(2,0,0)))
 raises("reject_radial_mode",ValueError,lambda:sp.radial_pattern(source,3,1,orientation="SPIN"))
 raises("reject_ray_direction",ValueError,lambda:sp.raycast_surface((0,0,0),(0,0,0)))
 raises("raise_on_miss",LookupError,lambda:sp.place_by_raycast(marker2,(0,0,2),(1,0,0),.5,on_miss="RAISE"))
 raises("reject_miss_mode",ValueError,lambda:sp.place_by_raycast(marker2,(0,0,2),(1,0,0),on_miss="IGNORE"))
 check("invalid_inputs_no_objects",len(bpy.data.objects)==count,len(bpy.data.objects),count)
 status="PASS"
except Exception as x:
 status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(x),"expected":"none"});raise
finally:
 result={"module":"surface_placement","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks};out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005";out.mkdir(parents=True,exist_ok=True);(out/"surface_placement.json").write_text(json.dumps(result,indent=2)+"\n");print("BAL005_RESULT "+json.dumps({k:result[k] for k in ("module","status","assertions","failures","duration_seconds")}))
