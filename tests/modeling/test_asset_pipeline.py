"""Executed in Blender: collection, preview and export/reimport pipeline test."""
import json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from assetlab.modeling import asset_pipeline,industrial_materials
from references import materials,primitives,validation
started=time.perf_counter();checks=[]
def check(n,c,m=None,e=True):
 o=bool(c);checks.append({"name":n,"status":"PASS" if o else "FAIL","measured":m,"expected":e})
 if not o:raise AssertionError(f"{n}: {m!r} != {e!r}")
def raises(n,t,f):
 try:f()
 except t as x:checks.append({"name":n,"status":"PASS","measured":type(x).__name__,"expected":t.__name__});return
 raise AssertionError(f"{n}: expected {t.__name__}")
try:
 bpy.ops.wm.read_factory_settings(use_empty=True)
 check("deterministic_name",asset_pipeline.deterministic_name("Pump Skid #4","Cold Weather")=="pump-skid-4--cold-weather",asset_pipeline.deterministic_name("Pump Skid #4","Cold Weather"),"pump-skid-4--cold-weather")
 a=primitives.create_box("PipelineBase",(1.4,.8,.18),(0,0,.09));b=primitives.create_cylinder("PipelineTank",.28,.75,24,(0,0,.55));c=primitives.create_box("PipelineControl",(.35,.3,.4),(.45,0,.38));objects=[a,b,c]
 mat=industrial_materials.painted_steel("PipelinePaint",(.16,.34,.52,1),.35)
 for obj in objects:materials.assign_material(obj,mat)
 collection=asset_pipeline.organize_collection("PipelineTest",objects,False);check("collection_objects",all(obj.name in collection.objects for obj in objects));check("objects_still_scene",all(obj.name in bpy.context.scene.collection.objects for obj in objects))
 setup=asset_pipeline.setup_preview(objects,(128,96));check("preview_camera",setup["camera"].type=="CAMERA");check("preview_lights",set(setup["lights"])=={"key","fill","rim","sun"});check("scene_camera",bpy.context.scene.camera==setup["camera"]);check("preview_bounds",setup["bounds"]["radius"]>0)
 output=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005"/"pipeline"
 report=asset_pipeline.export_asset(objects,output,"Pump Skid #4","Cold Weather",True,(128,96),4,2,False)
 check("pipeline_pass",report["status"]=="PASS",report["status"],"PASS");check("basename",report["basename"]=="pump-skid-4--cold-weather");check("geometry_pass",report["geometry_validation"]["status"]=="PASS");check("reimport_pass",report["glb_reimport"]["status"]=="PASS",report["glb_reimport"]["status"],"PASS");check("blend_pass",report["blend"]["status"]=="PASS");check("preview_nonuniform",report["preview"]["statistics"]["rgb_range"]>.02,report["preview"]["statistics"]["rgb_range"],"> .02");check("preview_size",(report["preview"]["statistics"]["width"],report["preview"]["statistics"]["height"])==(128,96))
 root=Path(report["output_dir"]);base=report["basename"]
 for suffix in (".blend",".fbx",".glb",".png",".validation.json"):
  path=root/(base+suffix);check("file_"+suffix[1:],path.is_file() and path.stat().st_size>0,{"exists":path.is_file(),"bytes":path.stat().st_size if path.exists() else 0},"> 0 bytes")
 saved=json.loads(Path(report["metadata_path"]).read_text());check("metadata_schema",saved["schema"]=="blenderassetlab.asset-pipeline.v1");check("metadata_units",saved["units"]["internal"]=="meters" and saved["units"]["unreal_centimeters_per_meter"]==100);check("unreal_not_claimed",saved["units"]["unreal_import_tested"] is False);check("source_count",report["glb"]["snapshot"]["object_count"]==3);check("import_count",report["glb_reimport"]["imported_snapshot"]["object_count"]==3);check("material_presence",next(x for x in report["glb_reimport"]["checks"] if x["name"]=="material_presence")["status"]=="PASS")
 raises("reject_empty_name",ValueError,lambda:asset_pipeline.deterministic_name("***","v"));raises("reject_empty_collection",ValueError,lambda:asset_pipeline.organize_collection("Bad",[]));raises("reject_empty_export",ValueError,lambda:asset_pipeline.export_asset([],output,"bad"));raises("reject_nonmesh",TypeError,lambda:asset_pipeline.export_asset([setup["camera"]],output,"bad"))
 status="PASS"
except Exception as x:
 status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(x),"expected":"none"});raise
finally:
 result={"module":"asset_pipeline","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks};out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005";out.mkdir(parents=True,exist_ok=True);(out/"asset_pipeline.json").write_text(json.dumps(result,indent=2)+"\n");print("BAL005_RESULT "+json.dumps({k:result[k] for k in ("module","status","assertions","failures","duration_seconds")}))
