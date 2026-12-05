"""Executed in Blender: Principled inputs, nodes, tags and assignment tests."""
import json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from assetlab.modeling import industrial_materials as im
from references import materials,primitives,validation
started=time.perf_counter();checks=[]
def check(n,c,m=None,e=True):
 o=bool(c);checks.append({"name":n,"status":"PASS" if o else "FAIL","measured":m,"expected":e})
 if not o:raise AssertionError(f"{n}: {m!r} != {e!r}")
def raises(n,t,f):
 try:f()
 except t as x:checks.append({"name":n,"status":"PASS","measured":type(x).__name__,"expected":t.__name__});return
 raise AssertionError(f"{n}: expected {t.__name__}")
def node(m):return materials.principled_node(m)
try:
 bpy.ops.wm.read_factory_settings(use_empty=True)
 paint=im.painted_steel("SafetyYellow",(.82,.52,.04,1),.31,.03,.4);p=node(paint)
 check("paint_metallic",math.isclose(p.inputs["Metallic"].default_value,.03,abs_tol=1e-6),p.inputs["Metallic"].default_value,.03);check("paint_roughness",math.isclose(p.inputs["Roughness"].default_value,.31,abs_tol=1e-6));check("paint_procedural",paint["bal_procedural"] is True);check("paint_noise",sum(n.type=="TEX_NOISE" for n in paint.node_tree.nodes)==1);check("paint_export_limit","baking" in paint["bal_export_limitation"].lower())
 bare=im.bare_metal("Machined",(.55,.57,.6,1),.18);b=node(bare);check("bare_metallic",math.isclose(b.inputs["Metallic"].default_value,1,abs_tol=1e-6));check("bare_nonprocedural",bare["bal_procedural"] is False)
 worn=im.worn_metal("Worn",(.12,.16,.2,1),(.5,.45,.38,1),.5,6,.27);w=node(worn);check("worn_metallic",math.isclose(w.inputs["Metallic"].default_value,.72,abs_tol=1e-6));check("worn_nodes",sum(n.type=="TEX_NOISE" for n in worn.node_tree.nodes)==1 and sum(n.type=="BUMP" for n in worn.node_tree.nodes)==1);check("worn_category",worn["bal_material_category"]=="worn_metal")
 rubber=im.rubber("Seal",(.02,.025,.03,1),.8,.3);r=node(rubber);check("rubber_dielectric",math.isclose(r.inputs["Metallic"].default_value,0,abs_tol=1e-6));check("rubber_ior",math.isclose(r.inputs["IOR"].default_value,1.52,abs_tol=1e-6));check("rubber_noise",sum(n.type=="TEX_NOISE" for n in rubber.node_tree.nodes)==1)
 glass=im.industrial_glass("Guard",(.7,.9,1,1),.04,1.47);g=node(glass);check("glass_transmission",math.isclose(g.inputs["Transmission Weight"].default_value,1,abs_tol=1e-6));check("glass_ior",math.isclose(g.inputs["IOR"].default_value,1.47,abs_tol=1e-6));check("glass_category",glass["bal_material_category"]=="glass")
 indicator=im.emissive_indicator("StatusGreen",(.1,1,.2,1),7.5,(.01,.03,.01,1));e=node(indicator);check("indicator_strength",math.isclose(e.inputs["Emission Strength"].default_value,7.5,abs_tol=1e-6));check("indicator_color",tuple(round(x,3) for x in e.inputs["Emission Color"].default_value)==(.1,1,.2,1));check("indicator_base",tuple(round(x,3) for x in e.inputs["Base Color"].default_value)==(.01,.03,.01,1))
 palette=im.standard_palette("Test");check("palette_keys",set(palette)=={"paint","paint_worn","metal","worn","rubber","glass","indicator"},sorted(palette));check("palette_unique",len({m.name for m in palette.values()})==7)
 objects=[]
 for i,(label,mat) in enumerate(palette.items()):
  obj=primitives.create_box("Sample_"+label,(.2,.2,.2),location=(i*.3,0,0));index=im.assign(obj,mat);objects.append(obj);check(label+"_slot",index==0,index,0);check(label+"_assigned",obj.material_slots[0].material==mat)
 check("assignment_validation",all(validation.validate_mesh(o,closed_solid=True,require_materials=True)["status"]=="PASS" for o in objects))
 same=im.assign(objects[0],palette["paint"]);check("assignment_reuses_slot",same==0 and len(objects[0].material_slots)==1,{"index":same,"slots":len(objects[0].material_slots)},{"index":0,"slots":1})
 count=len(bpy.data.materials)
 raises("reject_paint_roughness",ValueError,lambda:im.painted_steel("Bad",roughness=1.1))
 raises("reject_variation",ValueError,lambda:im.bare_metal("Bad",variation=-.1))
 raises("reject_wear_scale",ValueError,lambda:im.worn_metal("Bad",wear_scale=0))
 raises("reject_bump",ValueError,lambda:im.worn_metal("Bad",bump_strength=-1))
 raises("reject_rubber_variation",ValueError,lambda:im.rubber("Bad",variation=2))
 raises("reject_glass_ior",ValueError,lambda:im.industrial_glass("Bad",ior=.8))
 raises("reject_emission",ValueError,lambda:im.emissive_indicator("Bad",strength=-1))
 raises("reject_off_color",ValueError,lambda:im.emissive_indicator("Bad",off_color=(2,0,0)))
 check("invalid_materials_not_created",len(bpy.data.materials)==count,len(bpy.data.materials),count)
 status="PASS"
except Exception as x:
 status="FAIL";checks.append({"name":"uncaught_exception","status":"FAIL","measured":repr(x),"expected":"none"});raise
finally:
 result={"module":"industrial_materials","status":status,"assertions":len(checks),"failures":sum(c["status"]=="FAIL" for c in checks),"duration_seconds":round(time.perf_counter()-started,6),"checks":checks};out=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005";out.mkdir(parents=True,exist_ok=True);(out/"industrial_materials.json").write_text(json.dumps(result,indent=2)+"\n");print("BAL005_RESULT "+json.dumps({k:result[k] for k in ("module","status","assertions","failures","duration_seconds")}))
