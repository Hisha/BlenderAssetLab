"""Build and export a compact tracked articulated BAL-006 demonstration."""
import json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import (articulated_assemblies,asset_pipeline,cabling_systems,
    containers_and_tanks,hull_geometry,industrial_materials,modular_connections,
    tooling_components,tracks_and_wheels)

def run():
    bpy.ops.wm.read_factory_settings(use_empty=True);started=time.perf_counter();palette=industrial_materials.standard_palette("BAL006Machine");rubber=industrial_materials.rubber("BAL006TrackRubber",variation=0)
    objects=[];wheel_centers=[]
    centers_x=(-1.15,0,1.15)
    for side_index,y in enumerate((-.62,.62)):
        centers=[(x,y,.48) for x in centers_x];wheel_centers.append(centers)
        track=tracks_and_wheels.continuous_track_loop(f"Track{side_index+1}",centers,.42,(0,1,0),.145,.18,.042,18,rubber);objects+=track.objects
        for i,center in enumerate(centers):objects+=tracks_and_wheels.road_wheel(f"Road{side_index+1}_{i+1}",center,(0,1,0),.36,.15,.085,.78,palette["metal"]).objects
    profile_a=hull_geometry.cross_section("ROUNDED_RECTANGLE",(1.35,.62),16,.09);profile_b=hull_geometry.cross_section("ROUNDED_RECTANGLE",(1.12,.72),16,.08)
    hull=hull_geometry.section_loft("MachineHull",[{"profile":profile_a,"center":(-1.05,0,.92),"normal":(1,0,.08),"up_hint":(0,0,1)},{"profile":profile_b,"center":(1.0,0,1.02),"normal":(1,0,.08),"up_hint":(0,0,1)}],True,palette["paint"]);objects.append(hull)
    arm=articulated_assemblies.articulated_arm("ServiceArm",(-.45,0,1.35),(1.15,.9),(32,-48),(0,1,0),(1,0,0),((-10,55),(-65,10)),.18,.12,None,palette["paint"]);objects+=arm.objects
    tool_point=Vector(arm.attachments["tool"]);bucket_forward=Vector((1,0,-.25)).normalized();bucket_up=Vector((0,0,1));bucket_up=(bucket_up-bucket_forward*bucket_up.dot(bucket_forward)).normalized();bucket_origin=tool_point+bucket_forward*(.58*.55)-bucket_up*(.5*.24);bucket=tooling_components.excavator_bucket("Bucket",bucket_origin,bucket_forward,bucket_up,.78,.58,.5,.03,4,.13,palette["paint"],palette["metal"]);objects+=bucket.objects
    tank=containers_and_tanks.cylindrical_tank("UtilityTank",(-.55,0,1.45),(0,1,0),.22,.65,"ROUNDED",.09,2,palette["metal"]);objects+=tank.objects
    cable=cabling_systems.routed_cable("ArmCable",[(-.45,.18,1.48),(.15,.2,1.75),(.72,.2,1.8),tuple(tool_point+Vector((0,.2,.12)))],.012,.055,2,True,True,rubber,palette["metal"]);objects+=cable.objects
    plate=modular_connections.mounting_plate("RearModuleMount",(-.9,-.36,1.05),(0,-1,0),(0,0,1),(.42,.28),.025,"RECTANGLE",4,(.3,.18),.14,.012,palette["paint"],palette["metal"]);objects+=plate.objects
    root=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal006"/"demo";report=asset_pipeline.export_asset(objects,root,"Tracked Articulated Utility Machine","bal006",True,(384,288),8,4,False)
    relationships={"track_link_counts":[len([o for o in objects if o.name.startswith(f"Track{i+1}_Link")]) for i in range(2)],"wheel_centers":wheel_centers,"arm_base":arm.attachments["base"],"arm_tool":arm.attachments["tool"],"bucket_mount":bucket.attachments["mount"],"tool_alignment_error_m":float((Vector(arm.attachments["tool"])-Vector(bucket.attachments["mount"])).length),"source_object_count":len(objects)}
    if relationships["tool_alignment_error_m"]>1e-5:raise AssertionError("bucket mount is not aligned to arm tool attachment")
    summary={"schema":"blenderassetlab.bal006-demo.v1","status":"PASS","configuration":"tracked articulated utility machine with bucket, tank, cable and modular mount","pipeline":report,"relationships":relationships,"seconds":round(time.perf_counter()-started,6),"limitations":["visual mechanisms only","no physics/contact simulation","no engineering certification","Blender GLB reimport verified; Unreal not tested"]}
    path=root/"demonstration_summary.json";path.write_text(json.dumps(summary,indent=2)+"\n");print("BAL006_DEMO "+json.dumps({"status":"PASS","objects":len(objects),"path":str(path),"seconds":summary["seconds"]}));return summary
if __name__=="__main__":run()
