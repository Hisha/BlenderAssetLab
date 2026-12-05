"""Build two headless BAL-005 industrial demonstrations and export artifacts."""
import json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import bpy
from mathutils import Vector
from assetlab.modeling import (access_systems,armor_panels,asset_pipeline,cooling_systems,
    hydraulic_systems,industrial_materials,power_systems,structural_components)

def move(objects,offset):
    delta=Vector(offset)
    for obj in objects:obj.matrix_world.translation+=delta
    bpy.context.view_layer.update()

def build_actuator_station():
    palette=industrial_materials.standard_palette("ActuatorStation")
    hose_rubber=industrial_materials.rubber("ActuatorStationHoseRubber",variation=0)
    platform=structural_components.platform("StationPlatform",(0,0,0),(3.6,1.8),.06,.16,palette["metal"])
    unit=power_systems.power_unit("HydraulicPower",(-.55,0,.22),.72,.28,False,palette["paint"])
    actuator=hydraulic_systems.hydraulic_cylinder_between("LiftActuator",(-1.35,-.55,.45),(.75,-.55,1.65),1.75,.75,.115,.042,.24,.025,.032,palette["paint"],palette["metal"])
    hose=hydraulic_systems.hydraulic_hose("PressureHose",[(-.3,-.2,.65),(-.1,-.65,.9),(.4,-.8,1.25),(.72,-.58,1.55)],.018,.032,.05,True,hose_rubber)
    vent=cooling_systems.vent_assembly("CoolingVent",(1.25,.35,.9),(0,1,.15),(.8,.5),.42,6,palette["paint"])
    access=access_systems.removable_access_panel("ServicePanel",[(-.45,-.3),(.45,-.3),(.5,.18),(.25,.36),(-.4,.34)],.05,[(-.28,-.15),(.28,-.15),(.25,.16),(-.25,.16)],(1.1,-.55,.85),(0,-1,0),False,palette["paint"])
    objects=platform.objects+unit.objects+actuator.objects+hose.objects+vent.objects+access.objects
    return objects,{"configuration":"mounted hydraulic actuator and vented power enclosure","object_count":len(objects)}

def build_generator_walkway():
    palette=industrial_materials.standard_palette("GeneratorWalkway")
    walk=access_systems.walkway("GeneratorWalkway",(0,0,0),(4.2,1.2),.055,.16,.9,True,palette["metal"])
    unit=power_systems.power_unit("GeneratorSet",(-.45,0,.24),.78,.31,True,palette["paint"])
    exchanger=cooling_systems.heat_exchanger("GeneratorCooler",(1.15,.75,.18),2,5,14,palette["metal"]);move(exchanger.objects,(1.35,0,.85))
    hatch=access_systems.hatch("InspectionHatch",(-1.5,0,.28),(.7,.55),.04,38,palette["paint"])
    duct=cooling_systems.rectangular_duct("ExhaustDuct",(.7,.35,.75),(1.55,.6,1.45),(.42,.28),.025,palette["metal"])
    objects=walk.objects+unit.objects+exchanger.objects+hatch.objects+[duct]
    return objects,{"configuration":"fan-cooled generator with walkway, hatch and exchanger","object_count":len(objects)}

def run():
    root=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005"/"demo";root.mkdir(parents=True,exist_ok=True);results=[]
    for asset,variant,builder in (("Industrial Actuator Station","standard",build_actuator_station),("Generator Service Walkway","compact",build_generator_walkway)):
        bpy.ops.wm.read_factory_settings(use_empty=True);objects,description=builder();started=time.perf_counter()
        report=asset_pipeline.export_asset(objects,root,asset,variant,True,(192,144),4,2,False)
        if report["status"]!="PASS":raise AssertionError(f"pipeline failed for {asset}")
        results.append({"asset":asset,"variant":variant,"description":description,"pipeline":report,"seconds":round(time.perf_counter()-started,6)})
    summary={"schema":"blenderassetlab.bal005-demo.v1","status":"PASS","configurations":results,"count":len(results)}
    path=root/"demonstration_summary.json";path.write_text(json.dumps(summary,indent=2)+"\n");print("BAL005_DEMO "+json.dumps({"status":"PASS","count":len(results),"path":str(path)}));return summary

if __name__=="__main__":run()
