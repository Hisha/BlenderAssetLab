"""Executed in Blender: non-destructive finishing and validation tests."""
import json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from assetlab.modeling import asset_finishing as af,industrial_materials
from references import beveled_geometry,mesh_creation,primitives,validation
started=time.perf_counter();checks=[]
def check(n,c,m=None,e=True):
 o=bool(c);checks.append({"name":n,"status":"PASS" if o else "FAIL","measured":m,"expected":e})
 if not o:raise AssertionError(f"{n}: {m!r} != {e!r}")
def raises(n,t,f):
 try:f()
 except t as x:checks.append({"name":n,"status":"PASS","measured":type(x).__name__,"expected":t.__name__});return x
 raise AssertionError(f"{n}: expected {t.__name__}")
try:
 bpy.ops.wm.read_factory_settings(use_empty=True)
 cube=primitives.create_box("Cube",(1,2,3),(2,-1,.5));nr=af.normal_report(cube,True);check("normal_pass",nr["status"]=="PASS",nr["status"],"PASS");check("normal_outward",nr["outward"] is True);check("normal_volume",nr["volume"]["world_signed_volume"]>0)
 inverted=primitives.create_cube("Inverted",1);mesh_creation.flip_normals(inverted);ir=af.normal_report(inverted,True);check("inverted_fails",ir["status"]=="FAIL",ir["status"],"FAIL");check("inverted_signed",ir["volume"]["world_signed_volume"]<0,ir["volume"]["world_signed_volume"],"< 0")
 modified=primitives.create_box("Modified",(1,.8,.6));beveled_geometry.add_bevel_modifier(modified,.04,3);base_faces=len(modified.data.polygons);er=af.evaluated_mesh_report(modified,True);check("evaluated_pass",er["status"]=="PASS",er["status"],"PASS");check("evaluated_flag",er["evaluated"] is True);check("evaluated_more_faces",er["statistics"]["counts"]["faces"]>base_faces,er["statistics"]["counts"]["faces"],f"> {base_faces}");check("temporary_removed",all(not o.name.endswith("_EvaluatedCheck") for o in bpy.data.objects))
 verts=[(-.5,-.5,-.5),(.5,-.5,-.5),(.5,.5,-.5),(-.5,.5,-.5),(-.5,-.5,.5),(.5,-.5,.5),(.5,.5,.5),(-.5,.5,.5),(4,4,4)]
 faces=[(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
 dirty=mesh_creation.mesh_from_pydata("Dirty",verts,faces=faces,recalc=False);original_count=len(dirty.data.vertices);clean,report=af.cleanup_object(dirty,remove_loose=True,in_place=False,require_closed=True)
 check("cleanup_copy",clean!=dirty and clean.data!=dirty.data);check("original_unchanged",len(dirty.data.vertices)==original_count,len(dirty.data.vertices),original_count);check("clean_removed_vertex",len(clean.data.vertices)==8,len(clean.data.vertices),8);check("cleanup_delta",report["changes"]["vertices"]==-1,report["changes"]["vertices"],-1);check("cleanup_pass",report["status"]=="PASS")
 inplace=primitives.create_cube("InPlace",1);same,inreport=af.cleanup_object(inplace,in_place=True);check("inplace_identity",same==inplace);check("inplace_flag",inreport["in_place"] is True)
 plane=primitives.create_plane("OpenPlane",1);error=raises("reject_invalid_cleanup",af.FinishingError,lambda:af.cleanup_object(plane,require_closed=True));check("failed_candidate_retained",error.candidate is not None and error.candidate.name in bpy.data.objects);check("failed_report",error.report["status"]=="FAIL")
 mat1=industrial_materials.painted_steel("FinishPaint");mat2=industrial_materials.bare_metal("FinishMetal");slot=af.assign_material(cube,mat1);check("assign_slot",slot==0);af.assign_material(cube,mat2,replace=True);check("replace_slot",len(cube.material_slots)==1 and cube.material_slots[0].material==mat2)
 other=primitives.create_box("Other",(.5,.5,.5),(-2,1,0));bounds=af.combined_bounds([cube,other]);check("bounds_finite",bounds["finite"] is True);check("bounds_contains",bounds["min"][0]<=-2.25 and bounds["max"][0]>=2.5,bounds,{"x":"contains both"})
 finished,freport=af.finish_asset([cube,other],cleanup=True,in_place=False,material=mat1,require_closed=True);check("finish_count",len(finished)==2,len(finished),2);check("finish_pass",freport["status"]=="PASS",freport["status"],"PASS");check("finish_materials",all(any(slot.material==mat1 for slot in o.material_slots) for o in finished));check("finish_cleanup_reports",len(freport["cleanup"])==2)
 count=len(bpy.data.objects)
 raises("reject_empty_bounds",ValueError,lambda:af.combined_bounds([]));raises("reject_empty_finish",ValueError,lambda:af.finish_asset([]));raises("reject_merge_distance",ValueError,lambda:af.cleanup_object(cube,merge_distance=0));raises("reject_nonmesh",TypeError,lambda:af.normal_report(object()))
 check("invalid_inputs_no_objects",len(bpy.data.objects)==count,len(bpy.data.objects),count)
 status="PASS"
except Exception as x:
 status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(x),"expected":"none"});raise
finally:
 result={"module":"asset_finishing","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks};out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005";out.mkdir(parents=True,exist_ok=True);(out/"asset_finishing.json").write_text(json.dumps(result,indent=2)+"\n");print("BAL005_RESULT "+json.dumps({k:result[k] for k in ("module","status","assertions","failures","duration_seconds")}))
