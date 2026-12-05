"""Reopen one saved BAL-005 blend and write a separate studio preview."""
import argparse,hashlib,json,os,struct,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from references import camera_lighting,rendering

def geometry_digest(objects):
    digest=hashlib.sha256()
    for obj in sorted(objects,key=lambda item:item.name):
        digest.update(obj.name.encode());digest.update(struct.pack("<16d",*[float(v) for row in obj.matrix_world for v in row]))
        for vertex in obj.data.vertices:digest.update(struct.pack("<3d",*map(float,vertex.co)))
        for polygon in obj.data.polygons:digest.update(struct.pack("<I",len(polygon.vertices)));digest.update(struct.pack(f"<{len(polygon.vertices)}I",*polygon.vertices))
    return digest.hexdigest()

parser=argparse.ArgumentParser();parser.add_argument("--label",required=True);parser.add_argument("--basename",required=True);args=parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
meshes=[obj for obj in bpy.context.scene.objects if obj.type=="MESH"]
if not meshes:raise RuntimeError("saved blend contains no mesh objects")
before=geometry_digest(meshes);materials=sorted({slot.material.name for obj in meshes for slot in obj.material_slots if slot.material})
for obj in list(bpy.context.scene.objects):
    if obj.type in {"CAMERA","LIGHT"}:bpy.data.objects.remove(obj,do_unlink=True)
bounds=camera_lighting.world_space_bounds(meshes);center=Vector(bounds["center"]);radius=max(float(bounds["radius"]),.2)
camera=camera_lighting.create_camera("BAL006PreviewCamera",camera_type="ORTHO",ortho_scale=radius*2.5,clip_start=.01,clip_end=max(1000,radius*20))
camera_lighting.frame_objects(camera,meshes,margin=1.18,direction=(1.25,-1.5,.9),aspect=1280/960);camera_lighting.set_scene_camera(camera)
camera_lighting.configure_world((.18,.18,.18,1),.45)
lights={
 "key":camera_lighting.create_area_light("BAL006Key",center+Vector((radius*1.5,-radius*1.3,radius*1.7)),center,1100,radius*.9,(1,.96,.9,1)),
 "fill":camera_lighting.create_area_light("BAL006Fill",center+Vector((-radius*1.4,-radius*.7,radius*.8)),center,430,radius*1.2,(.86,.92,1,1)),
 "rim":camera_lighting.create_area_light("BAL006Rim",center+Vector((.2*radius,radius*1.6,radius*1.25)),center,780,radius*.65,(1,.91,.82,1)),
}
bpy.context.scene.view_settings.look="Medium High Contrast";bpy.context.scene.view_settings.exposure=.35
after=geometry_digest(meshes)
if before!=after:raise AssertionError("preview setup changed modeled geometry or transforms")
root=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal006"/"corrected_previews";root.mkdir(parents=True,exist_ok=True);png=root/(args.basename+"--improved.png")
started=time.perf_counter();render=rendering.render_scene(bpy.context.scene,png,64,(1280,960),8,False,True,8,True)
report={"schema":"blenderassetlab.bal006-preview.v1","status":"PASS","asset":args.label,"source_blend":bpy.data.filepath,"output":str(png),"geometry_digest_before":before,"geometry_digest_after":after,"geometry_unchanged":before==after,"mesh_objects":len(meshes),"materials_preserved":materials,"settings":{"resolution":[1280,960],"engine":"CYCLES","device":"CPU","samples":64,"threads":8,"denoising":True,"camera":"ORTHO","camera_direction":[1.25,-1.5,.9],"margin":1.18,"background_rgba":[.18,.18,.18,1],"lights":["key","fill","rim"],"exposure":.35},"render":render,"seconds":round(time.perf_counter()-started,6)}
path=root/(args.basename+"--improved.json");path.write_text(json.dumps(report,indent=2)+"\n");print("BAL006_PREVIEW "+json.dumps({"status":"PASS","asset":args.label,"png":str(png),"seconds":report["seconds"]}))
