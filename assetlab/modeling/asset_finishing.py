"""Explicit cleanup, normals, evaluated geometry, materials and bounds checks."""
from __future__ import annotations
import math
import bpy
from references import materials,mesh_creation,validation
from ._core import positive

class FinishingError(ValueError):
    """Raised with the measured report and retained candidate on failure."""
    def __init__(self,message,report=None,candidate=None):
        super().__init__(message);self.report=report;self.candidate=candidate

def normal_report(obj,closed_solid=True):
    """Report finite/unit face normals and signed-volume orientation."""
    if not hasattr(obj,"type") or obj.type!="MESH":raise TypeError("obj must be a mesh")
    zero=[];nonfinite=[]
    for polygon in obj.data.polygons:
        length=polygon.normal.length
        if not all(math.isfinite(float(v)) for v in polygon.normal):nonfinite.append(polygon.index)
        if length<=1e-9:zero.append(polygon.index)
    volume=validation.signed_volume(obj) if obj.data.polygons else None
    oriented=(not closed_solid) or (volume is not None and volume["finite"] and volume["world_signed_volume"]>0)
    return {"status":"PASS" if not zero and not nonfinite and oriented else "FAIL","zero_normals":zero,"non_finite_normals":nonfinite,"volume":volume,"outward":oriented}

def evaluated_mesh_report(obj,closed_solid=True,**kwargs):
    """Validate actual modifier-evaluated geometry using a disposable mesh."""
    if not hasattr(obj,"type") or obj.type!="MESH":raise TypeError("obj must be a mesh")
    depsgraph=bpy.context.evaluated_depsgraph_get();evaluated=obj.evaluated_get(depsgraph);mesh=bpy.data.meshes.new_from_object(evaluated,depsgraph=depsgraph);temp=bpy.data.objects.new(obj.name+"_EvaluatedCheck",mesh);bpy.context.scene.collection.objects.link(temp);temp.matrix_world=obj.matrix_world.copy();bpy.context.view_layer.update()
    try:
        report=validation.validate_mesh(temp,closed_solid=closed_solid,**kwargs);report["source_object"]=obj.name;report["evaluated"]=True;return report
    finally:
        bpy.data.objects.remove(temp,do_unlink=True)
        if mesh.users==0:bpy.data.meshes.remove(mesh)

def cleanup_object(obj,merge_distance=1e-5,recalculate_normals=True,remove_loose=True,in_place=False,require_closed=True):
    """Clean a duplicate by default, measure changes, validate, and return it.

    Set ``in_place=True`` only to opt into mutating the original. Failed
    candidates are retained and attached to ``FinishingError`` for inspection.
    """
    if not hasattr(obj,"type") or obj.type!="MESH":raise TypeError("obj must be a mesh")
    merge_distance=positive(merge_distance,"merge_distance")
    candidate=obj
    if not in_place:
        candidate=obj.copy();candidate.data=obj.data.copy();candidate.name=obj.name+"_Clean";bpy.context.scene.collection.objects.link(candidate);bpy.context.view_layer.update()
    before=validation.mesh_statistics(candidate);mesh_creation.cleanup_mesh(candidate,merge_distance,recalculate_normals,remove_loose);after=validation.mesh_statistics(candidate);result=validation.validate_mesh(candidate,closed_solid=require_closed)
    report={"status":result["status"],"in_place":bool(in_place),"source":obj.name,"candidate":candidate.name,"before":before,"after":after,"validation":result,"changes":{"vertices":after["counts"]["vertices"]-before["counts"]["vertices"],"edges":after["counts"]["edges"]-before["counts"]["edges"],"faces":after["counts"]["faces"]-before["counts"]["faces"]}}
    if result["status"]!="PASS":raise FinishingError("cleanup result failed validation",report,candidate)
    return candidate,report

def assign_material(obj,material,replace=False):
    """Assign a material; replacing slots requires explicit ``replace=True``."""
    if not isinstance(material,bpy.types.Material):raise TypeError("material must be a Blender material")
    if replace:obj.data.materials.clear()
    return materials.assign_material(obj,material)

def combined_bounds(objects):
    """Return finite world-space min/max/center/size for mesh objects."""
    items=list(objects)
    if not items:raise ValueError("objects must not be empty")
    reports=[validation.mesh_bounds(obj,"WORLD") for obj in items];minimum=tuple(min(r["min"][i] for r in reports) for i in range(3));maximum=tuple(max(r["max"][i] for r in reports) for i in range(3));size=tuple(maximum[i]-minimum[i] for i in range(3));center=tuple((minimum[i]+maximum[i])/2 for i in range(3))
    return {"min":minimum,"max":maximum,"center":center,"size":size,"finite":all(math.isfinite(v) for v in minimum+maximum)}

def finish_asset(objects,cleanup=False,in_place=False,material=None,require_closed=True):
    """Optionally clean, assign material, then validate an object collection."""
    items=list(objects)
    if not items:raise ValueError("objects must not be empty")
    finished=[];cleanup_reports=[]
    for obj in items:
        target=obj
        if cleanup:target,report=cleanup_object(obj,in_place=in_place,require_closed=require_closed);cleanup_reports.append(report)
        if material is not None:assign_material(target,material)
        finished.append(target)
    report=validation.validate_objects(finished,closed_solid=require_closed,require_materials=material is not None);report["bounds"]=combined_bounds(finished);report["cleanup"]=cleanup_reports
    if report["status"]!="PASS":raise FinishingError("asset failed finishing validation",report,finished)
    return finished,report

__all__=["FinishingError","normal_report","evaluated_mesh_report","cleanup_object","assign_material","combined_bounds","finish_asset"]
