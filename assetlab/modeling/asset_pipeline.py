"""Deterministic organization, preview, validation and editable/export pipeline."""
from __future__ import annotations
import json,re,sys
from pathlib import Path
_REFERENCES = Path(__file__).resolve().parents[2] / "references"
if str(_REFERENCES) not in sys.path:
    sys.path.insert(0,str(_REFERENCES))
import bpy
from mathutils import Vector
from references import camera_lighting,export,rendering,validation
from . import asset_finishing

def deterministic_name(asset_name,variant="default"):
    """Return a lowercase filesystem-safe deterministic asset basename."""
    def clean(value):
        value=re.sub(r"[^A-Za-z0-9]+","-",str(value).strip()).strip("-").lower()
        if not value:raise ValueError("name components must contain letters or digits")
        return value
    return clean(asset_name)+"--"+clean(variant)

def organize_collection(name,objects,exclusive=False):
    """Link objects to a named collection; optionally unlink other collections."""
    items=list(objects)
    if not items:raise ValueError("objects must not be empty")
    collection=bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if collection.name not in bpy.context.scene.collection.children:bpy.context.scene.collection.children.link(collection)
    for obj in items:
        if not isinstance(obj,bpy.types.Object):raise TypeError("objects must contain Blender objects")
        if obj.name not in collection.objects:collection.objects.link(obj)
        if exclusive:
            for current in list(obj.users_collection):
                if current!=collection:current.objects.unlink(obj)
    bpy.context.view_layer.update();return collection

def setup_preview(objects,resolution=(320,240),camera_direction=(1,-1,.7),margin=1.25):
    """Create a framed camera and CPU studio-light setup for mesh objects."""
    items=list(objects)
    if not items:raise ValueError("objects must not be empty")
    bounds=camera_lighting.world_space_bounds(items);center=Vector(bounds["center"]);radius=max(bounds["radius"],.2)
    camera=camera_lighting.create_camera("BALPreviewCamera",lens=52);camera_lighting.frame_objects(camera,items,margin,camera_direction,resolution[0]/resolution[1]);camera_lighting.set_scene_camera(camera)
    lights=camera_lighting.create_studio_lighting(center,radius*2.2,1.0)
    return {"camera":camera,"lights":lights,"bounds":bounds}

def export_asset(objects,output_dir,asset_name,variant="default",preview=True,resolution=(256,192),samples=8,threads=2,apply_modifiers=False):
    """Validate, save editable blend, export FBX/GLB, reimport GLB and report.

    Output uses meters internally. FBX uses the reference Unreal-oriented axes;
    GLB is glTF Y-up. This verifies Blender reimport, not Unreal import.
    """
    items=list(objects)
    if not items:raise ValueError("objects must not be empty")
    if any(getattr(obj,"type",None)!="MESH" for obj in items):raise TypeError("objects must contain mesh objects")
    base=deterministic_name(asset_name,variant);root=Path(output_dir).expanduser()/base;root.mkdir(parents=True,exist_ok=True)
    collection=organize_collection("BAL_"+base.replace("-","_"),items)
    geometry=validation.validate_objects(items,closed_solid=True)
    if geometry["status"]!="PASS":raise asset_finishing.FinishingError("asset failed pre-export validation",geometry,items)
    preview_report=None;preview_setup=None
    if preview:
        preview_setup=setup_preview(items,resolution);preview_report=rendering.render_scene(bpy.context.scene,root/(base+".png"),samples,resolution,threads,False,False,6,True)
    blend_path=export.save_blend(root/(base+".blend"));blend_report=export.blend_report(blend_path)
    source=export.mesh_snapshot(items);fbx_report=export.export_fbx(items,root/(base+".fbx"),apply_modifiers=apply_modifiers);glb_report=export.export_glb(items,root/(base+".glb"),apply_modifiers=apply_modifiers)
    # Avoid Blender's automatic `.001` suffix from making an otherwise exact
    # in-session material round trip look like a material loss. Source materials
    # are temporarily parked under private names; no geometry or shader changes.
    source_materials=[]
    for obj in items:
        for slot in obj.material_slots:
            if slot.material and all(slot.material!=entry[0] for entry in source_materials):source_materials.append((slot.material,slot.material.name))
    for index,(material,_name) in enumerate(source_materials):material.name=f"__BAL_SOURCE_{index}"
    imported=None
    try:
        imported=export.import_asset(glb_report["path"],"glb",clear_scene=False);reimport=export.verify_reimport(source,imported["objects"],require_names=False)
    finally:
        if imported is not None:
            imported_materials=[]
            for obj in imported["objects"]:
                for slot in getattr(obj,"material_slots",[]):
                    if slot.material and slot.material not in imported_materials:imported_materials.append(slot.material)
            for index,material in enumerate(imported_materials):material.name=f"__BAL_IMPORTED_{index}"
        for material,name in source_materials:material.name=name
    metadata={"schema":"blenderassetlab.asset-pipeline.v1","status":"PASS" if reimport["status"]=="PASS" else "FAIL","asset_name":asset_name,"variant":variant,"basename":base,"units":{"internal":"meters","unreal_centimeters_per_meter":100,"glb_axis":"Y-up","fbx_forward":"-Z","fbx_up":"Y","unreal_import_tested":False},"collection":collection.name,"geometry_validation":geometry,"blend":blend_report,"fbx":fbx_report,"glb":glb_report,"glb_reimport":reimport,"preview":preview_report}
    metadata_path=root/(base+".validation.json");metadata_path.write_text(json.dumps(metadata,indent=2)+"\n",encoding="utf-8")
    if metadata["status"]!="PASS":raise asset_finishing.FinishingError("GLB reimport verification failed",metadata,imported["objects"])
    metadata["metadata_path"]=str(metadata_path);metadata["output_dir"]=str(root);return metadata

__all__=["deterministic_name","organize_collection","setup_preview","export_asset"]
